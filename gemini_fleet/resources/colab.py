"""Multi-account Google Colab High-Mem farm (NON-PMU ONLY) with strict zero-standby billing & 15s reaper.

Key invariants merged from ``colab-offload``:
  1. Zero standby billing: ``colab exec`` stops the VM immediately on exit unless ``--keep`` is passed.
  2. Automatic 15s singleton background reaper stops EVERY non-busy VM of ANY shape idle >= 60s across
     all ``~/.colab/profiles/*`` AND default ``~/.config/colab-cli/sessions.json``.
  3. Never trust stale ``sessions.json`` ``running: true`` — cross-check real local PIDs & ``ps``.
  4. Never run hardware-PMU benchmarks (``ZED_BENCH_REQUIRE_PMU=1``) on Colab (fail-closed refusal).
  5. Always scrub emails (``@``) and runtime-proxy URLs from all ``colab`` CLI output.
"""

from __future__ import annotations

import argparse
import base64
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import (
    ACTIVE_WORKERS_FILE,
    COLAB_ACTIVITY_FILE,
    COLAB_DEFAULT_SESSIONS_FILE,
    COLAB_PROFILES_DIR,
    COLAB_REAPER_LOG_FILE,
    COLAB_REAPER_PID_FILE,
    DEFAULT_COLAB_IDLE_REAP_SECS,
    DEFAULT_COLAB_REAPER_INTERVAL_SECS,
    REPO_ROOT,
    RESOURCES_STATE_FILE,
    STATE_DIR,
    atomic_write_json,
    list_profile_dirs,
    pid_alive,
    read_json,
)
from .profiles import (
    colab_base_cmd,
    colab_env,
    load_active_workers,
    prune_stale_active_workers,
    record_worker_state,
    scan_live_cli_processes,
)

PMU_FORBIDDEN_RE = re.compile(r"ZED_BENCH_REQUIRE_PMU\s*=\s*(?:1|true)", re.I)


def scrub_colab_output(text: str) -> str:
    """Drop lines containing email addresses (``@``) and redact proxy-token URLs."""
    out_lines: list[str] = []
    for line in (text or "").splitlines():
        if "@" in line:
            continue
        out_lines.append(re.sub(r"[a-zA-Z]+://\S*", "<url removed>", line))
    return "\n".join(out_lines)


def load_colab_activity() -> dict[str, dict[str, Any]]:
    data = read_json(COLAB_ACTIVITY_FILE, {})
    return data if isinstance(data, dict) else {}


COLAB_PANEL_FP_FILE = STATE_DIR / "colab_panel_fp.json"
PANEL_REFRESH_STAMP_FILE = STATE_DIR / "panel_resources_refresh.ts"
DETACHED_RUNNING_RE = re.compile(r"^(?:PID=\d+|RUNNING:)")
DETACHED_PID_RE = re.compile(r"^PID=(\d+)\b")


def touch_colab_activity(
    profile: str,
    session: str,
    *,
    busy: bool,
    pid: int | None = None,
    detached: bool = False,
    remote_pid: int | None = None,
    status_line: str | None = None,
) -> None:
    now_ts = int(time.time())
    data = load_colab_activity()
    key = f"{profile}:{session}"
    cur = data.get(key) if isinstance(data.get(key), dict) else {}
    rec: dict[str, Any] = {
        "profile": profile,
        "session": session,
        "busy": busy,
        "pid": pid if (busy and not detached) else None,
        "detached": bool(detached) if busy else False,
        "createdTs": int(cur.get("createdTs") or now_ts),
        "lastActiveTs": now_ts,
    }
    if busy and detached:
        eff_rpid = remote_pid if remote_pid is not None else cur.get("remotePid")
        if isinstance(eff_rpid, int) and eff_rpid > 0:
            rec["remotePid"] = eff_rpid
    if status_line:
        rec["statusLine"] = status_line[:120]
    elif busy and cur.get("statusLine"):
        rec["statusLine"] = cur["statusLine"]
    data[key] = rec
    atomic_write_json(COLAB_ACTIVITY_FILE, data, sort_keys=True)


