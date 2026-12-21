"""First-time guided resource overview, prerequisite check, and step-by-step login onboarding."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ..config import (
    AGY_PROFILES_DIR,
    COLAB_PROFILES_DIR,
    COLAB_SCOPES,
    DEFAULT_MAX_HM_PER_COLAB_ACCT,
    ENV_FILE,
    HOME,
    MAX_WORKERS_PER_ACCOUNT,
    ONBOARDING_FILE,
    PI_PROFILES_DIR,
    REPO_ROOT,
    agy_bin,
    atomic_write_json,
    find_bin,
    pi_bin,
    read_json,
)
from .colab import colab_reaper_status
from .probes import pi_auth_check, probe_agy_profile, probe_colab_profile, resolve_adc_email, run_survey
from .profiles import agy_env, write_email_hint

RESOURCE_CATALOG: list[dict[str, str]] = [
    {
        "lane": "Lane A (ALWAYS ON)",
        "name": "Gemini Web UI (gemini.google.com)",
        "pool": "Web UI Ultra Task allowance (slow-burn; nearly impossible to exhaust)",
        "limits": f"Up to {MAX_WORKERS_PER_ACCOUNT} concurrent Task workers / Ultra account (~7.8 GiB RAM & 20 GiB / 471k inodes shared per account VM)",
        "setup": "Sign each Ultra account into your attached Chrome window + enable chrome://inspect/#remote-debugging",
    },
    {
        "lane": "Lane B1 (PARALLEL w/ Lane A)",
        "name": "pi CLI via Google AI Ultra 3P OAuth (google-ai-ultra)",
        "pool": "$100/month free credit x 12 months per Ultra account (separate from Web UI & agy; 7-day OAuth renewal)",
        "limits": "Isolated --agent-dir ~/.pi/profiles/<name>; runs concurrently with Web UI & API keys",
        "setup": "fleet_resources.py login pi-oauth <profile>",
    },
    {
        "lane": "Lane B1 (PARALLEL w/ Lane A)",
        "name": "pi CLI via Gemini API Key (google / AI Studio)",
        "pool": "ANOTHER free $100/month promo credit per account (AI Studio: Cloud Billing + non-recurring $5 + link to new API key + accept promo)",
        "limits": f"Packed in {ENV_FILE} (chmod 600) as GOOGLE_GEMINI_API_KEY_0..N-1 (indices independent of Chrome /u/K/)",
        "setup": f"Append GOOGLE_GEMINI_API_KEY_<i>=<key> to {ENV_FILE}",
    },
    {
        "lane": "Lane B2 (PARALLEL w/ Lane A after B1 exhausted)",
        "name": "Commandline agy CLI (Antigravity)",
        "pool": "Direct Antigravity 5h + weekly quota (separate from Web UI & pi; guarded fail-closed until B1 pools deplete)",
        "limits": "1 isolated worker per account (HOME=~/.agy/profiles/<name>, --no-server)",
        "setup": "fleet_resources.py login agy <profile>",
    },
    {
        "lane": "Compute Offload (PARALLEL, NON-PMU ONLY)",
        "name": "Google Colab High-Mem Farm (--high-mem)",
        "pool": "~2,500-5,000 Compute Units/month per Ultra account (expires monthly; strict ZERO-STANDBY billing with 15s auto-reaper)",
        "limits": f"Up to ~{DEFAULT_MAX_HM_PER_COLAB_ACCT}x 8-core / 50 GB RAM / 226 GB disk hm VMs per account (0.26 CU/hr; NEVER for hardware PMU!)",
        "setup": "fleet_resources.py login colab <profile> (ignore gcloud's harmless quota-project warning)",
    },
]


def check_prerequisites(*, live_web_connected: bool = False) -> list[dict[str, Any]]:
    """Inspect required and optional CLI tools plus Chrome remote debugging availability."""
    chrome_candidates = [
        HOME / ".config" / "google-chrome" / "DevToolsActivePort",
        HOME / ".config" / "google-chrome-beta" / "DevToolsActivePort",
        HOME / ".config" / "google-chrome-unstable" / "DevToolsActivePort",
        HOME / ".config" / "chromium" / "DevToolsActivePort",
        HOME / "Library" / "Application Support" / "Google" / "Chrome" / "DevToolsActivePort",
    ]
    chrome_path = next((str(p) for p in chrome_candidates if p.is_file()), None)
    if not chrome_path and live_web_connected:
        chrome_path = "connected via live agent-browser session"
    if not chrome_path:
        try:
            r = subprocess.run(["ps", "-eo", "args="], capture_output=True, text=True, timeout=4)
            if r.returncode == 0 and (
                "agent-browser-linux" in r.stdout
                or "agent-browser-darwin" in r.stdout
                or "--remote-debugging-port" in r.stdout
            ):
                chrome_path = "active Chrome CDP / agent-browser daemon"
        except Exception:
            pass
    tools = [
        ("agent-browser", find_bin("agent-browser"), "npm install -g agent-browser", "Required for Lane A Web UI & Dashboard"),
        ("pi", find_bin("pi", [HOME / "bin" / "pi", HOME / ".pi" / "agent" / "bin" / "pi"]), "Install pi CLI", "Required for Lane B1 (3P Ultra OAuth + Gemini API keys)"),
        ("agy", find_bin("agy", [HOME / "bin" / "agy", HOME / ".local" / "bin" / "agy"]), "Install Antigravity CLI (agy)", "Required for Lane B2 (multi-account CLI fallback)"),
        ("colab", find_bin("colab", [HOME / ".local" / "bin" / "colab"]), "uv tool install google-colab-cli", "Required for Colab compute offload"),
        ("gcloud", find_bin("gcloud"), "Install Google Cloud CLI (gcloud)", "Required for Colab ADC OAuth login"),
        ("chrome-devtools", chrome_path, "Open chrome://inspect/#remote-debugging -> Allow remote debugging", "Required to attach Chrome without launching a fresh profile"),
    ]
    return [
        {"name": name, "installed": bool(path), "path": path, "installHint": hint, "purpose": purpose}
        for name, path, hint, purpose in tools
    ]


def is_onboarding_complete() -> bool:
    data = read_json(ONBOARDING_FILE, None)
    return isinstance(data, dict) and bool(data.get("completed"))


def mark_onboarding_complete(target_accounts: int, gaps_remaining: int) -> dict[str, Any]:
    payload = {
        "completed": True,
        "completedTs": int(time.time()),
        "targetUltraCount": target_accounts,
        "gapsRemaining": gaps_remaining,
    }
    atomic_write_json(ONBOARDING_FILE, payload)
    return payload


def cmd_login(args: argparse.Namespace) -> int:
    """Initialize an isolated per-account profile directory and run (or print) interactive login."""
    svc = args.service
    prof = args.profile
    if svc == "agy":
        pdir = AGY_PROFILES_DIR / prof
        gdir = pdir / ".gemini"
        if not args.print_only:
            gdir.mkdir(parents=True, exist_ok=True)
            pdir.chmod(0o700)
            skills_src = HOME / ".gemini" / "skills"
            skills_dst = gdir / "skills"
            if skills_src.is_dir() and not skills_dst.exists():
                skills_dst.symlink_to(skills_src)
        cmd = [agy_bin(), "login"] + (["--no-browser"] if args.no_browser else [])
        print(f"# Isolated agy OAuth login for profile '{prof}' ({pdir}):")
        print(f"HOME={shlex.quote(str(pdir))} {shlex.join(cmd)}")
        if args.print_only:
            return 0
        rc = subprocess.call(cmd, env=agy_env(pdir))
        if rc == 0:
            info = probe_agy_profile(pdir, check_quota=False)
            print(f"Verified agy profile '{prof}': signedIn={info['signedIn']} email={info['email']}")
        return rc

    if svc in ("pi-oauth", "pi-api-key"):
        pdir = PI_PROFILES_DIR / prof
        if not args.print_only:
            pdir.mkdir(parents=True, exist_ok=True)
            pdir.chmod(0o700)
        if svc == "pi-oauth":
            cmd = [pi_bin(), "--agent-dir", str(pdir), "auth", "login", "google-ai-ultra"]
            if args.no_browser:
                cmd.append("--no-browser")
        else:
            cmd = [pi_bin(), "--agent-dir", str(pdir), "auth", "login", "google", "--api-key"]
        print(f"# Isolated {svc} login for profile '{prof}' ({pdir}):")
        print(shlex.join(cmd))
        if args.print_only:
            return 0
        rc = subprocess.call(cmd)
        if rc == 0:
            if args.email:
                write_email_hint(pdir, args.email)
            prov = "google-ai-ultra" if svc == "pi-oauth" else "google"
            print(f"Verified {svc} profile '{prof}': {pi_auth_check(pdir, prov)}")
        return rc

    if svc == "colab":
        pdir = COLAB_PROFILES_DIR / prof
        gdir = pdir / "gcloud"
        adc_link = pdir / "adc.json"
        if not args.print_only:
            gdir.mkdir(parents=True, exist_ok=True)
            pdir.chmod(0o700)
            gdir.chmod(0o700)
        cmd = ["gcloud", "auth", "application-default", "login", f"--scopes={COLAB_SCOPES}"]
        if args.no_browser:
            cmd.append("--no-launch-browser")
        print(f"# Isolated Colab ADC OAuth login for Ultra profile '{prof}' ({pdir}):")
        print(
            "# NOTE: Ignore gcloud's harmless 'WARNING: Cannot find a quota project to add to ADC' — "
            "do NOT run `gcloud auth application-default set-quota-project` (Colab does not use a GCP quota project)."
        )
        print(
            f"mkdir -p {shlex.quote(str(gdir))} && "
            f"CLOUDSDK_CONFIG={shlex.quote(str(gdir))} {shlex.join(cmd)} && "
            f"ln -sf gcloud/application_default_credentials.json {shlex.quote(str(adc_link))}"
        )
        if args.print_only:
            return 0
        env = os.environ.copy()
        env["CLOUDSDK_CONFIG"] = str(gdir)
        rc = subprocess.call(cmd, env=env)
        if rc == 0:
            if adc_link.is_symlink() or adc_link.exists():
                adc_link.unlink()
            adc_link.symlink_to("gcloud/application_default_credentials.json")
            em = args.email or resolve_adc_email(pdir)
            write_email_hint(pdir, em)
            info = probe_colab_profile(pdir, live=True)
            print(
                f"Verified Colab profile '{prof}': email={info['email']} balance={info['balanceUnits']} CU "
                "(any gcloud quota-project warning above is harmless and can be ignored)"
            )
        return rc

    print(f"Unknown service: {svc}", file=sys.stderr)
    return 2


def build_onboarding_plan(survey: dict[str, Any], prereqs: list[dict[str, Any]]) -> dict[str, Any]:
    """Construct a structured step-by-step setup plan across all 5 resource lanes."""
    script_ref = f"python3 {REPO_ROOT / 'fleet_resources.py'}"
    panel_ref = f"python3 {REPO_ROOT / 'gemini_panel.py'}"
    expected = survey.get("expectedProfiles") or ["gemini0"]
    pi_by = {p["profile"]: p for p in survey.get("pi", [])}
    agy_by = {a["profile"]: a for a in survey.get("agy", [])}
    colab_by = {c["profile"]: c for c in survey.get("colab", [])}
    web_ultra = [a for a in survey.get("web", {}).get("accounts", []) if a.get("isUltra")]
    api_slots = survey.get("piApiEnvSlots", [])

    steps: list[dict[str, Any]] = []
    missing_tools = [t for t in prereqs if not t["installed"]]
    steps.append({
        "step": 1,
        "title": "Install prerequisites & enable Chrome remote debugging",
        "ready": len(missing_tools) == 0,
        "actions": [f"{t['name']}: {t['installHint']} ({t['purpose']})" for t in missing_tools]
        or ["All required binaries and Chrome DevToolsActivePort are ready."],
    })
    steps.append({
        "step": 2,
        "title": "Sign Google AI Ultra accounts into Chrome Gemini Web UI (Lane A: 15 workers/account)",
        "ready": len(web_ultra) >= max(1, survey.get("targetUltraCount", 1)),
        "actions": [
            "Open https://gemini.google.com/u/0/app in Chrome and sign into every Ultra account (profile avatar -> Add another account).",
            "Attach ONCE: agent-browser --session gemini-pool --auto-connect (click Allow in Chrome; never re-run --auto-connect after connecting).",
            "Disable Chrome's download popup at chrome://settings/downloads ('Show downloads when they're done' -> OFF).",
            f"Verify accounts & quotas: python3 {REPO_ROOT / 'gemini_backend.py'} quota",
        ],
    })

    missing_pi_oauth = [p for p in expected if p not in pi_by or not pi_by[p].get("oauthReady")]
    steps.append({
        "step": 3,
        "title": "Log into pi 3P Ultra OAuth ($100/mo x 12mo separate pool — Lane B1)",
        "ready": len(missing_pi_oauth) == 0 and len(expected) > 0,
        "missingProfiles": missing_pi_oauth,
        "actions": [f"{script_ref} login pi-oauth {p}" for p in missing_pi_oauth]
        or [f"All {len(expected)} pi-oauth profiles are authenticated and ready."],
    })

    target_n = max(1, survey.get("targetUltraCount", 1))
    missing_api = max(0, target_n - len(api_slots))
    steps.append({
        "step": 4,
        "title": "Add packed Gemini API keys to ~/.env ($100/mo AI Studio promo each — Lane B1)",
        "ready": missing_api == 0,
        "actions": (
            [
                "For each Ultra account: open https://aistudio.google.com -> add Cloud Billing -> fund with non-recurring $5 -> link billing to a new API key -> accept the $100/mo promo popup.",
                f"Store packed keys in {ENV_FILE} (chmod 600 {ENV_FILE}) as GOOGLE_GEMINI_API_KEY_0 .. GOOGLE_GEMINI_API_KEY_{target_n - 1}.",
            ]
            if missing_api > 0
            else [f"All {len(api_slots)}/{target_n} packed Gemini API key slots are configured in {ENV_FILE}."]
        ),
    })

    missing_agy = [p for p in expected if p not in agy_by or not agy_by[p].get("signedIn")]
    steps.append({
        "step": 5,
        "title": "Log into isolated multi-account agy CLI profiles (Lane B2 fallback)",
        "ready": len(missing_agy) == 0 and len(expected) > 0,
        "missingProfiles": missing_agy,
        "actions": [f"{script_ref} login agy {p}" for p in missing_agy]
        or [f"All {len(expected)} agy CLI profiles are signed in."],
    })

    missing_colab = [p for p in expected if p not in colab_by or not colab_by[p].get("hasAdc")]
    steps.append({
        "step": 6,
        "title": "Log into isolated per-account Colab ADC profiles (Compute Offload, Non-PMU, Zero-Standby)",
        "ready": len(missing_colab) == 0 and len(expected) > 0,
        "missingProfiles": missing_colab,
        "actions": (
            [
                "# Ignore gcloud's harmless 'Cannot find a quota project to add to ADC' warning — do NOT run set-quota-project!",
                *[f"{script_ref} login colab {p}" for p in missing_colab],
            ]
            if missing_colab
            else [f"All {len(expected)} Colab ADC profiles are configured."]
        ),
    })

    reaper_running = bool(colab_reaper_status().get("running"))
    steps.append({
        "step": 7,
        "title": "Mount Single-Tab Fleet Control Panel & arm 15s zero-standby Colab auto-reaper",
        "ready": reaper_running,
        "actions": [
            f"{panel_ref} --session gemini-pool inject --seed --wait-secs 3",
            f"{script_ref} colab reaper-start --idle-secs 60 --interval 15",
            f"{script_ref} onboard --mark-complete",
        ],
    })

    return {
        "onboardingComplete": is_onboarding_complete(),
        "resourceCatalog": RESOURCE_CATALOG,
        "prerequisites": prereqs,
        "targetUltraCount": survey.get("targetUltraCount", 0),
        "expectedProfiles": expected,
        "steps": steps,
        "setupGapsCount": len(survey.get("setupGaps", [])),
    }


def _print_onboarding_human(plan: dict[str, Any], survey: dict[str, Any]) -> None:
    print("=" * 78)
    print("GEMINI-FLEET — MULTI-RESOURCE INVENTORY & GUIDED LOGIN ONBOARDING")
    print("=" * 78)
    print(f"First-run onboarding marked complete: {plan['onboardingComplete']}\n")

    print("1. ALL FIVE COORDINATED RESOURCE LANES (4 Separate LLM Pools + Cloud Compute):")
    for idx, res in enumerate(plan["resourceCatalog"], 1):
        print(f"   [{idx}] {res['lane']} — {res['name']}")
        print(f"       Pool:   {res['pool']}")
        print(f"       Limits: {res['limits']}")
        print(f"       Setup:  {res['setup']}")
    print()

    print("2. LOCAL PREREQUISITES:")
    for t in plan["prerequisites"]:
        mark = "OK  " if t["installed"] else "MISS"
        print(f"   [{mark}] {t['name']:16s} {t['path'] or t['installHint']}")
    print()

    print("3. CURRENT PER-ACCOUNT READINESS MATRIX:")
    expected = plan["expectedProfiles"]
    pi_by = {p["profile"]: p for p in survey.get("pi", [])}
    agy_by = {a["profile"]: a for a in survey.get("agy", [])}
    colab_by = {c["profile"]: c for c in survey.get("colab", [])}
    web_n = survey["prioritySummary"]["tier1_webUltraAccounts"]
    api_n = len(survey.get("piApiEnvSlots", []))
    print(f"   Web UI Ultra logins detected: {web_n} ({web_n * MAX_WORKERS_PER_ACCOUNT} max concurrent tasks)")
    print(f"   Packed ~/.env Gemini API keys: {api_n}/{max(1, survey['targetUltraCount'])}")
    print(f"   {'Profile':10s} {'pi-OAuth':10s} {'agy CLI':10s} {'Colab ADC':12s} Email")
    print("   " + "-" * 64)
    for prof in expected:
        po = "READY" if (pi_by.get(prof) or {}).get("oauthReady") else "MISSING"
        ag = "READY" if (agy_by.get(prof) or {}).get("signedIn") else "MISSING"
        cb_d = colab_by.get(prof) or {}
        cb = f"{cb_d['balanceUnits']:.0f} CU" if cb_d.get("hasAdc") and cb_d.get("balanceUnits") is not None else ("READY" if cb_d.get("hasAdc") else "MISSING")
        em = (agy_by.get(prof) or {}).get("email") or cb_d.get("email") or (pi_by.get(prof) or {}).get("email") or "-"
        print(f"   {prof:10s} {po:10s} {ag:10s} {cb:12s} {em}")
    print()

    print("4. STEP-BY-STEP SETUP WALKTHROUGH:")
    for st in plan["steps"]:
        badge = "DONE" if st["ready"] else "TODO"
        print(f"   Step {st['step']} [{badge}]: {st['title']}")
        for act in st["actions"]:
            print(f"      -> {act}")
    print()
    if plan["setupGapsCount"] == 0:
        print("All discovered accounts are configured across all 5 resource lanes!")
    else:
        print(f"{plan['setupGapsCount']} setup gap(s) remaining. Run `python3 {REPO_ROOT / 'fleet_resources.py'} onboard --interactive` to step through logins interactively.")


def cmd_onboard(args: argparse.Namespace) -> int:
    """Display full resource overview & step user through any missing logins."""
    survey = run_survey(
        live_web=not args.skip_web,
        live_agy_quota=not args.skip_agy_quota,
        live_colab=not args.skip_colab,
        resolve_colab_emails=False,
    )
    prereqs = check_prerequisites(live_web_connected=(survey.get("web", {}).get("source") == "live_quota"))
    plan = build_onboarding_plan(survey, prereqs)

    if args.mark_complete:
        res = mark_onboarding_complete(survey["targetUltraCount"], len(survey.get("setupGaps", [])))
        print(json.dumps(res, indent=2))
        return 0

    if args.json:
        print(json.dumps(plan, indent=2))
        return 0

    _print_onboarding_human(plan, survey)

    if not args.interactive:
        return 0

    if not sys.stdin.isatty():
        print("Non-interactive stdin detected; re-run from an interactive terminal to execute browser OAuth prompts.", file=sys.stderr)
        return 0

    for svc, step_num in (("pi-oauth", 3), ("agy", 5), ("colab", 6)):
        step_info = next((s for s in plan["steps"] if s["step"] == step_num), None)
        missing = (step_info or {}).get("missingProfiles") or []
        if not missing:
            continue
        ans = input(f"\nRun Step {step_num} ({svc}) login for {len(missing)} missing profile(s) ({', '.join(missing)})? [y/N]: ").strip().lower()
        if ans not in ("y", "yes"):
            continue
        for prof in missing:
            print(f"\n--- Logging in {svc} for profile '{prof}' ---")
            login_ns = argparse.Namespace(service=svc, profile=prof, email=None, no_browser=args.no_browser, print_only=False)
            cmd_login(login_ns)

    ans_done = input("\nMark first-run onboarding complete? [Y/n]: ").strip().lower()
    if ans_done in ("", "y", "yes"):
        mark_onboarding_complete(survey["targetUltraCount"], len(survey.get("setupGaps", [])))
        print(f"Saved onboarding marker to {ONBOARDING_FILE}")
    return 0
