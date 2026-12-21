#!/usr/bin/env python3
"""Unified Multi-Resource Fleet Survey, Onboarding, Auth Helper, Dispatcher & Colab Farm CLI.

Thin executable wrapper delegating to ``gemini_fleet.resources.cli``.
"""

from __future__ import annotations

from gemini_fleet.resources.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
