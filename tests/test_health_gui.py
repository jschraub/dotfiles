"""Health rendering uses a recording read-only helper, never a host audit."""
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


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: isolated health panel')
class HealthGuiTest(unittest.TestCase):
    def test_actual_findings_counts_filters_navigation_and_explicit_refresh_at_all_scales(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale):
                self.exercise(scale)

    def test_stale_failed_invalid_and_disconnected_checks_never_show_healthy(self):
        for mode in ('stale', 'failed', 'invalid', 'stopped'):
            with self.subTest(mode=mode):
                self.exercise('1', mode)

    def exercise(self, scale, mode=''):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-health.qml', target / 'test.qml')
            shutil.copyfile(ROOT / 'tests/health-fake-bridge.py', target / 'health.py')
            record = Path(directory) / 'requests.jsonl'
            process = subprocess.Popen(
                [QS, '-p', str(target / 'test.qml'), '--no-color'], stdout=log, stderr=subprocess.STDOUT,
                env=dict(os.environ, QT_SCALE_FACTOR=scale, ATELIER_FAKE_HEALTH_MODE=mode,
                         ATELIER_FAKE_HEALTH_RECORD=str(record)))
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
                    self.fail('Health UI did not settle: ' + json.dumps(state()))
                actions = lambda: [json.loads(line)['action'] for line in record.read_text().splitlines()]
                self.assertFalse(state()['started'])
                ipc('open')
                wait_for(lambda s: not s['busy'] and (s['available'] or bool(s['message'])))
                self.assertEqual(actions(), ['status'])
                if mode == 'invalid':
                    self.assertFalse(state()['available'])
                    self.assertTrue(state()['stale'])
                    self.assertIn('Invalid health response', state()['message'])
                    return
                self.assertEqual(state()['data']['counts'], dict(OK=1, DRIFT=1, UNKNOWN=1))
                self.assertEqual(len(state()['rows']), 2)
                self.assertEqual(state()['stale'], mode == 'stale')
                self.assertTrue(any('Required Matrix package' in text for text in state()['text']))
                ipc('focusControl', 'health-filter')
                ipc('key', 'Alt+Down')
                wait_for(lambda s: s['popup'])
                ipc('key', 'Escape')
                wait_for(lambda s: not s['popup'])
                self.assertEqual(state()['panel'], 'health', 'Escape must close the dropdown, not the panel')
                ipc('key', 'Alt+Down')
                ipc('key', 'Down')
                ipc('key', 'Return')
                wait_for(lambda s: len(s['rows']) == 3 and not s['popup'])
                self.assertEqual(actions(), ['status'], 'Filtering must never run repairs or another check')
                if mode in ('failed', 'stopped'):
                    ipc('refresh')
                    wait_for(lambda s: not s['busy'] and not s['available'] and bool(s['message']))
                    self.assertTrue(state()['stale'])
                    self.assertEqual(state()['data']['counts']['DRIFT'], 1)
                    if mode == 'stopped':
                        ipc('refresh')
                        wait_for(lambda s: s['available'] and not s['busy'])
                        self.assertEqual(actions(), ['status', 'status', 'status'])
                    return
                ipc('focusControl', 'health-updates')
                self.assertEqual(state()['focused'], 'health-updates')
                self.assertEqual(actions(), ['status'])
                ipc('key', 'Return')
                self.assertEqual(state()['panel'], 'updates')
                self.assertEqual(actions(), ['status'], 'Navigation must not apply setup')
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Binding loop', 'Unable to assign'):
                    self.assertNotIn(error, output, output)
