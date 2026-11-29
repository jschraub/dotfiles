"""The regression command must distinguish coverage from a skipped check."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/test_atelier.py"


class RegressionRunnerTest(unittest.TestCase):
    def test_list_is_read_only_and_names_each_test_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(RUNNER), "--list"], cwd=directory,
                env=dict(os.environ, PATH=""), capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for label in ("core", "api", "ui", "hardware", "NOT TESTED"):
                self.assertIn(label, result.stdout)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_missing_requested_api_tools_is_not_a_passing_skip(self):
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "result.json"
            result = subprocess.run(
                [sys.executable, str(RUNNER), "api", "--report", str(report)],
                env=dict(os.environ, PATH=""), capture_output=True, text=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("NOT TESTED", result.stdout + result.stderr)
            data = json.loads(report.read_text())
            self.assertEqual(data["status"], "not-tested")
            self.assertEqual(data["tests_run"], 0)
            self.assertIn("opencode", data["reason"])

    def test_unknown_suite_is_rejected(self):
        result = subprocess.run(
            [sys.executable, str(RUNNER), "hardware"],
            capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid choice", result.stderr)
