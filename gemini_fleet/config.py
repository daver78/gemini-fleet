"""Shared configuration, path discovery, atomic JSON storage, and process locks for gemini-fleet.

All runtime state lives outside the repository under ``GEMINI_FLEET_STATE_DIR``
(default ``~/.cache/gemini-web-fleet``, mode ``0700``). Secrets, cookies, tokens,
and API keys are never logged or written into repository directories.
"""

from __future__ import annotations

import fcntl
import json
import os
import pathlib
import re
import shutil
import time
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = pathlib.Path.home()

# Browser & default model settings
BROWSER_SESSION = os.environ.get("GEMINI_BROWSER_SESSION", "gemini-pool")
DEFAULT_MODEL = os.environ.get("GEMINI_DEFAULT_MODEL", "4 Neon")
DEFAULT_EFFORT = os.environ.get("GEMINI_DEFAULT_EFFORT", "high")
DEFAULT_PI_OAUTH_MODEL = os.environ.get("FLEET_PI_OAUTH_MODEL", "gemini-4-neon:xhigh")
DEFAULT_PI_API_MODEL = os.environ.get("FLEET_PI_API_MODEL", "gemini-4-neon:xhigh")
DEFAULT_AGY_MODEL = os.environ.get("FLEET_AGY_MODEL", "gemini-4-neon-xhigh")

# Platform concurrency & billing limits
MAX_WORKERS_PER_ACCOUNT = 15  # Google hard server limit: 15 concurrent running tasks per account
DEFAULT_MAX_HM_PER_COLAB_ACCT = 2  # Empirically measured live cap per Ultra account (8 vCPUs / 50 GiB RAM / 0.26 CU/hr each; L4 12c / TPU V5E1 24c stack on top)
DEFAULT_COLAB_IDLE_REAP_SECS = 60
DEFAULT_COLAB_REAPER_INTERVAL_SECS = 15

# Per-account Web UI new-session launch pacing: >= 3 minutes (random 180..210s) within each
# Ultra account; different Ultra accounts (u/0, u/2, ...) launch in parallel with zero delay.
WEBUI_LAUNCH_MIN_INTERVAL_SECS = max(180.0, float(os.environ.get("GEMINI_WEBUI_LAUNCH_MIN_SECS", "180.0")))
WEBUI_LAUNCH_MAX_INTERVAL_SECS = max(
    WEBUI_LAUNCH_MIN_INTERVAL_SECS,
    float(os.environ.get("GEMINI_WEBUI_LAUNCH_MAX_SECS", "210.0")),
)

# Runtime state & profile directories (strictly outside repo)
STATE_DIR = pathlib.Path(
    os.environ.get("GEMINI_FLEET_STATE_DIR") or (HOME / ".cache" / "gemini-web-fleet")
).expanduser()
ENV_FILE = pathlib.Path(os.environ.get("FLEET_ENV_FILE") or (HOME / ".env")).expanduser()
AGY_PROFILES_DIR = pathlib.Path(
    os.environ.get("AGY_PROFILES_DIR") or (HOME / ".agy" / "profiles")
).expanduser()
PI_PROFILES_DIR = pathlib.Path(
    os.environ.get("PI_PROFILES_DIR") or (HOME / ".pi" / "profiles")
).expanduser()
PI_API_PROFILES_DIR = pathlib.Path(
    os.environ.get("PI_API_PROFILES_DIR") or (HOME / ".pi" / "api-profiles")
).expanduser()
PI_API_KEYS_DIR = pathlib.Path(
    os.environ.get("PI_API_KEYS_DIR") or (HOME / ".pi" / "api-keys")
).expanduser()
COLAB_PROFILES_DIR = pathlib.Path(
    os.environ.get("COLAB_PROFILES_DIR") or (HOME / ".colab" / "profiles")
).expanduser()

ROSTER_FILE = STATE_DIR / "gemini_bus_roster.json"
SESSIONS_FILE = STATE_DIR / "gemini_backend_sessions.json"
STATE_FILE = STATE_DIR / "gemini_backend_state.json"
RESOURCES_STATE_FILE = STATE_DIR / "fleet_resources_state.json"
ACTIVE_WORKERS_FILE = STATE_DIR / "active_resource_workers.json"
COOLDOWN_FILE = STATE_DIR / "resource_cooldowns.json"
COLAB_ACTIVITY_FILE = STATE_DIR / "colab_activity.json"
COLAB_REAPER_PID_FILE = STATE_DIR / "colab_reaper.pid"
COLAB_REAPER_LOG_FILE = STATE_DIR / "colab_reaper.log"
ONBOARDING_FILE = STATE_DIR / "onboarding_complete.json"
POOL_LOCK_FILE = STATE_DIR / "gemini_pool.lock"
STATE_LOCK_FILE = STATE_DIR / "gemini_fleet_state.lock"
WEBUI_LAUNCH_PACER_FILE = STATE_DIR / "webui_launch_pacer.json"
WEBUI_LAUNCH_LOCK_FILE = STATE_DIR / "webui_launch_pacer.lock"
WEBUI_LAUNCH_QUEUE_LOCK_FILE = STATE_DIR / "webui_launch_queue.lock"
WEBUI_LAUNCH_QUEUE_DIR = STATE_DIR / "webui_launch_queue"
COLAB_DEFAULT_SESSIONS_FILE = HOME / ".config" / "colab-cli" / "sessions.json"
PANEL_BUNDLE_FILE = REPO_ROOT / "gemini_fleet_panel.js"

