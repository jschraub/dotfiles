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
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile

from check_setup import Audit, registry
from install_access import FILES, greeter_config

ROOT = Path(__file__).resolve().parents[1]
MACHINES = ('mini-mecha', 'oki-mecha')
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
    'theme': ('desktop-theme/.themes/Atelier/gtk-3.0/gtk.css', 'gtk-4.0/.config/gtk-4.0/gtk.css'),
    'casting': ('casting/.config/dotfiles/casting',),
    'keyring': ('keyring/.local/bin/desktop-keyring',),
}
SCRIPTS = {
    'hyprland': ('scripts/install_cursor.py',),
    'theme': ('theme/', 'scripts/apply_theme.py', 'scripts/render_theme.py', 'scripts/install_cursor.py', 'setup-theme.sh'),
    'zed': ('scripts/setup_zed.py', 'setup-zed.sh', 'scripts/apply_theme.py'),
    'keyring': ('scripts/setup-oo7.sh',),
}
MANUAL = ('setup-thunar.sh', 'scripts/configure_thunar.py', 'thunar/', 'scripts/setup_atelier_ai.py', 'atelier-ai/', 'setup-tty.sh', 'setup-cloudflare-skills.sh',
          'setup-mattpocock-skills.sh', 'install-', 'pam-setup/', 'upall-setup/',
          'matrix-setup/', 'scripts/setup-atelier-access.sh', 'scripts/cleanup-atelier.sh')


class UpdateError(RuntimeError):
    pass


