#!/usr/bin/env python3
"""Keep the reviewed updater's result visible in its dedicated terminal."""
from pathlib import Path
import argparse
from contextlib import nullcontext
import os
import subprocess


def main():
    commands = {'update': ('update.sh',), 'setup-ai': ('setup.sh', 'ai'),
                'setup-thunar': ('setup.sh', 'thunar')}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=tuple(commands), default='update')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    command = commands[args.action]
    try:
        lock = nullcontext()
        if args.action != 'update':
            from update_desktop import Updater, update_lock, UpdateError
            updater = Updater(root=root)
            status = updater.status(os.environ.get('HYPR_MACHINE'))
            if not status['can_update']:
                raise UpdateError(' '.join(status['blockers']) or 'Setup is blocked. Refresh the panel.')
            option = next(step for step in status['setup_options'] if step['id'] == args.action)
            if not option['ready']:
                raise UpdateError('Update the checkout before running this setup.')
            machine, _, _ = updater.preflight(os.environ.get('HYPR_MACHINE'))
            lock = update_lock(updater.state_path(machine))
        with lock:
            if args.action != 'update':
                updater.preflight(os.environ.get('HYPR_MACHINE'))
            result = subprocess.run([str(root / command[0]), *command[1:]], cwd=root)
        label = "Desktop update" if args.action == 'update' else "Setup"
        print(f"\n{label} finished." if result.returncode == 0 else
              f"\n{label} did not complete. Read the messages above; nothing will be retried automatically.")
        print("The Atelier panel reads the updater's verified deployment record, not this terminal's exit status.")
    except OSError:
        print("Could not start the desktop updater. Check this checkout and run ./update.sh yourself.")
    except RuntimeError as error:
        print("Setup did not start: " + str(error))
    try:
        input("\nPress Enter to close this window.")
    except (EOFError, KeyboardInterrupt):
        pass


if __name__ == '__main__':
    main()
