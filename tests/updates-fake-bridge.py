"""Fixture only: records requests; never starts Git, Ghostty or an updater."""
import json
import os
from pathlib import Path
import sys
import time

mode = os.environ.get('ATELIER_FAKE_UPDATES_MODE', '')
terminal = False
checked = None
completed = set()
for line in sys.stdin:
    request = json.loads(line)
    with Path(os.environ['ATELIER_FAKE_UPDATES_RECORD']).open('a') as record:
        record.write(json.dumps(request) + '\n')
    action = request['action']
    if action == 'status' and terminal and mode in ('setup-ai', 'setup-thunar', 'apply-setup'):
        terminal = False
        completed.add(mode)
    if action == 'check' and mode == 'stopped':
        sys.exit(1)
    if action == 'check' and mode == 'check-failed':
        print(json.dumps(dict(type='result', requestId=request['requestId'], ok=False,
                              message='Could not fetch origin/main. Nothing was installed or retried.')), flush=True)
        continue
    if action == 'check':
        checked = '2026-11-28T12:00:00+00:00'
    if action in ('update', 'setup-ai', 'setup-thunar', 'apply-setup'):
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
                 pending='setup-ai' not in completed, completed='setup-ai' in completed,
                 reason='Optional setup, not a drift warning.' if 'setup-ai' in completed else 'AI setup source changed. This is not a configuration audit.'),
            dict(id='setup-thunar', title='Apply Thunar settings', ready=True,
                 pending='setup-thunar' not in completed, completed='setup-thunar' in completed,
                 reason='Optional setup, not a drift warning.' if 'setup-thunar' in completed else 'File-manager setup source changed. This is not a configuration audit.')
        ],
        manual_review=[path for action_id, path in (
            ('setup-ai', 'atelier-ai/client.mjs'), ('setup-thunar', 'thunar/preferences.json'))
            if action_id not in completed],
        blockers=['Tracked files have local changes.'] if blocked else [],
        can_check=not blocked, can_update=not blocked, update_active=False,
        missing_dependencies=[], authentication_refresh_required=False,
        verified_current_checkout=False
    )
    repaired = 'apply-setup' in completed
    setup_audit = dict(
        available=True, machine='mini-mecha', profile='/fixture/machine.json', required=['ai', 'thunar', 'matrix'],
        checked_at='2026-11-29T12:00:00+00:00', healthy=False, can_apply=not blocked and not repaired,
        components=[dict(id=item, mode=True, required=True, state='OK' if repaired else 'DRIFT')
                    for item in ('ai', 'thunar', 'matrix')],
        findings=[] if repaired else [
            dict(component='ai', state='DRIFT', label='AI runtime', detail='not installed'),
            dict(component='thunar', state='DRIFT', label='Thunar settings', detail='configuration differs'),
            dict(component='matrix', state='DRIFT', label='Matrix Studio version',
                 detail='Installed: 1.0.0-1; available: 1.1.0-1')
        ],
        counts={'OK': 3 if repaired else 0, 'DRIFT': 0 if repaired else 3, 'UNKNOWN': 1},
        matrix_update=dict(state='OK' if repaired else 'DRIFT',
                           detail='Installed: 1.1.0-1; available: 1.1.0-1' if repaired else
                                  'Installed: 1.0.0-1; available: 1.1.0-1'),
        repair_items=[] if repaired else ['ai', 'thunar', 'matrix'], retired_installed=[], manual=[]
    )
    if mode == 'large-audit':
        if action == 'status':
            time.sleep(0.2)  # Results arrive after the panel has already laid out.
        status.update(last_verified_revision='a' * 40, verified_current_checkout=True,
                      remote=dict(cached=True, revision='a' * 40, ahead=0, behind=0),
                      incoming_changes=[], refresh=[])
        setup_audit.update(can_apply=False, required=['component-' + str(i) for i in range(60)],
            components=[dict(id='component-' + str(i), mode=True, required=True, state='OK') for i in range(60)],
            findings=[dict(component='fixture', state='UNKNOWN', label='Manual verification ' + str(i),
                           detail='Machine-local runtime verification is still required.') for i in range(9)],
            counts=dict(OK=619, DRIFT=0, UNKNOWN=9), matrix_update=None, repair_items=[])
    print(json.dumps(dict(type='result', requestId=request['requestId'], ok=True,
                          data=dict(status=status, setup_audit=setup_audit, checked_at=checked, terminal_active=terminal,
                                    message='Update terminal opened.' if terminal else ''))), flush=True)
