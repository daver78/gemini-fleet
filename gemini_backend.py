#!/usr/bin/env python3
"""Direct-to-server Gemini Web UI fleet controller CLI.

Thin executable wrapper delegating to ``gemini_fleet.backend.cli``.
"""

from __future__ import annotations

import sys

from gemini_fleet.backend.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
