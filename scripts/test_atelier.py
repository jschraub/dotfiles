#!/usr/bin/env python3
"""Run explicit regression tiers without changing the installed desktop."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
UI_MODULES = (
    "test_command_icons", "test_ai_gui", "test_ai_history_gui", "test_updates_gui", "test_battery_gui", "test_displays_gui", "test_health_gui", "test_launcher_gui",
    "test_shortcut_context_gui", "test_notification_icons_gui", "test_ui_consistency.UiConsistencyGuiTest", "test_accessibility.ContrastTest",
)
MANUAL = (
    "Physical suspend/resume, battery/charging, docking and display hotplug",
    "Actual audio/Bluetooth devices, casting receivers and NVIDIA capture",
    "Password/fingerprint login and unlock, TPM/keyring recovery, screen readers",
    "Real provider inference and web research",
    "Wayland-only PanelWindow placement, accessibility layout, OSD and power-menu integration",
)


def finish(report, destination):
    if destination:
        destination = Path(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["status"] in ("passed", "passed-with-uncovered") else 1


class CoverageResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.passed = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", nargs="?", default="core", choices=("core", "api", "ui", "all"))
    parser.add_argument("--list", action="store_true", help="Describe tiers without running tests")
    parser.add_argument("--report", help="Write a JSON coverage/result report")
    args = parser.parse_args()
    if args.list:
        print("core: unit/integration checks, including disposable setup/update fixtures for both profiles")
        print("api: isolated OpenCode server + pinned client; native validation, queued messages, no inference")
        print("ui: offscreen Quickshell rendering and keyboard tests with fake services at 1x/2x")
        print("all: run core, api and ui in separate processes")
        print("hardware: NOT TESTED automatically; physical checks remain machine-local")
        return 0

    if args.suite == "all":
        reports = []
        with tempfile.TemporaryDirectory(prefix="atelier-regression-") as directory:
            for suite in ("core", "api", "ui"):
                report_path = Path(directory) / (suite + ".json")
                result = subprocess.run(
                    [sys.executable, "-B", str(Path(__file__).resolve()), suite,
                     "--report", str(report_path)], cwd=ROOT)
                reports.append(json.loads(report_path.read_text()) if report_path.exists() else {
                    "suite": suite, "status": "failed", "reason": "Runner exited without a report",
                    "exit_code": result.returncode
                })
        report = {
            "suite": "all",
            "status": "passed-with-uncovered" if all(
                r["status"] in ("passed", "passed-with-uncovered") for r in reports) else "failed",
            "suites": reports, "not_tested": list(MANUAL)
        }
        print("Overall:", report["status"], flush=True)
        return finish(report, args.report)

    report = {"suite": args.suite, "tests_run": 0, "not_tested": list(MANUAL)}
    required = {"core": (), "api": ("node", "opencode"), "ui": ("node", "qs")}[args.suite]
    missing = [tool for tool in required if not shutil.which(tool)]
    if missing:
        report.update(status="not-tested", reason="Missing prerequisites: " + ", ".join(missing))
        print("NOT TESTED:", report["reason"], flush=True)
        return finish(report, args.report)

    # Explicit tiers do not inherit opt-ins for live notifications, TPM, GTK
    # windows or broad desktop previews. UI uses only the safe fixture allowlist.
    for key in ("ATELIER_GUI_TESTS", "ATELIER_API_TESTS", "ATELIER_NOTIFICATION_TESTS",
                "ATELIER_TPM_TESTS", "ATELIER_GTK_TESTS",
                "ATELIER_OO7_DAEMON", "ATELIER_OO7_LEGACY_FIXTURE", "DOTFILES_LIVE_TESTS"):
        os.environ.pop(key, None)
    if args.suite == "api":
        os.environ["ATELIER_API_TESTS"] = "1"
    elif args.suite == "ui":
        os.environ["ATELIER_GUI_TESTS"] = "1"
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ["QT_QUICK_BACKEND"] = "software"
        os.environ.pop("WAYLAND_DISPLAY", None)
        os.environ.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
    sys.path.insert(0, str(ROOT / "tests"))
    loader = unittest.TestLoader()
    suite = (loader.discover(str(ROOT / "tests")) if args.suite == "core" else
             loader.loadTestsFromNames(UI_MODULES if args.suite == "ui" else ("test_ai_live_contract",)))
    result = unittest.TextTestRunner(verbosity=2, resultclass=CoverageResult).run(suite)
    report.update(
        tests_run=result.testsRun, passed=len(result.passed),
        skipped=[{"test": test.id(), "reason": reason} for test, reason in result.skipped],
        failures=[test.id() for test, _ in result.failures],
        errors=[test.id() for test, _ in result.errors],
    )
    # An explicitly requested API/UI tier cannot succeed by skipping its checks.
    successful = result.wasSuccessful() and result.testsRun > 0 and not (
        args.suite != "core" and result.skipped)
    report["status"] = "passed-with-uncovered" if successful else "failed"
    print(f"\n{args.suite}: {report['passed']} passed; {len(result.skipped)} NOT TESTED/skipped", flush=True)
    for item in MANUAL:
        print("NOT TESTED:", item, flush=True)
    return finish(report, args.report)


if __name__ == "__main__":
    raise SystemExit(main())