def colab_probe_remote_pid(profile_dir: Path | None, session: str, remote_pid: int) -> bool:
    """Return True if ``remote_pid`` is still alive inside the remote Colab VM."""
    if remote_pid <= 0:
        return False
    env = colab_env(profile_dir) if profile_dir is not None else os.environ.copy()
    cell = (
        "import os, sys\n"
        f"try:\n    os.kill({int(remote_pid)}, 0)\n    print('ALIVE')\n"
        "except ProcessLookupError:\n    print('DEAD')\n"
        "except PermissionError:\n    print('ALIVE')\n"
    )
    try:
        r = subprocess.run(
            colab_base_cmd(profile_dir) + ["exec", "-s", session, "--timeout", "15"],
            input=cell,
            env=env,
            capture_output=True,
            text=True,
            timeout=25,
        )
        return r.returncode == 0 and "ALIVE" in (r.stdout or "")
    except Exception:
        return False


def drop_colab_activity(profile: str, session: str) -> None:
    data = load_colab_activity()
    key = f"{profile}:{session}"
    if key in data:
        del data[key]
        atomic_write_json(COLAB_ACTIVITY_FILE, data, sort_keys=True)


def colab_reaper_status() -> dict[str, Any]:
    """Return status of the singleton 15s zero-standby Colab auto-reaper timer."""
    pid: int | None = None
    meta: dict[str, Any] = {}
    if COLAB_REAPER_PID_FILE.is_file():
        raw = read_json(COLAB_REAPER_PID_FILE, None)
        if isinstance(raw, dict) and isinstance(raw.get("pid"), int):
            meta = raw
            pid = raw["pid"]
        else:
            try:
                pid = int(COLAB_REAPER_PID_FILE.read_text().strip())
            except Exception:
                pid = None
    alive = pid_alive(pid)
    if alive and pid:
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "ignore")
            if ("fleet_resources.py" not in cmd and "gemini_fleet" not in cmd) or "reaper" not in cmd:
                alive = False
        except Exception:
            pass
    return {
        "running": alive,
        "pid": pid if alive else None,
        "idleSecs": meta.get("idleSecs", DEFAULT_COLAB_IDLE_REAP_SECS) if alive else None,
        "intervalSecs": meta.get("intervalSecs", DEFAULT_COLAB_REAPER_INTERVAL_SECS) if alive else None,
        "startedTs": meta.get("startedTs") if alive else None,
        "logFile": str(COLAB_REAPER_LOG_FILE),
    }


def ensure_colab_reaper_running(
    *,
    idle_secs: int = DEFAULT_COLAB_IDLE_REAP_SECS,
    interval: int = DEFAULT_COLAB_REAPER_INTERVAL_SECS,
    push_panel: bool = True,
) -> dict[str, Any]:
    """Ensure the singleton background Colab auto-reaper daemon is running."""
    st = colab_reaper_status()
    if st["running"]:
        return {**st, "startedNow": False}
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    entry = REPO_ROOT / "fleet_resources.py"
    cmd = [
        sys.executable,
        "-u",
        str(entry),
        "colab",
        "reaper",
        "--idle-secs",
        str(max(15, int(idle_secs))),
        "--interval",
        str(max(10, int(interval))),
    ]
    if push_panel:
        cmd.append("--push-panel")
    with open(COLAB_REAPER_LOG_FILE, "a", encoding="utf-8") as log_fp:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    meta = {
        "pid": proc.pid,
        "idleSecs": max(15, int(idle_secs)),
        "intervalSecs": max(10, int(interval)),
        "startedTs": int(time.time()),
    }
    atomic_write_json(COLAB_REAPER_PID_FILE, meta)
    return {**meta, "running": True, "startedNow": True, "logFile": str(COLAB_REAPER_LOG_FILE)}


def stop_colab_reaper() -> dict[str, Any]:
    """Stop the singleton background Colab auto-reaper daemon if running."""
    st = colab_reaper_status()
    if not st["running"] or not st["pid"]:
        COLAB_REAPER_PID_FILE.unlink(missing_ok=True)
        return {"stopped": False, "reason": "not_running"}
    pid = int(st["pid"])
    try:
        os.kill(pid, 15)
        for _ in range(10):
            if not pid_alive(pid):
                break
            time.sleep(0.2)
        if pid_alive(pid):
            os.kill(pid, 9)
    except Exception:
        pass
    COLAB_REAPER_PID_FILE.unlink(missing_ok=True)
    return {"stopped": True, "pid": pid}


