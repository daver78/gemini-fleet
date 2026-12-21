"""Unit tests for config, project ownership guards, CLI parsers, and atomic state storage."""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from gemini_fleet.backend.cli import build_parser as build_backend_parser
from gemini_fleet.backend.state import assert_project_ownership
from gemini_fleet.config import (
    atomic_write_json,
    ensure_project_header,
    extract_project_from_text,
    profile_sort_key,
    read_json,
    sanitize_project_name,
)
from gemini_fleet.panel.controller import build_parser as build_panel_parser
from gemini_fleet.resources.cli import build_parser as build_resources_parser


class ConfigAndStateTests(unittest.TestCase):
    def test_project_name_sanitization(self) -> None:
        self.assertEqual(sanitize_project_name("zed"), "zed")
        self.assertEqual(sanitize_project_name(" my_proj-2.1 "), "my_proj-2.1")
        self.assertIsNone(sanitize_project_name(""))
        self.assertIsNone(sanitize_project_name(None))
        with self.assertRaises(ValueError):
            sanitize_project_name("bad project name!")

    def test_project_header_extraction_and_enforcement(self) -> None:
        self.assertEqual(extract_project_from_text("# Project: zed\n\nhello"), "zed")
        self.assertEqual(extract_project_from_text("\n  # project: Foo_1\nbody"), "Foo_1")
        self.assertIsNone(extract_project_from_text("hello world\n# Project: late"))

        prefixed = ensure_project_header("Run unit tests", "alpha")
        self.assertTrue(prefixed.startswith("# Project: alpha\n\nRun unit tests"))
        self.assertEqual(ensure_project_header("# Project: alpha\nDo X", "alpha"), "# Project: alpha\nDo X")
        with self.assertRaises(RuntimeError):
            ensure_project_header("# Project: beta\nDo X", "alpha")

    def test_profile_natural_sort(self) -> None:
        names = ["gemini10", "gemini2", "gemini0", "gemini1", "alpha"]
        self.assertEqual(sorted(names, key=profile_sort_key), ["alpha", "gemini0", "gemini1", "gemini2", "gemini10"])

    def test_atomic_json_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = pathlib.Path(td) / "sub" / "state.json"
            atomic_write_json(target, {"b": 2, "a": [1, 3]}, sort_keys=True)
            self.assertEqual(read_json(target, None), {"a": [1, 3], "b": 2})
            self.assertEqual(read_json(pathlib.Path(td) / "missing.json", {"x": 1}), {"x": 1})

    def test_project_ownership_fail_closed(self) -> None:
        foreign = {"name": "u0_1", "acct": 0, "project": "pnp"}
        with self.assertRaises(RuntimeError) as ctx:
            assert_project_ownership(foreign, "zed")
        self.assertIn("PROJECT_OWNERSHIP_CONFLICT", str(ctx.exception))

        unnamed = {"name": "u0_2", "acct": 0, "project": None}
        with self.assertRaises(RuntimeError) as ctx2:
            assert_project_ownership(unnamed, "zed", allow_claim_unnamed=False)
        self.assertIn("PROJECT_OWNERSHIP_UNCLAIMED", str(ctx2.exception))

        # Allowed when explicitly claiming unnamed or matching owner
        assert_project_ownership(unnamed, "zed", allow_claim_unnamed=True)
        assert_project_ownership({"name": "u0_3", "acct": 0, "project": "zed"}, "zed")
        assert_project_ownership(foreign, "zed", force=True)

    def test_cli_parsers_accept_all_key_commands(self) -> None:
        b = build_backend_parser()
        args_q = b.parse_args(["quota"])
        self.assertEqual(args_q.cmd, "quota")
        self.assertEqual(args_q.accts, [])
        args_w = b.parse_args(["--project", "zed", "watch", "--daemon", "--reap-idle-colab-secs", "60"])
        self.assertEqual(args_w.project, "zed")
        self.assertTrue(args_w.daemon)
        args_w2 = b.parse_args(["watch", "--project", "alpha", "--daemon"])
        self.assertEqual(args_w2.project, "alpha")

        r = build_resources_parser()
        args_ob = r.parse_args(["onboard", "--json"])
        self.assertEqual(args_ob.subcmd, "onboard")
        self.assertTrue(args_ob.json)
        args_cb = r.parse_args(["colab", "reaper-start", "--idle-secs", "60", "--interval", "15"])
        self.assertEqual(args_cb.colab_action, "reaper-start")

        p = build_panel_parser()
        args_inj = p.parse_args(["--session", "gemini-pool", "inject", "--seed"])
        self.assertEqual(args_inj.cmd, "inject")
        self.assertTrue(args_inj.seed)


if __name__ == "__main__":
    unittest.main()
