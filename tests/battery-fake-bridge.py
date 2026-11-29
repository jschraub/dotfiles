"""Recording laptop fixture. Never accesses real devices or a desktop service."""
import json
import os
from pathlib import Path
import sys

mode = os.environ.get('ATELIER_FAKE_BATTERY_MODE', '')
active = 'balanced'
terminal = False
for line in sys.stdin:
    request = json.loads(line)
    with Path(os.environ['ATELIER_FAKE_BATTERY_RECORD']).open('a') as output:
        output.write(json.dumps(request) + '\n')
    action = request['action']
    if action == 'set-profile':
        if mode == 'stopped':
            sys.exit(1)
        if mode == 'failed':
            print(json.dumps(dict(type='result', requestId=request['requestId'], ok=False,
                                  message='Profile change refused. Nothing was retried.')), flush=True)
            continue
        active = request['profile']
    if action == 'set-limit':
        terminal = True
    state = dict(
        batteries=[] if mode == 'desktop' else [dict(
            name='BAT1', model='Framework', percent=50, status='Discharging', health=92.5,
            cycles=120, watts=10, seconds=7200, limit=80, start=None,
            limit_supported=True, limit_choices=[60, 80, 100])],
        chargers=[dict(name='AC', online=False)],
        profiles=dict(available=True, active=active, options=['power-saver', 'balanced', 'performance'],
                      details='amd_pstate', error=''),
        terminal_active=terminal, message='Review the charge limit in the terminal.' if terminal else '')
    print(json.dumps(dict(type='result', requestId=request['requestId'], ok=True, data=state)), flush=True)
