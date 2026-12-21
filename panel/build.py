#!/usr/bin/env python3
"""Zero-dependency deterministic bundler for the Single-Tab Gemini Fleet Control Panel.

Combines ``panel/panel.css`` and ``panel/src/*.js`` into ``gemini_fleet_panel.js``,
enforces CSP Trusted-Types safety (zero ``innerHTML``, ``outerHTML``, ``insertAdjacentHTML``,
``document.write``, or ``eval(`` calls), and validates JavaScript syntax via ``node --check``.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

PANEL_DIR = Path(__file__).resolve().parent
REPO_ROOT = PANEL_DIR.parent
CSS_FILE = PANEL_DIR / "panel.css"
SRC_DIR = PANEL_DIR / "src"
OUT_FILE = REPO_ROOT / "gemini_fleet_panel.js"

FORBIDDEN_TRUSTED_TYPES_RE = re.compile(
    r"\b(?:innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\s*\()"
)


def assemble() -> str:
    css = CSS_FILE.read_text(encoding="utf-8")
    parts = sorted(SRC_DIR.glob("*.js"))
    if not parts:
        raise RuntimeError(f"No source modules found under {SRC_DIR}")

    chunks: list[str] = [
        "// GENERATED FILE — edit panel/panel.css and panel/src/*.js, then run `python3 panel/build.py`.\n"
    ]
    css_injected = False
    for part in parts:
        body = part.read_text(encoding="utf-8")
        if "__PANEL_CSS_JSON__" in body:
            body = body.replace("__PANEL_CSS_JSON__", json.dumps(css))
            css_injected = True
        chunks.append(body.rstrip() + "\n")
    if not css_injected:
        raise RuntimeError("No source module contained the __PANEL_CSS_JSON__ placeholder")
    return "\n".join(chunks)


def audit_trusted_types(bundle: str) -> list[str]:
    """Return any lines violating CSP Trusted-Types rules (excluding comment-only lines)."""
    violations: list[str] = []
    for lineno, line in enumerate(bundle.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith("//") or stripped.startswith("*"):
            continue
        if FORBIDDEN_TRUSTED_TYPES_RE.search(line):
            violations.append(f"L{lineno}: {stripped[:120]}")
    return violations


def main() -> int:
    ap = argparse.ArgumentParser(description="Build and audit gemini_fleet_panel.js")
    ap.add_argument("--check", action="store_true", help="Verify checked-in bundle matches source without overwriting")
    ap.add_argument("--verify", action="store_true", help="Write bundle, audit Trusted-Types, and run node --check")
    args = ap.parse_args()

    bundle = assemble()
    violations = audit_trusted_types(bundle)
    if violations:
        print("TRUSTED-TYPES AUDIT FAILED:", file=sys.stderr)
        for v in violations:
            print(f"  {v}", file=sys.stderr)
        return 1

    if args.check:
        if not OUT_FILE.is_file() or OUT_FILE.read_text(encoding="utf-8") != bundle:
            print(f"Bundle drift detected: {OUT_FILE} is out of date. Run `python3 panel/build.py`.", file=sys.stderr)
            return 1
        print(f"OK: {OUT_FILE.name} matches modular sources ({len(bundle.splitlines())} lines, 0 Trusted-Types issues).")
    else:
        OUT_FILE.write_text(bundle, encoding="utf-8")
        print(f"Built {OUT_FILE} ({len(bundle.splitlines())} lines, 0 Trusted-Types issues).")

    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", str(OUT_FILE)], capture_output=True, text=True)
        if r.returncode != 0:
            print(f"node --check FAILED:\n{r.stderr}", file=sys.stderr)
            return r.returncode
        print("OK: node --check passed.")
    elif args.verify:
        print("WARN: node not installed; skipped syntax check.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
