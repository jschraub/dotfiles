#!/usr/bin/env python3
"""Keep the reviewed updater's result visible in its dedicated terminal."""
from pathlib import Path
import subprocess


def main():
    root = Path(__file__).resolve().parents[1]
    try:
        result = subprocess.run([str(root / 'update.sh')], cwd=root)
        print("\nDesktop update finished." if result.returncode == 0 else
              "\nDesktop update did not complete. Read the messages above; nothing will be retried automatically.")
        print("The Atelier panel reads the updater's verified deployment record, not this terminal's exit status.")
    except OSError:
        print("Could not start the desktop updater. Check this checkout and run ./update.sh yourself.")
    try:
        input("\nPress Enter to close this window.")
    except (EOFError, KeyboardInterrupt):
        pass


if __name__ == '__main__':
    main()
