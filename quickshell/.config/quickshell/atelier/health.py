#!/usr/bin/env python3
"""Read-only desktop diagnostics. No repair, restart, journal or credential API."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from update_bridge import checkout

STATES = ('OK', 'DRIFT', 'UNKNOWN')
UNITS = (
    ('pipewire.service', 'PipeWire audio', 'audio', False),
    ('pipewire-pulse.service', 'PulseAudio compatibility', 'audio', False),
    ('wireplumber.service', 'Audio session manager', 'audioDevices', False),
    ('xdg-desktop-portal.service', 'Desktop portal', 'sharing', True),
    ('xdg-desktop-portal-hyprland.service', 'Hyprland capture portal', 'sharing', True),
)
MANUAL = (
    ('Login and unlock', 'Passwords, fingerprint, TPM and keyring recovery require machine-local verification.', 'updates'),
    ('Physical hardware', 'Audio/Bluetooth devices, battery charging, docking, suspend/resume and casting receivers remain unverified.', 'displays'),
    ('AI providers', 'Authentication and inference are not exercised by a desktop health check.', 'ai'),
)


def finding(group, label, state, detail, panel=''):
    return dict(group=group, label=label, state=state, detail=detail, panel=panel)


class HealthChecks:
    def __init__(self, root=None, run=subprocess.run, disk_usage=shutil.disk_usage, home=None):
        self.root, self.run = root, run
        self.disk_usage, self.home = disk_usage, home or Path.home()

    def query(self, argv, timeout=5):
        return self.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout)

    def setup(self):
        try:
            root = self.root if self.root is not None else checkout()
            result = self.query([sys.executable, '-B', str(root / 'scripts/desktop_setup.py'), '--json'], timeout=120)
            if result.returncode not in (0, 1, 2):
                raise ValueError()
            data = json.loads(result.stdout)
            rows = data.get('findings')
            if (data.get('machine') not in ('mini-mecha', 'oki-mecha') or not isinstance(rows, list)
                    or not rows or len(rows) > 10000):
                raise ValueError()
            findings = []
            for row in rows:
                if (not isinstance(row, dict) or row.get('state') not in STATES
                        or not all(isinstance(row.get(key), str) for key in ('component', 'label', 'detail'))):
                    raise ValueError()
                # Keep actual package/config findings, not receipts, repair
                # instructions as executable code, release URLs or local secrets.
                findings.append(finding('Setup · ' + row['component'], row['label'], row['state'], row['detail'], 'updates'))
            return data['machine'], findings
        except (OSError, ValueError, RuntimeError, AttributeError, subprocess.SubprocessError):
            return '', [finding('Setup', 'Desired-state audit', 'UNKNOWN',
                'Cannot finish the read-only setup audit. Open Desktop updates or run scripts/desktop_setup.py --json from the linked checkout.', 'updates')]

    def compositor(self):
        try:
            result = self.query(['hyprctl', '-j', 'configerrors'])
            if result.returncode:
                raise ValueError()
            errors = json.loads(result.stdout)
            if not isinstance(errors, list) or not all(isinstance(value, str) for value in errors):
                raise ValueError()
            # Hyprland can encode an empty configerrors reply as [""].
            errors = [value for value in errors if value.strip()]
            return finding('Session', 'Hyprland configuration', 'DRIFT' if errors else 'OK',
                f'{len(errors)} active configuration errors. Inspect hyprctl configerrors locally; error text is not collected here.'
                if errors else 'The running compositor reports no configuration errors. This does not qualify physical display behavior.', 'displays')
        except (OSError, ValueError, subprocess.SubprocessError):
            return finding('Session', 'Hyprland configuration', 'UNKNOWN',
                           'Cannot query the running compositor. Refresh in the Hyprland session.', 'displays')

    def unit(self, spec):
        unit, label, panel, activated = spec
        try:
            result = self.query(['systemctl', '--user', 'show', unit, '--no-pager',
                                 '--property=LoadState,ActiveState,SubState,Result'])
            values = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
            if result.returncode and values.get('LoadState') != 'not-found':
                raise ValueError()
            load, active = values.get('LoadState'), values.get('ActiveState')
            if not load or not active:
                raise ValueError()
            if load == 'not-found':
                state, detail = 'DRIFT', 'Required desktop unit is not installed. Review the setup audit; no service was started.'
            elif active == 'failed' or load in ('error', 'bad-setting', 'masked'):
                state, detail = 'DRIFT', 'Service is failed, masked or invalid. Inspect it locally before choosing a repair.'
            elif load != 'loaded':
                state, detail = 'UNKNOWN', 'Unit load state is not recognized. Inspect the service locally.'
            elif active == 'active':
                state, detail = 'OK', 'Active now. Service activity does not prove devices or portal capture work.'
            elif activated:
                state, detail = 'UNKNOWN', 'Inactive or transitioning. Portals can activate on demand; capture was not requested.'
            elif active == 'inactive':
                state, detail = 'DRIFT', 'Required audio service is inactive. Inspect the service and current session.'
            else:
                state, detail = 'UNKNOWN', 'Service is transitioning or its state is unknown. Refresh to inspect again.'
            return finding('Services', label, state, unit + ' · ' + detail, panel)
        except (OSError, ValueError, subprocess.SubprocessError):
            return finding('Services', label, 'UNKNOWN', unit + ' · Cannot read user-service state. No service was changed.', panel)

    def failed_units(self):
        try:
            result = self.query(['systemctl', '--user', '--failed', '--no-legend', '--plain', '--no-pager', '--full', '--all'])
            if result.returncode:
                raise ValueError()
            units = []
            for line in result.stdout.splitlines():
                if not line.strip():
                    continue
                fields = line.split()
                if len(fields) < 4 or fields[2] != 'failed' or not re.fullmatch(r'[-A-Za-z0-9_.@\\:]+', fields[0]):
                    raise ValueError()
                units.append(fields[0])
            # No descriptions, environment, journal text, command arguments or
            # arbitrary service operations cross the helper's output boundary.
            return finding('Services', 'Failed user units', 'DRIFT' if units else 'OK',
                           f'{len(units)} failed user units. Inspect systemctl --user --failed locally.'
                           if units else 'No failed user units were reported.', 'updates')
        except (OSError, ValueError, subprocess.SubprocessError):
            return finding('Services', 'Failed user units', 'UNKNOWN',
                           'Cannot query the user service manager. No units were reset or restarted.', 'updates')

    def disk(self):
        try:
            usage = self.disk_usage(self.home)
            if usage.total <= 0 or not 0 <= usage.free <= usage.total:
                raise ValueError()
            low = usage.free < 2 * 1024**3 or usage.free / usage.total < 0.05
            return finding('Storage', 'Home filesystem free space', 'DRIFT' if low else 'OK',
                           f'{usage.free / 1024**3:.1f} GiB free ({usage.free / usage.total:.1%}). '
                           + ('Low space: review files locally. Nothing is deleted.' if low else 'No low-space threshold was reached.'))
        except (OSError, ValueError):
            return finding('Storage', 'Home filesystem free space', 'UNKNOWN', 'Cannot read filesystem capacity. No files were changed.')

    def status(self):
        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=4) as pool:
            setup = pool.submit(self.setup)
            checks = [pool.submit(self.compositor), pool.submit(self.failed_units), pool.submit(self.disk)]
            checks.extend(pool.submit(self.unit, spec) for spec in UNITS)
            machine, findings = setup.result()
            findings.extend(check.result() for check in checks)
        findings.extend(finding('Manual verification', label, 'UNKNOWN', detail, panel) for label, detail, panel in MANUAL)
        counts = dict(Counter(row['state'] for row in findings))
        severity = {'DRIFT': 0, 'UNKNOWN': 1, 'OK': 2}
        findings.sort(key=lambda row: (severity[row['state']], row['group'], row['label']))
        return dict(machine=machine, findings=findings, counts=counts,
                    checked_at=datetime.now(timezone.utc).isoformat(), duration_seconds=round(time.monotonic() - started, 1))


def main():
    checks = HealthChecks()
    for line in sys.stdin:
        request = {}
        try:
            if len(line) > 4096:
                raise ValueError()
            request = json.loads(line)
            if not isinstance(request, dict):
                request = {}
                raise ValueError()
            if request.get('action') != 'status':
                raise ValueError()
            reply = dict(ok=True, data=checks.status())
        except (OSError, ValueError, subprocess.SubprocessError):
            reply = dict(ok=False, message='Health check unavailable. Refresh to inspect current state. No repair was attempted.')
        print(json.dumps(dict(type='result', requestId=request.get('requestId'), **reply)), flush=True)


if __name__ == '__main__':
    main()
