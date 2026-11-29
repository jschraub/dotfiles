"""AI panel real-keyboard tests using fake services; no requests reach a model."""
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


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: temporary AI panel')
class AIGuiTest(unittest.TestCase):
    def test_rejected_submission_is_visible_preserves_draft_and_is_not_replayed(self):
        self.check_failure('reject', 'InvalidRequestError', 1)

    def test_bridge_exit_is_visible_preserves_draft_and_is_not_replayed(self):
        self.check_failure('disconnect', 'AI bridge stopped', 1)

    def test_unavailable_service_does_not_submit_a_question(self):
        self.check_failure('offline', 'OpenCode unavailable', 0)

    def check_failure(self, mode, expected_message, expected_submissions):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-ai-service.qml', target / 'test.qml')
            shutil.copyfile(ROOT / 'tests/ai-fake-bridge.mjs', target / 'ai_bridge.mjs')
            record = Path(directory) / 'requests.jsonl'
            process = subprocess.Popen(
                [QS, '-p', str(target / 'test.qml'), '--no-color'], stdout=log,
                stderr=subprocess.STDOUT, env=dict(os.environ,
                    ATELIER_FAKE_AI_MODE=mode, ATELIER_FAKE_AI_RECORD=str(record)))
            try:
                def ipc(*args):
                    reply = subprocess.run(
                        [QS, 'ipc', '--pid', str(process.pid), 'call', 'test', *args],
                        capture_output=True, text=True, timeout=3)
                    self.assertEqual(reply.returncode, 0, reply.stderr)
                    return reply.stdout

                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    ready = subprocess.run(
                        [QS, 'ipc', '--pid', str(process.pid), 'call', 'test', 'status'],
                        capture_output=True, text=True, timeout=3)
                    if ready.returncode == 0 or process.poll() is not None:
                        break
                    time.sleep(.05)
                self.assertIsNone(process.poll())
                ipc('prepare', 'Keep this rejected question', 'true')
                state = {}
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    state = json.loads(ipc('status'))
                    if not state['busy'] and expected_message in state['message']:
                        break
                    time.sleep(.02)
                self.assertIn(expected_message, state['message'])
                self.assertIn(state['message'], state['visibleText'])
                self.assertEqual(state['draft'], 'Keep this rejected question')
                self.assertFalse(state['busy'])
                ipc('refresh')
                ipc('close')
                time.sleep(.25)
                requests = [json.loads(line) for line in record.read_text().splitlines()]
                self.assertEqual(len([r for r in requests if r['action'] == 'ask']), expected_submissions)
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Unable to assign', 'Binding loop'):
                    self.assertNotIn(error, output, output)

    @unittest.skipUnless(shutil.which('node'), 'Node required for optional AI bridge')
    def test_real_qml_service_defers_an_explicit_question_until_initialization_once(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-ai-service.qml', target / 'test.qml')
            shutil.copyfile(ROOT / 'tests/ai-fake-bridge.mjs', target / 'ai_bridge.mjs')
            process = subprocess.Popen([QS, '-p', str(target / 'test.qml'), '--no-color'],
                                       stdout=log, stderr=subprocess.STDOUT)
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
                    time.sleep(.05)
                self.assertIsNone(process.poll())
                state = lambda: json.loads(ipc('status'))
                self.assertFalse(state()['started'], 'Creating the UI must not start the bridge')
                ipc('prepare', 'Explicit fixture question', 'true')
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    current = state()
                    if current['chat'].get('id') and not current['busy']:
                        break
                    time.sleep(.02)
                self.assertEqual(state()['chat']['id'], 'sesFixture1')
                self.assertEqual(state()['chat']['messages'][0]['text'], 'Explicit fixture question')
                self.assertFalse(state()['busy'])
                self.assertEqual(state()['draft'], '')
                ipc('prepare', 'Draft only', 'false')
                self.assertEqual(state()['draft'], 'Draft only')
                self.assertEqual(state()['chat']['id'], 'sesFixture1', 'Preparing a draft must not send it')
                ipc('close')
                self.assertEqual(state()['chat']['id'], 'sesFixture1')
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Unable to assign', 'Binding loop', 'Required property'):
                    self.assertNotIn(error, output, output)

    def test_ask_work_selection_explicit_send_busy_and_keyboard_navigation(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale), tempfile.TemporaryDirectory() as directory, \
                    tempfile.TemporaryFile(mode='w+') as log:
                target = Path(directory) / 'atelier'
                shutil.copytree(CONFIG, target)
                shutil.copyfile(ROOT / 'tests/atelier-ai.qml', target / 'test.qml')
                process = subprocess.Popen([QS, '-p', str(target / 'test.qml'), '--no-color'],
                                           env=dict(os.environ, QT_SCALE_FACTOR=scale),
                                           stdout=log, stderr=subprocess.STDOUT)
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
                        time.sleep(.05)
                    self.assertIsNone(process.poll())
                    state = lambda: json.loads(ipc('status'))
                    self.assertEqual(state()['requests'], [])
                    ipc('draft', 'Only this question')
                    self.assertEqual(state()['requests'], [])
                    ipc('key', 'Ctrl+Return')
                    self.assertEqual(state()['requests'][-1]['prompt'], 'Only this question')
                    ipc('key', 'Alt+W')
                    self.assertEqual(state()['mode'], 'work')
                    self.assertEqual(state()['selected'], 'sesOne')
                    ipc('filter', 'other')
                    self.assertEqual(state()['selected'], 'sesTwo')
                    ipc('followup', 'Continue this session')
                    ipc('key', 'Ctrl+Return')
                    self.assertEqual(state()['requests'][-1], {'action': 'prompt', 'id': 'sesTwo', 'prompt': 'Continue this session'})
                    ipc('filter', 'no matching session')
                    self.assertEqual(state()['selected'], '')
                    before = len(state()['requests'])
                    ipc('key', 'Ctrl+Return')
                    self.assertEqual(len(state()['requests']), before)
                    ipc('newWork')
                    ipc('key', 'Escape')
                    self.assertFalse(state()['creating'])
                    self.assertEqual(state()['panel'], 'ai')
                    ipc('key', 'Alt+A')
                    ipc('settings')
                    ipc('filter', 'other')
                    ipc('followup', 'Do not send work from Settings')
                    before = len(state()['requests'])
                    ipc('key', 'Ctrl+Return')
                    self.assertEqual(len(state()['requests']), before)
                    self.assertTrue(state()['allowWeb'])
                    ipc('focusControl', 'ai-allow-web')
                    ipc('key', 'Return')
                    self.assertFalse(state()['settingsAllowWeb'])
                    self.assertTrue(state()['allowWeb'], 'An unsaved preference must not misrepresent active permissions')
                    ipc('focusControl', 'ai-save-defaults')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1]['action'], 'preferences')
                    self.assertFalse(state()['requests'][-1]['allowWeb'])
                    self.assertFalse(state()['allowWeb'])
                    ipc('key', 'Alt+A')
                    ipc('busy')
                    before = len(state()['requests'])
                    ipc('key', 'Ctrl+Return')
                    self.assertEqual(len(state()['requests']), before)
                    ipc('settings')
                    ipc('key', 'Alt+R')
                    self.assertEqual(state()['requests'][-1]['action'], 'refresh')
                    ipc('key', 'Escape')
                    self.assertEqual(state()['panel'], '', state())
                finally:
                    process.terminate()
                    process.wait(timeout=5)
                    log.seek(0)
                    output = log.read()
                    for error in ('ERROR', 'ReferenceError', 'TypeError', 'Unable to assign', 'Binding loop', 'Required property'):
                        self.assertNotIn(error, output, output)
