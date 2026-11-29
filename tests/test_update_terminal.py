"""The terminal handoff runs one reviewed updater and keeps its result visible."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UpdateTerminalTest(unittest.TestCase):
    def test_setup_buttons_run_only_fixed_setup_arguments(self):
        for action, item in (('setup-ai', 'ai'), ('setup-thunar', 'thunar')):
            with self.subTest(action=action), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / 'scripts').mkdir()
                shutil.copyfile(ROOT / 'scripts/run_desktop_update.py', root / 'scripts/run_desktop_update.py')
                (root / 'scripts/update_desktop.py').write_text(
                    'from pathlib import Path\nfrom contextlib import contextmanager\n'
                    'class UpdateError(RuntimeError): pass\n'
                    'class Updater:\n'
                    ' def __init__(self,root): self.root=root\n'
                    ' def status(self,*args): return {"can_update":True,"setup_options":'
                    '[{"id":"setup-ai","ready":True},{"id":"setup-thunar","ready":True}]}\n'
                    ' def preflight(self,*args): return ("fixture",[],{})\n'
                    ' def state_path(self,*args): return self.root/"setup-lock"\n'
                    '@contextmanager\n'
                    'def update_lock(path):\n'
                    ' path.write_text("held")\n'
                    ' try: yield\n'
                    ' finally: path.unlink()\n')
                setup = root / 'setup.sh'
                setup.write_text('#!/bin/sh\n[ -f setup-lock ] || exit 31\nprintf "%s\\n" "$@" > invoked\n')
                setup.chmod(0o700)
                result = subprocess.run(
                    [sys.executable, '-B', str(root / 'scripts/run_desktop_update.py'), '--action', action],
                    cwd=root, input='\n', capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((root / 'invoked').read_text(), item + '\n')
                self.assertIn('Press Enter to close', result.stdout)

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
