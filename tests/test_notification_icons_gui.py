"""Paint fake notification icons without owning the notification service."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import struct
import tempfile
import time
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'quickshell/.config/quickshell/atelier'
QS = os.environ.get('ATELIER_QS_BINARY', shutil.which('qs') or 'qs')


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: fake notification icon rendering')
class NotificationIconsGuiTest(unittest.TestCase):
    def test_missing_notification_icon_never_paints_the_magenta_checkerboard(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale):
                self.exercise(scale)

    def exercise(self, scale):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryFile(mode='w+') as log:
            target = Path(directory) / 'atelier'
            shutil.copytree(CONFIG, target)
            shutil.copyfile(ROOT / 'tests/atelier-notification-icons.qml', target / 'test.qml')
            def chunk(kind, data):
                return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
            native = target / 'native notification.png'
            native.write_bytes(b'\x89PNG\r\n\x1a\n' +
                chunk(b'IHDR', struct.pack('>IIBBBBB', 4, 4, 8, 2, 0, 0, 0)) +
                chunk(b'IDAT', zlib.compress((b'\0' + b'\0\xcc\xff' * 4) * 4)) + chunk(b'IEND', b''))
            broken = target / 'broken.svg'
            broken.write_text('not an image')
            process = subprocess.Popen([QS, '-p', str(target / 'test.qml'), '--no-color'],
                stdout=log, stderr=subprocess.STDOUT,
                env=dict(os.environ, QS_ICON_THEME='atelier-no-such-theme', QT_SCALE_FACTOR=scale))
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
                def wait_for(predicate, method='status'):
                    deadline = time.monotonic() + 4
                    while time.monotonic() < deadline:
                        state = json.loads(ipc(method))
                        if predicate(state):
                            return state
                        time.sleep(.02)
                    self.fail('Notification image did not settle: ' + ipc(method))
                state = wait_for(lambda state: state['magenta'] > 0 or state['painted'] > 4)
                self.assertEqual(state['magenta'], 0, 'Broken notification icon placeholder is visible: ' + str(state))
                self.assertTrue(state['fallbackVisible'], state)
                self.assertGreater(state['painted'], 4, state)
                self.assertEqual(state['removals'], 0)
                for compact in ('false', 'true'):
                    ipc('compact', compact)
                    ipc('contentImage', '')
                    baseline = json.loads(ipc('contentStatus'))['height']
                    for missing in ('image://icon/atelier-missing-removable-drive',
                                    'image://icon/invalid%ZZ', str(broken),
                                    (target / 'missing content.png').as_uri()):
                        ipc('contentImage', missing)
                        content = wait_for(lambda s: s['magenta'] > 0 or
                                           (not s['imageVisible'] and s['height'] == baseline), 'contentStatus')
                        self.assertEqual(content['magenta'], 0, 'Missing content image paints the checkerboard: ' + str(content))
                        self.assertEqual(content['height'], baseline, 'Missing content image leaves an empty image slot')
                        self.assertEqual(content['title'], 'SanDisk Ultra USB 3.0 can be safely unplugged')
                        self.assertEqual(content['body'], 'The device can be removed.')
                        self.assertEqual(content['removals'], 0)
                    for valid in (str(native), native.as_uri()):
                        ipc('contentImage', valid)
                        content = wait_for(lambda s: s['imageVisible'] and s['cyan'] > 20, 'contentStatus')
                        self.assertEqual(content['magenta'], 0)
                        self.assertEqual(content['imageHeight'], 80 if compact == 'true' else 100)
                        self.assertGreater(content['height'], baseline)
                        ipc('contentImage', 'image://icon/atelier-missing-removable-drive')
                        content = wait_for(lambda s: not s['imageVisible'] and s['height'] == baseline, 'contentStatus')
                        self.assertEqual(content['magenta'], 0)
                for icon in (str(target / 'does-not-exist.svg'), str(broken), '', 'https://example.invalid/icon.png',
                             'image://icon/atelier-missing-header'):
                    ipc('icon', icon)
                    state = wait_for(lambda state: state['fallbackVisible'] and state['painted'] > 4)
                    self.assertFalse(state['nativeVisible'])
                    self.assertEqual(state['magenta'], 0)
                for icon in (str(native), native.as_uri()):
                    ipc('icon', icon)
                    state = wait_for(lambda state: state['nativeVisible'] and state['painted'] > 4)
                    self.assertFalse(state['fallbackVisible'])
                    self.assertEqual(state['magenta'], 0)
                self.assertEqual(state['removals'], 0)
            finally:
                process.terminate()
                process.wait(timeout=5)
                log.seek(0)
                output = log.read()
                for error in ('ERROR', 'ReferenceError', 'TypeError', 'Binding loop', 'Unable to assign'):
                    self.assertNotIn(error, output, output)
