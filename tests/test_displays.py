"""Display review/apply fixtures. Never change the host compositor or hardware."""
import copy
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('displays', ROOT / 'quickshell/.config/quickshell/atelier/displays.py')
displays = importlib.util.module_from_spec(spec)
spec.loader.exec_module(displays)


def output(name='eDP-2', **extra):
    return dict(name=name, description='Fixture output', serial='fixture-' + name,
                disabled=False, width=2560, height=1600, scale=1, transform=0,
                refreshRate=165, x=0, y=0, dpmsStatus=True, mirrorOf='none',
                availableModes=['2560x1600@165.00Hz', '1920x1200@60.00Hz'],
                colorManagementPreset='hdr', currentFormat='XRGB2101010',
                sdrBrightness=1.2, sdrSaturation=1.2) | extra


class DisplaysTest(unittest.TestCase):
    def setUp(self):
        self.raw = [output(), output('DP-4', x=2560)]
        self.info = dict(lid='open', power=[dict(name='AC', online=True)])
        self.calls, self.fail, self.readback = [], False, True
        self.controller = displays.DisplayController(run=self.command, read_context=lambda: copy.deepcopy(self.info), sleep=lambda _: None)

    def command(self, argv, **kwargs):
        self.calls.append(argv)
        self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
        self.assertNotIn('shell', kwargs)
        if argv == ['hyprctl', '-j', 'monitors', 'all']:
            return subprocess.CompletedProcess(argv, 0, json.dumps(self.raw), '')
        if argv == ['hyprctl', 'eval', displays.CAPABILITY]:
            return subprocess.CompletedProcess(argv, 0, 'ok' if not self.fail else 'Lua error', '')
        if self.fail:
            return subprocess.CompletedProcess(argv, 0, 'Lua error', '')
        if self.readback:
            code = argv[-1]
            name = re.search(r'atelier_display_controls.apply\("([^"]+)"', code)[1]
            row = next(row for row in self.raw if row['name'] == name)
            fields = code.split('atelier_display_controls.apply(', 1)[1]
            if 'disabled = ' in fields:
                row['disabled'] = 'disabled = true' in fields
            elif 'scale = ' in fields:
                row['scale'] = float(re.search(r'scale = ([\d.]+)', fields)[1])
            elif 'position = ' in fields:
                row['x'], row['y'] = map(int, re.search(r'position = "(-?\d+)x(-?\d+)"', fields).groups())
            elif 'mode = ' in fields:
                row['width'], row['height'], row['refreshRate'] = displays.mode_parts(re.search(r'mode = "([^"]+)"', fields)[1])
        return subprocess.CompletedProcess(argv, 0, 'ok', '')

    def review(self, **request):
        return self.controller.handle(dict(action='review', output='eDP-2', **request))

    def apply(self, state):
        return self.controller.handle(dict(action='apply', reviewId=state['review']['id']))

    def writes(self):
        return [call for call in self.calls if call[:2] == ['hyprctl', 'eval'] and call[-1] != displays.CAPABILITY]

    def test_status_and_review_are_read_only_apply_is_explicit_and_verified(self):
        state = self.controller.handle(dict(action='status'))
        self.assertTrue(state['supported'])
        self.assertEqual(len(state['outputs']), 2)
        reviewed = self.review(operation='scale', value=1.25)
        self.assertEqual(self.writes(), [])
        state = self.apply(reviewed)
        self.assertIn('Confirmed', state['message'])
        self.assertEqual(self.raw[0]['scale'], 1.25)
        self.assertEqual(self.raw[0]['colorManagementPreset'], 'hdr')
        self.assertEqual(len(self.writes()), 1)
        self.assertIn('m.serial == "fixture-eDP-2"', self.writes()[0][-1])
        with self.assertRaisesRegex(displays.DisplayError, 'No matching'):
            self.apply(reviewed)
        self.assertEqual(len(self.writes()), 1)

    def test_cancel_wrong_token_and_reconnect_never_apply(self):
        state = self.review(operation='enabled', value=False)
        self.controller.handle(dict(action='cancel'))
        with self.assertRaises(displays.DisplayError):
            self.apply(state)
        self.review(operation='enabled', value=False)
        with self.assertRaises(displays.DisplayError):
            self.controller.handle(dict(action='apply', reviewId='foreign'))
        self.assertFalse(self.writes())

    def test_hotplug_lid_power_and_layout_changes_invalidate_review(self):
        mutations = [lambda: self.raw.pop(), lambda: self.raw[1].update(serial='new-device'),
                     lambda: self.raw[1].update(x=3000), lambda: self.info.update(lid='closed'),
                     lambda: self.info['power'][0].update(online=False)]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                self.setUp()
                state = self.review(operation='enabled', value=False)
                mutate()
                with self.assertRaisesRegex(displays.DisplayError, 'changed after review'):
                    self.apply(state)
                self.assertFalse(self.writes())
        self.setUp()
        self.review(operation='scale', value=1.25)
        self.raw.pop()
        self.assertIsNone(self.controller.status()['review'])

    def test_last_usable_display_closed_lid_mirrors_and_bad_controls_are_refused(self):
        self.raw = [output()]
        with self.assertRaisesRegex(displays.DisplayError, 'last usable'):
            self.review(operation='enabled', value=False)
        self.raw.append(output('DP-4', disabled=True))
        self.info['lid'] = 'closed'
        self.raw[0]['disabled'] = True
        with self.assertRaisesRegex(displays.DisplayError, 'Open the laptop lid'):
            self.review(operation='enabled', value=True)
        self.setUp()
        for request in (dict(operation='mode', value='9999x9999@60Hz'), dict(operation='mode', value='1920x1200@60Hz; os.execute("reboot")'),
                        dict(operation='scale', value=True), dict(operation='scale', value=1.3),
                        dict(operation='enabled', value='false'), dict(operation='power-off', value=True),
                        dict(operation='position', value='right', reference='missing')):
            with self.subTest(request=request), self.assertRaises(displays.DisplayError):
                self.review(**request)
        self.raw[1]['mirrorOf'] = 'eDP-2'
        with self.assertRaisesRegex(displays.DisplayError, 'Mirrored'):
            self.review(operation='scale', value=1.25)
        self.assertFalse(self.writes())

    def test_relative_positions_use_transformed_logical_dimensions(self):
        self.raw[1].update(width=3840, height=2160, scale=1.5, transform=1, x=100, y=200)
        state = self.review(operation='position', value='right', reference='DP-4')
        self.assertIn('1540, 200', state['review']['summary'])
        self.apply(state)
        self.assertEqual(self.raw[0]['x'], 1540)
        state = self.review(operation='mode', value='1920x1200@60.00Hz')
        self.apply(state)
        self.assertEqual((self.raw[0]['width'], self.raw[0]['height']), (1920, 1200))

    def test_unsupported_adapter_failed_apply_and_readback_never_report_success_or_retry(self):
        self.fail = True
        self.assertFalse(self.controller.status()['supported'])
        with self.assertRaises(displays.DisplayError):
            self.review(operation='scale', value=1.25)
        self.fail = False
        state = self.review(operation='scale', value=1.25)
        self.fail = True
        with self.assertRaises(displays.DisplayError):
            self.apply(state)
        self.fail = False
        state = self.review(operation='scale', value=1.25)
        self.readback = False
        with self.assertRaisesRegex(displays.DisplayError, 'readback'):
            self.apply(state)
        self.assertEqual(len(self.writes()), 2)
        self.assertIsNone(self.controller.review)

    def test_lid_and_charger_context_is_read_only_and_unknown_is_not_open(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'lid/LID0').mkdir(parents=True)
            (root / 'lid/LID0/state').write_text('state: closed')
            (root / 'power/AC').mkdir(parents=True)
            (root / 'power/AC/type').write_text('Mains')
            (root / 'power/AC/online').write_text('1')
            state = displays.context(root / 'lid', root / 'power')
            self.assertEqual(state['lid'], 'closed')
            self.assertTrue(state['power'][0]['online'])
            self.assertEqual(displays.context(root / 'missing', root / 'none')['lid'], 'unknown')

    def test_unexpected_color_readback_cannot_claim_preserved_hdr(self):
        original = self.controller.command
        def changed(args):
            result = original(args)
            if args[:2] == ['hyprctl', 'eval'] and args[-1] != displays.CAPABILITY:
                self.raw[0]['colorManagementPreset'] = 'srgb'
            return result
        self.controller.command = changed
        state = self.review(operation='scale', value=1.25)
        with self.assertRaisesRegex(displays.DisplayError, 'color/bit-depth'):
            self.apply(state)
        self.assertEqual(len(self.writes()), 1)

    @unittest.skipUnless(shutil.which('lua'), 'Lua interpreter required for the actual monitor adapter')
    def test_lua_adapter_retains_full_defaults_exact_rules_and_runtime_lid_changes(self):
        module = ROOT / 'hyprland-common/.config/hypr/display_controls.lua'
        script = r'''
local clock = 100
os.time = function() return clock end
local calls = {}
local monitor = { name = "DP-4", enabled = true, width = 3840, height = 2160, refresh_rate = 120,
                  x = 2560, y = 0, scale = 1, transform = 0 }
hl = { monitor = function(rule) table.insert(calls, rule) end,
       get_monitors = function(_) return {monitor} end }
local adapter = dofile(arg[1])
adapter.configure({ output = "", mode = "preferred", position = "auto", scale = 1, cm = "hdr",
    bitdepth = 10, sdrbrightness = 1.2, sdrsaturation = 1.2, icc = "/private/profile.icc" })
assert(not pcall(function() adapter.apply("DP-4", {scale = 1.5}) end))
clock = 111
adapter.apply("DP-4", {scale = 1.5})
local first = calls[#calls]
assert(first.cm == "hdr" and first.bitdepth == 10 and first.icc == "/private/profile.icc")
assert(first.mode == "3840x2160@120.00000" and first.position == "2560x0" and first.scale == 1.5)
adapter.apply("DP-4", {disabled = true})
local next = calls[#calls]
assert(next.disabled and next.cm == nil and next.scale == nil)
assert(not pcall(function() adapter.apply("DP-4", {cm = "srgb"}) end))
'''
        result = subprocess.run(['lua', '-', str(module)], input=script, text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
