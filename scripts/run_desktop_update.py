#!/usr/bin/env python3
"""Keep the reviewed updater's result visible in its dedicated terminal."""
from pathlib import Path
import argparse
from contextlib import nullcontext
import os
import subprocess


def main():
    commands = {'update': ('update.sh',), 'setup-ai': ('setup.sh', 'ai'),
                'setup-thunar': ('setup.sh', 'thunar'), 'apply-setup': ('scripts/desktop_setup.py', '--apply')}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--action', choices=tuple(commands), default='update')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    command = commands[args.action]
    try:
        lock = nullcontext()
        if args.action in ('setup-ai', 'setup-thunar'):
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
            if args.action in ('setup-ai', 'setup-thunar'):
                updater.preflight(os.environ.get('HYPR_MACHINE'))
                digest = updater.setup_source_digest(args.action)
            argv = [str(root / command[0]), *command[1:]]
            if args.action == 'apply-setup':
                import sys
                argv = [sys.executable, '-B', *argv]
            result = subprocess.run(argv, cwd=root)
            if args.action == 'update' and result.returncode == 0 and (root / 'scripts/desktop_setup.py').is_file():
                import sys
                print("\nChecking the cached Matrix Studio update plan. Any installation requires approval.", flush=True)
                result = subprocess.run(
                    [sys.executable, '-B', str(root / 'scripts/desktop_setup.py'), '--apply-matrix'], cwd=root)
            if args.action in ('setup-ai', 'setup-thunar') and result.returncode == 0:
                updater.record_setup_success(machine, args.action, digest)
        label = "Desktop update" if args.action == 'update' else "Setup"
        print("\nManaged setup repairs finished; manual verification is still required."
              if args.action == 'apply-setup' and result.returncode == 2 else
              f"\n{label} finished." if result.returncode == 0 else
              f"\n{label} did not complete. Read the messages above; nothing will be retried automatically.")
        print("The Atelier panel reaudits installed setup; this terminal's exit status is not proof of health."
              if args.action == 'apply-setup' else
              "The Atelier panel reads the updater's verified deployment record, not this terminal's exit status.")
    except OSError:
        print("Could not start the desktop updater. Check this checkout and run ./update.sh yourself.")
    except RuntimeError as error:
        print("Setup could not be completed or recorded: " + str(error))
    try:
        input("\nPress Enter to close this window.")
    except (EOFError, KeyboardInterrupt):
        pass


if __name__ == '__main__':
    main()
