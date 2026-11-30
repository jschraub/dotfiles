"""Rendered update UI uses a recording worker, never the real checkout or network."""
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


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: fake desktop updater UI')
class UpdatesGuiTest(unittest.TestCase):
    def test_open_is_cached_only_check_is_explicit_and_update_handoff_cannot_duplicate(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale):
                self.exercise(scale)

    def test_local_edits_block_update_and_check_actions(self):
        self.exercise('1', 'blocked')

    def test_fetch_failure_is_visible_and_is_not_replayed(self):
        self.exercise('1', 'check-failed')

    def test_worker_exit_does_not_replay_a_check_on_reconnect(self):
        self.exercise('1', 'stopped')

    def test_whole_setup_action_reaudits_and_clears_actual_drift_without_replaying(self):
        self.exercise('1', 'apply-setup')

    def test_machine_settings_opens_without_launching_setup(self):
        self.exercise('1', 'configure-setup')

    def test_summary_hides_audit_details_until_the_information_toggle_is_activated(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale):
                self.exercise(scale, 'large-audit')

    def exercise(self, scale, mode=''):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-updates.qml', target / 'test.qml')
            shutil.copyfile(ROOT / 'tests/updates-fake-bridge.py', target / 'update_bridge.py')
            record = Path(directory) / 'requests.jsonl'
            process = subprocess.Popen(
                [QS, '-p', str(target / 'test.qml'), '--no-color'], stdout=log,
                stderr=subprocess.STDOUT, env=dict(os.environ, QT_SCALE_FACTOR=scale,
                    ATELIER_FAKE_UPDATES_RECORD=str(record), ATELIER_FAKE_UPDATES_MODE=mode))
            try:
                def ipc(*args):
                    result = subprocess.run(
                        [QS, 'ipc', '--pid', str(process.pid), 'call', 'test', *args],
                        capture_output=True, text=True, timeout=3)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return result.stdout
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    ready = subprocess.run(
                        [QS, 'ipc', '--pid', str(process.pid), 'call', 'test', 'status'],
                        capture_output=True, text=True, timeout=3)
                    if ready.returncode == 0 or process.poll() is not None:
                        break
                    time.sleep(.05)
                self.assertIsNone(process.poll())
                state = lambda: json.loads(ipc('status'))
                self.assertFalse(state()['started'])
                ipc('open')

                def wait_for(predicate):
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        value = state()
                        if predicate(value):
                            return value
                        time.sleep(.02)
                    self.fail('UI did not reach expected state: ' + json.dumps(state()))

                current = wait_for(lambda s: s['available'] and not s['busy'])
                if mode == 'large-audit':
                    self.assertFalse(any('Checkout revision' in text for text in current['text']))
                    self.assertFalse(any('component-0' == text for text in current['text']))
                    self.assertFalse(any('Manual verification 0' in text for text in current['text']))
                    self.assertTrue(any('No configuration drift' in text for text in current['text']))
                    self.assertTrue(any('9' in text and 'unverified' in text for text in current['text']))
                    ipc('focusControl', 'updates-details-toggle')
                    ipc('key', 'Return')
                    current = wait_for(lambda s: any('component-0' == text for text in s['text']))
                    self.assertTrue(any('Checkout revision' in text for text in current['text']))
                    ipc('key', 'Alt+I')
                    current = wait_for(lambda s: not any('Checkout revision' in text for text in s['text']))
                    self.assertFalse(any('component-0' == text for text in current['text']))
                    self.assertEqual([json.loads(line)['action'] for line in record.read_text().splitlines()], ['status'])
                    return
                self.assertTrue(any('cached' in text.lower() for text in current['text']))
                self.assertFalse(any('Checkout revision' in text for text in current['text']))
                wait_for(lambda s: s['focused'] == ('updates-check' if mode != 'blocked' else 'updates-refresh'))
                ipc('focusControl', 'updates-details-toggle')
                ipc('key', 'Return')
                current = wait_for(lambda s: any('Checkout revision' in text for text in s['text']))
                self.assertTrue(any('aaaaaaaaaaaa' in text for text in current['text']))
                self.assertTrue(any('bbbbbbbbbbbb' in text for text in current['text']))
                self.assertEqual([json.loads(line)['action'] for line in record.read_text().splitlines()], ['status'])
                if mode == 'blocked':
                    self.assertTrue(any('local changes' in text for text in current['text']))
                    ipc('key', 'Alt+U')
                    ipc('key', 'Alt+C')
                    self.assertEqual([json.loads(line)['action'] for line in record.read_text().splitlines()], ['status'])
                    return
                self.assertTrue(any('matrix' == text for text in current['text']))
                self.assertTrue(any('Installed: 1.0.0-1; available: 1.1.0-1' in text for text in current['text']))
                self.assertFalse(any('setup source changed' in text for text in current['text']))
                if mode in ('apply-setup', 'configure-setup'):
                    ipc('focusControl', 'updates-apply' if mode == 'apply-setup' else 'updates-profile')
                    ipc('key', 'Return')
                    if mode == 'configure-setup':
                        wait_for(lambda s: not s['busy'])
                        actions = [json.loads(line)['action'] for line in record.read_text().splitlines()]
                        self.assertEqual(actions.count('configure-setup'), 1)
                        self.assertEqual(actions.count('apply-setup'), 0)
                        return
                    wait_for(lambda s: s['terminal'] and not s['busy'])
                    ipc('key', 'Return')
                    ipc('key', 'Alt+R')
                    finished = wait_for(lambda s: not s['terminal'] and not s['busy']
                        and not s['setup']['repair_items'])
                    self.assertEqual(finished['setup']['counts']['DRIFT'], 0)
                    self.assertTrue(any('Installed: 1.1.0-1; available: 1.1.0-1' in text
                                        for text in finished['text']))
                    self.assertFalse(any('not installed' in text for text in finished['text']))
                    actions = [json.loads(line)['action'] for line in record.read_text().splitlines()]
                    self.assertEqual(actions.count(mode), 1)
                    self.assertEqual(actions.count('update'), 0)
                    self.assertEqual(actions.count('check'), 0)
                    return
                ipc('focusControl', 'updates-check')
                ipc('key', 'Tab')
                self.assertEqual(state()['focused'], 'updates-refresh')
                ipc('key', 'Tab')
                self.assertEqual(state()['focused'], 'updates-apply')
                ipc('key', 'Tab')
                self.assertEqual(state()['focused'], 'updates-update')
                ipc('key', 'Shift+Tab')
                self.assertEqual(state()['focused'], 'updates-apply')
                ipc('key', 'Alt+C')
                if mode in ('check-failed', 'stopped'):
                    expected = 'Could not fetch' if mode == 'check-failed' else 'connection stopped'
                    failed = wait_for(lambda s: not s['busy'] and expected in s['message'])
                    self.assertIn(failed['message'], failed['text'])
                    self.assertFalse(failed['checked'])
                    self.assertFalse(failed['terminal'])
                    ipc('key', 'Alt+R')
                    wait_for(lambda s: s['available'] and not s['busy'])
                    actions = [json.loads(line)['action'] for line in record.read_text().splitlines()]
                    self.assertEqual(actions.count('check'), 1)
                    self.assertEqual(actions.count('update'), 0)
                    return
                wait_for(lambda s: bool(s['checked']) and not s['busy'])
                ipc('key', 'Alt+U')
                wait_for(lambda s: s['terminal'] and not s['busy'])
                ipc('key', 'Alt+U')
                ipc('key', 'Escape')
                self.assertEqual(state()['panel'], '')
                actions = [json.loads(line)['action'] for line in record.read_text().splitlines()]
                self.assertEqual(actions.count('check'), 1)
                self.assertEqual(actions.count('update'), 1)
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Binding loop', 'Unable to assign'):
                    self.assertNotIn(error, output, output)
