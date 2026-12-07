"""Load real machine Lua configs through old/new stow links, never Hyprland."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMON = ROOT / 'hyprland-common/.config/hypr'

HARNESS = r'''
local monitors, environment, bindings = {}, {}, 0
local function noop() end
local dispatcher
dispatcher = setmetatable({}, {
    __index = function() return dispatcher end,
    __call = function() return dispatcher end,
})
hl = {
    monitor = function(rule) table.insert(monitors, rule) end,
    env = function(key, value) environment[key] = value end,
    on = noop, config = noop, curve = noop, animation = noop, gesture = noop,
    bind = function() bindings = bindings + 1 end,
    window_rule = noop, dsp = dispatcher,
    exec_cmd = function() error("Config parsing must not execute session commands") end,
}
-- Use only the fixture search path, not any modules from the host.
package.path = os.getenv("HOME") .. "/.config/hypr/?.lua"
package.cpath = ""
dofile(CONFIG)
assert(bindings > 30, "The rest of the shared config must still load")
assert(type(atelier_display_controls.configure) == "function")
assert(#monitors == (LAPTOP and 5 or 1), "All original monitor rules must load")
for _, rule in ipairs(monitors) do
    assert(rule.cm == "hdr" and rule.bitdepth == 10)
    assert(rule.sdrbrightness == 1.2 and rule.sdrsaturation == 1.2)
end
if LAPTOP then
    assert(monitors[2].output == "eDP-2" and monitors[2].mode == "2560x1600@165")
    assert(monitors[2].position == "0x0")
    assert(environment.AQ_DRM_DEVICES == "/dev/dri/card2:/dev/dri/card1")
    assert(environment.LIBVA_DRIVER_NAME == "nvidia")
end
assert((atelier_display_controls.version == 1) == ADAPTER)
assert((type(atelier_display_controls.apply) == "function") == ADAPTER)
'''


ADAPTER_FIXTURE = '''local M = { version = 1 }
function M.configure(rule) hl.monitor(rule) end
function M.apply() end
_G.atelier_display_controls = M
return M
'''


@unittest.skipUnless(shutil.which('lua'), 'Lua interpreter required for deployed module-loading fixtures')
class DisplayConfigLoadingTest(unittest.TestCase):
    def load(self, machine, adapter='missing'):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / '.config/hypr'
            config.mkdir(parents=True)
            for name in ('common.lua', 'colors.lua'):
                (config / name).symlink_to(COMMON / name)
            if adapter == 'installed':
                (config / 'display_controls.lua').write_text(ADAPTER_FIXTURE)
            elif adapter == 'atelier':
                atelier_hypr = home / '.local/share/atelier/hypr'
                atelier_hypr.mkdir(parents=True)
                (atelier_hypr / 'display_controls.lua').write_text(ADAPTER_FIXTURE)
            elif adapter == 'broken':
                (config / 'display_controls.lua').write_text('error("BROKEN_DISPLAY_ADAPTER")\n')
            elif adapter == 'broken-link':
                (config / 'display_controls.lua').symlink_to(home / 'missing-module.lua')
            source = ROOT / f'hyprland-{machine}/.config/hypr/hyprland.lua'
            script = ('CONFIG = ' + json.dumps(str(source)) + '\n'
                      + 'LAPTOP = ' + str(machine == 'mini-mecha').lower() + '\n'
                      + 'ADAPTER = ' + str(adapter in ('installed', 'atelier')).lower() + '\n' + HARNESS)
            return subprocess.run(['lua', '-'], input=script, text=True, capture_output=True,
                                  env=dict(os.environ, HOME=str(home)), timeout=5)

    def test_new_config_with_old_deployed_links_keeps_both_machines_usable_read_only(self):
        for machine in ('mini-mecha', 'oki-mecha'):
            for adapter in ('missing', 'broken-link'):
                with self.subTest(machine=machine, adapter=adapter):
                    result = self.load(machine, adapter)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_restowed_adapter_enables_controls_without_changing_machine_defaults(self):
        for machine in ('mini-mecha', 'oki-mecha'):
            for adapter in ('installed', 'atelier'):
                with self.subTest(machine=machine, adapter=adapter):
                    result = self.load(machine, adapter)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_real_adapter_errors_are_not_hidden_as_missing_optional_capabilities(self):
        result = self.load('mini-mecha', 'broken')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('BROKEN_DISPLAY_ADAPTER', result.stderr)
