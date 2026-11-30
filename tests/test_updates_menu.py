"""Native update-panel scroll regression with delayed, large fake audit results."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'quickshell/.config/quickshell/atelier'
QS = os.environ.get('ATELIER_QS_BINARY', shutil.which('qs') or 'qs')


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: native update menu with fake helper')
class UpdatesMenuTest(unittest.TestCase):
    def test_loaded_audit_scrolls_without_pushing_actions_out_of_the_card(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale):
                self.exercise(scale)

    def exercise(self, scale):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-updates-menu.qml', target / 'test.qml')
            shutil.copyfile(ROOT / 'tests/updates-fake-bridge.py', target / 'update_bridge.py')
            record = Path(directory) / 'requests.jsonl'
            process = subprocess.Popen([QS, '-p', str(target / 'test.qml'), '--no-color'],
                stdout=log, stderr=subprocess.STDOUT,
                env=dict(os.environ, QT_QPA_PLATFORM='wayland', QT_SCALE_FACTOR=scale,
                         ATELIER_FAKE_UPDATES_MODE='large-audit',
                         ATELIER_FAKE_UPDATES_RECORD=str(record)))
            try:
                def ipc(*args):
                    result = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', *args],
                                            capture_output=True, text=True, timeout=3)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return result.stdout
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    ready = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', 'status'],
                                           capture_output=True, text=True, timeout=3)
                    if ready.returncode == 0 or process.poll() is not None:
                        break
                    time.sleep(.03)
                self.assertIsNone(process.poll())
                ipc('open')
                deadline = time.monotonic() + 5
                state = lambda: json.loads(ipc('status'))
                while time.monotonic() < deadline:
                    if state()['available'] and not state()['busy']:
                        break
                    time.sleep(.02)
                self.assertTrue(state()['available'])
                self.assertTrue(state()['checkVisible'])
                compact_height = state()['cardHeight']
                ipc('details')
                self.assertGreater(state()['cardHeight'], compact_height)
                self.assertTrue(state()['checkVisible'], 'Loaded audit pushed Check outside the visible panel')
                self.assertTrue(state()['refreshVisible'], 'Loaded audit pushed Refresh outside the visible panel')
                self.assertEqual(ipc('wheel', '-120', '6').strip(), 'true')
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline and max(state()['scroll'] or [0]) <= 0:
                    time.sleep(.03)
                self.assertGreater(max(state()['scroll'] or [0]), 0, 'Wheel scrolling did not move the loaded audit')
                self.assertTrue(state()['checkVisible'])
                self.assertTrue(state()['refreshVisible'])
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and not state()['endVisible']:
                    ipc('wheel', '-1200', '1')
                    time.sleep(.08)
                self.assertTrue(state()['endVisible'], 'Cannot reach the end of the loaded audit: ' + json.dumps(state()))
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline and max(state()['scroll'] or [0]) > 0:
                    ipc('wheel', '1200', '1')
                    time.sleep(.08)
                self.assertEqual(max(state()['scroll'] or [0]), 0)
                ipc('details')
                self.assertEqual(state()['cardHeight'], compact_height)
                self.assertTrue(state()['checkVisible'])
                self.assertTrue(state()['refreshVisible'])
                self.assertEqual([json.loads(line)['action'] for line in record.read_text().splitlines()], ['status'])
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Binding loop', 'Unable to assign'):
                    self.assertNotIn(error, output, output)
