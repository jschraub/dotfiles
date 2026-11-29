"""The terminal handoff runs one reviewed updater and keeps its result visible."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UpdateTerminalTest(unittest.TestCase):
    def test_terminal_runs_the_existing_updater_once_and_preserves_failed_output(self):
        for code in (0, 1):
            with self.subTest(exit=code), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / 'scripts').mkdir()
                shutil.copyfile(ROOT / 'scripts/run_desktop_update.py', root / 'scripts/run_desktop_update.py')
                updater = root / 'update.sh'
                updater.write_text(
                    '#!/bin/sh\nprintf "reviewed updater output\\n"\nprintf x >> invoked\nexit ' + str(code) + '\n')
                updater.chmod(0o700)
                result = subprocess.run(
                    [sys.executable, '-B', str(root / 'scripts/run_desktop_update.py')],
                    cwd=root, input='\n', capture_output=True, text=True, timeout=5)
                self.assertEqual((root / 'invoked').read_text(), 'x')
                self.assertIn('reviewed updater output', result.stdout)
                self.assertIn('Press Enter to close', result.stdout)
                self.assertIn('did not complete' if code else 'finished', result.stdout)
                self.assertNotIn('Traceback', result.stderr)
