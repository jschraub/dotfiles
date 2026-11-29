#!/usr/bin/env python3
"""Read Hyprland outputs and apply one explicitly reviewed runtime change."""
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

MODE = re.compile(r'([1-9]\d{1,4})x([1-9]\d{1,4})@(\d{1,3}(?:\.\d{1,5})?)(?:Hz)?')
SCALES = (1, 1.25, 1.5, 1.75, 2, 2.5, 3)
CAPABILITY = 'assert(type(atelier_display_controls) == "table" and atelier_display_controls.version == 1, "Restow hyprland-common, then reload the managed Hyprland config to enable display controls.")'


class DisplayError(ValueError):
    pass


def token(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def finite(value, minimum, maximum):
    return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum


def mode_parts(value):
    match = MODE.fullmatch(value) if isinstance(value, str) else None
    if not match or not 1 <= float(match[3]) <= 999:
        raise DisplayError('Choose a currently advertised display mode.')
    return int(match[1]), int(match[2]), float(match[3])


def context(lid_root=Path('/proc/acpi/button/lid'), power_root=Path('/sys/class/power_supply')):
    lids, power = [], []
    for path in sorted(lid_root.glob('*/state')):
        try:
            value = path.read_text().strip().split()[-1].lower()
            lids.append(value if value in ('open', 'closed') else 'unknown')
        except (OSError, IndexError):
            lids.append('unknown')
    for path in sorted(power_root.glob('*')):
        try:
            if (path / 'type').read_text().strip() in ('Mains', 'USB', 'USB_C', 'USB_PD'):
                value = (path / 'online').read_text().strip()
                power.append(dict(name=path.name, online={'0': False, '1': True}.get(value)))
        except OSError:
            pass
    return dict(lid='closed' if 'closed' in lids else 'open' if lids and all(v == 'open' for v in lids) else 'unknown',
                power=power)


def normalize(raw):
    if not isinstance(raw, list) or len(raw) > 32:
        raise DisplayError('Unsupported compositor display response. Nothing was changed.')
    rows = []
    for source in raw:
        if not isinstance(source, dict):
            raise DisplayError('Invalid compositor output.')
        name = source.get('name')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', name):
            raise DisplayError('Unsupported output name. Manage this output in Hyprland.')
        if any(row['name'] == name for row in rows) or type(source.get('disabled')) is not bool:
            raise DisplayError('Incomplete compositor display state.')
        enabled = not source['disabled']
        for key, minimum, maximum in (('width', 0, 32768), ('height', 0, 32768),
                                       ('refreshRate', 0, 999), ('scale', 0.25, 8),
                                       ('x', -100000, 100000), ('y', -100000, 100000),
                                       ('transform', 0, 7)):
            if not finite(source.get(key), minimum, maximum):
                raise DisplayError('Incomplete compositor display geometry.')
        modes = source.get('availableModes')
        if not isinstance(modes, list):
            raise DisplayError('Display modes are unavailable.')
        modes = list(dict.fromkeys(mode for mode in modes if isinstance(mode, str) and MODE.fullmatch(mode)))
        width, height = source['width'], source['height']
        # Hyprland width/height are physical pixels. Transform swaps logical axes.
        if source['transform'] % 2:
            width, height = height, width
        rows.append(dict(
            name=name, description=str(source.get('description', name)),
            serial=str(source.get('serial', '')), internal=name.startswith(('eDP', 'LVDS', 'DSI')),
            enabled=enabled, width=source['width'], height=source['height'], refresh=source['refreshRate'],
            scale=source['scale'], transform=source['transform'], x=source['x'], y=source['y'],
            logical_width=round(width / source['scale']), logical_height=round(height / source['scale']),
            dpms=source.get('dpmsStatus') is True, mirror=source.get('mirrorOf', 'none'),
            modes=modes, color=source.get('colorManagementPreset', 'unknown'),
            format=source.get('currentFormat', 'unknown'),
            sdr_brightness=source.get('sdrBrightness'), sdr_saturation=source.get('sdrSaturation')))
    return sorted(rows, key=lambda row: row['name'])


class DisplayController:
    def __init__(self, run=subprocess.run, read_context=context, sleep=time.sleep):
        self.run, self.read_context, self.sleep = run, read_context, sleep
        self.review = None

    def command(self, args):
        result = self.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=5)
        if result.returncode:
            raise DisplayError('Compositor request failed. Refresh to inspect actual displays; nothing was retried.')
        return result.stdout.strip()

    def scan(self):
        outputs = normalize(json.loads(self.command(['hyprctl', '-j', 'monitors', 'all'])))
        info = self.read_context()
        return dict(outputs=outputs, **info)

    def status(self, message=''):
        state = self.scan()
        try:
            supported = self.command(['hyprctl', 'eval', CAPABILITY]) == 'ok'
        except (DisplayError, OSError, subprocess.SubprocessError):
            supported = False
        if self.review and self.review['baseline'] != token(state):
            self.review = None
            message = 'Displays or lid state changed. The review was cancelled; review again.'
        return dict(**state, supported=supported, review=self.public_review(), message=message,
                    reason='' if supported else 'Read-only: restow hyprland-common from the checkout, then reload the managed Hyprland config to enable reviewed controls.')

    def public_review(self):
        return {key: self.review[key] for key in ('id', 'summary')} if self.review else None

    def plan(self, request, state):
        row = next((row for row in state['outputs'] if row['name'] == request.get('output')), None)
        if not row:
            raise DisplayError('Output disconnected. Refresh and choose a connected output.')
        if any(r['mirror'] not in ('none', '', None) for r in state['outputs']):
            raise DisplayError('Mirrored layouts are read-only. Manage mirroring in the existing Hyprland configuration.')
        operation, value = request.get('operation'), request.get('value')
        patch = {}
        if operation == 'enabled':
            if type(value) is not bool or value == row['enabled']:
                raise DisplayError('Choose a different output state.')
            if value and row['internal'] and state['lid'] != 'open':
                raise DisplayError('Open the laptop lid before enabling the internal panel.')
            if not value and not any(r['name'] != row['name'] and r['enabled'] and r['dpms']
                                     and not (r['internal'] and state['lid'] != 'open') for r in state['outputs']):
                raise DisplayError('Cannot disable the last usable display. Enable another display first.')
            patch = dict(disabled=not value)
            summary = ('Enable ' if value else 'Disable ') + row['name']
        else:
            if not row['enabled'] or not row['dpms']:
                raise DisplayError('Enable and wake this display before changing its geometry.')
            if row['internal'] and state['lid'] != 'open':
                raise DisplayError('Open the laptop lid before changing the internal panel.')
            if operation == 'mode':
                if value not in row['modes']:
                    raise DisplayError('That mode is no longer advertised. Refresh and choose again.')
                width, height, refresh = mode_parts(value)
                if (abs(width / row['scale'] - round(width / row['scale'])) > 0.01
                        or abs(height / row['scale'] - round(height / row['scale'])) > 0.01):
                    raise DisplayError('That mode is incompatible with the current scale. Choose a compatible scale first.')
                patch = dict(mode=value.removesuffix('Hz'))
                summary = f'{row["name"]}: {value}'
            elif operation == 'scale':
                if type(value) not in (int, float) or value not in SCALES:
                    raise DisplayError('Choose an available scale preset.')
                if any(abs(size / value - round(size / value)) > 0.01 for size in (row['width'], row['height'])):
                    raise DisplayError('This scale does not divide the output dimensions. Choose another preset.')
                patch = dict(scale=value)
                summary = f'{row["name"]}: scale {value:g}×'
            elif operation == 'position':
                reference = next((r for r in state['outputs'] if r['name'] == request.get('reference')
                                  and r['name'] != row['name'] and r['enabled'] and r['dpms']), None)
                if not reference or value not in ('right', 'left', 'above', 'below'):
                    raise DisplayError('Choose another active output and a relative position.')
                x, y = reference['x'], reference['y']
                if value == 'right':
                    x += reference['logical_width']
                elif value == 'left':
                    x -= row['logical_width']
                elif value == 'above':
                    y -= row['logical_height']
                else:
                    y += reference['logical_height']
                patch = dict(position=f'{x}x{y}')
                summary = f'{row["name"]}: {value} of {reference["name"]} at {x}, {y}'
            else:
                raise DisplayError('Unsupported display control.')
        return row['name'], patch, summary

    def handle(self, request):
        action = request.get('action')
        if action == 'cancel':
            self.review = None
            return self.status('Review cancelled. Nothing was changed.')
        if action == 'status':
            return self.status()
        if action == 'review':
            self.review = None
            state = self.status()
            if not state['supported']:
                raise DisplayError(state['reason'])
            # Fingerprint only stable hardware/layout state, not presentation.
            baseline = {key: state[key] for key in ('outputs', 'lid', 'power')}
            name, patch, summary = self.plan(request, state)
            self.review = dict(id=uuid.uuid4().hex, baseline=token(baseline), state=baseline,
                               name=name, patch=patch, summary=summary)
            return state | dict(review=self.public_review())
        if action != 'apply':
            raise DisplayError('Unsupported display action.')
        reviewed, self.review = self.review, None  # consume before any mutation, even on failure
        if not reviewed or request.get('reviewId') != reviewed['id']:
            raise DisplayError('No matching live review. Review the change again.')
        state = self.scan()
        if token(state) != reviewed['baseline']:
            raise DisplayError('Displays or lid state changed after review. Nothing was applied.')
        # A second guard runs inside the compositor before hl.monitor. Only safe
        # connector names, validated numbers and fixed field names become Lua.
        guards = []
        guards.append('assert(#hl.get_monitors({ all = true }) == ' + str(len(state['outputs'])) + ', "Topology changed during review")')
        for row in state['outputs']:
            guards.append('do local m; for _, candidate in ipairs(hl.get_monitors({ all = true })) do if candidate.name == '
                          + json.dumps(row['name']) + ' then m = candidate end end; assert(m and m.width == '
                          + str(row['width']) + ' and m.height == ' + str(row['height'])
                          + ' and m.enabled == ' + str(row['enabled']).lower()
                          + ' and math.abs(m.scale - ' + str(row['scale']) + ') < 0.0001'
                          + ' and m.serial == ' + json.dumps(row['serial'])
                          + ' and m.x == ' + str(row['x']) + ' and m.y == ' + str(row['y'])
                          + ' and m.transform == ' + str(row['transform'])
                          + ' and math.abs(m.refresh_rate - ' + str(row['refresh']) + ') < 0.01'
                          + ', "Display changed during review") end')
        fields = ', '.join(key + ' = ' + (str(value).lower() if type(value) is bool else
                                         json.dumps(value)) for key, value in reviewed['patch'].items())
        code = '; '.join([CAPABILITY] + guards + [
            'atelier_display_controls.apply(' + json.dumps(reviewed['name']) + ', { ' + fields + ' })'])
        if self.command(['hyprctl', 'eval', code]) != 'ok':
            raise DisplayError('Compositor refused the display change. Refresh and review again; nothing was retried.')
        # Output changes settle asynchronously. Poll reads only, never repeat eval.
        for _ in range(12):
            state = self.scan()
            row = next((r for r in state['outputs'] if r['name'] == reviewed['name']), None)
            if row and self.matches(row, reviewed['patch']):
                for before in reviewed['state']['outputs']:
                    after = next((r for r in state['outputs'] if r['name'] == before['name']), None)
                    if before['enabled'] and after and after['enabled'] and any(
                            before[key] != after[key] for key in ('color', 'format', 'sdr_brightness', 'sdr_saturation')):
                        raise DisplayError('Display geometry applied, but color/bit-depth readback changed. Inspect the current display state; no change was retried.')
                return self.status('Confirmed: ' + reviewed['summary'] + '. Session only; machine configuration and lid policy are unchanged.')
            self.sleep(0.1)
        raise DisplayError('Display readback did not match. The result is unknown. Refresh to inspect actual outputs; no change was retried.')

    @staticmethod
    def matches(row, patch):
        if 'disabled' in patch:
            return row['enabled'] is not patch['disabled']
        if 'scale' in patch:
            return abs(row['scale'] - patch['scale']) < 0.001
        if 'position' in patch:
            return patch['position'] == f'{row["x"]}x{row["y"]}'
        width, height, refresh = mode_parts(patch['mode'])
        return row['width'] == width and row['height'] == height and abs(row['refresh'] - refresh) < 0.02


def main():
    controller = DisplayController()
    for line in sys.stdin:
        request = {}
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                request = {}
                raise DisplayError('Invalid request.')
            reply = dict(ok=True, data=controller.handle(request))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            controller.review = None
            reply = dict(ok=False, message=str(error) if isinstance(error, DisplayError)
                         else 'Display connection failed. Refresh to inspect actual state; no request was replayed.')
        print(json.dumps(dict(type='result', requestId=request.get('requestId'), **reply)), flush=True)


if __name__ == '__main__':
    main()
