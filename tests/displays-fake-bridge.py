#!/usr/bin/env python3
"""Recording UI fixture. No compositor, sysfs or subprocess access."""
import json
import os
import sys

mode = os.environ.get('ATELIER_FAKE_DISPLAY_MODE', '')
outputs = [dict(name='eDP-2', description='Internal fixture', internal=True, enabled=True,
                width=2560, height=1600, refresh=165, x=0, y=0, scale=1, dpms=True,
                modes=['2560x1600@165.00Hz', '1920x1200@60.00Hz'], color='hdr', format='XRGB2101010', mirror='none'),
           dict(name='DP-4', description='Dock fixture', internal=False, enabled=True,
                width=3840, height=2160, refresh=120, x=2560, y=0, scale=1, dpms=True,
                modes=['3840x2160@120.00Hz'], color='hdr', format='XRGB2101010', mirror='none')]
review, message, value = None, '', None
for line in sys.stdin:
    request = json.loads(line)
    with open(os.environ['ATELIER_FAKE_DISPLAY_RECORD'], 'a') as record:
        record.write(json.dumps(request) + '\n')
    action = request['action']
    message = ''
    if action == 'review':
        review = dict(id='review-fixture', summary='eDP-2: scale 1.25×')
        value = request['value']
    elif action == 'apply':
        review = None
        if mode == 'stopped':
            sys.exit(0)
        if mode == 'failed':
            print(json.dumps(dict(type='result', requestId=request['requestId'], ok=False,
                                  message='Display change refused. Refresh; nothing was retried.')), flush=True)
            continue
        outputs[0]['scale'] = value
        message = 'Confirmed session-only display change.'
    elif action == 'cancel':
        review = None
    elif action == 'status' and review and mode == 'hotplug':
        outputs = outputs[:1]
        review = None
        message = 'Displays changed. Review cancelled.'
    data = dict(outputs=outputs, lid='open', power=[dict(name='AC', online=True)],
                supported=mode != 'unsupported', reason='Read-only fixture' if mode == 'unsupported' else '',
                review=review, message=message)
    print(json.dumps(dict(type='result', requestId=request['requestId'], ok=True, data=data)), flush=True)
