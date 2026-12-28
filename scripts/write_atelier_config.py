#!/usr/bin/env python3
"""Write or update ~/.config/atelier/config.json for this dotfiles checkout."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MACHINES = ('mini-mecha', 'oki-mecha')


def detect_machine(requested=None, config_home=None, hostname=None):
    if requested in MACHINES:
        return requested
    if config_home is not None:
        hypr = config_home / 'hypr/hyprland.lua'
        if hypr.exists():
            resolved = str(hypr.resolve())
            for name in MACHINES:
                if f'hyprland-{name}' in resolved:
                    return name
    host = hostname or socket.gethostname()
    for name in MACHINES:
        if name in host:
            return name
    return ''


def backup(path):
    target = path.with_name(path.name + '.pre-atelier.' + datetime.now().strftime('%Y%m%d%H%M%S%f'))
    shutil.copy2(path, target)
    print(f'Backup: {target}')
    return target


def write_config(*, root=ROOT, home=None, config_home=None, machine=None, dry_run=False):
    root = Path(root).resolve()
    home = Path.home() if home is None else Path(home)
    config_home = Path(config_home) if config_home is not None else Path(os.environ.get('XDG_CONFIG_HOME') or home / '.config')
    target = config_home / 'atelier/config.json'
    if target.is_symlink():
        raise SystemExit(f'Refusing to overwrite symlink config: {target}')

    existing = {}
    if target.exists():
        try:
            loaded = json.loads(target.read_text())
            if not isinstance(loaded, dict) or loaded.get('version', 1) != 1:
                raise ValueError()
            existing = loaded
        except (OSError, ValueError):
            raise SystemExit('Invalid Atelier configuration. Review config.json before updating.') from None

    detected = detect_machine(machine, config_home=config_home)
    hyprpaper = '~/.config/hypr/hyprpaper-oki-mecha.conf' if detected == 'oki-mecha' else '~/.config/hypr/hyprpaper.conf'

    updated = dict(existing)
    updated['version'] = 1
    wallpaper = dict(updated.get('wallpaper')) if isinstance(updated.get('wallpaper'), dict) else {}
    wallpaper['hyprpaperConfig'] = hyprpaper
    updated['wallpaper'] = wallpaper

    providers = dict(updated.get('providers')) if isinstance(updated.get('providers'), dict) else {}
    providers['updates'] = str(root / 'scripts/atelier_update_provider.py')
    providers['health'] = str(root / 'scripts/atelier_health_provider.py')
    updated['providers'] = providers

    rendered = json.dumps(updated, indent=2) + '\n'
    if target.exists() and target.read_text() == rendered:
        print(f'Atelier config up to date: {target}')
        return target
    if dry_run:
        print(f'[dry-run] would write {target}')
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        backup(target)
    fd, tmp = tempfile.mkstemp(prefix='.atelier-config-', dir=target.parent)
    try:
        with os.fdopen(fd, 'w') as handle:
            handle.write(rendered)
        os.chmod(tmp, 0o600)
        os.replace(tmp, target)
    finally:
        Path(tmp).unlink(missing_ok=True)
    print(f'Wrote Atelier config: {target}')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--machine', choices=MACHINES, default=os.environ.get('HYPR_MACHINE'))
    parser.add_argument('--home')
    parser.add_argument('--config-home')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    write_config(
        home=args.home,
        config_home=args.config_home,
        machine=args.machine,
        dry_run=args.dry_run,
    )


if __name__ == '__main__':
    main()
