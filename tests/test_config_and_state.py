"""Unit tests for config, project ownership guards, CLI parsers, and atomic state storage."""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from unittest import mock

from gemini_fleet.backend.cli import build_parser as build_backend_parser
from gemini_fleet.backend.dispatch import backend_wipe_account_vm, build_vm_wipe_prompt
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
        args_rel = b.parse_args(["--project", "zed", "release", "--wipe-if-empty", "u0", "u2"])
        self.assertEqual(args_rel.cmd, "release")
        self.assertTrue(args_rel.wipe_if_empty)
        self.assertEqual(args_rel.targets, ["u0", "u2"])
        args_wipe = b.parse_args(["--project", "zed", "wipe-vm", "1", "3"])
        self.assertEqual(args_wipe.cmd, "wipe-vm")
        self.assertEqual(args_wipe.accts, [1, 3])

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

    def test_vm_wipe_prompt_and_active_worker_fail_closed_guard(self) -> None:
        prompt = build_vm_wipe_prompt(7)
        self.assertIn("u/7", prompt)
        self.assertIn("rm -rf --one-file-system --preserve-root=all", prompt)
        self.assertIn("The workspace is empty.", prompt)
        self.assertIn("vm-disk-watchdog", prompt)

        foreign_active = [{"name": "u7_1", "acct": 7, "project": "pnp", "convId": "abc123"}]
        with mock.patch("gemini_fleet.backend.dispatch.load_sessions_raw", return_value=foreign_active), \
             mock.patch("gemini_fleet.backend.dispatch.backend_new_worker") as mock_new:
            res = backend_wipe_account_vm(7, project="zed")
            self.assertFalse(res["ok"])
            self.assertTrue(res["skipped"])
            self.assertEqual(res["reason"], "ACCOUNT_HAS_ACTIVE_WORKERS")
            mock_new.assert_not_called()

        # Verify save_sessions_raw/load_sessions_raw preserve ephemeralWipe flag on active convIds only.
        from gemini_fleet.backend import state as backend_state
        with tempfile.TemporaryDirectory() as td:
            sf = pathlib.Path(td) / "sessions.json"
            with mock.patch.object(backend_state, "SESSIONS_FILE", sf):
                backend_state.save_sessions_raw([
                    {"name": "u2", "acct": 2, "convId": "deadbeef", "project": "zed", "ephemeralWipe": True},
                    {"name": "u3", "acct": 3, "convId": None, "project": None, "ephemeralWipe": True},
                ])
                loaded = backend_state.load_sessions_raw()
                self.assertEqual(loaded[0].get("ephemeralWipe"), True)
                self.assertNotIn("ephemeralWipe", loaded[1])


if __name__ == "__main__":
    unittest.main()