# Backwards-compatible panel storage/channel keys shared with live Chrome tabs
PANEL_STORAGE_KEY = "zed_fleet_panel_v2"
PANEL_SYNC_CHANNEL = "zed_fleet_sync_v1"

COLAB_SCOPES = (
    "openid,"
    "https://www.googleapis.com/auth/cloud-platform,"
    "https://www.googleapis.com/auth/userinfo.email,"
    "https://www.googleapis.com/auth/colaboratory"
)

PROJECT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
PROJECT_HEADER_RE = re.compile(r"^\s*#\s*Project:\s*([A-Za-z0-9][A-Za-z0-9._-]{0,31})\b", re.I)


def ensure_state_dir() -> pathlib.Path:
    """Create ``STATE_DIR`` with owner-only permissions (0700) if missing."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(STATE_DIR, 0o700)
    except OSError:
        pass
    return STATE_DIR


class FileLock:
    """Exclusive POSIX ``flock`` context manager protecting shared JSON files and CDP access."""

    def __init__(self, lock_path: pathlib.Path) -> None:
        self._lock_path = lock_path
        self._fp: Any = None

    def __enter__(self) -> "FileLock":
        ensure_state_dir()
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = open(self._lock_path, "a+")
        fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._fp is not None:
            try:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
            finally:
                self._fp.close()
                self._fp = None


def state_lock() -> FileLock:
    """Lock protecting shared sessions and backend state JSON across concurrent watchers."""
    return FileLock(STATE_LOCK_FILE)


def pool_lock() -> FileLock:
    """Lock serializing single-session ``agent-browser`` CDP evaluations."""
    return FileLock(POOL_LOCK_FILE)


def webui_launch_lock() -> FileLock:
    """Lock serializing cross-process Web UI new-session launch pacing slots."""
    return FileLock(WEBUI_LAUNCH_LOCK_FILE)


def webui_queue_lock() -> FileLock:
    """Lock serializing Web UI queued launch draining across concurrent watchers."""
    return FileLock(WEBUI_LAUNCH_QUEUE_LOCK_FILE)


def read_json(path: pathlib.Path, default: Any) -> Any:
    """Load JSON from ``path``, returning ``default`` if absent or unreadable."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def atomic_write_json(path: pathlib.Path, data: Any, *, sort_keys: bool = False, mode: int = 0o600) -> None:
    """Write JSON atomically via a unique sibling temp file and ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=sort_keys) + "\n", encoding="utf-8")
    try:
        tmp.chmod(mode)
    except OSError:
        pass
    tmp.replace(path)


def sanitize_project_name(project: str | None) -> str | None:
    """Validate and normalize a short multi-agent project namespace."""
    if project is None:
        return None
    cleaned = str(project).strip()
    if not cleaned:
        return None
    if not PROJECT_NAME_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid project name {project!r}: use 1-32 chars of [A-Za-z0-9._-]")
    return cleaned


def extract_project_from_text(text: str | None) -> str | None:
    """Parse an optional ``# Project: <name>`` header from the top of a prompt."""
    if not text:
        return None
    for line in str(text).splitlines()[:5]:
        stripped = line.strip()
        if not stripped:
            continue
        match = PROJECT_HEADER_RE.match(stripped)
        return match.group(1) if match else None
    return None


def ensure_project_header(text: str, project: str | None) -> str:
    """Ensure ``text`` starts with ``# Project: <project>`` when a project is set."""
    proj = sanitize_project_name(project)
    if not proj:
        return text
    existing = extract_project_from_text(text)
    if existing:
        if existing.lower() != proj.lower():
            raise RuntimeError(
                f"PROJECT_HEADER_MISMATCH: prompt starts with '# Project: {existing}' "
                f"but watcher/command project is '{proj}'"
            )
        return text
    return f"# Project: {proj}\n\n{text.lstrip()}"


def profile_sort_key(name: str) -> tuple[str, int, str]:
    """Natural sort key so ``gemini2`` precedes ``gemini10``."""
    match = re.match(r"^([a-zA-Z_-]+?)(\d+)$", name)
    if match:
        return (match.group(1), int(match.group(2)), name)
    return (name, 10**9, name)


def list_profile_dirs(root: pathlib.Path) -> list[pathlib.Path]:
    """Return naturally-sorted non-hidden subdirectories of ``root``."""
    if not root.is_dir():
        return []
    dirs = [p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")]
    dirs.sort(key=lambda p: profile_sort_key(p.name))
    return dirs


def find_bin(name: str, fallbacks: list[pathlib.Path] | None = None) -> str | None:
    """Locate an executable on PATH or in ``fallbacks``, returning ``None`` if absent."""
    found = shutil.which(name)
    if found:
        return found
    for candidate in fallbacks or []:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def agy_bin() -> str:
    return find_bin("agy", [HOME / "bin" / "agy", HOME / ".local" / "bin" / "agy"]) or "agy"


def pi_bin() -> str:
    return find_bin("pi", [HOME / "bin" / "pi", HOME / ".pi" / "agent" / "bin" / "pi"]) or "pi"


def colab_bin() -> str:
    return find_bin("colab", [HOME / ".local" / "bin" / "colab"]) or "colab"


def pid_alive(pid: int | None) -> bool:
    """Return ``True`` if ``pid`` refers to a live local OS process."""
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False
