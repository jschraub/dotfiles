"""Opt-in real keyboard tests with fake app/panel/search actions at both scales."""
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


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: temporary command center UI')
class LauncherGuiTest(unittest.TestCase):
    def test_keyboard_actions_panels_explicit_modes_and_no_implicit_web_search(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale), tempfile.TemporaryDirectory() as directory, \
                    tempfile.TemporaryFile(mode='w+') as log:
                target = Path(directory) / 'atelier'
                shutil.copytree(CONFIG, target)
                shutil.copyfile(ROOT / 'tests/atelier-launcher.qml', target / 'test.qml')
                process = subprocess.Popen([QS, '-p', str(target / 'test.qml'), '--no-color'],
                                           env=dict(os.environ, QT_SCALE_FACTOR=scale, XDG_CONFIG_HOME=str(Path(directory) / 'config')),
                                           stdout=log, stderr=subprocess.STDOUT)
                try:
                    def ipc(*args):
                        reply = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', *args],
                                               capture_output=True, text=True, timeout=3)
                        self.assertEqual(reply.returncode, 0, reply.stderr)
                        return reply.stdout
                    deadline = time.monotonic() + 8
                    while time.monotonic() < deadline:
                        ready = subprocess.run([QS, 'ipc', '--pid', str(process.pid), 'call', 'test', 'status'],
                                               capture_output=True, text=True, timeout=3)
                        if ready.returncode == 0 or process.poll() is not None:
                            break
                        time.sleep(.05)
                    self.assertIsNone(process.poll())
                    state = lambda: json.loads(ipc('status'))
                    def wait_pins(predicate):
                        deadline = time.monotonic() + 5
                        while time.monotonic() < deadline:
                            current = state()
                            if predicate(current):
                                return current
                            time.sleep(.02)
                        self.fail('Pin state did not settle: ' + json.dumps(state()))
                    ipc('preparePins')
                    wait_pins(lambda s: s['pinsReady'] and not s['pinsBusy'])
                    ipc('query', 'thunar')
                    ipc('key', 'Alt+S')
                    wait_pins(lambda s: len(s['pins']) == 1 and not s['pinsBusy'])
                    self.assertEqual(state()['requests'], [], 'Pinning must never launch')
                    ipc('query', '')
                    self.assertEqual(state()['rows'][0]['id'], 'thunar.desktop')
                    self.assertTrue(state()['rows'][0]['pinned'])
                    saved = Path(directory) / 'config/atelier/command-pins.json'
                    self.assertEqual(json.loads(saved.read_text())['pins'], [{'kind': 'app', 'id': 'thunar.desktop'}])
                    ipc('disconnectPins')
                    wait_pins(lambda s: not s['pinsReady'])
                    ipc('key', 'Alt+S')  # disconnected pin clicks must not be queued
                    ipc('preparePins')
                    wait_pins(lambda s: s['pinsReady'] and not s['pinsBusy'])
                    self.assertEqual(len(state()['pins']), 1)
                    ipc('key', 'Alt+S')
                    wait_pins(lambda s: not s['pins'] and not s['pinsBusy'])
                    ipc('rankingDevice', 'true')
                    for query, identifier in (('Code', 'code.desktop'), ('ghossty', 'ghostty.desktop'),
                                              ('thnuar', 'thunar.desktop'), ('vsc', 'vscode.desktop')):
                        ipc('query', query)
                        self.assertEqual(state()['rows'][0]['id'], identifier)
                        ipc('key', 'Down')
                        ipc('key', 'Up')
                        self.assertEqual(state()['requests'], [], 'Ranking and selection must never execute')
                    for query in ('rebot', 'shutdwon'):
                        ipc('query', query)
                        self.assertFalse(any(row['id'] in ('shutdown', 'reboot') for row in state()['rows']))
                    ipc('rankingDevice', 'false')
                    ipc('query', 'wifi')
                    self.assertEqual(state()['rows'][0]['id'], 'wifi-off')
                    self.assertEqual(state()['requests'], [])
                    ipc('key', 'Alt+P')
                    self.assertEqual(state()['panel'], 'network')
                    self.assertEqual(state()['requests'], [])
                    ipc('query', 'Bluetooth')
                    ipc('key', 'Alt+P')
                    self.assertEqual(state()['panel'], 'bluetooth')
                    self.assertEqual(state()['requests'], [])
                    ipc('query', 'not a real app or command')
                    ipc('key', 'Return')
                    self.assertEqual(state()['rows'], [])
                    self.assertEqual(state()['requests'], [])
                    ipc('query', 'zen')
                    ipc('key', 'Alt+Right')
                    self.assertEqual(state()['parent'], 'zen.desktop')
                    self.assertTrue(state()['focused'])
                    ipc('key', 'Down')
                    self.assertEqual(state()['index'], 1)
                    ipc('key', 'Down')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1], {
                        'action': 'launch-action', 'id': 'zen.desktop', 'desktopAction': 'new-private-window'})
                    ipc('key', 'Escape')
                    self.assertEqual(state()['parent'], '')
                    self.assertEqual(state()['query'], 'zen')
                    ipc('query', 'zen private')
                    self.assertEqual(len(state()['rows']), 1)
                    self.assertEqual(state()['rows'][0]['action'], 'new-private-window')
                    ipc('clear')
                    ipc('key', 'Alt+W')
                    self.assertEqual(state()['mode'], 'web')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'], [])
                    ipc('query', '? fish & chips')
                    self.assertEqual(state()['requests'], [], 'Typing alone must never send a query')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'], [{'action': 'web-search', 'query': 'fish & chips'}])
                    ipc('provider', 'false')
                    ipc('clear')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'], [])
                    ipc('key', 'Alt+C')
                    self.assertEqual(state()['mode'], 'calc')
                    ipc('query', '= 6 * 7')
                    # Wait only for the local debounce, never a real calculation/service.
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline and not state()['requests']:
                        time.sleep(.02)
                    self.assertEqual(state()['requests'][0]['action'], 'calculate')
                    ipc('result', '42')
                    self.assertEqual(state()['rows'][0]['name'], '42')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1], {'action': 'copy-calculation', 'expression': '6 * 7'})
                    ipc('key', 'Ctrl+L')
                    self.assertTrue(state()['focused'])
                    ipc('query', 'thunar')
                    self.assertEqual(state()['rows'][0]['id'], 'thunar.desktop')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1], {'action': 'launch', 'id': 'thunar.desktop'})
                    ipc('key', 'Escape')
                    self.assertEqual(state()['panel'], '')
                    # Controls are the primary typed path, panels remain secondary.
                    ipc('query', 'volume 40%')
                    self.assertEqual(state()['rows'][0]['id'], 'volume-set')
                    ipc('clear')
                    ipc('key', 'Return')
                    request = state()['requests'][0]
                    self.assertEqual((request['action'], request['id'], request['value']),
                                     ('command-control', 'volume-set', 40))
                    self.assertTrue(state()['busy'])
                    ipc('key', 'Return')
                    self.assertEqual(len(state()['requests']), 1, 'Pending actions must not be repeated')
                    ipc('reply', 'false')
                    self.assertFalse(state()['busy'])
                    self.assertEqual(state()['message'], 'Test failure')
                    self.assertEqual(state()['panel'], 'launcher')
                    ipc('reply', 'true')  # An unrelated/late result must not close the launcher.
                    self.assertEqual(state()['panel'], 'launcher')
                    ipc('query', 'volume down')
                    ipc('key', 'Return')
                    ipc('query', 'thunar')
                    ipc('reply', 'true')
                    self.assertEqual(state()['panel'], 'launcher', 'Completion must not close a newer query')
                    ipc('clear')
                    ipc('query', 'volume 101%')
                    self.assertTrue(state()['rows'][0]['disabled'])
                    ipc('clear')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'], [])
                    for query, identifier in (('shutdown', 'shutdown'), ('reboot', 'reboot'),
                                              ('sleep', 'suspend'), ('mute', 'mute'),
                                              ('mic mute', 'mic-mute'), ('wifi on', 'wifi-on')):
                        ipc('query', query)
                        self.assertEqual(state()['rows'][0]['id'], identifier)
                        self.assertEqual(state()['requests'], [], 'Typing must never execute a control')
                        ipc('key', 'Return')
                        self.assertEqual(state()['requests'][-1]['id'], identifier)
                        ipc('reply', 'true')
                        self.assertEqual(state()['panel'], '')
                        ipc('clear')
                    ipc('query', 'shutdown panel')
                    self.assertEqual(state()['rows'][0]['kind'], 'panel')
                    ipc('key', 'Return')
                    self.assertEqual(state()['panel'], 'power')
                    self.assertEqual(state()['requests'], [])
                    ipc('query', 'bluetooth')
                    ipc('key', 'Return')
                    self.assertFalse(state()['bluetooth'])
                    self.assertEqual(state()['panel'], '')
                    ipc('query', 'quiet')
                    ipc('key', 'Return')
                    self.assertTrue(state()['quiet'])
                    self.assertEqual(state()['requests'], [])
                    ipc('sources')
                    ipc('query', 'Office')
                    self.assertEqual(state()['rows'][0]['id'], 'connection-up')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1]['uuid'], 'office-uuid')
                    ipc('reply', 'true')
                    ipc('clear')
                    ipc('query', 'Desk speakers')
                    ipc('key', 'Return')
                    self.assertEqual(state()['device'], 'Speakers')
                    ipc('query', 'pause')
                    ipc('key', 'Return')
                    self.assertFalse(state()['playing'])
                    ipc('query', 'next')
                    ipc('key', 'Return')
                    self.assertEqual(state()['next'], 1)
                    self.assertEqual(state()['requests'], [], 'Native controls must not spawn alternate tools')
                    ipc('query', 'Desk speakers')
                    ipc('removedOutput')
                    self.assertIn('no longer available', state()['message'])
                    self.assertEqual(state()['panel'], 'launcher')
                    ipc('query', '')
                    self.assertFalse(any(r['kind'] == 'control' for r in state()['rows']),
                                     'Never select destructive actions on an empty query')
                    ipc('unavailable')
                    ipc('query', 'volume')
                    self.assertTrue(state()['rows'][0]['disabled'])
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'], [])
                    ipc('key', 'Alt+P')
                    self.assertEqual(state()['panel'], 'audio', 'Unavailable actions still offer the panel')
                    ipc('offline')
                    ipc('query', 'shutdown')
                    self.assertTrue(state()['rows'][0]['disabled'])
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'], [], 'Never queue destructive actions while offline')
                    # Explicit file and AI modes never fall through to web search.
                    ipc('query', '@ invoice')
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline and not state()['rows']:
                        time.sleep(.02)
                    self.assertEqual(state()['mode'], 'files')
                    self.assertEqual(state()['rows'][0]['kind'], 'file')
                    self.assertFalse(state()['fileHidden'])
                    self.assertEqual(state()['requests'], [])
                    ipc('key', 'Alt+H')
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline and not state()['fileHidden']:
                        time.sleep(.02)
                    self.assertTrue(state()['query'].startswith('@.'))
                    self.assertTrue(state()['fileHidden'])
                    ipc('key', 'Alt+Right')
                    self.assertEqual(state()['fileParent'], 'invoice.pdf')
                    ipc('key', 'Down')
                    ipc('key', 'Down')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1]['choice'], 'zed')
                    ipc('key', 'Escape')
                    self.assertEqual(state()['fileParent'], '')
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline and not state()['rows']:
                        time.sleep(.02)
                    ipc('key', 'Alt+P')
                    self.assertEqual(state()['requests'][-1]['choice'], 'reveal')
                    ipc('key', 'Escape')
                    self.assertFalse(state()['fileHidden'])
                    ipc('clear')
                    ipc('query', '! explain Wayland')
                    self.assertEqual(state()['mode'], 'ai')
                    self.assertEqual(state()['requests'], [])
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1], {'action': 'ai', 'mode': 'ask',
                        'draft': 'explain Wayland', 'query': '', 'submit': True})
                    ipc('query', '!work dotfiles')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'][-1]['mode'], 'work')
                    self.assertEqual(state()['requests'][-1]['query'], 'dotfiles')
                    self.assertFalse(state()['requests'][-1]['submit'])
                    # Missing pins remain removable, never launchable.
                    ipc('clear')
                    ipc('query', 'thunar')
                    ipc('key', 'Alt+S')
                    wait_pins(lambda s: len(s['pins']) == 1 and not s['pinsBusy'])
                    ipc('removeThunar')
                    ipc('query', '')
                    self.assertTrue(state()['rows'][0]['disabled'])
                    self.assertEqual(state()['rows'][0]['id'], 'thunar.desktop')
                    ipc('key', 'Return')
                    self.assertEqual(state()['requests'], [])
                    ipc('key', 'Alt+S')
                    wait_pins(lambda s: not s['pins'] and not s['pinsBusy'])
                finally:
                    process.terminate()
                    process.wait(timeout=5)
                    log.seek(0)
                    output = log.read()
                    for error in ('ERROR', 'ReferenceError', 'TypeError', 'Unable to assign', 'Binding loop', 'Required property'):
                        self.assertNotIn(error, output, output)
