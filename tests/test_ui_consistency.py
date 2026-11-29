"""Shared presentation contracts and rendered keyboard-only controls."""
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


class UiConsistencyContractTest(unittest.TestCase):
    def test_shared_empty_states_and_popup_aware_panel_navigation(self):
        for name in ('Launcher', 'NetworkPanel', 'BluetoothPanel', 'MediaPanel',
                     'TrayPanel', 'NotificationCenter', 'ClipboardPanel', 'DevicePicker', 'SharingPanel'):
            with self.subTest(panel=name):
                self.assertIn('EmptyState {', (CONFIG / (name + '.qml')).read_text())
        menu = (CONFIG / 'MenuWindow.qml').read_text()
        self.assertEqual(menu.count('!Focus.popupOpen(contents.item)'), 3)
        self.assertNotIn('root.activeFocus ? Theme.accent', (CONFIG / 'SearchField.qml').read_text())
        self.assertIn('keyboardOnlyFocus: false', (CONFIG / 'AccessCard.qml').read_text())


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: shared controls and dropdown keyboard tests')
class UiConsistencyGuiTest(unittest.TestCase):
    def test_mouse_keyboard_focus_dropdown_selection_escape_and_tab_at_all_scales(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale):
                self.exercise(scale)

    def exercise(self, scale):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-ui-consistency.qml', target / 'test.qml')
            process = subprocess.Popen([QS, '-p', str(target / 'test.qml'), '--no-color'],
                stdout=log, stderr=subprocess.STDOUT, env=dict(os.environ, QT_SCALE_FACTOR=scale))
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
                state = lambda: json.loads(ipc('status'))
                def wait_for(predicate):
                    deadline = time.monotonic() + 4
                    while time.monotonic() < deadline:
                        current = state()
                        if predicate(current):
                            return current
                        time.sleep(.02)
                    self.fail('Shared controls did not settle: ' + json.dumps(state()))
                for name in ('search', 'select', 'editor', 'action'):
                    ipc('focusControl', name, 'true')
                    control = next(row for row in state()['controls'] if row['name'] == name)
                    self.assertTrue(control['focus'])
                    self.assertEqual(control['color'], state()['accent'], control)
                    self.assertEqual(control['border'], 1)
                    # forceActiveFocus does not replace the reason on an
                    # already-focused item. Exercise a real focus transition.
                    ipc('focusControl', 'search' if name == 'action' else 'action', 'true')
                    ipc('focusControl', name, 'false')
                    control = next(row for row in state()['controls'] if row['name'] == name)
                    self.assertEqual(control['border'], 0 if name == 'action' else 1)
                    if name != 'action':
                        self.assertEqual(control['color'], state()['line'], control)
                self.assertIn('Nothing connects automatically', state()['emptyName'])
                self.assertEqual(state()['activations'], 0)
                ipc('focusControl', 'select', 'true')
                ipc('key', 'Alt+Down')
                wait_for(lambda s: s['popup'])
                ipc('key', 'Down')
                self.assertEqual(state()['selections'], 0, 'Highlight must not select or execute')
                ipc('key', 'Escape')
                wait_for(lambda s: not s['popup'])
                self.assertFalse(state()['closed'])
                self.assertEqual(state()['index'], 0)
                ipc('key', 'Alt+Down')
                ipc('key', 'Down')
                ipc('key', 'Return')
                wait_for(lambda s: not s['popup'] and s['index'] == 1)
                self.assertEqual(state()['selections'], 1)
                self.assertEqual(state()['activations'], 0)
                ipc('key', 'Alt+Down')
                wait_for(lambda s: s['popup'])
                ipc('key', 'Tab')
                wait_for(lambda s: not s['popup'] and s['focused'] == 'select')
                self.assertEqual(state()['selections'], 1)
                ipc('key', 'Tab')
                self.assertEqual(state()['focused'], 'editor')
                ipc('key', 'Shift+Tab')
                self.assertEqual(state()['focused'], 'select')
                ipc('key', 'Escape')
                self.assertTrue(state()['closed'])
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Binding loop', 'Unable to assign'):
                    self.assertNotIn(error, output, output)
