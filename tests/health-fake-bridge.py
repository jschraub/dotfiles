#!/usr/bin/env python3
"""UI recording fixture. No subprocesses, host settings or network."""
from datetime import datetime, timezone
import json
import os
import sys

mode = os.environ.get('ATELIER_FAKE_HEALTH_MODE', '')
count = 0
for line in sys.stdin:
    request = json.loads(line)
    with open(os.environ['ATELIER_FAKE_HEALTH_RECORD'], 'a') as record:
        record.write(json.dumps(request) + '\n')
    count += 1
    if count > 1 and mode == 'stopped':
        sys.exit(0)
    if count > 1 and mode == 'failed':
        print(json.dumps(dict(type='result', requestId=request['requestId'], ok=False,
                             message='Health fixture unavailable; no repair attempted.')), flush=True)
        continue
    data = dict(machine='mini-mecha', counts=dict(OK=999, DRIFT=0, UNKNOWN=0),
                findings=[
                    dict(group='Setup · matrix', label='Required Matrix package missing', state='DRIFT', detail='Review setup before installing.', panel='updates'),
                    dict(group='Services', label='PipeWire audio', state='OK', detail='Active now, not a physical audio test.', panel='audio'),
                    dict(group='Manual verification', label='Hardware unverified', state='UNKNOWN', detail='Docking and suspend need local checks.', panel='displays')],
                checked_at='2020-01-01T00:00:00+00:00' if mode == 'stale' else datetime.now(timezone.utc).isoformat())
    if mode == 'invalid':
        data['findings'] = 'not a list'
    print(json.dumps(dict(type='result', requestId=request['requestId'], ok=True, data=data)), flush=True)