class Updater:
    def __init__(self, root=ROOT, home=None, system=Path('/'), hostname=None):
        self.root = root.resolve()
        self.home = Path.home() if home is None else home
        self.system = system
        self.hostname = socket.gethostname() if hostname is None else hostname
        self.non_interactive = False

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
            for anchor in anchors:
                relative = Path(anchor.format(machine=machine))
                source = self.root / relative
                target = self.home / Path(*relative.parts[1:])
                # An application directory may be a real Stow merge directory.
                owned = target.resolve() == source.resolve()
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
        unsafe = [name for name in untracked if name and name.split('/')[0] in packages]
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

    def baseline(self, machine):
        path = self.state_path(machine)
        if not path.exists():
            return None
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
            return revision
        except (ValueError, KeyError, TypeError, UpdateError):
            raise UpdateError(f'Invalid/unrelated success record: {path}. Inspect it; it was not overwritten.') from None

    def access_files(self):
        ui = 'quickshell/.config/quickshell/atelier/'
        files = {ui + name: '/etc/atelier/access/' + name for name in FILES}
        files.update({
            'auth-setup/qmldir': '/etc/atelier/access/qmldir',
            'backgrounds/.config/backgrounds/tolkien/balrog.jpg': '/usr/share/atelier/access/background.jpg',
            'greetd-setup/greeter-avatar.png': f'/usr/share/atelier/access/avatars/{os.getuid()}.png',
            'auth-setup/pam/atelier-lock': '/etc/pam.d/atelier-lock',
            'auth-setup/pam/atelier-fingerprint': '/etc/pam.d/atelier-fingerprint',
            'auth-setup/pam/atelier-login': '/etc/pam.d/atelier-login',
            'auth-setup/pam-method/pam_atelier_method.c': '/etc/atelier/access/pam_atelier_method.c',
            'scripts/build_auth_method.py': '/etc/atelier/access/auth_method_build.py',
            'greetd-setup/etc/greetd/hyprland.lua': '/etc/greetd/atelier-hyprland.lua',
        })
        pam = self.system / 'etc/pam.d/greetd'
        if pam.is_file() and any(line.split() == ['auth', 'substack', 'atelier-login'] for line in pam.read_text().splitlines()):
            files['auth-setup/pam/greetd'] = '/etc/pam.d/greetd'
        return files

    def access_status(self, baseline=None):
        staged = (self.system / 'etc/atelier/access').is_dir()
        if not staged:
            return False, []
        differences = []
        for source, destination in self.access_files().items():
            expected = (self.root / source).read_bytes()
            if source == 'greetd-setup/etc/greetd/hyprland.lua':
                expected = greeter_config(expected.decode()).encode()
            target = self.system / destination.lstrip('/')
            if target.is_symlink() or not target.is_file() or target.read_bytes() != expected:
                if source.startswith('auth-setup/pam/') and target.is_file():
                    previous = self.run(['git', 'show', f'{baseline}:{source}'], capture=True).stdout.encode() if baseline else None
                    if target.is_symlink() or target.read_bytes() != previous:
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

    def plan(self, machine, items, entries):
        revision = self.git('rev-parse', 'HEAD')
        baseline = self.baseline(machine)
        previous_items = json.loads(self.state_path(machine).read_text()).get('items', []) if baseline else []
        changes = self.git('diff', '--name-only', '-z', baseline, revision).split('\0') if baseline else []
        changes = [path for path in changes if path]
        selected = []
        for item in items:
            prefixes = tuple(package + '/' for package in self.stow_packages([item], entries, machine)) + SCRIPTS.get(item, ())
            if item not in previous_items or 'setup.sh' in changes or any(path.startswith(prefixes) for path in changes):
                selected.append(item)
        staged, access = self.access_status(baseline)
        missing = self.missing_packages(items, entries)
        manual = [path for path in changes if path.startswith(MANUAL) or path.endswith('/fish_plugins')]
        return dict(machine=machine, revision=revision, baseline=baseline, changes=changes,
                    items=items, selected=selected, stow=self.stow_packages(selected, entries, machine),
                    missing=missing, staged=staged, access=access, manual=manual)

    def show(self, plan):
        print(f"\nMachine: {plan['machine']}\nCheckout: {self.root}")
        ahead, behind = self.git('rev-list', '--left-right', '--count', 'HEAD...origin/main').split()
        print(f'Cached origin/main: {ahead} local-only, {behind} incoming commits')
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
            status.update(machine=machine, installed_items=items, can_check=True)
            plan = self.plan(machine, items, entries)
            status.update(last_verified_revision=plan['baseline'], last_verified_checked=True, local_changes=plan['changes'],
                          refresh=plan['selected'], missing_dependencies=plan['missing'],
                          authentication_refresh_required=bool(plan['access']),
                          can_update=not status['blockers'])
            if plan['baseline']:
                record = json.loads(self.state_path(machine).read_text())
                status.update(last_verified_at=record.get('verified_at'), checks=record.get('checks', {}))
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
        changed = set(status['incoming_changes'] + status['local_changes'])
        for action, title, prefixes, command, reason in (
            ('setup-ai', 'Set up AI runtime', ('atelier-ai/', 'scripts/setup_atelier_ai.py'), './setup.sh ai', 'AI setup source changed. This is not a configuration audit.'),
            ('setup-thunar', 'Apply Thunar settings', ('thunar/', 'setup-thunar.sh', 'scripts/configure_thunar.py'), './setup.sh thunar', 'File-manager setup source changed. This is not a configuration audit.'),
        ):
            paths = sorted(path for path in changed if path.startswith(prefixes))
            ready = not any(path == 'setup.sh' or path.startswith(prefixes) for path in status['incoming_changes'])
            option = dict(id=action, title=title, command=command,
                          reason=reason if paths else 'Optional setup, not a drift warning. Install or reapply these settings from this checkout.',
                          paths=paths, ready=ready)
            status['setup_options'].append(option)
            if paths:
                status['manual_steps'].append(option)
        status['manual_review'] = sorted(path for path in changed if path.startswith(MANUAL) or path.endswith('/fish_plugins'))
        status['verified_current_checkout'] = bool(status['last_verified_revision'] == revision and not status['blockers'])
        return status

    @staticmethod
    def show_status(status):
        print('READ ONLY: cached origin/main, not a live network check. No files or services changed.')
        print('Checkout revision: ' + status['checkout_revision'][:12])
        print('Last verified deployment: ' + (status['last_verified_revision'] or (
            'none recorded' if status['last_verified_checked'] else 'unknown (inspection blocked)')))
        print('Linked files can reload before deployment is verified; these revisions are not interchangeable.')
        remote = status['remote']
        if 'revision' in remote:
            print(f"Cached origin/main: {remote['revision'][:12]}, {remote['ahead']} local-only, {remote['behind']} incoming")
        print('Refresh pending: ' + (' '.join(status['refresh']) or 'none identified'))
        for path in status['incoming_changes']:
            print('  Cached incoming change: ' + path)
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
            self.run(['stow', '--simulate', '--restow', '--no-folding', '--dir', self.root,
                      '--target', self.home, *packages], capture=True)

    def audit(self, plan):
        class UpdateAudit(Audit):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self.blocking_unknown = []

            def report(self, state, label, detail=''):
                super().report(state, label, detail)
                if state == 'UNKNOWN' and label not in ('runtime appearance', 'authentication runtime', 'Fish plugins', 'casting runtime', 'keyring runtime'):
                    self.blocking_unknown.append(label)

        audit = UpdateAudit(root=self.root, home=self.home, machine=plan['machine'])
        entries = registry(self.root)
        audit.packages(['stow'])
        for item in plan['items'] + (['access'] if plan['staged'] else []):
            audit.item(item, entries)
        print('\nAudit: ' + ', '.join(f'{audit.counts[state]} {state}' for state in ('OK', 'DRIFT', 'UNKNOWN')))
        if audit.counts['DRIFT'] or audit.blocking_unknown:
            raise UpdateError('Audit needs attention. No success revision was recorded; rerun after resolving it.')

    def apply(self, plan):
        checks = dict(configuration='not-tested', installed_scope='not-tested',
                      hyprland_runtime='not-tested', quickshell='not-tested',
                      hardware_and_authentication='manual')
        if self.non_interactive and (plan['missing'] or plan['access']):
            raise UpdateError('Non-interactive update needs new dependencies or a privileged authentication refresh. '
                              'Run ./update.sh interactively to review/approve it. No success revision recorded.')
        if self.git('rev-parse', 'HEAD') != plan['revision'] or self.git('status', '--porcelain', '--untracked-files=no'):
            raise UpdateError('Checkout changed after planning. Rerun; no configuration was applied.')
        self.simulate_stow(plan['stow'])
        if plan['missing']:
            helper = next((name for name in ('paru', 'yay') if shutil.which(name)), None)
            self.run(([helper] if helper else ['sudo', 'pacman']) + ['-S', '--needed', *plan['missing']])
            remaining = self.missing_packages(plan['items'], registry(self.root))
            if remaining:
                raise UpdateError('Required dependencies are still unsatisfied: ' + ' '.join(remaining))
        self.simulate_stow(plan['stow'])
        if plan['stow']:
            self.run(['stow', '--restow', '--no-folding', '--dir', self.root, '--target', self.home, *plan['stow']])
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
            self.run(['sudo', sys.executable, '-B', self.root / 'scripts/install_access.py', '--account', pwd.getpwuid(os.getuid()).pw_name])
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
        checks['installed_scope'] = 'passed'
        if self.git('rev-parse', 'HEAD') != plan['revision'] or self.git('status', '--porcelain', '--untracked-files=no'):
            raise UpdateError('Checkout changed during the update; no success revision recorded.')
        path = self.state_path(plan['machine'])
        data = dict(version=1, machine=plan['machine'], checkout=str(self.root),
                    revision=plan['revision'], items=plan['items'],
                    verified_at=datetime.now(timezone.utc).isoformat(), checks=checks)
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
    def __init__(self, updater, spawn=subprocess.Popen):
        self.updater = updater
        self.updater.non_interactive = True
        self.spawn = spawn
        self.terminal = None
        self.checked_at = None

    def snapshot(self, message=""):
        active = self.terminal is not None and self.terminal.poll() is None
        if self.terminal is not None and not active:
            self.terminal = None
            message = message or "Update terminal closed. Check the verified deployment below; terminal exit alone does not prove success."
        return dict(status=self.updater.status(), checked_at=self.checked_at,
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
                    self.updater.run(['git', 'fetch', 'origin'], capture=True, timeout=45)
                except (UpdateError, subprocess.TimeoutExpired):
                    raise UpdateError('Could not fetch origin/main. Check network or Git authentication in a terminal. Nothing was installed or retried.') from None
            self.checked_at = datetime.now(timezone.utc).isoformat()
            return self.snapshot("Fetched origin/main. Nothing was installed.")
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
        if not args.non_interactive and not confirm('Fetch origin/main and fast-forward this checkout? Linked applications may automatically reload changed files.'):
            raise UpdateError('Cancelled; checkout unchanged.')
        before = updater.git('rev-parse', 'HEAD')
        updater.run(['git', 'fetch', 'origin'])
        updater.preflight(args.machine)
        # Reject ahead/diverged local branches, even though merge --ff-only would
        # otherwise accept an ahead branch as "already up to date".
        if updater.run(['git', 'merge-base', '--is-ancestor', 'HEAD', 'origin/main'], capture=True, allowed=(0, 1)).returncode:
            raise UpdateError('Local main is ahead of or diverged from origin/main. Resolve it manually; nothing was reset.')
        updater.run(['git', 'merge', '--ff-only', 'origin/main'])
        after = updater.git('rev-parse', 'HEAD')
        changed = updater.git('diff', '--name-only', before, after).splitlines()
        if any(path in changed for path in ('update.sh', 'scripts/update_desktop.py', 'scripts/check_setup.py', 'scripts/install_access.py')):
            raise UpdateError('Updater code changed. Rerun ./update.sh to use the new implementation before applying configuration.')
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
