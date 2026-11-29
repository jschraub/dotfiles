#!/usr/bin/env python3
"""Explicit account-local command pins. No queries, launch history or commands."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

LIMIT = 48


def descriptor(value):
    if not isinstance(value, dict) or set(value) - {'kind', 'id', 'action'}:
        raise ValueError('Invalid pin identity.')
    kind, identifier = value.get('kind'), value.get('id')
    if (kind not in ('app', 'action', 'panel', 'web-mode', 'calc-mode', 'ai-mode', 'file-mode')
            or not isinstance(identifier, str) or not re.fullmatch(r'[\w.-]{1,200}', identifier)
            or (kind in ('app', 'action') and not identifier.endswith('.desktop'))):
        raise ValueError('This entry cannot be pinned.')
    result = dict(kind=kind, id=identifier)
    if kind == 'action':
        action = value.get('action')
        if not isinstance(action, str) or not re.fullmatch(r'[\w.-]{1,200}', action):
            raise ValueError('Invalid desktop action identity.')
        result['action'] = action
    elif 'action' in value:
        raise ValueError('Unexpected desktop action.')
    return result


class PinStore:
    def __init__(self, path=None):
        self.path = path or Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'atelier/command-pins.json'

    def read(self):
        try:
            if self.path.is_symlink() or self.path.stat().st_size > 32768:
                raise ValueError('Pin file is linked or too large. Review it manually; it was not changed.')
            raw = self.path.read_bytes()
            if not raw:
                raise ValueError('Pin file is empty. Review it manually; it was not changed.')
        except FileNotFoundError:
            raw = b''
        try:
            data = json.loads(raw) if raw else dict(version=1, pins=[])
            if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('pins'), list):
                raise ValueError()
            pins = [descriptor(pin) for pin in data['pins']]
            if len(pins) > LIMIT or len({json.dumps(pin, sort_keys=True) for pin in pins}) != len(pins):
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError('Cannot read command pins. Review command-pins.json; it was not overwritten.') from None
        return dict(pins=pins, revision=hashlib.sha256(raw).hexdigest())

    def handle(self, request):
        if request.get('action') == 'status':
            return self.read()
        if request.get('action') != 'toggle':
            raise ValueError('Unsupported pin action.')
        pin = descriptor(request.get('pin'))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path.with_suffix('.lock'), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = self.read()
            if request.get('revision') != state['revision']:
                raise ValueError('Pins changed elsewhere. Refresh and select again; nothing was retried.')
            pins = state['pins']
            if pin in pins:
                pins.remove(pin)
            elif len(pins) < LIMIT:
                pins.append(pin)
            else:
                raise ValueError(f'Keep at most {LIMIT} pins. Unpin an entry first.')
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, delete=False) as output:
                    temporary = Path(output.name)
                    json.dump(dict(version=1, pins=pins), output, indent=2)
                    output.write('\n')
                    output.flush()
                    os.fsync(output.fileno())
                os.replace(temporary, self.path)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
            return self.read()


def main():
    store = PinStore()
    for line in sys.stdin:
        request = {}
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                request = {}
                raise ValueError('Invalid request.')
            reply = dict(ok=True, data=store.handle(request))
        except (OSError, ValueError) as error:
            reply = dict(ok=False, message=str(error) if isinstance(error, ValueError)
                         else 'Cannot access command pins. Check the file permissions and refresh.')
        print(json.dumps(dict(type='result', requestId=request.get('requestId'), **reply)), flush=True)


if __name__ == '__main__':
    main()
