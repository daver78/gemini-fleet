"""Unit tests for packed API keys, Colab output scrubbing, zero-standby reaper & onboarding."""

from __future__ import annotations

import os
import pathlib
import tempfile
import unittest
from unittest import mock

from gemini_fleet.resources import colab as colab_mod
from gemini_fleet.resources import onboard as onboard_mod
from gemini_fleet.resources.profiles import read_env_gemini_api_key_slots, resolve_env_gemini_api_key_secret


class ResourcesAndColabTests(unittest.TestCase):
    def test_packed_env_api_keys_never_leak_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_f = pathlib.Path(td) / ".env"
            env_f.write_text(
                "# Comment line\n"
                "GOOGLE_GEMINI_API_KEY_0=AIzaSySuperSecretValueZero12345\n"
                "export GOOGLE_GEMINI_API_KEY_2='AIzaSySuperSecretValueTwo67890'\n"
                "OTHER_VAR=ignore_me\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {}, clear=True):
                slots = read_env_gemini_api_key_slots(env_f)
                self.assertEqual([s["slot"] for s in slots], ["api0", "api2"])
                serialized = repr(slots)
                self.assertNotIn("AIzaSy", serialized)
                self.assertEqual(resolve_env_gemini_api_key_secret("api0", env_f), "AIzaSySuperSecretValueZero12345")
                self.assertEqual(resolve_env_gemini_api_key_secret("api2", env_f), "AIzaSySuperSecretValueTwo67890")
                self.assertIsNone(resolve_env_gemini_api_key_secret("api1", env_f))

    def test_scrub_colab_output_strips_emails_and_urls(self) -> None:
        raw = (
            "Normal build line ok\n"
            "Signed in as user.secret@example.com\n"
            "Upload failed: https://runtime-proxy.example.com/upload?token=SUPERSECRET\n"
            "Done.\n"
        )
        scrubbed = colab_mod.scrub_colab_output(raw)
        self.assertNotIn("user.secret@example.com", scrubbed)
        self.assertNotIn("SUPERSECRET", scrubbed)
        self.assertIn("<url removed>", scrubbed)
        self.assertIn("Normal build line ok", scrubbed)
        self.assertIn("Done.", scrubbed)

    def test_pmu_forbidden_regex(self) -> None:
        self.assertIsNotNone(colab_mod.PMU_FORBIDDEN_RE.search("ZED_BENCH_REQUIRE_PMU=1 cargo test"))
        self.assertIsNotNone(colab_mod.PMU_FORBIDDEN_RE.search("export ZED_BENCH_REQUIRE_PMU = true"))
        self.assertIsNone(colab_mod.PMU_FORBIDDEN_RE.search("cargo test --workspace"))

    def test_colab_list_sessions_skips_unnamed_question_mark_entries(self) -> None:
        fake_out = (
            "[?] m-hm-euw4c0-abc123 | Hardware: CPU | Shape: High-RAM | Variant: DEFAULT\n"
            "[hm_gemini0_1] m-hm-use1d0-def456 | Hardware: CPU | Shape: High-RAM | Variant: DEFAULT\n"
        )
        m = mock.Mock(returncode=0, stdout=fake_out)
        with mock.patch.object(colab_mod.subprocess, "run", return_value=m):
            self.assertEqual(colab_mod.colab_list_sessions(None), ["hm_gemini0_1"])

    def test_zero_standby_reaper_stops_stale_running_and_spares_live_pid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prof_dir = pathlib.Path(td) / "gemini0"
            prof_dir.mkdir()
            # Stale sessions.json falsely claiming running=true for hm_stale
            (prof_dir / "sessions.json").write_text(
                '{"hm_stale": {"name": "hm_stale", "running": true}, "hm_live": {"name": "hm_live", "running": true}}',
                encoding="utf-8",
            )
            stopped_calls: list[list[str]] = []

            def fake_run(cmd: list[str], **_kw: object) -> mock.Mock:
                stopped_calls.append(cmd)
                m = mock.Mock()
                m.returncode = 0
                return m

            def fake_list(pdir: pathlib.Path | None) -> list[str]:
                return ["hm_stale", "hm_live"] if pdir == prof_dir else []

            with (
                mock.patch.object(colab_mod, "colab_list_sessions", side_effect=fake_list),
                mock.patch.object(colab_mod, "load_active_workers", return_value={}),
                mock.patch.object(colab_mod, "scan_live_cli_processes", return_value={"colab:gemini0:hm_live": {"kind": "WORKING"}}),
                mock.patch.object(colab_mod, "load_colab_activity", return_value={}),
                mock.patch.object(colab_mod, "drop_colab_activity"),
                mock.patch.object(colab_mod.subprocess, "run", side_effect=fake_run),
            ):
                stopped = colab_mod.reap_idle_colab_vms([prof_dir], idle_secs=0, force_stop=False, push_panel=False)

            self.assertEqual([s["session"] for s in stopped], ["hm_stale"])
            self.assertEqual(len(stopped_calls), 1)
            self.assertIn("hm_stale", stopped_calls[0])
            self.assertNotIn("hm_live", stopped_calls[0])

    def test_onboarding_plan_lays_out_all_five_resources_and_seven_steps(self) -> None:
        fake_survey = {
            "targetUltraCount": 2,
            "expectedProfiles": ["gemini0", "gemini1"],
            "web": {"accounts": [{"acct": 0, "isUltra": True}]},
            "pi": [{"profile": "gemini0", "oauthReady": True}],
            "piApiEnvSlots": [{"slot": "api0"}],
            "agy": [{"profile": "gemini0", "signedIn": True}],
            "colab": [],
            "setupGaps": [{"service": "colab"}],
            "prioritySummary": {"tier1_webUltraAccounts": 1},
        }
        fake_prereqs = [{"name": "agent-browser", "installed": True, "path": "/usr/bin/agent-browser", "installHint": "", "purpose": ""}]
        with mock.patch.object(onboard_mod, "colab_reaper_status", return_value={"running": False}):
            plan = onboard_mod.build_onboarding_plan(fake_survey, fake_prereqs)
        self.assertEqual(len(plan["resourceCatalog"]), 5)
        self.assertEqual(len(plan["steps"]), 7)
        step3 = next(s for s in plan["steps"] if s["step"] == 3)
        self.assertEqual(step3["missingProfiles"], ["gemini1"])
        step6 = next(s for s in plan["steps"] if s["step"] == 6)
        self.assertEqual(step6["missingProfiles"], ["gemini0", "gemini1"])
        self.assertTrue(any("set-quota-project" in a for a in step6["actions"]))

    def test_colab_panel_refresh_passes_refresh_flag_and_tracks_detached_working(self) -> None:
        from gemini_fleet.resources import probes as probes_mod

        calls: list[list[str]] = []

        def fake_run(cmd: list[str], **_kw: object) -> mock.Mock:
            calls.append(cmd)
            m = mock.Mock()
            m.returncode = 0
            return m

        with (
            mock.patch.object(colab_mod.subprocess, "run", side_effect=fake_run),
            mock.patch.object(colab_mod, "PANEL_REFRESH_STAMP_FILE", pathlib.Path(tempfile.gettempdir()) / "test_panel_refresh.ts"),
        ):
            colab_mod._refresh_panel_resources(async_bg=False)
        self.assertTrue(calls and "--refresh" in calls[0] and "sync-resources" in calls[0])

        now_ts = int(colab_mod.time.time())
        fake_colab = [{
            "profile": "gemini1",
            "hasAdc": True,
            "balanceUnits": 2400.0,
            "usageRatePerHr": 0.26,
            "activeVms": 1,
            "maxHmVms": 5,
            "sessions": [{"name": "zed_seal_opt3_gemini1_1", "accelerator": "NONE", "running": False}],
        }]
        fake_act = {
            "gemini1:zed_seal_opt3_gemini1_1": {
                "profile": "gemini1",
                "session": "zed_seal_opt3_gemini1_1",
                "busy": True,
                "detached": True,
                "pid": os.getpid(),
                "lastActiveTs": now_ts,
                "statusLine": "Detached job active (RUNNING:764)",
            }
        }
        with (
            mock.patch.object(probes_mod, "load_active_workers", return_value={}),
            mock.patch.object(probes_mod, "scan_live_cli_processes", return_value={}),
            mock.patch.object(probes_mod, "load_colab_activity", return_value=fake_act),
        ):
            _, compute = probes_mod._build_worker_boxes(
                expected_profiles=["gemini1"],
                env_api_slots=[],
                pi_res=[],
                agy_res=[],
                colab_res=fake_colab,
                now_ts=now_ts,
            )
        self.assertEqual(len(compute), 1)
        self.assertEqual(compute[0]["kind"], "WORKING")
        self.assertIn("RUNNING:764", compute[0]["statusLine"])


if __name__ == "__main__":
    unittest.main()