def colab_list_sessions(profile_dir: Path | None) -> list[str]:
    """Query live named Colab session names from Google's server for one profile.

    Skips unnamed ``[?]`` entries (which often belong to another isolated profile's ``sessions.json``
    sharing the same Google account as the default ADC config).
    """
    env = colab_env(profile_dir) if profile_dir is not None else os.environ.copy()
    r = subprocess.run(
        colab_base_cmd(profile_dir) + ["sessions"],
        env=env,
        capture_output=True,
        text=True,
        timeout=25,
    )
    if r.returncode != 0:
        return []
    out: list[str] = []
    for line in (r.stdout or "").splitlines():
        m = re.match(r"^\s*\[([^\]]+)\]\s+\S", line)
        if m:
            sname = m.group(1).strip()
            if sname and sname != "?" and sname.lower() != "colab":
                out.append(sname)
    return out


def _refresh_panel_resources(*, async_bg: bool = False, min_interval_s: float = 4.0) -> None:
    panel_py = REPO_ROOT / "gemini_panel.py"
    if not panel_py.is_file():
        return
    now_ts = time.time()
    if async_bg and min_interval_s > 0:
        try:
            if PANEL_REFRESH_STAMP_FILE.is_file():
                prev = float(PANEL_REFRESH_STAMP_FILE.read_text().strip() or "0")
                if (now_ts - prev) < min_interval_s:
                    return
            PANEL_REFRESH_STAMP_FILE.parent.mkdir(parents=True, exist_ok=True)
            PANEL_REFRESH_STAMP_FILE.write_text(f"{now_ts:.3f}\n")
        except Exception:
            pass
        try:
            subprocess.Popen(
                [sys.executable, str(panel_py), "sync-resources", "--refresh"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                close_fds=True,
            )
        except Exception:
            pass
        return
    try:
        PANEL_REFRESH_STAMP_FILE.parent.mkdir(parents=True, exist_ok=True)
        PANEL_REFRESH_STAMP_FILE.write_text(f"{now_ts:.3f}\n")
    except Exception:
        pass
    try:
        subprocess.run(
            [sys.executable, str(panel_py), "sync-resources", "--refresh"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=35,
        )
    except Exception:
        pass


def _resources_state_needs_refresh(now_ts: float, *, max_working_age_s: float = 20.0) -> bool:
    """Return True if ``RESOURCES_STATE_FILE`` lags ``ACTIVE_WORKERS_FILE`` or shows stale ``WORKING`` cards."""
    if not RESOURCES_STATE_FILE.is_file():
        return False
    try:
        state_mtime = RESOURCES_STATE_FILE.stat().st_mtime
    except OSError:
        return False
    try:
        if ACTIVE_WORKERS_FILE.is_file() and ACTIVE_WORKERS_FILE.stat().st_mtime > (state_mtime + 0.5):
            return True
    except OSError:
        pass
    if (now_ts - state_mtime) < max_working_age_s:
        return False
    snap = read_json(RESOURCES_STATE_FILE, {})
    if not isinstance(snap, dict):
        return False
    for key in ("llmWorkers", "computeWorkers"):
        rows = snap.get(key)
        if isinstance(rows, list) and any(
            isinstance(x, dict) and str(x.get("kind") or "").upper() == "WORKING" for x in rows
        ):
            return True
    return False


def reap_idle_colab_vms(
    profiles: list[Path],
    *,
    target_profile: str | None = None,
    target_session: str | None = None,
    idle_secs: int = 0,
    force_stop: bool = False,
    push_panel: bool = False,
) -> list[dict[str, Any]]:
    """Stop every non-busy Colab VM (ALL shapes, zero standby) idle ``>= idle_secs``."""
    stopped_now: list[dict[str, Any]] = []
    live_fp: list[list[Any]] = []
    now_dt = datetime.now()
    now_ts = time.time()
    wstates = load_active_workers()
    live_procs = scan_live_cli_processes()
    activity = load_colab_activity()

    targets: list[tuple[str, Path | None, Path]] = [(p.name, p, p / "sessions.json") for p in profiles]
    if not target_profile or target_profile == "default":
        targets.append(("default", None, COLAB_DEFAULT_SESSIONS_FILE))

    for prof_name, pdir, sf in targets:
        meta_by_name: dict[str, dict[str, Any]] = {}
        sdata = read_json(sf, None)
        if isinstance(sdata, dict):
            for k, v in sdata.items():
                if isinstance(v, dict):
                    meta_by_name[str(v.get("name") or k)] = v

        live_sessions = colab_list_sessions(pdir)
        live_set = set(live_sessions)
        for akey in list(activity.keys()):
            if akey.startswith(f"{prof_name}:") and akey.split(":", 1)[1] not in live_set:
                drop_colab_activity(prof_name, akey.split(":", 1)[1])

        cenv = colab_env(pdir) if pdir is not None else os.environ.copy()
        for sname in live_sessions:
            if target_session and sname != target_session:
                continue
            smeta = meta_by_name.get(sname) or {}
            wid = f"colab:{prof_name}:{sname}"
            wcur = wstates.get(wid) or {}
            wpid = wcur.get("pid")
            act_rec = activity.get(f"{prof_name}:{sname}") or {}
            act_pid = act_rec.get("pid")
            is_detached = bool(act_rec.get("detached") or wcur.get("detached"))
            detached_window_s = max(idle_secs, 90)
            detached_fresh = (
                (
                    isinstance(act_rec.get("lastActiveTs"), (int, float))
                    and (now_ts - float(act_rec["lastActiveTs"])) < detached_window_s
                )
                or (
                    isinstance(wcur.get("updatedTs"), (int, float))
                    and (now_ts - float(wcur["updatedTs"])) < detached_window_s
                )
            )
            detached_busy = False
            if is_detached and (bool(act_rec.get("busy")) or wcur.get("kind") == "WORKING"):
                if detached_fresh:
                    detached_busy = True
                else:
                    rpid = act_rec.get("remotePid") or wcur.get("remotePid")
                    if isinstance(rpid, int) and rpid > 0 and colab_probe_remote_pid(pdir, sname, rpid):
                        detached_busy = True
                        touch_colab_activity(
                            prof_name,
                            sname,
                            busy=True,
                            detached=True,
                            remote_pid=rpid,
                            status_line=act_rec.get("statusLine") or wcur.get("statusLine"),
                        )
                        record_worker_state(
                            wid,
                            {
                                "service": "colab",
                                "profile": prof_name,
                                "session": sname,
                                "kind": "WORKING",
                                "statusLine": act_rec.get("statusLine") or wcur.get("statusLine") or f"Detached PID={rpid} active",
                                "pid": None,
                                "detached": True,
                                "remotePid": rpid,
                            },
                        )
            local_busy = (
                (wid in live_procs)
                or (not is_detached and wcur.get("kind") == "WORKING" and pid_alive(wpid if isinstance(wpid, int) else None))
                or (not is_detached and bool(act_rec.get("busy")) and pid_alive(act_pid if isinstance(act_pid, int) else None))
            )
            actively_busy = local_busy or detached_busy
            if not force_stop and actively_busy:
                live_fp.append([prof_name, sname, True])
                continue
            if idle_secs > 0 and not force_stop:
                age_candidates: list[float] = []
                if isinstance(act_rec.get("lastActiveTs"), (int, float)):
                    age_candidates.append(now_ts - float(act_rec["lastActiveTs"]))
                last_ex = smeta.get("last_execution")
                last_str = last_ex[-1] if isinstance(last_ex, list) and last_ex else None
                if last_str:
                    try:
                        age_candidates.append((now_dt - datetime.strptime(last_str[:19], "%Y-%m-%d %H:%M:%S")).total_seconds())
                    except Exception:
                        pass
                if not age_candidates and sf.is_file():
                    try:
                        age_candidates.append(now_ts - sf.stat().st_mtime)
                    except Exception:
                        pass
                if not age_candidates:
                    touch_colab_activity(prof_name, sname, busy=False)
                    live_fp.append([prof_name, sname, False])
                    continue
                if min(age_candidates) < idle_secs:
                    live_fp.append([prof_name, sname, False])
                    continue

            # Re-check live busy state right before stopping to prevent TOCTOU races
            # when `colab exec` starts while `reap_idle_colab_vms` is iterating profiles.
            if not force_stop:
                fresh_w = load_active_workers().get(wid) or {}
                fresh_a = load_colab_activity().get(f"{prof_name}:{sname}") or {}
                fresh_procs = scan_live_cli_processes()
                fresh_det = bool(fresh_a.get("detached") or fresh_w.get("detached"))
                if (
                    (wid in fresh_procs)
                    or (
                        not fresh_det
                        and fresh_w.get("kind") == "WORKING"
                        and pid_alive(fresh_w.get("pid") if isinstance(fresh_w.get("pid"), int) else None)
                    )
                    or (
                        not fresh_det
                        and bool(fresh_a.get("busy"))
                        and pid_alive(fresh_a.get("pid") if isinstance(fresh_a.get("pid"), int) else None)
                    )
                    or (
                        fresh_det
                        and (bool(fresh_a.get("busy")) or fresh_w.get("kind") == "WORKING")
                        and isinstance(fresh_a.get("lastActiveTs"), (int, float))
                        and (time.time() - float(fresh_a["lastActiveTs"])) < detached_window_s
                    )
                ):
                    live_fp.append([prof_name, sname, True])
                    continue

            r = subprocess.run(
                colab_base_cmd(pdir) + ["stop", "-s", sname],
                env=cenv,
                capture_output=True,
                text=True,
                timeout=60,
            )
            drop_colab_activity(prof_name, sname)
            stopped_now.append({
                "profile": prof_name,
                "session": sname,
                "ok": r.returncode == 0,
                "idleSecsThreshold": idle_secs,
            })

    live_colab_pairs = {(str(row[0]), str(row[1])) for row in live_fp}
    pruned_dead = prune_stale_active_workers(live_colab_pairs, now_ts=int(now_ts))

    if push_panel:
        live_fp.sort()
        prev_meta = read_json(COLAB_PANEL_FP_FILE, {})
        prev_fp = prev_meta.get("fp") if isinstance(prev_meta, dict) else None
        prev_ts = float(prev_meta.get("ts") or 0) if isinstance(prev_meta, dict) else 0.0
        need_push = (
            bool(stopped_now)
            or bool(pruned_dead)
            or (live_fp != prev_fp)
            or (bool(live_fp) and (now_ts - prev_ts) >= 20.0)
            or _resources_state_needs_refresh(now_ts)
        )
        if need_push:
            atomic_write_json(COLAB_PANEL_FP_FILE, {"fp": live_fp, "ts": now_ts}, sort_keys=True)
            _refresh_panel_resources()
    return stopped_now


def cmd_colab(args: argparse.Namespace) -> int:
    """Handle ``fleet_resources.py colab <status|provision|exec|reap|reaper*>``."""
    from .probes import probe_colab_profile

    sub = args.colab_action
    if sub == "reaper-start":
        st = ensure_colab_reaper_running(
            idle_secs=int(getattr(args, "idle_secs", 0) or DEFAULT_COLAB_IDLE_REAP_SECS),
            interval=int(getattr(args, "interval", 0) or DEFAULT_COLAB_REAPER_INTERVAL_SECS),
            push_panel=True,
        )
        print(json.dumps(st, indent=2))
        return 0
    if sub == "reaper-status":
        print(json.dumps(colab_reaper_status(), indent=2))
        return 0
    if sub == "reaper-stop":
        print(json.dumps(stop_colab_reaper(), indent=2))
        return 0

    profiles = list_profile_dirs(COLAB_PROFILES_DIR)
    if args.profile and args.profile != "default":
        profiles = [p for p in profiles if p.name == args.profile]
    if not profiles and args.profile != "default":
        print("No Colab profiles found under ~/.colab/profiles/. Run `fleet_resources.py login colab gemini0`.", file=sys.stderr)
        return 1

    if sub == "status":
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            rows = list(ex.map(lambda d: probe_colab_profile(d, live=True, resolve_email=args.resolve_emails), profiles))
        print(json.dumps({"reaper": colab_reaper_status(), "profiles": rows}, indent=2))
        return 0

    if sub == "provision":
        reaper_info = ensure_colab_reaper_running(
            idle_secs=DEFAULT_COLAB_IDLE_REAP_SECS,
            interval=DEFAULT_COLAB_REAPER_INTERVAL_SECS,
            push_panel=True,
        )
        target = args.count
        max_per = args.max_hm_per_acct
        created: list[dict[str, str]] = []
        refused: set[str] = set()
        existing_by_prof = {p.name: colab_list_sessions(p) for p in profiles}
        round_idx = 0
        while len(created) < target and len(refused) < len(profiles):
            progressed = False
            for p in profiles:
                if len(created) >= target:
                    break
                if p.name in refused:
                    continue
                cur = existing_by_prof[p.name]
                if len(cur) >= max_per:
                    refused.add(p.name)
                    continue
                sname = f"{args.prefix}_{p.name}_{len(cur) + 1}"
                while sname in cur:
                    round_idx += 1
                    sname = f"{args.prefix}_{p.name}_{len(cur) + 1 + round_idx}"
                cmd = colab_base_cmd(p) + ["new", "-s", sname, "--high-mem"]
                if args.gpu:
                    cmd.extend(["--gpu", args.gpu])
                r = subprocess.run(cmd, env=colab_env(p), capture_output=True, text=True, timeout=120)
                if r.returncode == 0:
                    cur.append(sname)
                    touch_colab_activity(p.name, sname, busy=False)
                    created.append({"profile": p.name, "session": sname})
                    progressed = True
                else:
                    msg = scrub_colab_output((r.stderr + "\n" + r.stdout).strip())
                    if "allocation refused" not in msg.lower() and "precondition failed" not in msg.lower():
                        print(f"[warn] {p.name} new {sname} failed: {msg[:200]}", file=sys.stderr)
                    refused.add(p.name)
            if not progressed:
                break
        if created:
            _refresh_panel_resources(async_bg=True)
        print(json.dumps({"requested": target, "created": created, "fullProfiles": sorted(refused), "reaper": reaper_info}, indent=2))
        return 0 if created else 1

    if sub == "exec":
        if not args.profile or not args.session:
            print("colab exec requires --profile <name> and --session <name>", file=sys.stderr)
            return 2
        pdir = None if args.profile == "default" else (COLAB_PROFILES_DIR / args.profile)
        script_body = Path(args.script).read_text() if args.script else (args.cmd or "")
        if not script_body.strip():
            print("colab exec requires --cmd or --script", file=sys.stderr)
            return 2
        if PMU_FORBIDDEN_RE.search(script_body):
            print(
                "REFUSED: Hardware-PMU benchmarks (`ZED_BENCH_REQUIRE_PMU=1`) must NEVER run on Colab "
                "(cloud containers lack hardware perf counters). Run PMU scaling on local unloaded Core 0.",
                file=sys.stderr,
            )
            return 2
        if getattr(args, "keep", False):
            ensure_colab_reaper_running(
                idle_secs=DEFAULT_COLAB_IDLE_REAP_SECS,
                interval=DEFAULT_COLAB_REAPER_INTERVAL_SECS,
                push_panel=True,
            )
        b64_script = base64.b64encode(("set -euo pipefail\n" + script_body.rstrip() + "\n").encode("utf-8")).decode("ascii")
        cell = (
            "import base64, pathlib, subprocess, sys\n"
            f"pathlib.Path('/tmp/_colab_exec_job.sh').write_bytes(base64.b64decode({b64_script!r}))\n"
            "p = subprocess.Popen(['bash', '/tmp/_colab_exec_job.sh'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)\n"
            "for line in p.stdout:\n"
            "    sys.stdout.write(line)\n"
            "    sys.stdout.flush()\n"
            "rc = p.wait()\n"
            "if rc != 0:\n"
            "    raise SystemExit(rc)\n"
        )
        cmd = colab_base_cmd(pdir) + ["exec", "-s", args.session, "--timeout", str(args.timeout)]
        wid = f"colab:{args.profile}:{args.session}"
        hdrs = re.findall(r'echo\s+"===\s*([^"]+?)\s*==="', script_body)
        sline = " · ".join(hdrs[:3])[:110] if hdrs else (Path(args.script).name if args.script else script_body.strip().splitlines()[0][:100])
        t0 = time.time()
        touch_colab_activity(args.profile, args.session, busy=True, pid=os.getpid(), status_line=sline)
        record_worker_state(
            wid,
            {
                "service": "colab",
                "profile": args.profile,
                "session": args.session,
                "project": os.environ.get("GEMINI_PROJECT") or None,
                "kind": "WORKING",
                "statusLine": sline,
                "pid": os.getpid(),
                "detached": False,
                "startedTs": int(t0),
            },
        )
        _refresh_panel_resources(async_bg=True)
        cenv = colab_env(pdir) if pdir is not None else os.environ.copy()
        try:
            r = subprocess.run(cmd, input=cell, env=cenv, capture_output=True, text=True, timeout=args.timeout + 30)
            rc, out_txt, err_txt = r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired as exc:
            rc = 124
            out_txt = (exc.stdout or b"").decode("utf-8", "ignore") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err_txt = f"colab exec timed out after {args.timeout + 30}s\n"
        dt = round(time.time() - t0, 1)
        scrubbed_out = scrub_colab_output(out_txt)
        scrubbed_err = scrub_colab_output(err_txt)
        first_out = next((ln.strip() for ln in scrubbed_out.splitlines() if ln.strip()), "")
        detached_active = bool(getattr(args, "keep", False)) and rc == 0 and bool(DETACHED_RUNNING_RE.match(first_out))
        if detached_active:
            m_rpid = DETACHED_PID_RE.match(first_out)
            remote_pid = int(m_rpid.group(1)) if m_rpid else None
            dline = f"Detached job active ({first_out[:80]})"
            record_worker_state(
                wid,
                {
                    "service": "colab",
                    "profile": args.profile,
                    "session": args.session,
                    "project": os.environ.get("GEMINI_PROJECT") or None,
                    "kind": "WORKING",
                    "statusLine": dline,
                    "pid": None,
                    "detached": True,
                    "remotePid": remote_pid,
                },
            )
            touch_colab_activity(
                args.profile,
                args.session,
                busy=True,
                detached=True,
                remote_pid=remote_pid,
                status_line=dline,
            )
        else:
            record_worker_state(
                wid,
                {
                    "kind": "DONE" if rc == 0 else "ERROR",
                    "statusLine": f"Finished ({dt}s) · {sline}" if rc == 0 else f"Exit {rc} ({dt}s) · {sline}",
                    "durationSec": dt,
                    "pid": None,
                    "detached": False,
                },
            )
            if not getattr(args, "keep", False):
                subprocess.run(colab_base_cmd(pdir) + ["stop", "-s", args.session], env=cenv, capture_output=True, text=True, timeout=60)
                drop_colab_activity(args.profile, args.session)
            else:
                touch_colab_activity(args.profile, args.session, busy=False)
        # Emit completed job stdout/stderr BEFORE best-effort panel refresh so slow surveys can never drop output.
        sys.stdout.write(scrubbed_out + ("\n" if scrubbed_out and not scrubbed_out.endswith("\n") else ""))
        sys.stdout.flush()
        sys.stderr.write(scrubbed_err + ("\n" if scrubbed_err and not scrubbed_err.endswith("\n") else ""))
        sys.stderr.flush()
        if detached_active or getattr(args, "keep", False):
            _refresh_panel_resources(async_bg=True)
        else:
            _refresh_panel_resources()
        return rc

    if sub in ("reap", "reaper"):
        idle_secs = int(getattr(args, "idle_secs", 0) or 0)
        if sub == "reaper" and idle_secs <= 0:
            idle_secs = DEFAULT_COLAB_IDLE_REAP_SECS
        force_stop = bool(getattr(args, "force", False))
        push_panel = bool(getattr(args, "push_panel", False))
        if sub == "reap":
            stopped = reap_idle_colab_vms(
                profiles,
                target_profile=args.profile,
                target_session=args.session,
                idle_secs=idle_secs,
                force_stop=force_stop,
                push_panel=push_panel,
            )
            print(json.dumps({"stopped": stopped}, indent=2))
            return 0
        interval = max(10, int(getattr(args, "interval", DEFAULT_COLAB_REAPER_INTERVAL_SECS) or DEFAULT_COLAB_REAPER_INTERVAL_SECS))
        print(
            json.dumps({
                "event": "colab_reaper_started",
                "ts": int(time.time()),
                "pid": os.getpid(),
                "idleSecs": idle_secs,
                "intervalSecs": interval,
                "zeroStandby": True,
            }),
            flush=True,
        )
        while True:
            try:
                stopped = reap_idle_colab_vms(
                    profiles,
                    target_profile=args.profile,
                    target_session=args.session,
                    idle_secs=idle_secs,
                    force_stop=force_stop,
                    push_panel=push_panel,
                )
                if stopped:
                    print(json.dumps({"ts": int(time.time()), "stopped": stopped}), flush=True)
            except Exception as exc:
                print(json.dumps({"ts": int(time.time()), "err": str(exc)}), flush=True)
            time.sleep(interval)

    return 2
