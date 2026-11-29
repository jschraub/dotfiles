"""Rendered laptop controls use a recording helper, never host hardware."""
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


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: isolated battery panel')
class BatteryGuiTest(unittest.TestCase):
    def test_capabilities_keyboard_selection_and_reviewed_charge_limit_at_all_scales(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale):
                self.exercise(scale)

    def test_desktop_has_no_fake_battery_controls(self):
        self.exercise('1', 'desktop')

    def test_refused_profile_action_is_visible_and_not_replayed(self):
        self.exercise('1', 'failed')

    def test_disconnected_profile_action_is_not_replayed_on_refresh(self):
        self.exercise('1', 'stopped')

    def exercise(self, scale, mode=''):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-battery.qml', target / 'test.qml')
            shutil.copyfile(ROOT / 'tests/battery-fake-bridge.py', target / 'battery.py')
            record = Path(directory) / 'requests.jsonl'
            process = subprocess.Popen(
                [QS, '-p', str(target / 'test.qml'), '--no-color'], stdout=log, stderr=subprocess.STDOUT,
                env=dict(os.environ, QT_SCALE_FACTOR=scale, ATELIER_FAKE_BATTERY_MODE=mode,
                         ATELIER_FAKE_BATTERY_RECORD=str(record)))
            try:
                def ipc(*args):
                    result = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', *args],
                                            text=True, capture_output=True, timeout=3)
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
                state = lambda: json.loads(ipc('status'))
                def wait_for(predicate):
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        current = state()
                        if predicate(current):
                            return current
                        time.sleep(.02)
                    self.fail('Battery UI did not reach state: ' + json.dumps(state()))
                self.assertFalse(state()['started'])
                ipc('open')
                current = wait_for(lambda s: s['available'] and not s['busy'])
                actions = lambda: [json.loads(line)['action'] for line in record.read_text().splitlines()]
                self.assertEqual(actions(), ['status'])
                if mode == 'desktop':
                    self.assertTrue(any('No system battery' in text for text in current['text']))
                    self.assertFalse(any(text in ('60%', '80%', '100%') for text in current['text']))
                    return
                self.assertTrue(any('92.5%' in text and '120' in text for text in current['text']))
                ipc('focusControl', 'battery-profile-power-saver')
                self.assertEqual(state()['focused'], 'battery-profile-power-saver')
                self.assertEqual(actions(), ['status'])
                ipc('key', 'Return')
                if mode in ('failed', 'stopped'):
                    wait_for(lambda s: not s['busy'] and bool(s['message']) and not s['available'])
                    ipc('refresh')
                    wait_for(lambda s: s['available'] and not s['busy'])
                    self.assertEqual(actions().count('set-profile'), 1)
                    return
                wait_for(lambda s: not s['busy'] and s['data']['profiles']['active'] == 'power-saver')
                ipc('focusControl', 'battery-limit-BAT1-100')
                self.assertEqual(actions().count('set-limit'), 0)
                ipc('key', 'Return')
                wait_for(lambda s: not s['busy'] and s['data']['terminal_active'])
                ipc('key', 'Return')
                self.assertEqual(actions().count('set-limit'), 1)
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Binding loop', 'Unable to assign'):
                    self.assertNotIn(error, output, output)
