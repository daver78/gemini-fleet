"""CLI entrypoint for ``fleet_resources.py``."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from ..config import (
    DEFAULT_AGY_MODEL,
    DEFAULT_COLAB_REAPER_INTERVAL_SECS,
    DEFAULT_MAX_HM_PER_COLAB_ACCT,
    REPO_ROOT,
)
from .colab import cmd_colab
from .onboard import cmd_login, cmd_onboard
from .probes import print_survey_human, run_survey
from .runners import cmd_dispatch, read_prompt, run_agy_session, run_pi_session


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Unified Multi-Resource Fleet Orchestrator (Web UI, pi OAuth/API, agy, Colab)")
    sub = ap.add_subparsers(dest="subcmd", required=True)

    p_ob = sub.add_parser("onboard", help="First-time resource overview, prerequisite check & guided login walkthrough")
    p_ob.add_argument("--interactive", action="store_true", help="Interactively run each missing login step-by-step")
    p_ob.add_argument("--no-browser", action="store_true", help="Pass --no-browser to interactive OAuth flows")
    p_ob.add_argument("--skip-web", action="store_true", help="Skip live Chrome quota query")
    p_ob.add_argument("--skip-agy-quota", action="store_true", help="Skip live `agy usage --json` calls")
    p_ob.add_argument("--skip-colab", action="store_true", help="Skip live `colab usage` calls")
    p_ob.add_argument("--mark-complete", action="store_true", help="Record first-run onboarding as completed")
    p_ob.add_argument("--json", action="store_true", help="Emit structured JSON onboarding plan")

    p_sv = sub.add_parser("survey", help="Mandatory startup survey across Web UI, pi OAuth, pi API key, agy, and Colab")
    p_sv.add_argument("--skip-web", action="store_true")
    p_sv.add_argument("--skip-agy-quota", action="store_true")
    p_sv.add_argument("--skip-colab", action="store_true")
    p_sv.add_argument("--resolve-colab-emails", action="store_true")
    p_sv.add_argument("--push-panel", action="store_true")
    p_sv.add_argument("--json", action="store_true")

    p_lg = sub.add_parser("login", help="Initialize isolated profile dir and run (or print) interactive login")
    p_lg.add_argument("service", choices=["agy", "pi-oauth", "pi-api-key", "colab"])
    p_lg.add_argument("profile", help="Profile directory name (e.g., gemini0, gemini1)")
    p_lg.add_argument("--email", help="Optional email hint stored in email.txt")
    p_lg.add_argument("--no-browser", action="store_true")
    p_lg.add_argument("--print-only", action="store_true")

    p_pi = sub.add_parser("run-pi", help="Run a non-interactive pi session via OAuth or Gemini API key")
    p_pi.add_argument("profile")
    p_pi.add_argument("--mode", choices=["oauth", "api-key"], required=True)
    p_pi.add_argument("--prompt")
    p_pi.add_argument("--prompt-file")
    p_pi.add_argument("--cwd")
    p_pi.add_argument("--model")
    p_pi.add_argument("--timeout", type=int, default=1800)
    p_pi.add_argument("--json-mode", action="store_true")

    p_agy = sub.add_parser("run-agy", help="Run an isolated commandline agy session (Stage B2 fallback)")
    p_agy.add_argument("profile")
    p_agy.add_argument("--prompt")
    p_agy.add_argument("--prompt-file")
    p_agy.add_argument("--cwd")
    p_agy.add_argument("--model", default=DEFAULT_AGY_MODEL)
    p_agy.add_argument("--timeout", type=int, default=1800)
    p_agy.add_argument("--force", action="store_true", help="Override Lane-B1 pi-first priority guard")

    p_dp = sub.add_parser("dispatch", help="Parallel multi-lane job dispatcher (Lane A Web UI + Lane B1 pi -> Lane B2 agy)")
    p_dp.add_argument("--jobs", required=True)
    p_dp.add_argument("--project", default=os.environ.get("GEMINI_PROJECT"))
    p_dp.add_argument("--cwd")
    p_dp.add_argument("--skip-web", action="store_true")
    p_dp.add_argument("--max-parallel", type=int, default=8)
    p_dp.add_argument("--max-queue-per-profile", type=int, default=2)
    p_dp.add_argument("--dry-run", action="store_true")

    p_cb = sub.add_parser("colab", help="Multi-account Colab high-mem offload farm (NON-PMU ONLY; zero standby VMs)")
    p_cb.add_argument("colab_action", choices=["status", "provision", "exec", "reap", "reaper", "reaper-start", "reaper-status", "reaper-stop"])
    p_cb.add_argument("--profile")
    p_cb.add_argument("--session")
    p_cb.add_argument("--count", type=int, default=5)
    p_cb.add_argument("--max-hm-per-acct", type=int, default=DEFAULT_MAX_HM_PER_COLAB_ACCT)
    p_cb.add_argument("--prefix", default="hm")
    p_cb.add_argument("--gpu", choices=["T4", "L4", "A100"])
    p_cb.add_argument("--cmd")
    p_cb.add_argument("--script")
    p_cb.add_argument("--timeout", type=int, default=110)
    p_cb.add_argument("--keep", action="store_true")
    p_cb.add_argument("--idle-secs", type=int, default=0)
    p_cb.add_argument("--interval", type=int, default=DEFAULT_COLAB_REAPER_INTERVAL_SECS)
    p_cb.add_argument("--force", action="store_true")
    p_cb.add_argument("--push-panel", action="store_true")
    p_cb.add_argument("--resolve-emails", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.subcmd == "onboard":
        return cmd_onboard(args)
    if args.subcmd == "survey":
        rep = run_survey(
            live_web=not args.skip_web,
            live_agy_quota=not args.skip_agy_quota,
            live_colab=not args.skip_colab,
            resolve_colab_emails=args.resolve_colab_emails,
        )
        if args.push_panel:
            panel_py = REPO_ROOT / "gemini_panel.py"
            if panel_py.is_file():
                subprocess.run(
                    [sys.executable, str(panel_py), "sync-resources", "--refresh"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=25,
                )
        if args.json:
            print(json.dumps(rep, indent=2))
        else:
            print_survey_human(rep)
        return 0
    if args.subcmd == "login":
        return cmd_login(args)
    if args.subcmd == "run-pi":
        res = run_pi_session(
            args.profile, args.mode, read_prompt(args.prompt, args.prompt_file),
            cwd=args.cwd, model=args.model, timeout_s=args.timeout, json_mode=args.json_mode,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1
    if args.subcmd == "run-agy":
        res = run_agy_session(
            args.profile, read_prompt(args.prompt, args.prompt_file),
            cwd=args.cwd, model=args.model, timeout_s=args.timeout, force=args.force,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("ok") else 1
    if args.subcmd == "dispatch":
        return cmd_dispatch(args)
    if args.subcmd == "colab":
        return cmd_colab(args)
    return 2
