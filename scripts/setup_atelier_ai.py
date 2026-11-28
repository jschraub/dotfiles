#!/usr/bin/env python3
"""Install the pinned OpenCode client bridge. Never installs credentials."""
import os
from pathlib import Path
import shutil
import subprocess
from apply_theme import backup

ROOT = Path(__file__).resolve().parents[1]


def main():
    if not shutil.which("node") or not shutil.which("npm"):
        raise SystemExit("Node and npm are required. Run ./setup.sh ai.")
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    target = data / "atelier/ai-runtime"
    if target.is_symlink():
        raise SystemExit("The AI runtime directory is a symlink. Inspect it before installing; nothing was changed.")
    target.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name in ("package.json", "package-lock.json", "client.mjs"):
        destination = target / name
        if destination.is_symlink():
            raise SystemExit(f"Managed runtime file is a symlink: {destination}. It was not overwritten.")
        if destination.exists() and destination.read_bytes() != (ROOT / "atelier-ai" / name).read_bytes():
            backup(destination)
        shutil.copy2(ROOT / "atelier-ai" / name, target / name)
    subprocess.run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"],
                   cwd=target, check=True)
    print("Atelier AI bridge installed. Provider credentials remain owned by OpenCode.")


if __name__ == "__main__":
    main()
