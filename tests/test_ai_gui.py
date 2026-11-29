"""AI panel real-keyboard tests using fake services; no requests reach a model."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'quickshell/.config/quickshell/atelier'
QS = os.environ.get('ATELIER_QS_BINARY', shutil.which('qs') or 'qs')


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: temporary AI panel')
class AIGuiTest(unittest.TestCase):
    @contextmanager
    def service_fixture(self, mode, scale='1'):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-ai-service.qml', target / 'test.qml')
            shutil.copyfile(ROOT / 'tests/ai-fake-bridge.mjs', target / 'ai_bridge.mjs')
            record = Path(directory) / 'requests.jsonl'
            process = subprocess.Popen([QS, '-p', str(target / 'test.qml'), '--no-color'],
                stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ,
                    QT_SCALE_FACTOR=scale, ATELIER_FAKE_AI_MODE=mode, ATELIER_FAKE_AI_RECORD=str(record)))
            try:
                deadline = time.monotonic() + 8
                while time.monotonic() < deadline:
                    ready = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', 'status'],
                                           capture_output=True, text=True, timeout=3)
                    if ready.returncode == 0 or process.poll() is not None:
                        break
                    time.sleep(.03)
                self.assertIsNone(process.poll())
                def ipc(*args):
                    reply = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', *args],
                                           capture_output=True, text=True, timeout=3)
                    self.assertEqual(reply.returncode, 0, reply.stderr)
                    return reply.stdout
                def wait_for(predicate):
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        current = json.loads(ipc('status'))
                        if predicate(current):
                            return current
                        time.sleep(.02)
                    self.fail('AI did not reach expected state: ' + ipc('status'))
                def requests():
                    return [json.loads(line) for line in record.read_text().splitlines()] if record.exists() else []
                yield ipc, wait_for, requests
            finally:
                process.terminate(); process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Unable to assign', 'Binding loop'):
                    self.assertNotIn(error, output, output)

    def test_offline_then_recovered_catalog_never_submits_the_initial_question(self):
        with self.service_fixture('recover') as (ipc, wait_for, requests):
            ipc('prepare', 'Keep offline draft', 'true')
            wait_for(lambda s: s['initialized'] and not s['refreshing'] and not s['connected'])
            ipc('refresh')
            state = wait_for(lambda s: s['canAsk'] and not s['refreshing'])
            self.assertEqual(state['draft'], 'Keep offline draft')
            self.assertFalse(state['pending'])
            self.assertFalse(any(r['action'] == 'ask' for r in requests()))
            ipc('ask')
            wait_for(lambda s: bool(s['chat'].get('id')) and not s['busy'])
            self.assertEqual(sum(r['action'] == 'ask' for r in requests()), 1)

    def test_refresh_restarts_a_stopped_bridge_without_replaying_the_question(self):
        with self.service_fixture('disconnect') as (ipc, wait_for, requests):
            ipc('prepare', 'Do not resend', 'true')
            wait_for(lambda s: not s['started'] and 'AI bridge stopped' in s['message'])
            ipc('refresh')
            state = wait_for(lambda s: s['canAsk'] and not s['refreshing'])
            self.assertEqual(state['draft'], 'Do not resend')
            self.assertEqual(sum(r['action'] == 'ask' for r in requests()), 1)
            self.assertEqual(sum(r['action'] == 'init' for r in requests()), 2)

    def test_reconnect_restores_known_conversation_by_reading_not_resending(self):
        with self.service_fixture('disconnect-after-chat') as (ipc, wait_for, requests):
            ipc('prepare', 'Find the existing result', 'true')
            wait_for(lambda s: not s['started'] and 'AI bridge stopped' in s['message'])
            ipc('refresh')
            state = wait_for(lambda s: s['canAsk'] and not s['refreshing'] and not s['restoring'])
            self.assertEqual(state['chat']['id'], 'sesRecovered')
            self.assertEqual(state['chat']['messages'][-1]['text'], 'Recovered answer')
            self.assertEqual(state['draft'], 'Find the existing result')
            self.assertEqual(sum(r['action'] == 'ask' for r in requests()), 1)
            self.assertEqual(sum(r['action'] == 'load' for r in requests()), 1)

    def test_missing_models_block_send_with_a_visible_explanation(self):
        with self.service_fixture('no-models') as (ipc, wait_for, requests):
            ipc('prepare', 'Keep until a provider is connected', 'true')
            state = wait_for(lambda s: s['connected'] and not s['refreshing'] and bool(s['message']))
            self.assertFalse(state['canAsk'])
            self.assertEqual(state['draft'], 'Keep until a provider is connected')
            self.assertTrue(any('No models available' in text for text in state['visibleText']))
            self.assertFalse(any(r['action'] == 'ask' for r in requests()))

    def test_invalid_protocol_releases_busy_state_preserves_draft_and_does_not_replay(self):
        with self.service_fixture('invalid') as (ipc, wait_for, requests):
            ipc('prepare', 'Keep after malformed reply', 'true')
            state = wait_for(lambda s: not s['started'] and 'Invalid AI response' in s['message'])
            self.assertFalse(state['busy'])
            self.assertEqual(state['draft'], 'Keep after malformed reply')
            ipc('refresh')
            wait_for(lambda s: s['canAsk'] and not s['refreshing'])
            self.assertEqual(sum(r['action'] == 'ask' for r in requests()), 1)

    def test_work_error_preserves_instructions_and_refresh_is_read_only(self):
        with self.service_fixture('work-reject') as (ipc, wait_for, requests):
            ipc('prepare', '', 'false')
            wait_for(lambda s: s['canAsk'] and not s['refreshing'])
            ipc('work', 'Keep these instructions')
            state = wait_for(lambda s: not s['workBusy'] and 'unknown' in s['message'])
            self.assertEqual(state['workDraft'], 'Keep these instructions')
            self.assertEqual(state['issue']['code'], 'timeout')
            ipc('refresh')
            wait_for(lambda s: s['connected'] and not s['refreshing'])
            self.assertEqual(sum(r['action'] == 'prompt' for r in requests()), 1)

    def test_live_disconnect_is_distinct_from_service_disconnect_and_refresh_resyncs(self):
        with self.service_fixture('live-disconnect') as (ipc, wait_for, requests):
            ipc('prepare', '', 'false')
            state = wait_for(lambda s: s['connected'] and s['live'] == 'disconnected')
            self.assertTrue(any('Live updates paused' in text for text in state['visibleText']))
            ipc('refresh')
            wait_for(lambda s: s['connected'] and s['live'] == 'live' and not s['refreshing'])
            self.assertFalse(any(r['action'] in ('ask', 'prompt') for r in requests()))

    def test_new_conversation_preserves_an_unsent_draft_and_does_not_submit_it(self):
        with self.service_fixture('ok') as (ipc, wait_for, requests):
            ipc('prepare', 'First question', 'true')
            wait_for(lambda s: bool(s['chat'].get('id')) and not s['busy'])
            ipc('prepare', 'Draft for another conversation', 'false')
            ipc('newQuestion')
            state = wait_for(lambda s: not s['chat'].get('id'))
            self.assertEqual(state['draft'], 'Draft for another conversation')
            self.assertEqual(sum(r['action'] == 'ask' for r in requests()), 1)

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
                    self.assertEqual(state()['fieldColor'], state()['expectedField'])
                    ipc('focusControl', 'ai-model')
                    ipc('key', 'Alt+Down')
                    self.assertTrue(state()['popup'])
                    self.assertEqual(state()['popupColor'], state()['expectedPanel'])
                    ipc('key', 'Down')
                    ipc('key', 'Return')
                    self.assertFalse(state()['popup'])
                    self.assertEqual(state()['model']['id'], 'fixture')
                    self.assertEqual(state()['requests'], [], 'Model selection must never send a prompt')
                    ipc('draft', 'A multiline draft')
                    ipc('focusControl', 'ai-prompt')
                    self.assertEqual(state()['promptOutline'], 1, state())
                    self.assertTrue(state()['promptVisual'])
                    ipc('key', 'Return')
                    self.assertIn('\n', state()['draft'])
                    self.assertEqual(state()['requests'], [], 'Enter inserts a newline; only Ctrl+Enter sends')
                    ipc('focusControl', 'ai-settings')
                    ipc('mouseFocus', 'ai-prompt')
                    self.assertEqual(state()['promptOutline'], 1, 'Mouse focus must not add a keyboard outline')
                    self.assertFalse(state()['promptVisual'])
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
                    ipc('workResult', 'create', 'false')
                    self.assertTrue(state()['creating'], 'Creation errors must leave the form available to correct')
                    ipc('workResult', 'create', 'true')
                    self.assertFalse(state()['creating'])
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
