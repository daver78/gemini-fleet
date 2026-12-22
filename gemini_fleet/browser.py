"""Single-session ``agent-browser`` CDP transport, tab helpers, and fail-closed /sorry gate.

All Chrome evaluations are serialized through ``pool_lock()`` on a single pre-approved
``--session`` so unrelated browser windows never receive unsolicited remote-debugging
prompts and no tab switching or focus stealing occurs during normal API operation.
"""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any

from .config import BROWSER_SESSION, PANEL_SYNC_CHANNEL, pool_lock

_TRANSIENT_CDP_ERRORS = (
    "Execution context was destroyed",
    "Inspected target navigated",
    "Cannot find context",
    "Target closed",
)


def ab_eval(
    js: str,
    *,
    session: str = BROWSER_SESSION,
    timeout: int = 45,
    retries: int = 2,
    use_stdin: bool = False,
) -> Any:
    """Evaluate ``js`` inside the attached ``agent-browser`` session under an exclusive lock."""
    last_err: Exception | None = None
    effective_stdin = use_stdin or len(js) > 32768
    cmd = ["agent-browser", "--session", session, "eval"] + (["--stdin"] if effective_stdin else [js])
    for attempt in range(retries + 1):
        try:
            with pool_lock():
                raw = subprocess.check_output(
                    cmd,
                    input=js if effective_stdin else None,
                    text=True,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                ).strip()
            if not raw:
                return None
            val = json.loads(raw)
            if isinstance(val, str) and (val.startswith("{") or val.startswith("[")):
                try:
                    return json.loads(val)
                except Exception:
                    return val
            return val
        except subprocess.CalledProcessError as exc:
            out = (exc.output or "").strip()
            last_err = RuntimeError(f"ab_eval rc={exc.returncode}: {out[:300]}")
            if attempt < retries and any(tok in out for tok in _TRANSIENT_CDP_ERRORS):
                time.sleep(2.5)
                continue
            raise last_err from None
        except Exception as exc:
            last_err = exc
            msg = str(exc)
            if attempt < retries and any(tok in msg for tok in _TRANSIENT_CDP_ERRORS):
                time.sleep(2.5)
                continue
            raise
    assert last_err is not None
    raise last_err


def ab_tab_list(session: str = BROWSER_SESSION) -> list[dict[str, Any]]:
    """List open tabs inside the already-approved ``agent-browser`` session."""
    raw = subprocess.check_output(
        ["agent-browser", "--session", session, "tab", "list", "--json"],
        text=True,
        stderr=subprocess.STDOUT,
        timeout=20,
    ).strip()
    data = json.loads(raw)
    if isinstance(data, dict) and isinstance(data.get("tabs"), list):
        return data["tabs"]
    if isinstance(data, dict) and isinstance(data.get("data"), dict) and isinstance(data["data"].get("tabs"), list):
        return data["data"]["tabs"]
    return data if isinstance(data, list) else []


def ab_tab_select(idx_or_id: str, session: str = BROWSER_SESSION) -> None:
    """Select an existing tab inside the approved ``agent-browser`` session."""
    subprocess.check_call(
        ["agent-browser", "--session", session, "tab", str(idx_or_id)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        timeout=20,
    )


def check_hub_and_sorry_gate(
    wait_reload_secs: float = 15.0,
    *,
    session: str = BROWSER_SESSION,
) -> dict[str, Any]:
    """Wait cleanly if the hub tab is mid-reload; fail closed on ``/sorry`` or wrong origin."""
    deadline = time.time() + wait_reload_secs
    js = """(async () => {
      const info = {
        href: location.href,
        origin: location.origin,
        ready: document.readyState,
        hasWiz: !!window.WIZ_global_data?.SNlM0e,
      };
      if (location.hostname.includes('google.com') && location.pathname.startsWith('/sorry')) {
        return JSON.stringify({ ...info, blocked: 'sorry_page' });
      }
      if (location.origin !== 'https://gemini.google.com') {
        return JSON.stringify({ ...info, blocked: 'wrong_origin' });
      }
      if (document.readyState !== 'complete' || !window.WIZ_global_data?.SNlM0e) {
        return JSON.stringify({ ...info, reloading: true });
      }
      return JSON.stringify({ ...info, ok: true });
    })()"""
    while True:
        try:
            st = ab_eval(js, session=session, timeout=20)
            if isinstance(st, dict) and (st.get("ok") or st.get("blocked")):
                return st
        except Exception as exc:
            if time.time() >= deadline:
                return {"blocked": "eval_error", "err": str(exc)}
        if time.time() >= deadline:
            return {"blocked": "reload_timeout"}
        time.sleep(1.5)


def broadcast_panel_sync(payload: dict[str, Any], *, session: str = BROWSER_SESSION) -> None:
    """Send a zero-focus same-origin ``BroadcastChannel`` update to the live Fleet Control Panel."""
    try:
        ab_eval(
            f"(() => {{ try {{ const c = new BroadcastChannel({json.dumps(PANEL_SYNC_CHANNEL)}); "
            f"c.postMessage({json.dumps(payload)}); c.close(); return true; }} catch (_) {{ return false; }} }})()",
            session=session,
            timeout=8,
            retries=0,
        )
    except Exception:
        pass
