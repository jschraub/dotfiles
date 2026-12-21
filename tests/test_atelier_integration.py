"""Disposable end-to-end tests for standalone Atelier setup, theme contract, and machine migration."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def make_bare_atelier_repo(workdir):
    """Create a minimal realistic standalone Atelier bare git repo for offline fixture tests."""
    src = workdir / 'atelier-src'
    (src / 'shell/.config/quickshell/atelier').mkdir(parents=True)
    (src / 'shell/.config/quickshell/atelier/shell.qml').write_text('import Quickshell\nShellRoot {}\n')
    (src / 'bin/.local/bin').mkdir(parents=True)
    for name in ('desktop-shell', 'desktop-polkit', 'desktop-control', 'desktop-lock', 'atelier-keep-awake'):
        p = src / 'bin/.local/bin' / name
        p.write_text('#!/bin/sh\necho ok\n')
        p.chmod(0o755)
    (src / 'hypr/.local/share/atelier/hypr').mkdir(parents=True)
    (src / 'hypr/.local/share/atelier/hypr/display_controls.lua').write_text('return { version = 1 }\n')

    # Embed a realistic install.sh matching standalone Atelier's contract.
    install_sh = src / 'install.sh'
    real_atelier = Path(os.environ.get('ATELIER_FIXTURE_SOURCE', str(Path.home() / 'code/atelier')))
    if (real_atelier / 'install.sh').is_file():
        shutil.copy2(real_atelier / 'install.sh', install_sh)
    else:
        install_sh.write_text('''#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
MIGRATE_FROM=""
DRY_RUN=0
CHECK_ONLY=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        --check) CHECK_ONLY=1; shift ;;
        --migrate-from) MIGRATE_FROM="$2"; shift 2 ;;
        shell|ai|access) shift ;;
        *) shift ;;
    esac
done
if [[ $CHECK_ONLY -eq 1 ]]; then
    [[ "$(readlink -f "$HOME/.config/quickshell/atelier/shell.qml")" == "$(readlink -f "$SCRIPT_DIR/shell/.config/quickshell/atelier/shell.qml")" ]]
    exit $?
fi
if [[ -n "$MIGRATE_FROM" ]]; then
    old_root="$(readlink -m "$MIGRATE_FROM")"
    for target in "$HOME/.config/quickshell/atelier" "$HOME/.local/bin/desktop-shell" "$HOME/.local/bin/desktop-polkit" \
                  "$HOME/.local/bin/desktop-control" "$HOME/.local/bin/desktop-lock" "$HOME/.local/bin/dotfiles-keep-awake.sh" \
                  "$HOME/.config/hypr/display_controls.lua"; do
        if [[ -L "$target" ]]; then
            case "$(readlink -m "$target")" in "$old_root"/*|"$old_root")
                [[ $DRY_RUN -eq 1 ]] || rm -- "$target" ;;
            esac
        fi
    done
fi
[[ $DRY_RUN -eq 1 ]] && exit 0
for pkg in shell bin hypr; do
    stow -R --no-folding -t "$HOME" -d "$SCRIPT_DIR" "$pkg"
done
''')
        install_sh.chmod(0o755)

    env = dict(os.environ, GIT_AUTHOR_NAME='Test', GIT_AUTHOR_EMAIL='test@example.com',
               GIT_COMMITTER_NAME='Test', GIT_COMMITTER_EMAIL='test@example.com')
    subprocess.run(['git', '-C', str(src), 'init', '-b', 'main'], check=True, capture_output=True, env=env)
    subprocess.run(['git', '-C', str(src), 'add', '.'], check=True, capture_output=True, env=env)
    subprocess.run(['git', '-C', str(src), 'commit', '-m', 'init'], check=True, capture_output=True, env=env)
    bare = workdir / 'atelier.git'
    subprocess.run(['git', 'clone', '--bare', str(src), str(bare)], check=True, capture_output=True, env=env)
    return bare


@unittest.skipUnless(shutil.which('stow') and shutil.which('git'), 'stow and git required')
class AtelierIntegrationTest(unittest.TestCase):
    def test_from_scratch_fresh_home_install_wires_theme_and_providers(self):
        with tempfile.TemporaryDirectory(prefix='atelier-fresh-') as td:
            work = Path(td)
            home = work / 'home'
            home.mkdir()
            bare = make_bare_atelier_repo(work)
            atelier_dir = home / 'code/atelier'
            env = dict(
                os.environ,
                HOME=str(home),
                XDG_CONFIG_HOME=str(home / '.config'),
                ATELIER_REPO=str(bare),
                ATELIER_DIR=str(atelier_dir),
                HYPR_MACHINE='oki-mecha',
            )
            res = subprocess.run([str(ROOT / 'install-atelier.sh'), 'shell'],
                                 cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertTrue((atelier_dir / '.git').is_dir())
            self.assertEqual(
                (home / '.config/quickshell/atelier/shell.qml').resolve(),
                (atelier_dir / 'shell/.config/quickshell/atelier/shell.qml').resolve(),
            )
            self.assertEqual(
                (home / '.local/share/atelier/hypr/display_controls.lua').resolve(),
                (atelier_dir / 'hypr/.local/share/atelier/hypr/display_controls.lua').resolve(),
            )
            self.assertEqual(
                (home / '.config/atelier/theme.json').resolve(),
                (ROOT / 'atelier-theme/.config/atelier/theme.json').resolve(),
            )
            cfg = json.loads((home / '.config/atelier/config.json').read_text())
            self.assertEqual(cfg['version'], 1)
            self.assertEqual(cfg['wallpaper']['hyprpaperConfig'], '~/.config/hypr/hyprpaper-oki-mecha.conf')
            self.assertEqual(cfg['providers']['updates'], str((ROOT / 'scripts/atelier_update_provider.py').resolve()))
            self.assertEqual(cfg['providers']['health'], str((ROOT / 'scripts/atelier_health_provider.py').resolve()))
            revision = subprocess.check_output(['git', '-C', atelier_dir, 'rev-parse', 'HEAD'], text=True).strip()
            trace = work / 'git-trace'
            for requested, success in ((revision, True), ('0' * 40, False)):
                result = subprocess.run([str(ROOT / 'install-atelier.sh'), '--revision', requested, '--dry-run', 'shell'],
                                        cwd=ROOT, env=dict(env, GIT_TRACE=str(trace)), capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
            self.assertNotRegex(trace.read_text(), r'git (pull|fetch|merge)\b')

    def test_second_machine_migration_handles_live_and_dangling_dotfiles_links_and_preserves_dirty_checkout(self):
        with tempfile.TemporaryDirectory(prefix='atelier-migrate-') as td:
            work = Path(td)
            home = work / 'home'
            home.mkdir()
            bare = make_bare_atelier_repo(work)
            atelier_dir = home / 'code/atelier'

            # Simulate an existing machine with live + dangling dotfiles symlinks + foreign files
            (home / '.config/quickshell').mkdir(parents=True)
            (home / '.local/bin').mkdir(parents=True)
            (home / '.config/hypr').mkdir(parents=True)
            (home / '.config/quickshell/atelier').symlink_to(ROOT / 'quickshell/.config/quickshell/atelier')
            (home / '.local/bin/desktop-shell').symlink_to(ROOT / 'hyprland-common/.local/bin/nonexistent-post-phase4-desktop-shell')
            (home / '.local/bin/dotfiles-keep-awake.sh').symlink_to(ROOT / 'hyprland-common/.local/bin/dotfiles-keep-awake.sh')
            (home / '.config/hypr/display_controls.lua').symlink_to(ROOT / 'hyprland-common/.config/hypr/display_controls.lua')
            (home / '.config/xdg-terminals.list').symlink_to(ROOT / 'quickshell/.config/xdg-terminals.list')
            foreign = home / '.local/bin/personal-tool'
            foreign.write_text('#!/bin/sh\necho keep\n')

            # Verify Updater.is_legacy_atelier() recognizes the pre-migration machine
            sys.path.insert(0, str(ROOT / 'scripts'))
            try:
                from update_desktop import Updater
                updater = Updater(root=ROOT, home=home, hostname='mini-mecha')
                self.assertTrue(updater.is_legacy_atelier())
            finally:
                sys.path.pop(0)

            env = dict(
                os.environ,
                HOME=str(home),
                XDG_CONFIG_HOME=str(home / '.config'),
                ATELIER_REPO=str(bare),
                ATELIER_DIR=str(atelier_dir),
                HYPR_MACHINE='mini-mecha',
            )
            res = subprocess.run([str(ROOT / 'install-atelier.sh'), 'shell'],
                                 cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertFalse((home / '.config/xdg-terminals.list').is_symlink())
            self.assertFalse((home / '.local/bin/dotfiles-keep-awake.sh').is_symlink())
            self.assertFalse((home / '.config/hypr/display_controls.lua').is_symlink())
            self.assertTrue(foreign.is_file())
            self.assertEqual(
                (home / '.local/bin/desktop-shell').resolve(),
                (atelier_dir / 'bin/.local/bin/desktop-shell').resolve(),
            )

            # Verify Updater now recognizes standalone Atelier instead of legacy
            sys.path.insert(0, str(ROOT / 'scripts'))
            try:
                from update_desktop import Updater
                old_env = os.environ.get('ATELIER_DIR')
                os.environ['ATELIER_DIR'] = str(atelier_dir)
                try:
                    updater = Updater(root=ROOT, home=home, hostname='mini-mecha')
                    self.assertFalse(updater.is_legacy_atelier())
                    self.assertTrue(updater.is_standalone_atelier())
                finally:
                    if old_env is None:
                        os.environ.pop('ATELIER_DIR', None)
                    else:
                        os.environ['ATELIER_DIR'] = old_env
            finally:
                sys.path.pop(0)

            # Dirty checkout in ATELIER_DIR must not be clobbered on re-run
            marker = atelier_dir / 'shell/.config/quickshell/atelier/shell.qml'
            marker.write_text('// local edit\n')
            rerun = subprocess.run([str(ROOT / 'install-atelier.sh'), 'shell'],
                                   cwd=ROOT, env=env, capture_output=True, text=True)
            self.assertEqual(rerun.returncode, 0, rerun.stdout + rerun.stderr)
            self.assertIn('uncommitted changes', rerun.stdout)
            self.assertEqual(marker.read_text(), '// local edit\n')
