#!/usr/bin/env python3
"""Plan and apply routine desktop updates without running bootstrap handlers."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from check_setup import Audit, registry
from atelier_plugins import PluginInstall, PluginError

ACCESS_UI_FILES = (
    'Theme.qml', 'Label.qml', 'ActionButton.qml', 'SearchField.qml',
    'AccessIdentity.qml', 'AccessCard.qml', 'AccessScene.qml', 'LockController.qml',
    'GreeterController.qml', 'FingerprintPolicy.qml', 'atelier_config.py',
    'access_identity.py', 'fingerprint_monitor.py', 'fingerprint_state.py',
    'fingerprint_environment.py', 'GreetdTransport.qml', 'greetd_transport.py',
    'greetd_protocol.py', 'lock.qml', 'greeter.qml',
)


def greeter_config(source):
    old = 'hl.exec_cmd("regreet; hyprctl dispatch \'hl.dsp.exit()\'")'
    new = 'hl.exec_cmd("/usr/bin/qs -p /etc/atelier/access/greeter.qml; hyprctl dispatch \'hl.dsp.exit()\'")'
    if source.count(new) == 1 and old not in source:
        return source
    if source.count(old) != 1:
        raise ValueError('Greeter startup changed; review its compositor config before installing')
    return source.replace(old, new)

ROOT = Path(__file__).resolve().parents[1]
MACHINES = ('mini-mecha', 'oki-mecha')
# Match setup.sh safe_stow exactly. Git ignores are deliberately NOT a deploy
# allowlist: ignored credentials/backups still block if Stow could link them.
STOW_IGNORE = r'(^|/)__pycache__($|/)|\.py[co]$'


def stow_ignored(path):
    return bool(re.search(STOW_IGNORE, path))


# Anchors identify existing installations, not merely installed application packages.
ANCHORS = {
    'hyprland': ('hyprland-{machine}/.config/hypr/hyprland.lua',),
    'quickshell': ('quickshell/.config/quickshell/atelier/shell.qml',),
    'ghostty': ('ghostty/.config/ghostty/config',),
    'fish': ('fish/.config/fish/config.fish',),
    'backgrounds': ('backgrounds/.config/backgrounds',),
    'avatars': ('avatars/.config/avatars',),
    'zed': ('zed/.config/zed/themes/atelier-amber.json',),
    'opencode': ('opencode/.config/opencode',),
    'theme': ('desktop-theme/.themes/Atelier/gtk-3.0/gtk.css', 'gtk-4.0/.config/gtk-4.0/gtk.css', 'atelier-theme/.config/atelier/theme.json'),
    'casting': ('casting/.config/dotfiles/casting',),
    'keyring': ('keyring/.local/bin/desktop-keyring',),
}
SCRIPTS = {
    'hyprland': ('scripts/install_cursor.py',),
    'quickshell': ('install-atelier.sh', 'scripts/write_atelier_config.py', 'scripts/atelier_update_provider.py', 'scripts/atelier_health_provider.py'),
    'theme': ('theme/', 'atelier-theme/', 'scripts/apply_theme.py', 'scripts/render_theme.py', 'scripts/install_cursor.py', 'setup-theme.sh'),
    'zed': ('scripts/setup_zed.py', 'setup-zed.sh', 'scripts/apply_theme.py'),
    'keyring': ('scripts/setup-oo7.sh',),
}
MANUAL = ('setup-thunar.sh', 'scripts/configure_thunar.py', 'thunar/', 'setup-tty.sh', 'setup-cloudflare-skills.sh',
          'setup-mattpocock-skills.sh', 'install-greetd-regreet.sh', 'install-matrix.sh', 'install-pam-hyprlock.sh', 'install-upall-nopasswd.sh', 'pam-setup/', 'upall-setup/',
          'matrix-setup/', 'scripts/cleanup-atelier.sh')
SETUP_ACTIONS = {
    'setup-ai': dict(title='Set up AI runtime', prefixes=('install-atelier.sh',),
                     command='./setup.sh ai', reason='AI setup source changed. This is not a configuration audit.'),
    'setup-thunar': dict(title='Apply Thunar settings', prefixes=('thunar/', 'setup-thunar.sh', 'scripts/configure_thunar.py'),
                         command='./setup.sh thunar', reason='File-manager setup source changed. This is not a configuration audit.'),
}


class UpdateError(RuntimeError):
    pass


class Updater:
    def __init__(self, root=ROOT, home=None, system=Path('/'), hostname=None):
        self.root = root.resolve()
        self.home = Path.home() if home is None else home
        self.system = system
        self.hostname = socket.gethostname() if hostname is None else hostname
        self.non_interactive = False
        self.plugins = PluginInstall(self.home)

    def plugins_revision(self):
        if not self.plugins.managed:
            return None
        try:
            return self.plugins.revision()
        except PluginError as error:
            raise UpdateError(str(error)) from None

    def run(self, argv, *, capture=False, allowed=(0,), timeout=None):
        environment = dict(os.environ, GIT_OPTIONAL_LOCKS='0')
        if self.non_interactive:
            environment['GIT_TERMINAL_PROMPT'] = '0'
            environment['GIT_SSH_COMMAND'] = environment.get('GIT_SSH_COMMAND', shlex.quote(environment.get('GIT_SSH', 'ssh'))) + ' -oBatchMode=yes'
        result = subprocess.run([str(arg) for arg in argv], cwd=self.root, text=True,
                                capture_output=capture, env=environment,
                                stdin=subprocess.DEVNULL if self.non_interactive else None,
                                **({'timeout': timeout} if timeout is not None else {}))
        if result.returncode not in allowed:
            raise UpdateError(f'Command failed ({result.returncode}): {shlex.join(map(str, argv))}'
                              + (f'\n{result.stderr.strip()}' if capture else ''))
        return result

    def git(self, *args):
        return self.run(['git', *args], capture=True).stdout.strip()

    @property
    def atelier_dir(self):
        return Path(os.environ.get('ATELIER_DIR') or self.home / 'code/atelier').resolve()

    def atelier_git(self, *args):
        return self.git('-C', self.atelier_dir, *args)

    def atelier_revision(self):
        repo = self.atelier_dir
        if not (repo / '.git').exists() or self.atelier_git('rev-parse', '--show-toplevel') != str(repo):
            raise UpdateError('Standalone Atelier checkout required. Run ./install-atelier.sh --ensure-checkout first.')
        if (self.atelier_git('symbolic-ref', '--quiet', '--short', 'HEAD') != 'main'
                or self.atelier_git('rev-parse', '--abbrev-ref', '@{upstream}') != 'origin/main'):
            raise UpdateError('Atelier requires main tracking origin/main.')
        if self.atelier_git('status', '--porcelain', '--untracked-files=normal'):
            raise UpdateError('Atelier has local changes. Preserve them before updating.')
        other = self.atelier_git('ls-files', '--others', '-z', '--', 'shell', 'hypr', 'bin', 'access')
        if any(name and not stow_ignored(name) for name in other.split('\0')):
            raise UpdateError('Untracked files in Atelier deployment sources need manual review.')
        for name in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply'):
            if (repo / self.atelier_git('rev-parse', '--git-path', name)).exists():
                raise UpdateError('Finish the in-progress Atelier Git operation before updating.')
        return self.atelier_git('rev-parse', 'HEAD')

    def atelier_remote(self):
        ahead, behind = map(int, self.atelier_git('rev-list', '--left-right', '--count', 'HEAD...origin/main').split())
        return dict(cached=True, revision=self.atelier_git('rev-parse', 'origin/main'), ahead=ahead, behind=behind)

    def fetch_origins(self, timeout=None):
        self.atelier_revision()
        repos = [[], ['-C', self.atelier_dir]]
        if self.plugins_revision():
            repos.append(['-C', self.plugins.repo])
        deadline = time.monotonic() + timeout if timeout is not None else None
        for repo in repos:
            remaining = deadline - time.monotonic() if deadline is not None else None
            if remaining is not None and remaining <= 0:
                raise UpdateError('Repository check timed out.')
            self.run(['git', *repo, 'fetch', 'origin'], capture=True, timeout=remaining)

    def _symlink_targets_prefix(self, link_path, prefix):
        if not link_path.is_symlink():
            return False
        raw = os.readlink(link_path)
        target = Path(os.path.normpath(str(link_path.parent / raw)))
        root_norm = Path(os.path.normpath(str(prefix)))
        return target == root_norm or root_norm in target.parents

    def is_legacy_atelier(self):
        old_prefix = self.root / 'quickshell'
        shell_dir = self.home / '.config/quickshell/atelier'
        shell_qml = shell_dir / 'shell.qml'
        if self._symlink_targets_prefix(shell_dir, old_prefix) or self._symlink_targets_prefix(shell_qml, old_prefix):
            return True
        if shell_qml.exists() and shell_qml.resolve().is_relative_to(old_prefix.resolve()):
            return True
        return False

    def is_standalone_atelier(self):
        atelier = self.atelier_dir
        expected = atelier / 'shell/.config/quickshell/atelier/shell.qml'
        target = self.home / '.config/quickshell/atelier/shell.qml'
        if not expected.is_file() or not target.exists():
            return False
        return target.resolve() == expected.resolve()

    def preflight(self, requested=None):
        if self.git('rev-parse', '--show-toplevel') != str(self.root):
            raise UpdateError('Run from the primary dotfiles checkout, not a nested repository.')
        if self.git('status', '--porcelain', '--untracked-files=no'):
            raise UpdateError('Tracked files have local changes. Commit or preserve them yourself; nothing was stashed/reset.')
        for name in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply'):
            path = Path(self.git('rev-parse', '--git-path', name))
            if (self.root / path).exists():
                raise UpdateError('Finish the in-progress Git operation before updating.')
        branch = self.git('symbolic-ref', '--quiet', '--short', 'HEAD')
        if branch != 'main' or self.git('rev-parse', '--abbrev-ref', '@{upstream}') != 'origin/main':
            raise UpdateError('Routine updates require main tracking origin/main; no branches are switched automatically.')
        config = Path(os.environ.get('XDG_CONFIG_HOME') or self.home / '.config')
        if config != self.home / '.config':
            raise UpdateError('Custom XDG_CONFIG_HOME needs explicit setup; routine Stow updates target ~/.config.')
        installed = []
        target = config / 'hypr/hyprland.lua'
        for machine in MACHINES:
            source = self.root / f'hyprland-{machine}/.config/hypr/hyprland.lua'
            if target.resolve() == source.resolve():
                installed.append(machine)
        host = next((name for name in MACHINES if name == self.hostname), None)
        choices = {name for name in [requested, host, *installed] if name}
        if len(choices) != 1 or not choices.issubset(MACHINES):
            raise UpdateError('Machine profile is unknown or disagrees with hostname/installed links. Resolve it before updating.')
        machine = choices.pop()
        if installed != [machine]:
            raise UpdateError('The machine profile is not linked to this checkout. Use setup.sh for initial installation.')
        entries = registry(self.root)
        items = []
        for item, anchors in ANCHORS.items():
            if item == 'quickshell':
                if self.is_standalone_atelier() or self.is_legacy_atelier():
                    items.append(item)
                continue
            for anchor in anchors:
                relative = Path(anchor.format(machine=machine))
                source = self.root / relative
                target = self.home / Path(*relative.parts[1:])
                # An application directory may be a real Stow merge directory.
                owned = source.exists() and target.resolve() == source.resolve()
                if source.is_dir() and target.is_dir() and not owned:
                    owned = any((target / file.relative_to(source)).resolve() == file.resolve()
                                for file in source.rglob('*') if file.is_file())
                if owned:
                    items.append(item)
                    break
        if not {'hyprland', 'quickshell', 'theme'}.issubset(items):
            raise UpdateError('An installed Atelier desktop/theme is required. Use setup.sh for initial installation.')
        packages = self.stow_packages(items, entries, machine)
        # Include ignored files too: Stow does not use Git's ignore rules.
        untracked = self.git('ls-files', '--others', '-z').split('\0')
        unsafe = [name for name in untracked if name and name.split('/')[0] in packages and not stow_ignored(name)]
        if unsafe:
            raise UpdateError('Untracked files inside managed Stow sources could be installed; move them aside first:\n' + '\n'.join(unsafe))
        return machine, items, entries

    @staticmethod
    def stow_packages(items, entries, machine):
        packages = []
        for item in items:
            packages.extend(entries[item][1])
            if item == 'hyprland':
                packages.extend(['editor', 'hyprland-common', f'hyprland-{machine}'])
        return list(dict.fromkeys(packages))

    def state_path(self, machine):
        base = Path(os.environ.get('XDG_STATE_HOME') or self.home / '.local/state')
        key = hashlib.sha256(str(self.root).encode()).hexdigest()[:16]
        return base / 'atelier/updates' / f'{machine}-{key}.json'

    def setup_state_path(self, machine):
        path = self.state_path(machine)
        return path.with_name(path.stem + '.setups.json')

    def setup_source_digest(self, action):
        if action not in SETUP_ACTIONS:
            raise UpdateError('Unsupported setup action.')
        sources = (*SETUP_ACTIONS[action]['prefixes'], 'setup.sh')
        if action == 'setup-thunar':
            sources += ('scripts/apply_theme.py', 'scripts/render_theme.py', 'theme/')
        files = self.git('ls-files', '-z', '--', *sources).split('\0')
        digest = hashlib.sha256()
        if action == 'setup-ai':
            self.atelier_revision()
            digest.update(self.atelier_git('ls-tree', 'HEAD', '--', 'ai', 'install.sh').encode())
        for name in sorted(filter(None, files)):
            file = self.root / name
            content = os.readlink(file).encode() if file.is_symlink() else file.read_bytes()
            digest.update(name.encode() + b'\0' + str(len(content)).encode() + b'\0' + content)
        return digest.hexdigest()

    def setup_completions(self, machine):
        path = self.setup_state_path(machine)
        if path.is_symlink():
            raise UpdateError(f'Setup completion record is a symlink: {path}. It was not overwritten.')
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text())
            if (data['version'] != 1 or data['machine'] != machine or data['checkout'] != str(self.root)
                    or not isinstance(data['actions'], dict)):
                raise ValueError()
            for action, receipt in data['actions'].items():
                if (action not in SETUP_ACTIONS or not isinstance(receipt, dict)
                        or not isinstance(receipt.get('digest'), str) or len(receipt['digest']) != 64
                        or any(c not in '0123456789abcdef' for c in receipt['digest'])
                        or not isinstance(receipt.get('completed_at'), str)):
                    raise ValueError()
            return data['actions']
        except (ValueError, KeyError, TypeError):
            raise UpdateError(f'Invalid setup completion record: {path}. It was not overwritten.') from None

    def record_setup_success(self, machine, action, expected_digest):
        # Called only after a zero exit status, while the terminal holds the update lock.
        self.preflight(machine)
        if self.setup_source_digest(action) != expected_digest:
            raise UpdateError('Setup sources changed during installation. Completion was not recorded.')
        actions = self.setup_completions(machine)
        actions[action] = dict(digest=expected_digest, completed_at=datetime.now(timezone.utc).isoformat())
        path = self.setup_state_path(machine)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix='.setup-', dir=path.parent)
        try:
            with os.fdopen(descriptor, 'w') as output:
                json.dump(dict(version=1, machine=machine, checkout=str(self.root), actions=actions), output, indent=2)
                output.write('\n')
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def deployment(self, machine):
        path = self.state_path(machine)
        if path.is_symlink():
            raise UpdateError('Deployment record is a symlink. Review it manually.')
        if not path.exists():
            return {}
        try:
            state = json.loads(path.read_text())
            revision = state['revision']
            if (state['machine'] != machine or state['checkout'] != str(self.root)
                    or len(revision) != 40 or any(c not in '0123456789abcdef' for c in revision)):
                raise ValueError()
            items = state.get('items', [])
            if not isinstance(items, list) or any(not isinstance(item, str) or item not in ANCHORS for item in items):
                raise ValueError()
            self.git('cat-file', '-e', revision + '^{commit}')
            if self.run(['git', 'merge-base', '--is-ancestor', revision, 'HEAD'], capture=True, allowed=(0, 1)).returncode:
                raise ValueError()
            if not isinstance(state.get('checks', {}), dict) or type(state.get('access_verified', False)) is not bool:
                raise ValueError()
            if 'atelier_revision' in state or 'atelier_checkout' in state or state.get('access_verified'):
                previous = state['atelier_revision']
                if (state['atelier_checkout'] != str(self.atelier_dir)
                        or not re.fullmatch('[0-9a-f]{40}', previous)
                        or self.run(['git', '-C', self.atelier_dir, 'merge-base', '--is-ancestor', previous, 'HEAD'],
                                    capture=True, allowed=(0, 1)).returncode):
                    raise ValueError()
            if 'plugins_revision' in state or 'plugins_checkout' in state:
                previous = state['plugins_revision']
                if (not self.plugins.managed or state['plugins_checkout'] != str(self.plugins.repo)
                        or not re.fullmatch('[0-9a-f]{40}', previous)
                        or self.run(['git', '-C', self.plugins.repo, 'merge-base', '--is-ancestor', previous, 'HEAD'],
                                    capture=True, allowed=(0, 1)).returncode):
                    raise ValueError()
            return state
        except (ValueError, KeyError, TypeError, UpdateError):
            raise UpdateError(f'Invalid/unrelated success record: {path}. Inspect it; it was not overwritten.') from None

    @staticmethod
    def access_baseline(record):
        if record.get('access_verified') is True and record.get('checks', {}).get('installed_scope') == 'passed':
            return record.get('atelier_revision')
        return None

    def access_install_command(self):
        cmd = [
            'sudo', sys.executable, '-B', str(self.atelier_dir / 'access/install_access.py'),
            '--account', pwd.getpwuid(os.getuid()).pw_name,
            '--greeter-hyprland', str(self.root / 'greetd-setup/etc/greetd/hyprland.lua'),
            '--background', str(self.root / 'backgrounds/.config/backgrounds/tolkien/balrog.jpg'),
            '--avatar', str(self.root / 'greetd-setup/greeter-avatar.png'),
        ]
        theme_json = self.root / 'atelier-theme/.config/atelier/theme.json'
        if theme_json.is_file():
            cmd.extend(['--theme', str(theme_json)])
        return cmd

    def access_files(self):
        atelier = self.atelier_dir
        files = {}
        ui = atelier / 'shell/.config/quickshell/atelier'
        auth = atelier / 'access/auth-setup'
        if (auth / 'qmldir').is_file():
            for name in ACCESS_UI_FILES:
                files[ui / name] = '/etc/atelier/access/' + name
            files.update({
                auth / 'qmldir': '/etc/atelier/access/qmldir',
                auth / 'pam/atelier-lock': '/etc/pam.d/atelier-lock',
                auth / 'pam/atelier-fingerprint': '/etc/pam.d/atelier-fingerprint',
                auth / 'pam/atelier-login': '/etc/pam.d/atelier-login',
                auth / 'pam-method/pam_atelier_method.c': '/etc/atelier/access/pam_atelier_method.c',
                atelier / 'access/build_auth_method.py': '/etc/atelier/access/auth_method_build.py',
            })
            pam = self.system / 'etc/pam.d/greetd'
            if pam.is_file() and any(line.split() == ['auth', 'substack', 'atelier-login'] for line in pam.read_text().splitlines()):
                files[auth / 'pam/greetd'] = '/etc/pam.d/greetd'
        files.update({
            self.root / 'backgrounds/.config/backgrounds/tolkien/balrog.jpg': '/usr/share/atelier/access/background.jpg',
            self.root / 'greetd-setup/greeter-avatar.png': f'/usr/share/atelier/access/avatars/{os.getuid()}.png',
            self.root / 'greetd-setup/etc/greetd/hyprland.lua': '/etc/greetd/atelier-hyprland.lua',
        })
        theme_json = self.root / 'atelier-theme/.config/atelier/theme.json'
        if theme_json.is_file():
            files[theme_json] = '/etc/atelier/access/theme.json'
        return files

    def access_status(self, atelier_baseline=None):
        staged = (self.system / 'etc/atelier/access').is_dir()
        if not staged:
            return False, []
        if not (self.atelier_dir / 'access/auth-setup/qmldir').is_file():
            raise UpdateError('Atelier Access sources missing. Review the standalone checkout.')
        differences = []
        pam_dir = self.atelier_dir / 'access/auth-setup/pam'
        for source, destination in self.access_files().items():
            expected = source.read_bytes()
            if source == self.root / 'greetd-setup/etc/greetd/hyprland.lua':
                expected = greeter_config(expected.decode()).encode()
            target = self.system / destination.lstrip('/')
            if target.is_symlink() or not target.is_file() or target.read_bytes() != expected:
                if source.parent == pam_dir and (target.exists() or target.is_symlink()):
                    previous = None
                    if atelier_baseline and source.name != 'greetd':
                        rev = subprocess.run(['git', '-C', str(self.atelier_dir), 'show',
                                              f'{atelier_baseline}:{source.relative_to(self.atelier_dir)}'],
                                             capture_output=True)
                        if rev.returncode == 0:
                            previous = rev.stdout
                    if target.is_symlink() or not target.is_file() or target.read_bytes() != previous:
                        raise UpdateError(f'Local/unknown PAM policy differs: {destination}. Review it manually; routine updates will not overwrite it.')
                differences.append(destination)
        pam = self.system / 'etc/pam.d/greetd'
        if pam.is_file() and any(line.split() == ['auth', 'substack', 'atelier-login'] for line in pam.read_text().splitlines()):
            module = self.system / 'usr/lib/security/pam_atelier_method.so'
            stamp = self.system / 'etc/atelier/access/pam-method.sha256'
            if (module.is_symlink() or not module.is_file() or not stamp.is_file()
                    or hashlib.sha256(module.read_bytes()).hexdigest() != stamp.read_text().strip()):
                differences.append('/usr/lib/security/pam_atelier_method.so')
        return True, differences

    def missing_packages(self, items, entries):
        dependencies = ['stow']
        for item in items:
            dependencies.extend(entries[item][0])
        selector = self.home / '.config/dotfiles/lock-screen'
        if selector.is_file() and selector.read_text().strip() == 'atelier':
            dependencies = [name for name in dependencies if name != 'hyprlock']
        keyring = self.home / '.config/dotfiles/keyring'
        if keyring.is_file() and keyring.read_text().strip() == 'oo7':
            dependencies = [name for name in dependencies if name != 'gnome-keyring']
        if (self.system / 'etc/atelier/access').is_dir():
            dependencies.extend(entries['access'][0])
        dependencies = list(dict.fromkeys(dependencies))
        result = self.run(['pacman', '-T', *dependencies], capture=True, allowed=(0, 127))
        missing = result.stdout.splitlines()
        if any(name not in dependencies for name in missing) or bool(missing) != (result.returncode == 127):
            raise UpdateError('Unexpected dependency query response; no packages were installed.')
        return missing

    def plan(self, machine, items, entries, *, atelier_revision=None):
        revision = self.git('rev-parse', 'HEAD')
        record = self.deployment(machine)
        baseline = record.get('revision')
        previous_items = record.get('items', [])
        atelier_revision = atelier_revision or self.atelier_revision()
        atelier_baseline = record.get('atelier_revision')
        plugins_revision = self.plugins_revision()
        plugins_baseline = record.get('plugins_revision')
        changes = self.git('diff', '--name-only', '-z', baseline, revision).split('\0') if baseline else []
        changes = [path for path in changes if path]
        selected = []
        atelier_migrate = self.is_legacy_atelier()
        for item in items:
            prefixes = tuple(package + '/' for package in self.stow_packages([item], entries, machine)) + SCRIPTS.get(item, ())
            if (item not in previous_items or 'setup.sh' in changes
                    or (item == 'quickshell' and (atelier_migrate or atelier_revision != atelier_baseline))
                    or any(path.startswith(prefixes) for path in changes)):
                selected.append(item)
        pam_baseline = self.access_baseline(record)
        staged, access = self.access_status(pam_baseline)
        if plugins_revision and plugins_revision != plugins_baseline:
            selected.append('plugins')
        missing = self.missing_packages(items + (['plugins'] if plugins_revision else []), entries)
        manual = [path for path in changes if path.startswith(MANUAL) or path.endswith('/fish_plugins')]
        return dict(machine=machine, revision=revision, baseline=baseline, changes=changes,
                    items=items, selected=selected, stow=self.stow_packages(selected, entries, machine),
                    missing=missing, staged=staged, access=access, manual=manual,
                    atelier_migrate=atelier_migrate, atelier_revision=atelier_revision,
                    atelier_baseline=atelier_baseline, pam_baseline=pam_baseline,
                    plugins_revision=plugins_revision, plugins_baseline=plugins_baseline,
                    last_verified_at=record.get('verified_at'), checks=record.get('checks', {}))

    def show(self, plan):
        print(f"\nMachine: {plan['machine']}\nCheckout: {self.root}")
        ahead, behind = self.git('rev-list', '--left-right', '--count', 'HEAD...origin/main').split()
        print(f'Cached origin/main: {ahead} local-only, {behind} incoming commits')
        print(f"Atelier: {(plan['atelier_baseline'] or 'unverified')[:12]} → {plan['atelier_revision'][:12]}")
        if plan['plugins_revision']:
            print(f"Plugins: {(plan['plugins_baseline'] or 'unverified')[:12]} → {plan['plugins_revision'][:12]}")
        print('Baseline: ' + (plan['baseline'][:12] if plan['baseline'] else 'first update; reconcile installed configuration once'))
        if plan['baseline'] and plan['baseline'] != plan['revision']:
            print(self.git('log', '--oneline', plan['baseline'] + '..' + plan['revision']))
        print('Installed scope: ' + ' '.join(plan['items']))
        print('Refresh: ' + (' '.join(plan['selected']) or 'no source changes'))
        print('Restow: ' + (' '.join(plan['stow']) or 'none'))
        print('Required packages: ' + (' '.join(plan['missing']) or 'already satisfied'))
        print('Root-owned authentication bundle: ' + ('approval required' if plan['access'] else 'matches' if plan['staged'] else 'not migrated; activation wizard remains separate'))
        for path in plan['access']:
            print('  Refresh copy: ' + path)
        for path in plan['manual']:
            print('  Manual review (bootstrap/policy not executed): ' + path)
        print('No full system upgrade, package cleanup, Fisher update, authentication activation, logout or reboot.')

    def status(self, requested=None):
        """Inspect cached metadata; never fetch, deploy, lock or record success."""
        revision = self.git('rev-parse', 'HEAD')
        status = dict(version=1, checkout=str(self.root), checkout_revision=revision,
                      machine=None, last_verified_revision=None, last_verified_checked=False,
                      remote=dict(cached=True),
                      incoming_changes=[], local_changes=[], installed_items=[],
                      atelier_incoming_changes=[], atelier_local_changes=[],
                      refresh=[], manual_steps=[], setup_options=[], blockers=[], can_check=False, can_update=False,
                      missing_dependencies=[], authentication_refresh_required=False,
                      update_active=False, last_verified_at=None, checks={})
        try:
            remote = self.git('rev-parse', 'origin/main')
            ahead, behind = map(int, self.git('rev-list', '--left-right', '--count', 'HEAD...origin/main').split())
            status['remote'].update(revision=remote, ahead=ahead, behind=behind)
            if behind:
                status['incoming_changes'] = self.git('diff', '--name-only', 'HEAD...origin/main').splitlines()
            if ahead:
                status['blockers'].append('Local main is ahead of or diverged from cached origin/main; resolve it manually.')
        except UpdateError:
            status['blockers'].append('Cached origin/main is unavailable; no network check was attempted.')
        try:
            machine, items, entries = self.preflight(requested)
            status.update(machine=machine, installed_items=items)
            status.update(atelier_revision=self.atelier_revision(), can_check=True)
            status['atelier_remote'] = self.atelier_remote()
            if status['atelier_remote']['ahead']:
                status['blockers'].append('Atelier main is ahead of or diverged from cached origin/main.')
            if status['atelier_remote']['behind']:
                status['atelier_incoming_changes'] = self.atelier_git('diff', '--name-only', 'HEAD...origin/main').splitlines()
            plan = self.plan(machine, items, entries, atelier_revision=status['atelier_revision'])
            status.update(atelier_last_verified_revision=plan['atelier_baseline'])
            if plan['plugins_revision']:
                status.update(plugins_revision=plan['plugins_revision'],
                              plugins_last_verified_revision=plan['plugins_baseline'],
                              plugins_remote=self.plugins.remote())
                if status['plugins_remote']['ahead']:
                    status['blockers'].append('Atelier plugins are ahead of or diverged from cached origin/main.')
            if plan['atelier_baseline']:
                status['atelier_local_changes'] = self.atelier_git('diff', '--name-only', plan['atelier_baseline'],
                                                                   plan['atelier_revision']).splitlines()
            status.update(last_verified_revision=plan['baseline'], last_verified_checked=True, local_changes=plan['changes'],
                          refresh=plan['selected'], missing_dependencies=plan['missing'],
                          authentication_refresh_required=bool(plan['access']),
                          can_update=not status['blockers'])
            status.update(last_verified_at=plan['last_verified_at'], checks=plan['checks'])
            lock_path = self.state_path(machine).with_suffix('.lock')
            if lock_path.is_file():
                with lock_path.open('r') as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        status.update(update_active=True, can_update=False, can_check=False)
                        status['blockers'].append('Another desktop updater is running.')
            if plan['missing']:
                status['blockers'].append('Missing dependencies: ' + ' '.join(plan['missing']))
            if plan['access']:
                status['blockers'].append('Root-owned authentication bundle needs separate interactive approval.')
        except (UpdateError, OSError, ValueError) as error:
            status['blockers'].append(str(error))
        incoming = status['incoming_changes'] + ['atelier/' + name for name in status['atelier_incoming_changes']]
        changed = set(incoming + status['local_changes'] + ['atelier/' + name for name in status['atelier_local_changes']])
        completions = {}
        try:
            if status['machine']:
                completions = self.setup_completions(status['machine'])
        except (UpdateError, OSError) as error:
            status['blockers'].append(str(error))
            status['can_update'] = False
        completed_prefixes = []
        for action, spec in SETUP_ACTIONS.items():
            prefixes = spec['prefixes'] + (('atelier/ai/', 'atelier/install.sh') if action == 'setup-ai' else ())
            paths = sorted(path for path in changed if path.startswith(prefixes))
            ready = status['last_verified_checked'] and not any(path == 'setup.sh' or path.startswith(prefixes) for path in incoming)
            receipt = completions.get(action)
            completed = bool(receipt and ready and receipt['digest'] == self.setup_source_digest(action))
            pending = not completed and bool(paths or receipt)
            if completed:
                completed_prefixes.extend(prefixes)
            option = dict(id=action, title=spec['title'], command=spec['command'],
                          reason=spec['reason'] if pending else 'Optional setup, not a drift warning. Install or reapply these settings from this checkout.',
                          paths=paths, ready=ready, pending=pending, completed=completed,
                          completed_at=receipt['completed_at'] if completed else None)
            status['setup_options'].append(option)
            if pending:
                status['manual_steps'].append(option)
        status['manual_review'] = sorted(path for path in changed
            if (path.startswith(MANUAL) or path.endswith('/fish_plugins'))
            and not path.startswith(tuple(completed_prefixes)))
        status['verified_current_checkout'] = bool(status['last_verified_revision'] == revision
            and status.get('plugins_revision') == status.get('plugins_last_verified_revision')
            and status.get('atelier_last_verified_revision') == status.get('atelier_revision') and not status['blockers'])
        return status

    @staticmethod
    def show_status(status):
        print('READ ONLY: cached origin/main, not a live network check. No files or services changed.')
        print('Checkout revision: ' + status['checkout_revision'][:12])
        if status.get('plugins_revision'):
            print('Plugins checkout: ' + status['plugins_revision'][:12] + ', last verified: '
                  + (status.get('plugins_last_verified_revision') or 'unknown')[:12]
                  + f", {status['plugins_remote']['behind']} incoming")
        if status.get('atelier_revision'):
            print('Atelier checkout: ' + status['atelier_revision'][:12] + ', last verified: '
                  + (status.get('atelier_last_verified_revision') or 'unknown')[:12]
                  + f", {status.get('atelier_remote', {}).get('behind', 'unknown')} incoming")
        print('Last verified deployment: ' + (status['last_verified_revision'] or (
            'none recorded' if status['last_verified_checked'] else 'unknown (inspection blocked)')))
        print('Linked files can reload before deployment is verified; these revisions are not interchangeable.')
        remote = status['remote']
        if 'revision' in remote:
            print(f"Cached origin/main: {remote['revision'][:12]}, {remote['ahead']} local-only, {remote['behind']} incoming")
        print('Refresh pending: ' + (' '.join(status['refresh']) or 'none identified'))
        for path in status['incoming_changes']:
            print('  Cached incoming change: ' + path)
        for path in status['atelier_incoming_changes']:
            print('  Cached Atelier change: ' + path)
        for step in status['manual_steps']:
            print(f"Manual step after pulling, review first: {step['command']} ({step['reason']})")
        for path in status['manual_review']:
            print('  Manual review: ' + path)
        for reason in status['blockers']:
            print('Needs attention: ' + reason)
        print('To fetch and deploy with validation/audit: ./update.sh')

    def validate(self):
        self.run([sys.executable, '-B', 'scripts/render_theme.py', '--check'])
        self.run(['Hyprland', '--verify-config', '-c', self.home / '.config/hypr/hyprland.lua'])

    def simulate_stow(self, packages):
        if packages:
            if not shutil.which('stow'):
                print('Stow simulation deferred until its missing dependency is installed.')
                return
            self.run(['stow', '--simulate', '--restow', '--no-folding', '--ignore=' + STOW_IGNORE, '--dir', self.root,
                      '--target', self.home, *packages], capture=True)

    def audit(self, plan):
        class UpdateAudit(Audit):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.blocking_unknown = []

            def report(self, state, label, detail=''):
                super().report(state, label, detail)
                if state == 'UNKNOWN' and label not in ('runtime appearance', 'authentication runtime', 'Fish plugins', 'casting runtime', 'keyring runtime', 'Weather location', 'Codex CLI'):
                    self.blocking_unknown.append(label)

        audit = UpdateAudit(root=self.root, home=self.home, machine=plan['machine'])
        entries = registry(self.root)
        audit.packages(['stow'])
        for item in plan['items'] + (['access'] if plan['staged'] else []):
            audit.item(item, entries)
        if plan['plugins_revision']:
            audit.item('plugins', entries)
        print('\nAudit: ' + ', '.join(f'{audit.counts[state]} {state}' for state in ('OK', 'DRIFT', 'UNKNOWN')))
        if audit.counts['DRIFT'] or audit.blocking_unknown:
            raise UpdateError('Audit needs attention. No success revision was recorded; rerun after resolving it.')

    def verify_sources(self, plan, when):
        if (self.git('rev-parse', 'HEAD') != plan['revision'] or self.git('status', '--porcelain', '--untracked-files=no')
                or self.plugins_revision() != plan['plugins_revision']
                or self.atelier_revision() != plan['atelier_revision']):
            raise UpdateError(f'Checkout changed {when}. Rerun; no success revision recorded.')

    def apply(self, plan):
        checks = dict(configuration='not-tested', installed_scope='not-tested',
                      hyprland_runtime='not-tested', quickshell='not-tested',
                      hardware_and_authentication='manual')
        if self.non_interactive and (plan['missing'] or plan['access']):
            raise UpdateError('Non-interactive update needs new dependencies or a privileged authentication refresh. '
                              'Run ./update.sh interactively to review/approve it. No success revision recorded.')
        self.verify_sources(plan, 'after planning')
        self.simulate_stow(plan['stow'])
        if plan['missing']:
            helper = next((name for name in ('paru', 'yay') if shutil.which(name)), None)
            self.run(([helper] if helper else ['sudo', 'pacman']) + ['-S', '--needed', *plan['missing']])
            remaining = self.missing_packages(plan['items'] + (['plugins'] if plan['plugins_revision'] else []), registry(self.root))
            if remaining:
                raise UpdateError('Required dependencies are still unsatisfied: ' + ' '.join(remaining))
        self.simulate_stow(plan['stow'])
        if plan['stow']:
            self.run(['stow', '--restow', '--no-folding', '--ignore=' + STOW_IGNORE,
                      '--dir', self.root, '--target', self.home, *plan['stow']])
        if 'quickshell' in plan['selected']:
            self.run(['bash', str(self.root / 'install-atelier.sh'), '--machine', plan['machine'],
                      '--revision', plan['atelier_revision'], 'shell'])
        if 'theme' in plan['selected']:
            self.run([sys.executable, '-B', 'scripts/apply_theme.py'])
        elif 'hyprland' in plan['selected']:
            self.run([sys.executable, '-B', 'scripts/install_cursor.py'])
        if 'zed' in plan['selected']:
            self.run([sys.executable, '-B', 'scripts/setup_zed.py', '--no-runtime'])
        if 'keyring' in plan['selected']:
            self.run([self.home / '.local/bin/desktop-keyring', 'refresh'])
        if plan['access']:
            if not confirm('Refresh the listed root-owned UI/PAM/assets with sudo? Existing differing copies are backed up. Selection is unchanged.'):
                raise UpdateError('Authentication refresh deferred. No success revision recorded; rerun when ready.')
            self.verify_sources(plan, 'during authentication review')
            if self.access_status(plan['pam_baseline']) != (True, plan['access']):
                raise UpdateError('Authentication bundle changed during review. Review a new plan.')
            self.run(self.access_install_command())
        self.validate()
        checks['configuration'] = 'passed'
        if os.environ.get('HYPRLAND_INSTANCE_SIGNATURE') and any(item in plan['selected'] for item in ('hyprland', 'quickshell')):
            self.run(['hyprctl', 'reload'])
            errors = self.run(['hyprctl', 'configerrors'], capture=True).stdout.strip()
            if errors:
                raise UpdateError('Hyprland reports configuration errors; no success revision recorded.\n' + errors)
            checks['hyprland_runtime'] = 'passed'
        if os.environ.get('WAYLAND_DISPLAY'):
            # Health-only IPC: never kill/restart the shell or an authentication process.
            if self.run(['qs', 'ipc', '-c', 'atelier', 'call', 'shell', 'health'], capture=True).stdout.strip() != 'ready':
                raise UpdateError('Atelier is not ready. Inspect qs log -c atelier; no success revision recorded.')
            checks['quickshell'] = 'passed'
        self.audit(plan)
        if plan['plugins_revision']:
            self.plugins.validate_files()
            checks['plugins'] = 'passed'
        checks['installed_scope'] = 'passed'
        self.verify_sources(plan, 'during the update')
        path = self.state_path(plan['machine'])
        data = dict(version=1, machine=plan['machine'], checkout=str(self.root),
                    revision=plan['revision'], items=plan['items'],
                    atelier_checkout=str(self.atelier_dir), atelier_revision=plan['atelier_revision'],
                    access_verified=plan['staged'],
                    verified_at=datetime.now(timezone.utc).isoformat(), checks=checks)
        if plan['plugins_revision']:
            data.update(plugins_checkout=str(self.plugins.repo), plugins_revision=plan['plugins_revision'])
        descriptor, temporary = tempfile.mkstemp(prefix='.update-', dir=path.parent)
        try:
            with os.fdopen(descriptor, 'w') as output:
                json.dump(data, output, indent=2)
                output.write('\n')
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        print(f"\nUpdated successfully to {plan['revision'][:12]}. Record: {path}")
        print('Open a new Fish shell; reopen GTK/editor/browser apps if their configuration changed.')
        if plan['access']:
            print('Manually test password/fingerprint unlock, all displays, resume and a fresh login. No session was restarted.')
        for path in plan['manual']:
            print('Manual follow-up: ' + path)


class UpdateController:
    """UI boundary: cached reads, explicit fetch, and a reviewed terminal handoff."""
    def __init__(self, updater, spawn=subprocess.Popen, setup_manager=None):
        self.updater = updater
        self.updater.non_interactive = True
        self.spawn = spawn
        self.terminal = None
        self.checked_at = None
        if setup_manager is None:
            from desktop_setup import SetupManager
            setup_manager = SetupManager(root=updater.root, home=updater.home,
                                         system=updater.system, hostname=updater.hostname)
        self.setup_manager = setup_manager
        self.setup_audit = None

    def snapshot(self, message=""):
        active = self.terminal is not None and self.terminal.poll() is None
        if self.terminal is not None and not active:
            self.terminal = None
            message = message or "Update terminal closed. Check the verified deployment below; terminal exit alone does not prove success."
        status = self.updater.status()
        if not active and not status['update_active']:
            from desktop_setup import SetupError
            try:
                self.setup_audit = dict(available=True, **self.setup_manager.inspect())
                try:
                    self.setup_manager.validate_checkout()
                    self.setup_audit['can_apply'] = bool(self.setup_audit['repair_items'] or self.setup_audit['retired_installed']
                                                        or self.setup_audit.get('native_refresh'))
                except SetupError as error:
                    self.setup_audit.update(can_apply=False, apply_blocker=str(error))
            except (SetupError, OSError) as error:
                self.setup_audit = dict(available=False, can_apply=False, error=str(error))
        return dict(status=status, setup_audit=self.setup_audit or dict(available=False, can_apply=False,
                    error='An update is active. Reaudit after it finishes.'), checked_at=self.checked_at,
                    terminal_active=active, message=message)

    def handle(self, action):
        if action == 'status':
            return self.snapshot()
        if action == 'check':
            if self.terminal is not None and self.terminal.poll() is None:
                raise UpdateError('Finish the open update terminal before checking again.')
            machine, _, _ = self.updater.preflight()
            with update_lock(self.updater.state_path(machine)):
                try:
                    self.updater.fetch_origins(timeout=45)
                except (UpdateError, subprocess.TimeoutExpired):
                    raise UpdateError('Could not fetch origin/main. Check network or Git authentication in a terminal. Nothing was installed or retried.') from None
            self.checked_at = datetime.now(timezone.utc).isoformat()
            from desktop_setup import SetupError
            from matrix_releases import ReleaseError
            message = "Fetched origin/main for all managed desktop repositories. Nothing was installed."
            try:
                release = self.setup_manager.check_updates()
                if release:
                    message += " Checked Matrix Studio package updates."
            except (SetupError, ReleaseError, OSError) as error:
                message += " Matrix Studio check: " + str(error)
            return self.snapshot(message)
        if action == 'configure-setup':
            from desktop_setup import SetupError
            try:
                profile = self.setup_manager.configure()
            except SetupError as error:
                raise UpdateError(str(error)) from None
            self.spawn([str(self.updater.root / 'editor/.local/bin/desktop-editor'), str(profile)],
                       cwd=self.updater.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, start_new_session=True)
            return self.snapshot('Machine preferences opened. Save, then refresh the setup audit.')
        if action == 'apply-setup':
            from desktop_setup import SetupError
            if self.terminal is not None and self.terminal.poll() is None:
                raise UpdateError('An update terminal is already open. Complete or close it first.')
            try:
                machine, _ = self.setup_manager.validate_checkout()
                audit = self.setup_manager.inspect()
                if not audit['repair_items'] and not audit['retired_installed'] and not audit.get('native_refresh'):
                    raise SetupError('No automatic repairs are currently indicated. Review any unknown or protected-policy findings.')
            except SetupError as error:
                raise UpdateError(str(error)) from None
            with update_lock(self.updater.state_path(machine)):
                self.terminal = self.spawn([
                    'ghostty', '--gtk-single-instance=false', '-e', sys.executable, '-B',
                    str(self.updater.root / 'scripts/run_desktop_update.py'), '--action', 'apply-setup'
                ], cwd=self.updater.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
            return self.snapshot('Setup review opened. Package removals need separate approval; health will be determined by a fresh audit.')
        if action in ('update', 'setup-ai', 'setup-thunar'):
            if self.terminal is not None and self.terminal.poll() is None:
                raise UpdateError('An update terminal is already open. Complete or close it first.')
            status = self.updater.status()
            if not status['can_update']:
                raise UpdateError(' '.join(status['blockers']) or 'Inspect the desktop update status before deploying.')
            if action != 'update':
                step = next((step for step in status['setup_options'] if step['id'] == action), None)
                if not step:
                    raise UpdateError('That setup step is no longer pending. Refresh status.')
                if not step['ready']:
                    raise UpdateError('Pull the changed setup sources using Review and update first.')
            with update_lock(self.updater.state_path(status['machine'])):
                argv = [
                    'ghostty', '--gtk-single-instance=false', '-e', sys.executable, '-B',
                    str(self.updater.root / 'scripts/run_desktop_update.py')
                ]
                if action != 'update':
                    argv.extend(['--action', action])
                self.terminal = self.spawn(argv, cwd=self.updater.root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True)
            return self.snapshot("Update terminal opened. Review its plan and prompts. No unattended approval was given.")
        raise UpdateError('Choose a supported desktop update action.')


def confirm(message):
    return input(message + ' [y/N] ').strip().lower() in ('y', 'yes')


@contextmanager
def update_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise UpdateError('Another updater is running for this checkout/machine.') from None
        yield


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='read-only local validation/audit; no fetch or state writes')
    mode.add_argument('--dry-run', action='store_true', help='read-only plan against the current checkout; no fetch or state writes')
    mode.add_argument('--status', action='store_true', help='read-only revision, cached incoming changes and manual follow-ups')
    parser.add_argument('--json', action='store_true', help='machine-readable output for --status')
    parser.add_argument('--non-interactive', action='store_true',
                        help='skip routine confirmations; never prompt; stop if dependencies/authentication need approval')
    parser.add_argument('--machine', choices=MACHINES, default=os.environ.get('HYPR_MACHINE'))
    args = parser.parse_args(argv)
    if args.json and not args.status:
        parser.error('--json requires --status')
    if os.geteuid() == 0:
        raise UpdateError('Run as your normal desktop user, not with sudo.')
    updater = Updater()
    updater.non_interactive = args.non_interactive
    if args.status:
        status = updater.status(args.machine)
        if args.json:
            print(json.dumps(status, indent=2))
        else:
            updater.show_status(status)
        return 0
    machine, items, entries = updater.preflight(args.machine)
    if args.check or args.dry_run:
        print('READ ONLY: current checkout and cached origin/main only; remote changes are not fetched.')
        plan = updater.plan(machine, items, entries)
        updater.show(plan)
        updater.validate()
        updater.simulate_stow(plan['stow'])
        if args.check:
            updater.audit(plan)
        return 0
    with update_lock(updater.state_path(machine)):
        updater.validate()
        if not args.non_interactive and not confirm('Fetch and fast-forward dotfiles, Atelier and any managed plugins from origin/main? Linked applications may automatically reload changed files.'):
            raise UpdateError('Cancelled; checkout unchanged.')
        before = updater.git('rev-parse', 'HEAD')
        updater.fetch_origins()
        updater.preflight(args.machine)
        plugin_target = None
        if updater.plugins_revision():
            try:
                plugin_target = updater.plugins.target()
            except PluginError as error:
                raise UpdateError(str(error)) from None
        updater.atelier_revision()
        if updater.atelier_remote()['ahead']:
            raise UpdateError('Atelier main is ahead of or diverged from origin/main. Resolve it manually.')
        # Reject ahead/diverged local branches, even though merge --ff-only would
        # otherwise accept an ahead branch as "already up to date".
        if updater.run(['git', 'merge-base', '--is-ancestor', 'HEAD', 'origin/main'], capture=True, allowed=(0, 1)).returncode:
            raise UpdateError('Local main is ahead of or diverged from origin/main. Resolve it manually; nothing was reset.')
        updater.run(['git', 'merge', '--ff-only', 'origin/main'])
        after = updater.git('rev-parse', 'HEAD')
        changed = updater.git('diff', '--name-only', before, after).splitlines()
        if any(path in changed for path in ('update.sh', 'scripts/update_desktop.py', 'scripts/check_setup.py', 'scripts/atelier_plugins.py')):
            raise UpdateError('Updater code changed. Rerun ./update.sh to use the new implementation before applying configuration.')
        updater.atelier_git('merge', '--ff-only', 'origin/main')
        if plugin_target:
            if updater.plugins.target() != plugin_target:
                raise UpdateError('Plugin target changed during update. Review again.')
            updater.plugins.git('merge', '--ff-only', plugin_target)
            if updater.plugins_revision() != plugin_target:
                raise UpdateError('Plugin revision changed during update. Review again.')
        machine, items, entries = updater.preflight(args.machine)
        plan = updater.plan(machine, items, entries)
        updater.show(plan)
        updater.validate()
        updater.simulate_stow(plan['stow'])
        if not args.non_interactive and not confirm('Apply this plan and audit the installed desktop?'):
            raise UpdateError('Apply cancelled. Checkout is pulled; no success revision recorded.')
        updater.apply(plan)
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (UpdateError, OSError, ValueError, EOFError, KeyboardInterrupt) as error:
        print(f'Update stopped: {error}', file=sys.stderr)
        raise SystemExit(1)
