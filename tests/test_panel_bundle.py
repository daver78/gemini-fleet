"""Static audits for panel bundle integrity, CSP Trusted-Types safety, JS/Python/Bash syntax."""

from __future__ import annotations

import pathlib
import py_compile
import shutil
import subprocess
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent


class PanelAndRepoIntegrityTests(unittest.TestCase):
    def test_panel_bundle_in_sync_and_trusted_types_safe(self) -> None:
        r = subprocess.run(
            [sys.executable, str(REPO_ROOT / "panel" / "build.py"), "--check"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(r.returncode, 0, msg=f"panel/build.py --check failed:\n{r.stdout}\n{r.stderr}")

    def test_sandbox_mbx_env_bash_syntax(self) -> None:
        r = subprocess.run(["bash", "-n", str(REPO_ROOT / "sandbox_mbx_env.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, msg=r.stderr)

    def test_all_python_files_compile_cleanly(self) -> None:
        py_files = [
            p for p in REPO_ROOT.rglob("*.py")
            if "__pycache__" not in p.parts
        ]
        self.assertGreaterEqual(len(py_files), 15)
        for p in py_files:
            py_compile.compile(str(p), doraise=True)

    def test_skill_and_readme_present_with_required_sections(self) -> None:
        skill = (REPO_ROOT / "SKILL.md").read_text(encoding="utf-8")
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("First-Time Invocation", skill)
        self.assertIn("15", skill)
        self.assertIn("Allocation refused (precondition failed)", skill)
        self.assertIn("O_TMPFILE", skill)
        self.assertIn("set-quota-project", skill)
        self.assertIn("15", readme)
        self.assertIn("ZERO-STANDBY", readme.upper())
        self.assertIn("O_TMPFILE", readme)
        self.assertIn("fleet_resources.py onboard", readme)

    def test_panel_always_auto_approves_without_checkbox_and_denies_drive(self) -> None:
        bundle = (REPO_ROOT / "gemini_fleet_panel.js").read_text(encoding="utf-8")
        self.assertNotIn("Auto-Approve confirmations", bundle)
        self.assertNotIn("state.settings.autoApprove", bundle)
        self.assertIn("Auto-denied Google Drive/Apps connector", bundle)

    def test_inspect_modal_and_backend_preserve_all_steps(self) -> None:
        bundle = (REPO_ROOT / "gemini_fleet_panel.js").read_text(encoding="utf-8")
        rpc_py = (REPO_ROOT / "gemini_fleet" / "backend" / "rpc.py").read_text(encoding="utf-8")
        state_py = (REPO_ROOT / "gemini_fleet" / "backend" / "state.py").read_text(encoding="utf-8")
        watcher_py = (REPO_ROOT / "gemini_fleet" / "backend" / "watcher.py").read_text(encoding="utf-8")
        self.assertNotIn("steps.slice(-40)", bundle)
        self.assertIn("Array.isArray(it.steps)", bundle)
        self.assertIn("pollAllSessions(key)", bundle)
        self.assertIn("displaySteps.push({ idx: reportedCount, title: s.lastStep })", bundle)
        self.assertIn("rawSteps.map", rpc_py)
        self.assertIn('"steps":', state_py)
        self.assertIn('"steps": steps', watcher_py)

    def test_node_syntax_check_if_available(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        r = subprocess.run([node, "--check", str(REPO_ROOT / "gemini_fleet_panel.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, msg=r.stderr)


if __name__ == "__main__":
    unittest.main()
