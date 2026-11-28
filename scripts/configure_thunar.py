#!/usr/bin/env python3
"""Apply managed Thunar preferences without replacing unrelated custom actions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET

from apply_theme import backup

ROOT = Path(__file__).resolve().parents[1]


def merge_actions(target, source):
    desired = ET.parse(source)
    current = ET.parse(target) if target.exists() else ET.ElementTree(ET.Element('actions'))
    if current.getroot().tag != 'actions':
        raise ValueError(f'Unexpected custom-action root in {target}')
    identifiers = {a.findtext('unique-id') for a in desired.getroot()}
    for action in list(current.getroot()):
        if action.findtext('unique-id') in identifiers:
            current.getroot().remove(action)
    for action in desired.getroot():
        if action.findtext('unique-id') == 'atelier-zed' and not shutil.which('zeditor'):
            action.find('command').text = 'zed %F'
        current.getroot().append(action)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        backup(target)
    current.write(target, encoding='utf-8', xml_declaration=True)


def main():
    for command in ('thunar', 'xfconf-query', 'xdg-mime'):
        if not shutil.which(command):
            raise SystemExit(f'Missing {command}; run ./setup-thunar.sh first')
    config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    actions = config / 'Thunar/uca.xml'
    # Parse before changing live preferences, so malformed local XML is preserved.
    if actions.exists():
        ET.parse(actions)
    result = subprocess.run(['xfconf-query', '-c', 'thunar', '-lv'],
                            capture_output=True, text=True)
    if result.stdout.strip():
        saved = config / 'Thunar/preferences.pre-atelier.txt'
        saved.parent.mkdir(parents=True, exist_ok=True)
        if saved.exists():
            backup(saved)
        saved.write_text(result.stdout)
    for key, (kind, value) in json.loads((ROOT / 'thunar/preferences.json').read_text()).items():
        command = ['xfconf-query', '-c', 'thunar', '-p', '/' + key]
        exists = subprocess.run(command, capture_output=True).returncode == 0
        subprocess.run(command + ([] if exists else ['--create', '--type', kind])
                       + ['--set', value], check=True)
    merge_actions(actions, ROOT / 'thunar/uca.xml')
    subprocess.run(['xdg-mime', 'default', 'thunar.desktop', 'inode/directory'], check=True)
    print('Thunar configured. Existing windows may need reopening to show new actions.')


if __name__ == '__main__':
    main()
