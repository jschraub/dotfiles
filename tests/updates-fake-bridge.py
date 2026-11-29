"""Fixture only: records requests; never starts Git, Ghostty or an updater."""
import json
import os
from pathlib import Path
import sys

mode = os.environ.get('ATELIER_FAKE_UPDATES_MODE', '')
terminal = False
checked = None
for line in sys.stdin:
    request = json.loads(line)
    with Path(os.environ['ATELIER_FAKE_UPDATES_RECORD']).open('a') as record:
        record.write(json.dumps(request) + '\n')
    action = request['action']
    if action == 'check' and mode == 'stopped':
        sys.exit(1)
    if action == 'check' and mode == 'check-failed':
        print(json.dumps(dict(type='result', requestId=request['requestId'], ok=False,
                              message='Could not fetch origin/main. Nothing was installed or retried.')), flush=True)
        continue
    if action == 'check':
        checked = '2026-11-28T12:00:00+00:00'
    if action in ('update', 'setup-ai', 'setup-thunar'):
        terminal = True
    blocked = mode == 'blocked'
    status = dict(
        machine='mini-mecha', checkout='/fixture/dotfiles',
        checkout_revision='a' * 40, last_verified_revision='b' * 40,
        last_verified_checked=True, last_verified_at=None, checks={},
        remote=dict(cached=True, revision='c' * 40, ahead=0, behind=1),
        refresh=['quickshell'], installed_items=['quickshell'],
        incoming_changes=['quickshell/shell.qml'], local_changes=[],
        manual_steps=[dict(command='./setup.sh ai', reason='Review changed AI runtime files')],
        setup_options=[
            dict(id='setup-ai', title='Set up AI runtime', ready=True,
                 reason='AI setup source changed. This is not a configuration audit.'),
            dict(id='setup-thunar', title='Apply Thunar settings', ready=True,
                 reason='Optional setup, not a drift warning.')
        ],
        manual_review=[], blockers=['Tracked files have local changes.'] if blocked else [],
        can_check=not blocked, can_update=not blocked, update_active=False,
        missing_dependencies=[], authentication_refresh_required=False,
        verified_current_checkout=False
    )
    print(json.dumps(dict(type='result', requestId=request['requestId'], ok=True,
                          data=dict(status=status, checked_at=checked, terminal_active=terminal,
                                    message='Update terminal opened.' if terminal else ''))), flush=True)
