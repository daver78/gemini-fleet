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


def ab_tab_select(
    idx_or_id: str,
    session: str = BROWSER_SESSION,
    *,
    pin: bool = False,
    keep_live: bool = False,
) -> None:
    """Select an existing tab inside the approved ``agent-browser`` session.

    When ``pin=True``, passes ``--pin-tab`` so ``agent-browser`` stays strictly bound to
    that tab even when the user opens, switches, or closes other browser tabs. When
    ``keep_live=True``, also runs ``tab keep live`` so Chrome does not throttle timers or
    background fetches while the tab is unfocused.
    """
    cmd = ["agent-browser", "--session", session]
    if pin:
        cmd.append("--pin-tab")
    cmd += ["tab", str(idx_or_id)]
    subprocess.check_call(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        timeout=20,
    )
    if keep_live:
        try:
            subprocess.call(
                ["agent-browser", "--session", session, "tab", "keep", "live", str(idx_or_id)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except Exception:
            pass


def ab_tab_pin(idx_or_id: str, session: str = BROWSER_SESSION) -> None:
    """Bind, stickily pin (``--pin-tab``), and mark ``keep live`` the Fleet hub tab."""
    ab_tab_select(idx_or_id, session=session, pin=True, keep_live=True)


def find_hub_tab_target(session: str = BROWSER_SESSION) -> str | None:
    """Find the existing Gemini Fleet Control Panel (or live Gemini hub) tab's target ID."""
    try:
        tabs = ab_tab_list(session=session)
    except Exception:
        return None
    best: tuple[int, str] | None = None
    for t in tabs:
        url = str(t.get("url") or "")
        if not url.startswith("https://gemini.google.com"):
            continue
        ref = str(t.get("targetId") or t.get("tabId") or "").strip()
        if not ref:
            continue
        title = str(t.get("title") or "")
        keep = str(t.get("keep") or "")
        if "Gemini Fleet Control Panel" in title:
            rank = 3
        elif keep == "live":
            rank = 2
        elif url.rstrip("/") in ("https://gemini.google.com/u/0/app", "https://gemini.google.com/app"):
            rank = 1
        else:
            rank = 0
        if rank > 0 and (best is None or rank > best[0]):
            best = (rank, ref)
    return best[1] if best is not None else None


def check_hub_and_sorry_gate(
    wait_reload_secs: float = 15.0,
    *,
    session: str = BROWSER_SESSION,
    auto_rebind: bool = True,
) -> dict[str, Any]:
    """Wait cleanly if the hub tab is mid-reload; fail closed on ``/sorry`` or wrong origin.

    If ``agent-browser`` drifted onto an unrelated tab (``wrong_origin``) while a pinned/live
    Gemini Fleet Control Panel tab is still open in the background, ``auto_rebind=True``
    re-binds and stickily pins (``--pin-tab`` + ``tab keep live``) back to the hub tab once
    so normal background operation resumes without requiring the user to refocus the tab.
    Never rebinds past a ``/sorry`` bot gate.
    """
    deadline = time.time() + wait_reload_secs
    rebound = False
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
            if isinstance(st, dict):
                if st.get("ok"):
                    return st
                if st.get("blocked") == "wrong_origin" and auto_rebind and not rebound:
                    rebound = True
                    hub_ref = find_hub_tab_target(session=session)
                    if hub_ref:
                        try:
                            ab_tab_pin(hub_ref, session=session)
                            continue
                        except Exception:
                            pass
                if st.get("blocked"):
                    return st
        except Exception as exc:
            if auto_rebind and not rebound and "tab_gone" in str(exc):
                rebound = True
                hub_ref = find_hub_tab_target(session=session)
                if hub_ref:
                    try:
                        ab_tab_pin(hub_ref, session=session)
                        continue
                    except Exception:
                        pass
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
