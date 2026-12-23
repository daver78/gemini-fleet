"""Profile environments, packed ``~/.env`` API key discovery, cooldowns, and live process scanning.

Security invariant: API keys, OAuth access/refresh tokens, and cookies are NEVER printed or logged.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from ..config import (
    ACTIVE_WORKERS_FILE,
    COOLDOWN_FILE,
    DEFAULT_AGY_MODEL,
    DEFAULT_PI_API_MODEL,
    DEFAULT_PI_OAUTH_MODEL,
    ENV_FILE,
    HOME,
    atomic_write_json,
    colab_bin,
    pid_alive,
    read_json,
)

ENV_API_KEY_RE = re.compile(r"^\s*(?:export\s+)?(GOOGLE_GEMINI_API_KEY_(\d+))\s*=\s*(.+?)\s*$")
QUOTA_ERR_RE = re.compile(
    r"429|402|resource_exhausted|quota|rate.?limit|allowance|limit\s+reached|too\s+many\s+requests"
    r"|prepayment\s+credits\s+are\s+depleted|oauth\s+refresh\s+failed",
    re.I,
)


def agy_env(profile_dir: Path) -> dict[str, str]:
    """Build an isolated ``HOME`` environment for a multi-account ``agy`` CLI profile."""
    env = os.environ.copy()
    env.update({
        "HOME": str(profile_dir),
        "DISPLAY": "",
        "SSH_CLIENT": "127.0.0.1 12345 22",
        "SSH_TTY": "/dev/pts/0",
        "CARGO_HOME": env.get("CARGO_HOME", str(HOME / ".cargo")),
        "RUSTUP_HOME": env.get("RUSTUP_HOME", str(HOME / ".rustup")),
        "XDG_CACHE_HOME": env.get("XDG_CACHE_HOME", str(HOME / ".cache")),
        "GIT_CONFIG_GLOBAL": env.get("GIT_CONFIG_GLOBAL", str(HOME / ".gitconfig")),
        "PATH": f"{HOME / 'bin'}:{HOME / '.local' / 'bin'}:{HOME / '.cargo' / 'bin'}:{env.get('PATH', '')}",
    })
    return env


def colab_env(profile_dir: Path) -> dict[str, str]:
    """Build an isolated ``CLOUDSDK_CONFIG`` + ADC environment for one Colab profile."""
    gcloud_dir = profile_dir / "gcloud"
    adc_path = profile_dir / "adc.json"
    if not adc_path.exists():
        cand = gcloud_dir / "application_default_credentials.json"
        if cand.is_file():
            adc_path = cand
    env = os.environ.copy()
    env["CLOUDSDK_CONFIG"] = str(gcloud_dir)
    env["GOOGLE_APPLICATION_CREDENTIALS"] = str(adc_path)
    return env


def colab_base_cmd(profile_dir: Path | None) -> list[str]:
    """Return the base ``colab --auth=adc [--config ...]`` invocation for a profile."""
    if profile_dir is None:
        return [colab_bin(), "--auth=adc"]
    return [colab_bin(), "--auth=adc", "--config", str(profile_dir / "sessions.json")]


def load_cooldowns() -> dict[str, dict[str, Any]]:
    data = read_json(COOLDOWN_FILE, {})
    return data if isinstance(data, dict) else {}


def save_cooldowns(data: dict[str, dict[str, Any]]) -> None:
    atomic_write_json(COOLDOWN_FILE, data, sort_keys=True)


def is_cooled_down(service: str, profile: str) -> tuple[bool, float]:
    cd = load_cooldowns().get(f"{service}:{profile}")
    if not cd:
        return (False, 0.0)
    rem = float(cd.get("until", 0)) - time.time()
    return (rem > 0, max(0.0, rem))


def mark_cooldown(service: str, profile: str, seconds: float, reason: str) -> None:
    data = load_cooldowns()
    data[f"{service}:{profile}"] = {
        "until": time.time() + max(60.0, seconds),
        "reason": reason[:200],
        "markedAt": int(time.time()),
    }
    save_cooldowns(data)


def extract_prompt_meta(prompt: str) -> tuple[str | None, str]:
    """Extract optional ``# Project: <name>`` and first summary line from prompt text."""
    proj: str | None = None
    summary = ""
    for ln in (prompt or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        m = re.match(r"^#\s*Project:\s*([A-Za-z0-9_.-]+)", s, re.I)
        if m and not proj:
            proj = m.group(1)
            continue
        if not summary:
            summary = re.sub(r"^#+\s*", "", s)[:120]
    return (proj, summary or "Running job…")


def load_active_workers() -> dict[str, dict[str, Any]]:
    data = read_json(ACTIVE_WORKERS_FILE, {})
    return data if isinstance(data, dict) else {}


def record_worker_state(worker_id: str, entry: dict[str, Any]) -> None:
    try:
        data = load_active_workers()
        cur = data.get(worker_id) if isinstance(data.get(worker_id), dict) else {}
        data[worker_id] = {**cur, **entry, "id": worker_id, "updatedTs": int(time.time())}
        atomic_write_json(ACTIVE_WORKERS_FILE, data, sort_keys=True)
    except Exception:
        pass


def scan_live_cli_processes() -> dict[str, dict[str, Any]]:
    """Detect active ``pi``, ``agy``, and ``colab exec`` workers from the local OS process table."""
    found: dict[str, dict[str, Any]] = {}
    now_ts = int(time.time())
    try:
        r = subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            return found
        for raw in r.stdout.splitlines():
            parts = raw.strip().split(None, 1)
            if len(parts) < 2:
                continue
            try:
                pid = int(parts[0])
            except ValueError:
                continue
            cmd = parts[1]

            m_pi = re.search(r"fleet_resources\.py\s+run-pi\s+([A-Za-z0-9_.-]+)\s+.*--mode\s+(oauth|api-key)", cmd)
            if m_pi:
                prof, mode = m_pi.group(1), m_pi.group(2)
                svc = "pi-oauth" if mode == "oauth" else "pi-api-key"
                wid = f"{svc}:{prof}"
                m_pf = re.search(r"--prompt-file\s+(\S+)", cmd)
                proj, line = (None, f"Running pi ({mode})…")
                if m_pf and Path(m_pf.group(1)).is_file():
                    proj, line = extract_prompt_meta(Path(m_pf.group(1)).read_text(errors="replace")[:1200])
                m_mod = re.search(r"--model\s+(\S+)", cmd)
                found[wid] = {
                    "id": wid,
                    "service": svc,
                    "profile": prof,
                    "project": proj,
                    "kind": "WORKING",
                    "statusLine": line,
                    "model": m_mod.group(1) if m_mod else (DEFAULT_PI_OAUTH_MODEL if mode == "oauth" else DEFAULT_PI_API_MODEL),
                    "pid": pid,
                    "updatedTs": now_ts,
                }
                continue

            m_agy = re.search(r"fleet_resources\.py\s+run-agy\s+([A-Za-z0-9_.-]+)\b", cmd)
            if m_agy:
                prof = m_agy.group(1)
                wid = f"agy:{prof}"
                m_pf = re.search(r"--prompt-file\s+(\S+)", cmd)
                proj, line = (None, "Running agy CLI session…")
                if m_pf and Path(m_pf.group(1)).is_file():
                    proj, line = extract_prompt_meta(Path(m_pf.group(1)).read_text(errors="replace")[:1200])
                m_mod = re.search(r"--model\s+(\S+)", cmd)
                found[wid] = {
                    "id": wid,
                    "service": "agy",
                    "profile": prof,
                    "project": proj,
                    "kind": "WORKING",
                    "statusLine": line,
                    "model": m_mod.group(1) if m_mod else DEFAULT_AGY_MODEL,
                    "pid": pid,
                    "updatedTs": now_ts,
                }
                continue

            m_cb = re.search(r"fleet_resources\.py\s+colab\s+exec\b.*--profile\s+([A-Za-z0-9_.-]+).*--session\s+([A-Za-z0-9_.-]+)", cmd)
            if m_cb:
                prof, sess = m_cb.group(1), m_cb.group(2)
                wid = f"colab:{prof}:{sess}"
                m_sc = re.search(r"--script\s+(\S+)", cmd)
                line = f"Executing {Path(m_sc.group(1)).name}" if m_sc else "Executing remote cloud compute job…"
                if m_sc and Path(m_sc.group(1)).is_file():
                    txt = Path(m_sc.group(1)).read_text(errors="replace")
                    hdrs = re.findall(r'echo\s+"===\s*([^"]+?)\s*==="', txt)
                    if hdrs:
                        line = " · ".join(hdrs[:3])[:110]
                found[wid] = {
                    "id": wid,
                    "service": "colab",
                    "profile": prof,
                    "session": sess,
                    "project": os.environ.get("GEMINI_PROJECT") or None,
                    "kind": "WORKING",
                    "statusLine": line,
                    "pid": pid,
                    "updatedTs": now_ts,
                }
    except Exception:
        pass
    return found


def read_email_hint(profile_dir: Path) -> str | None:
    ef = profile_dir / "email.txt"
    if ef.is_file():
        val = ef.read_text().strip()
        if "@" in val:
            return val.lower()
    return None


def write_email_hint(profile_dir: Path, email: str | None) -> None:
    if email and "@" in email:
        try:
            (profile_dir / "email.txt").write_text(email.strip().lower() + "\n")
        except Exception:
            pass


def read_env_gemini_api_key_slots(env_file: Path | None = None) -> list[dict[str, Any]]:
    """Discover packed ``GOOGLE_GEMINI_API_KEY_<i>`` slots in ``~/.env`` (NEVER returns secrets!)."""
    target_env = env_file or ENV_FILE
    slots: dict[int, str] = {}
    if target_env.is_file():
        try:
            for ln in target_env.read_text(errors="replace").splitlines():
                s = ln.strip()
                if not s or s.startswith("#"):
                    continue
                m = ENV_API_KEY_RE.match(s)
                if m:
                    val = m.group(3).strip().strip('"').strip("'")
                    if len(val) >= 10:
                        slots[int(m.group(2))] = m.group(1)
        except Exception:
            pass
    for k, v in os.environ.items():
        m = re.match(r"^GOOGLE_GEMINI_API_KEY_(\d+)$", k)
        if m and len(v.strip()) >= 10:
            slots[int(m.group(1))] = k
    res = []
    for idx in sorted(slots):
        slot_id = f"api{idx}"
        cd, cd_rem = is_cooled_down("pi-api-key", slot_id)
        res.append({
            "slot": slot_id,
            "index": idx,
            "envVar": slots[idx],
            "source": str(target_env) if target_env.is_file() else "env",
            "ready": True,
            "cooledDown": cd,
            "cooldownSec": int(cd_rem),
        })
    return res


def resolve_env_gemini_api_key_secret(slot: str, env_file: Path | None = None) -> str | None:
    """Resolve raw API key for ``api<i>`` in memory ONLY (never print or serialize)."""
    target_env = env_file or ENV_FILE
    m = re.match(r"^(?:GOOGLE_GEMINI_API_KEY_|api|gemini)?(\d+)$", slot.strip())
    if not m:
        return None
    idx = int(m.group(1))
    var = f"GOOGLE_GEMINI_API_KEY_{idx}"
    if os.environ.get(var, "").strip():
        return os.environ[var].strip()
    if target_env.is_file():
        for ln in target_env.read_text(errors="replace").splitlines():
            mm = ENV_API_KEY_RE.match(ln.strip())
            if mm and int(mm.group(2)) == idx:
                val = mm.group(3).strip().strip('"').strip("'")
                if len(val) >= 10:
                    return val
    return None


def resolve_live_worker_entry(
    wid: str,
    reg_workers: dict[str, dict[str, Any]],
    live_procs: dict[str, dict[str, Any]],
    now_ts: int,
) -> dict[str, Any] | None:
    """Resolve authoritative live status for a CLI/API/Colab worker, ignoring dead PIDs."""
    if wid in live_procs:
        return live_procs[wid]
    rec = reg_workers.get(wid)
    if not isinstance(rec, dict):
        return None
    if rec.get("kind") == "WORKING":
        if rec.get("detached"):
            if (now_ts - int(rec.get("updatedTs") or 0)) > 120:
                return None
        elif not pid_alive(rec.get("pid")):
            return None
    if rec.get("kind") in ("DONE", "ERROR") and (now_ts - int(rec.get("updatedTs") or 0)) > 900:
        return None
    return rec


def prune_stale_active_workers(
    live_colab_sessions: set[tuple[str, str]] | None = None,
    *,
    now_ts: int | None = None,
) -> int:
    """Flip dead-PID or expired-detached ``WORKING`` records in ``ACTIVE_WORKERS_FILE`` to terminal state."""
    now = int(time.time() if now_ts is None else now_ts)
    data = read_json(ACTIVE_WORKERS_FILE, {})
    if not isinstance(data, dict) or not data:
        return 0
    pruned = 0
    for rec in data.values():
        if not isinstance(rec, dict) or rec.get("kind") != "WORKING":
            continue
        if rec.get("detached"):
            age = now - int(rec.get("updatedTs") or 0)
            pair = (str(rec.get("profile") or ""), str(rec.get("session") or ""))
            if age > 120 and (live_colab_sessions is None or pair not in live_colab_sessions):
                rec["kind"] = "DONE"
                rec["statusLine"] = "Detached job ended (VM idle/gone)"
                rec["pid"] = None
                rec["updatedTs"] = now
                pruned += 1
        elif not pid_alive(rec.get("pid")):
            rec["kind"] = "ERROR"
            rec["statusLine"] = "Process exited (stale PID)"
            rec["pid"] = None
            rec["updatedTs"] = now
            pruned += 1
    if pruned > 0:
        atomic_write_json(ACTIVE_WORKERS_FILE, data, sort_keys=True)
    return pruned
