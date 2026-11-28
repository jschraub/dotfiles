"""Real Qt keyboard input in the real power menu, fake shell/no system actions."""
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


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: temporary keyboard power menu')
class PowerKeyboardTest(unittest.TestCase):
    def test_initial_focus_arrows_and_immediate_power_actions(self):
        for scale in ('1', '2'):
            with self.subTest(scale=scale):
                self.run_keyboard_test(scale)

    def run_keyboard_test(self, scale):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            config = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, config)
            shutil.copyfile(ROOT / 'tests/atelier-power-keys.qml', config / 'power-test.qml')
            process = subprocess.Popen([QS, '-p', str(config / 'power-test.qml'), '--no-color'],
                                       env=dict(os.environ, QT_SCALE_FACTOR=scale),
                                       stdout=log, stderr=subprocess.STDOUT)
            try:
                def ipc(*args):
                    result = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', *args],
                                            capture_output=True, text=True, timeout=5)
                    return result
                def state():
                    return json.loads(ipc('status').stdout)
                def key(name):
                    self.assertEqual(ipc('key', name).stdout.strip(), 'true')
                    time.sleep(.05)
                    return state()
                def reopen():
                    if state()['panel'] == 'power':
                        key('Escape')
                        if state()['panel'] == 'power':
                            key('Escape')
                    self.assertEqual(ipc('open').returncode, 0)
                    time.sleep(.1)
                    self.assertEqual(state()['focus'], 'power-lock')
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    response = ipc('status')
                    if process.poll() is not None or (response.returncode == 0 and json.loads(response.stdout)['width'] > 600):
                        break
                    time.sleep(.05)
                self.assertIsNone(process.poll())
                time.sleep(.15)
                self.assertEqual(state()['focus'], 'power-lock', state())
                self.assertEqual(state()['focusBorder'], 1, 'Keyboard focus stays visible')
                ipc('mouseFocus')
                self.assertEqual(state()['focusBorder'], 0, 'Mouse focus must not leave an amber outline')
                self.assertEqual(key('Tab')['focusBorder'], 1, 'Keyboard navigation restores its outline')
                key('Left')
                for direction, focus in [('Right', 'logout'), ('Down', 'shutdown'), ('Left', 'reboot'), ('Up', 'lock'), ('Tab', 'logout')]:
                    self.assertEqual(key(direction)['focus'], 'power-' + focus)
                selected = key('Return')
                self.assertEqual(selected['requests'], [{'action': 'power', 'choice': 'logout'}])
                self.assertEqual(selected['panel'], '')
                reopen()
                self.assertEqual(key('Escape')['panel'], '')
                self.assertEqual(state()['requests'], [])
                for shortcut, action in [('L', 'lock'), ('E', 'logout'), ('R', 'reboot'), ('S', 'shutdown')]:
                    reopen()
                    result = key(shortcut)
                    self.assertEqual(result['requests'], [{'action': 'power', 'choice': action}])
                    self.assertEqual(result['panel'], '')
                for activation in ('Space', 'Enter'):
                    reopen()
                    key('Down')
                    key('Right')
                    result = key(activation)
                    self.assertEqual(result['requests'], [{'action': 'power', 'choice': 'shutdown'}])
                    self.assertEqual(result['panel'], '')
                reopen()
                for _ in range(4):
                    key('Tab')
                self.assertEqual(state()['focus'], 'power-advanced', 'Advanced options must be reachable with Tab')
                self.assertTrue(key('Return')['advanced'])
                self.assertEqual(state()['focus'], 'power-firmware', 'Opening Advanced focuses the first available card')
                cards = state()['cards']
                back = state()['back']
                self.assertEqual(back['text'], '←')
                self.assertAlmostEqual(back['x'], cards[0]['x'], delta=1)
                self.assertLess(back['y'] + back['height'], cards[0]['y'])
                self.assertEqual(len(cards), 2)
                self.assertAlmostEqual(cards[0]['y'], cards[1]['y'], delta=1)
                self.assertAlmostEqual(cards[0]['width'], cards[1]['width'], delta=1)
                self.assertAlmostEqual(cards[1]['x'] - cards[0]['x'] - cards[0]['width'], 8, delta=1)
                self.assertEqual([c['shortcut'] for c in cards], ['B', 'M'])
                self.assertTrue(all(c['color'] == state()['green'] for c in cards))
                self.assertEqual(key('Right')['focus'], 'power-boot-menu')
                self.assertEqual(key('Left')['focus'], 'power-firmware')
                self.assertEqual(state()['requests'], [], 'Opening Advanced only queries capabilities')
                self.assertEqual(key('S')['requests'], [], 'Main power shortcuts are inactive in the submenu')
                self.assertTrue(key('Backspace')['advanced'], 'Backspace is no longer a navigation shortcut')
                self.assertFalse(key('Escape')['advanced'])
                self.assertEqual(state()['panel'], 'power', 'First Escape returns to the main power menu')
                self.assertEqual(state()['focus'], 'power-advanced')
                self.assertEqual(key('Escape')['panel'], '', 'Second Escape closes the menu')
                for shortcut, choice in [('B', 'firmware'), ('M', 'boot-menu')]:
                    reopen()
                    key('A')
                    result = key(shortcut)
                    self.assertEqual(result['requests'], [{'action': 'power', 'choice': choice}])
                    self.assertEqual(result['pending'], choice)
                    self.assertEqual(result['panel'], 'power', 'Wait for result so authorization failures remain visible')
                    self.assertFalse(result['firmwareEnabled'])
                    key(shortcut)
                    self.assertEqual(len(state()['requests']), 1)
                    ipc('result', 'false')
                    self.assertEqual(state()['panel'], 'power')
                    self.assertEqual(state()['pending'], '')
                    self.assertTrue(state()['firmwareEnabled'])
                    self.assertEqual(state()['message'], 'Authorization cancelled')
                key('Escape')
                reopen()
                key('A')
                key('M')
                ipc('result', 'true')
                self.assertEqual(state()['panel'], '', 'Successful requests close the panel')
                ipc('delaySupport', 'true')
                reopen()
                key('A')
                self.assertEqual(state()['focus'], 'power-back', 'Keep safe focus while capabilities load')
                ipc('resolveSupport')
                time.sleep(.1)
                self.assertEqual(state()['focus'], 'power-firmware', 'Focus the first card after the asynchronous reply')
                ipc('support', 'false')
                reopen()
                key('A')
                self.assertFalse(state()['firmwareEnabled'])
                self.assertFalse(state()['bootMenuEnabled'])
                self.assertEqual(key('B')['requests'], [])
                self.assertEqual(key('M')['requests'], [])
                self.assertEqual(key('Down')['focus'], 'power-back')
            finally:
                process.terminate()
                process.wait(timeout=10)
                log.seek(0)
                output = log.read()
                for issue in ['ERROR', 'ReferenceError', 'TypeError', 'Unable to assign', 'Binding loop']:
                    self.assertNotIn(issue, output, output)
