#!/usr/bin/env python3
"""Read laptop capabilities; change only explicitly selected profiles/charge limits."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SYSFS = Path('/sys/class/power_supply')
PROFILES = ('power-saver', 'balanced', 'performance')
LIMITS = (60, 80, 100)


class BatteryError(RuntimeError):
    pass


def text(path):
    try:
        return path.read_text().strip()
    except OSError:
        return None


def number(path, minimum=0, maximum=None):
    try:
        value = int(text(path))
        return value if value >= minimum and (maximum is None or value <= maximum) else None
    except (ValueError, TypeError):
        return None


def scan(root=SYSFS):
    batteries, chargers = [], []
    for device in sorted(root.glob('*')):
        kind = text(device / 'type')
        if kind in ('Mains', 'USB', 'USB_C', 'USB_PD'):
            online = number(device / 'online', maximum=1)
            chargers.append(dict(name=device.name, online=None if online is None else bool(online)))
        if (kind != 'Battery' or text(device / 'scope') == 'Device'
                or text(device / 'present') == '0'):
            continue
        full, design = number(device / 'energy_full'), number(device / 'energy_full_design')
        if not full or not design:
            full, design = number(device / 'charge_full'), number(device / 'charge_full_design')
        status = text(device / 'status') or 'Unknown'
        energy, capacity = number(device / 'energy_now'), number(device / 'energy_full')
        power = number(device / 'power_now')
        limit = number(device / 'charge_control_end_threshold', maximum=100)
        remaining, total, rate = energy, capacity, power
        if energy is None or not capacity or not power:
            remaining, total, rate = (number(device / name) for name in ('charge_now', 'charge_full', 'current_now'))
        seconds = None
        if remaining is not None and total and rate:
            target = total * limit / 100 if limit else total
            amount = remaining if status == 'Discharging' else target - remaining if status == 'Charging' else None
            if amount is not None and amount >= 0:
                estimate = round(amount / rate * 3600)
                if 0 < estimate <= 7 * 24 * 3600:
                    seconds = estimate
        start = number(device / 'charge_control_start_threshold', maximum=100)
        batteries.append(dict(
            name=device.name, model=text(device / 'model_name') or '',
            percent=number(device / 'capacity', maximum=100), status=status,
            health=round(full / design * 100, 1) if full and design else None,
            cycles=number(device / 'cycle_count'),
            watts=round(power / 1_000_000, 2) if power is not None else None,
            seconds=seconds, limit=limit, start=start,
            limit_supported=limit is not None and 1 <= limit <= 100,
            limit_choices=[value for value in LIMITS if start is None or value >= start]))
    return dict(batteries=batteries, chargers=chargers)


def profiles(run=subprocess.run):
    try:
        result = run(['powerprofilesctl', 'list'], capture_output=True, text=True, timeout=5,
                     stdin=subprocess.DEVNULL, env=dict(os.environ, LC_ALL='C'))
        if result.returncode:
            raise BatteryError()
        options = []
        for line in result.stdout.splitlines():
            match = re.fullmatch(r'\s*\*?\s*(power-saver|balanced|performance):\s*', line)
            if match and match[1] not in options:
                options.append(match[1])
        active = run(['powerprofilesctl', 'get'], capture_output=True, text=True, timeout=5,
                     stdin=subprocess.DEVNULL)
        if active.returncode or active.stdout.strip() not in options:
            raise BatteryError()
        return dict(available=True, active=active.stdout.strip(), options=options,
                    details=result.stdout.strip(), error='')
    except (OSError, subprocess.SubprocessError, BatteryError):
        return dict(available=False, active='', options=[], details='',
                    error='Power profile service unavailable. Existing power-management settings were left unchanged.')


def threshold_device(name, value, root=SYSFS):
    if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_:-]+', name)
            or type(value) is not int or value not in LIMITS):
        raise BatteryError('Invalid battery or charge-limit preset.')
    row = next((row for row in scan(root)['batteries'] if row['name'] == name), None)
    if not row or not row['limit_supported'] or value not in row['limit_choices']:
        raise BatteryError('This battery does not expose a compatible charge-limit control. Nothing was changed.')
    return row, root / name / 'charge_control_end_threshold'


def set_limit(name, value, confirm, run=subprocess.run, root=SYSFS):
    row, path = threshold_device(name, value, root)
    if row['limit'] == value:
        return 'The requested charge limit is already set.'
    if not confirm(f'Change {name} charge limit from {row["limit"]}% to {value}%? '
                   'This changes the hardware setting, not a dotfiles default.'):
        raise BatteryError('Cancelled. Charge limit unchanged.')
    current, path = threshold_device(name, value, root)
    if current['limit'] != row['limit'] or current['start'] != row['start']:
        raise BatteryError('Charge settings changed during review. Review again; nothing was written.')
    # Only a validated kernel threshold path and fixed numeric presets reach sudo.
    result = run(['sudo', '--', '/usr/bin/tee', '--', str(path)], input=str(value) + '\n', text=True)
    if result.returncode:
        raise BatteryError('The driver refused the limit or authorization was cancelled. Nothing was retried.')
    if number(path, maximum=100) != value:
        raise BatteryError('Charge-limit readback did not match. Refresh to inspect the actual setting.')
    return f'Confirmed {name} charge limit: {value}%. Persistence across reboot depends on the driver/firmware.'


class BatteryController:
    def __init__(self, root=SYSFS, run=subprocess.run, spawn=subprocess.Popen):
        self.root, self.run, self.spawn = root, run, spawn
        self.terminal = None

    def status(self, message=''):
        active = self.terminal is not None and self.terminal.poll() is None
        if self.terminal is not None and not active:
            self.terminal = None
            message = message or 'Charge-limit terminal closed. Settings below were reread from the hardware.'
        return dict(**scan(self.root), profiles=profiles(self.run), terminal_active=active, message=message)

    def handle(self, request):
        action = request.get('action')
        if action == 'status':
            return self.status()
        if self.terminal is not None and self.terminal.poll() is None:
            raise BatteryError('Finish or close the charge-limit review terminal first.')
        if action == 'set-profile':
            choice = request.get('profile')
            state = profiles(self.run)
            if choice not in PROFILES or choice not in state['options']:
                raise BatteryError('That power profile is not supported right now.')
            result = self.run(['powerprofilesctl', 'set', choice], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=30)
            if result.returncode:
                raise BatteryError('Power profile change failed or authorization was cancelled. Nothing was retried.')
            result = self.status()
            if result['profiles']['active'] != choice:
                raise BatteryError('Power profile readback differs. Refresh to inspect the current selection.')
            result['message'] = 'Confirmed power profile: ' + choice
            return result
        if action == 'set-limit':
            name, value = request.get('battery'), request.get('limit')
            threshold_device(name, value, self.root)
            self.terminal = self.spawn(
                ['ghostty', '--gtk-single-instance=false', '-e', sys.executable, '-B',
                 str(Path(__file__).resolve()), '--set-charge-limit', name, str(value)],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
            return self.status('Charge-limit review opened. No change is made until you approve in the terminal.')
        raise BatteryError('Unsupported battery action.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--set-charge-limit', nargs=2, metavar=('BATTERY', 'PERCENT'))
    args = parser.parse_args()
    if args.set_charge_limit:
        try:
            if os.geteuid() == 0:
                raise BatteryError('Run this review as your desktop user, not with sudo.')
            name, value = args.set_charge_limit
            threshold_device(name, int(value))
            directory = Path(os.environ.get('XDG_RUNTIME_DIR') or Path.home() / '.local/state/atelier')
            directory.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(directory / 'atelier-charge-limit.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, 'w') as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise BatteryError('Another charge-limit review is open. Finish or close it first.') from None
                print(set_limit(name, int(value), lambda message: input(message + ' [y/N] ').lower().strip() in ('y', 'yes')))
        except (BatteryError, ValueError, OSError, EOFError, KeyboardInterrupt) as error:
            print('Charge-limit change stopped:', str(error))
        try:
            input('\nPress Enter to close.')
        except (EOFError, KeyboardInterrupt):
            pass
        return
    controller = BatteryController()
    for line in sys.stdin:
        request = {}
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                request = {}
                raise BatteryError('Invalid request.')
            reply = dict(ok=True, data=controller.handle(request))
        except (BatteryError, OSError, ValueError, subprocess.SubprocessError) as error:
            reply = dict(ok=False, message=str(error) if isinstance(error, BatteryError)
                         else 'Battery connection failed. Refresh to inspect settings. Nothing was retried.')
        print(json.dumps(dict(type='result', requestId=request.get('requestId'), **reply)), flush=True)


if __name__ == '__main__':
    main()
