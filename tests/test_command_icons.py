"""Render command icons without a desktop icon theme or visible windows."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "quickshell/.config/quickshell/atelier"
QS = shutil.which("qs")


@unittest.skipUnless(QS, "Quickshell required for icon rendering")
class CommandIconsTest(unittest.TestCase):
    def test_builtin_and_missing_icons_render_without_theme_at_both_scales(self):
        bar = (CONFIG / "Bar.qml").read_text()
        self.assertIn('text: "󰧑"', bar)
        for scale in ("1", "1.5", "2"):
            with self.subTest(scale=scale), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / "atelier"
                shutil.copytree(CONFIG, target)
                shutil.copyfile(ROOT / "tests/atelier-command-icons.qml", target / "test.qml")
                (target / "native icon.svg").write_text(
                    '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24">'
                    '<rect width="24" height="24" fill="#e5a120"/></svg>')
                reply = subprocess.run(
                    [QS, "-p", str(target / "test.qml"), "--no-color"],
                    env=dict(os.environ, QT_QPA_PLATFORM="offscreen",
                             QS_ICON_THEME="atelier-no-such-theme", QT_SCALE_FACTOR=scale),
                    capture_output=True, text=True, timeout=15)
                output = reply.stdout + reply.stderr
                self.assertEqual(reply.returncode, 0, output)
                self.assertIn("COMMAND_ICONS_OK 26", output)
                self.assertNotIn("COMMAND_ICONS_FAILED", output)
