#!/usr/bin/env python3
"""Lazy update worker. No network operation is performed without an explicit check."""
import json
from pathlib import Path
import sys


def checkout():
    source = Path(__file__).resolve()
    for root in source.parents:
        if ((root / 'scripts/update_desktop.py').is_file() and (root / 'update.sh').is_file()
                and (root / 'quickshell/.config/quickshell/atelier/update_bridge.py').resolve() == source):
            return root
    raise RuntimeError('Atelier updates require a linked dotfiles checkout. Run setup.sh quickshell from that checkout.')


def main():
    try:
        root = checkout()
        sys.path.insert(0, str(root / 'scripts'))
        from update_desktop import Updater, UpdateController, UpdateError
        controller = UpdateController(Updater(root=root))
    except (RuntimeError, ImportError):
        print(json.dumps(dict(type='unavailable', message='Desktop updater unavailable. Restow Quickshell from your dotfiles checkout.')), flush=True)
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
            response = dict(type='result', requestId=request.get('requestId') if isinstance(request, dict) else None,
                            ok=False, message='Desktop update action failed. Inspect ./update.sh --status in a terminal. Nothing was retried.')
        print(json.dumps(response), flush=True)


if __name__ == '__main__':
    main()
