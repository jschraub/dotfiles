#!/usr/bin/env python3
"""Atelier updates provider adapter backed by dotfiles scripts/update_desktop.py."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from update_desktop import UpdateController, UpdateError, Updater


def main():
    try:
        controller = UpdateController(Updater(root=ROOT))
    except (RuntimeError, ImportError, UpdateError) as error:
        print(json.dumps(dict(type='unavailable', message=str(error))), flush=True)
        return
    for line in sys.stdin:
        request = {}
        try:
            if len(line) > 4096:
                raise ValueError()
            request = json.loads(line)
            if not isinstance(request, dict) or request.get('action') not in (
                    'status', 'check', 'update', 'setup-ai', 'setup-thunar', 'apply-setup', 'configure-setup'):
                raise ValueError()
            data = controller.handle(request['action'])
            response = dict(type='result', requestId=request.get('requestId'), ok=True, data=data)
        except UpdateError as error:
            response = dict(type='result', requestId=request.get('requestId'), ok=False, message=str(error))
        except (OSError, ValueError, TypeError):
            response = dict(
                type='result',
                requestId=request.get('requestId') if isinstance(request, dict) else None,
                ok=False,
                message='Desktop update action failed. Inspect ./update.sh --status in a terminal. Nothing was retried.',
            )
        print(json.dumps(response), flush=True)


if __name__ == '__main__':
    main()
