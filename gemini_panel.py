#!/usr/bin/env python3
"""Single-Tab Gemini Fleet Control Panel injector & CLI.

Thin executable wrapper delegating to ``gemini_fleet.panel.controller``.
"""

from __future__ import annotations

from gemini_fleet.panel.controller import main

if __name__ == "__main__":
    raise SystemExit(main())
