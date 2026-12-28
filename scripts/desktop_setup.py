#!/usr/bin/env python3
"""Compare actual dotfiles setup with shared, machine and account-local intent."""
from collections import Counter
from contextlib import redirect_stdout
from datetime import datetime, timezone
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import re
import socket
import subprocess
import sys
import tempfile

from check_setup import Audit, registry
from update_desktop import Updater, UpdateError, update_lock, stow_ignored
from matrix_releases import MatrixReleases, ReleaseError

ROOT = Path(__file__).resolve().parents[1]
MACHINES = ('mini-mecha', 'oki-mecha')
PROTECTED = {'access', 'greetd', 'keyring', 'pam', 'upall'}
PACKAGE = re.compile(r'^[a-zA-Z0-9@_+][a-zA-Z0-9@+_.-]*$')
PROTECTED_PACKAGES = {'pam', 'sudo', 'pacman', 'glibc', 'systemd', 'bash', 'greetd', 'oo7', 'gnome-keyring', 'polkit'}


class SetupError(RuntimeError):
    pass


class CollectedAudit(Audit):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.findings = []

    def report(self, state, label, detail=''):
        self.counts[state] += 1
        self.findings.append(dict(state=state, label=label, detail=detail))

    def packages(self, packages):
        for package in packages:
            try:
                result = subprocess.run(['pacman', '-T', package], capture_output=True, text=True)
                if result.returncode == 0:
                    self.report('OK', 'package ' + package)
                elif result.returncode == 127 and package in result.stdout.splitlines():
                    self.report('DRIFT', 'package ' + package, 'missing or version requirement unmet')
                else:
                    self.report('UNKNOWN', 'package ' + package, 'dependency query failed')
            except OSError:
                self.report('UNKNOWN', 'package ' + package, 'pacman unavailable')

    def item(self, item, entries):
        if item != 'matrix':
            return super().item(item, entries)
        before = len(self.findings)
        self.packages(['fw16-ledmatrix'])
        if all(f['state'] == 'OK' for f in self.findings[before:]):
            result = subprocess.run(['pacman', '-Qk', 'fw16-ledmatrix'], capture_output=True, text=True)
            self.report('OK' if result.returncode == 0 else 'DRIFT',
                        'Matrix Studio package files', '' if result.returncode == 0 else 'package files need repair')
        self.report('UNKNOWN', 'Matrix hardware and daemon ownership',
                    'Verify panels and any prototype migration locally. Setup never starts another daemon.')


class SetupManager:
    def __init__(self, root=ROOT, home=None, system=None, hostname=None, run=None, audit_factory=None,
                 releases=None):
        self.root = Path(root).resolve()
        self.home = Path.home() if home is None else Path(home)
        self.system = Path('/') if system is None else Path(system)
        self.hostname = socket.gethostname() if hostname is None else hostname
        self.run = run or subprocess.run
        self.audit_factory = audit_factory or CollectedAudit
        self.releases = releases or MatrixReleases(self.home, run=self.run)

    @property
    def local_profile(self):
        return Path(os.environ.get('XDG_CONFIG_HOME') or self.home / '.config') / 'atelier/machine.json'

    def read_json(self, path, optional=False):
        try:
            data = json.loads(path.read_text())
            if not isinstance(data, dict):
                raise ValueError()
            return data
        except FileNotFoundError:
            if optional:
                return {}
            raise SetupError(f'Missing profile: {path}') from None
        except (OSError, ValueError):
            raise SetupError(f'Cannot read profile: {path}. No settings were changed.') from None

    def profile(self, requested=None):
        shared = self.read_json(self.root / 'atelier-profiles.json')
        local = self.read_json(self.local_profile, optional=True)
        if shared.get('version') != 1 or (local and local.get('version') != 1):
            raise SetupError('Unsupported machine profile version.')
        entries = registry(self.root)
        known = set(entries) | {'pam', 'upall'}
        config = dict(components={}, retired_packages=[], matrix_package=None, matrix_source='auto')
        choices = {name for name in (requested, local.get('machine'),
                   self.hostname if self.hostname in MACHINES else None) if name}
        target = self.home / '.config/hypr/hyprland.lua'
        for machine in MACHINES:
            if target.is_symlink() and target.resolve() == (self.root / f'hyprland-{machine}/.config/hypr/hyprland.lua').resolve():
                choices.add(machine)
        if len(choices) != 1 or not choices.issubset(MACHINES):
            raise SetupError('Machine profile is unknown or conflicts with hostname/installed links. No profile was switched.')
        machine = choices.pop()
        machines = shared.get('machines', {})
        if not isinstance(machines, dict) or machine not in machines:
            raise SetupError('Machine profile is not defined in atelier-profiles.json.')
        for layer in (shared.get('defaults', {}), machines[machine], local):
            if not isinstance(layer, dict) or set(layer) - {'version', 'machine', 'components', 'retired_packages',
                                                          'matrix_package', 'matrix_source'}:
                raise SetupError('Unknown machine profile field.')
            components = layer.get('components', {})
            if not isinstance(components, dict) or set(components) - known:
                raise SetupError('Unknown setup component in machine profile.')
            if any(type(value) is not bool and value != 'preserve' for value in components.values()):
                raise SetupError('Component choices must be true, false or "preserve".')
            config['components'].update(components)
            for key in ('retired_packages', 'matrix_package', 'matrix_source'):
                if key in layer:
                    config[key] = layer[key]
        if set(config['components']) != known:
            raise SetupError('Profile must explicitly account for every setup item. Review newly added registry items.')
        retired = config['retired_packages']
        if not isinstance(retired, list) or any(not isinstance(p, str) or not PACKAGE.fullmatch(p) for p in retired):
            raise SetupError('Retired packages must be explicit package names, not commands or patterns.')
        config['retired_packages'] = list(dict.fromkeys(retired))
        if PROTECTED_PACKAGES.intersection(retired):
            raise SetupError('Authentication and core package retirement requires separate manual administration.')
        artifact = config['matrix_package']
        if config['matrix_source'] not in ('auto', 'github', 'aur'):
            raise SetupError('matrix_source must be auto, github or aur.')
        if artifact is not None and (
                not isinstance(artifact, dict) or set(artifact) != {'path', 'sha256'}
                or not isinstance(artifact['path'], str) or not artifact['path']
                or not isinstance(artifact['sha256'], str) or not re.fullmatch('[a-f0-9]{64}', artifact['sha256'])):
            raise SetupError('matrix_package needs a local package path and its reviewed SHA256 digest.')
        required_packages = {re.split(r'[<>=]', package)[0]
                             for item, mode in config['components'].items() if mode is True
                             for package in entries.get(item, ([], [], False))[0]}
        if config['components'].get('thunar') is True:
            required_packages.add('thunar')
        if config['components'].get('matrix') is True:
            required_packages.add('fw16-ledmatrix')
        if required_packages.intersection(retired):
            raise SetupError('A required package is also listed as retired. Resolve the profile conflict.')
        return machine, config, entries

    def preserved(self, item, entries):
        config = self.home / '.config'
        data = Path(os.environ.get('XDG_DATA_HOME') or self.home / '.local/share')
        paths = {
            'access': self.system / 'etc/atelier/access',
            'greetd': self.system / 'etc/greetd/config.toml',
            'keyring': config / 'dotfiles/keyring',
            'pam': config / 'hypr/hyprlock.conf',
            'upall': self.system / 'usr/local/libexec/upall-pacman',
            'casting': config / 'dotfiles/casting',
            'plugins': self.local_profile.parent.parent / 'dotfiles/atelier-plugins.json',
            'cloudflare-skills': config / 'opencode/skills/cloudflare-skills',
            'mattpocock-skills': config / 'opencode/skills/mattpocock-skills',
            'tty': config / 'fish/tty.fish',
            'matrix': data / 'unused-matrix-marker',
        }
        if item == 'keyring':
            return paths[item].is_file() and paths[item].read_text().strip() == 'oo7'
        if item == 'pam':
            # An existing system PAM file is not proof this repo owns its policy.
            return False
        if item == 'tty':
            console = self.system / 'etc/vconsole.conf'
            return console.is_file() and bool(re.search(r'^\s*FONT\s*=\s*["\']?ter-v16n', console.read_text(), re.M))
        if item in paths:
            return paths[item].exists()
        return any((self.home / file.relative_to(self.root / package)).exists()
                   for package in entries.get(item, ([], [], False))[1]
                   for file in (self.root / package).rglob('*') if file.is_file())

    def inspect(self, requested=None):
        machine, config, entries = self.profile(requested)
        required, components, findings, repairs, manual = [], [], [], [], []
        matrix_update = None
        for item, mode in config['components'].items():
            selected = mode is True or (mode == 'preserve' and self.preserved(item, entries))
            if not selected:
                components.append(dict(id=item, mode=mode, required=False, state='NOT_APPLICABLE'))
                continue
            required.append(item)
            audit = self.audit_factory(root=self.root, home=self.home, machine=machine)
            try:
                with redirect_stdout(io.StringIO()):
                    audit.item(item, entries)
                rows = [dict(component=item, **finding) for finding in audit.findings]
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                rows = [dict(component=item, **finding) for finding in audit.findings]
                rows.append(dict(component=item, state='UNKNOWN', label=item,
                                 detail='Unable to finish inspecting this component. No settings were changed.'))
            if not rows:
                rows = [dict(component=item, state='UNKNOWN', label=item, detail='No audit coverage available')]
            if item == 'matrix' and config['matrix_package'] is None:
                try:
                    matrix_update = self.releases.status(config['matrix_source'])
                    rows.append(dict(component='matrix', **{
                        key: matrix_update[key] for key in ('state', 'label', 'detail')}))
                except ReleaseError as error:
                    rows.append(dict(component='matrix', state='UNKNOWN', label='Matrix Studio updates',
                                     detail=str(error)))
            findings.extend(rows)
            states = {row['state'] for row in rows}
            state = 'DRIFT' if 'DRIFT' in states else 'UNKNOWN' if 'UNKNOWN' in states else 'OK'
            components.append(dict(id=item, mode=mode, required=True, state=state))
            if state == 'DRIFT':
                if item in PROTECTED:
                    manual.append(dict(id=item, reason='Existing authentication/privilege policy needs explicit machine-local review.'))
                elif item == 'matrix' and config['matrix_package'] is None and not (
                        matrix_update and matrix_update.get('release')):
                    manual.append(dict(id=item, reason='Select Check for updates to find a verified Matrix Studio package. The obsolete source installer will not run.'))
                else:
                    repairs.append(item)
        retired = []
        for name in config['retired_packages']:
            try:
                result = self.run(['pacman', '-Q', '--', name], capture_output=True, text=True, env=dict(os.environ, LC_ALL='C'))
                if result.returncode == 0:
                    actual = result.stdout.split()[0]
                    if not PACKAGE.fullmatch(actual):
                        raise ValueError()
                    retired.append(actual)
                    findings.append(dict(component='retired', state='DRIFT', label=actual,
                                         detail='Explicitly retired by this machine profile; removal requires separate approval.'))
                elif result.returncode != 1 or f"package '{name}' was not found" not in result.stderr:
                    raise ValueError()
            except (OSError, ValueError, IndexError):
                findings.append(dict(component='retired', state='UNKNOWN', label=name,
                                     detail='Cannot determine whether this retired package is installed.'))
        counts = dict(Counter(row['state'] for row in findings))
        native_refresh = []
        native_revision = None
        if any(entry['id'] in ('access', 'greetd') for entry in manual) and (self.system / 'etc/atelier/access').is_dir():
            updater = Updater(root=self.root, home=self.home, system=self.system, hostname=self.hostname)
            try:
                native_revision = updater.atelier_revision()
                _, native_refresh = updater.access_status(updater.access_baseline(updater.deployment(machine)))
            except (UpdateError, OSError) as error:
                manual.append(dict(id='authentication-policy', reason=str(error)))
        return dict(machine=machine, profile=str(self.local_profile), required=required,
                    components=components, findings=findings, counts=counts, repair_items=repairs,
                    retired_installed=list(dict.fromkeys(retired)), manual=manual,
                    native_refresh=native_refresh, native_revision=native_revision,
                    matrix_update=matrix_update,
                    healthy=not counts.get('DRIFT', 0) and not counts.get('UNKNOWN', 0),
                    checked_at=datetime.now(timezone.utc).isoformat())

    def git(self, *args):
        result = self.run(['git', *args], cwd=self.root, capture_output=True, text=True)
        if result.returncode:
            raise SetupError('Cannot inspect checkout metadata. No setup was applied.')
        return result.stdout.strip()

    def validate_checkout(self, requested=None):
        machine, config, entries = self.profile(requested)
        if self.git('rev-parse', '--show-toplevel') != str(self.root):
            raise SetupError('Setup requires the primary dotfiles checkout.')
        if self.git('status', '--porcelain', '--untracked-files=no'):
            raise SetupError('Tracked files have local changes. Nothing was reset or stashed.')
        if (self.git('symbolic-ref', '--quiet', '--short', 'HEAD') != 'main'
                or self.git('rev-parse', '--abbrev-ref', '@{upstream}') != 'origin/main'):
            raise SetupError('Reviewed setup requires main tracking origin/main.')
        packages = {package for item in entries for package in entries[item][1]}
        packages.update(('hyprland-common', 'hyprland-mini-mecha', 'hyprland-oki-mecha', 'editor'))
        if any(name and name.split('/')[0] in packages and not stow_ignored(name)
               for name in self.git('ls-files', '--others', '-z').split('\0')):
            raise SetupError('Untracked files inside managed Stow sources need review before setup.')
        for operation in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply'):
            if (self.root / self.git('rev-parse', '--git-path', operation)).exists():
                raise SetupError('Finish the in-progress Git operation before setup.')
        fingerprint = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
        return machine, (self.git('rev-parse', 'HEAD'), fingerprint)

    def install_matrix(self, artifact):
        path = artifact['path']
        source = self.home / path[2:] if path.startswith('~/') else Path(path)
        if not source.is_absolute() or not source.is_file():
            raise SetupError('Configured Matrix package is not a readable local package.')
        # Install the verified copy, not a source path that could change after hashing.
        with tempfile.TemporaryDirectory(prefix='atelier-matrix-package-') as directory:
            target = Path(directory) / source.name
            import shutil
            shutil.copyfile(source, target)
            if hashlib.sha256(target.read_bytes()).hexdigest() != artifact['sha256']:
                raise SetupError('Matrix package checksum mismatch. Nothing was installed.')
            query = self.run(['pacman', '-Qp', str(target)], capture_output=True, text=True)
            if query.returncode or query.stdout.split()[:1] != ['fw16-ledmatrix']:
                raise SetupError('Configured artifact is not a fw16-ledmatrix package.')
            print('Installing the explicitly configured Matrix Studio package. A checksum is not a publisher signature.')
            result = self.run(['sudo', 'pacman', '-U', '--', str(target)])
            if result.returncode:
                raise SetupError('Matrix package installation did not complete. No service was started.')

    def check_updates(self):
        _, config, entries = self.profile()
        mode = config['components']['matrix']
        if config['matrix_package'] is None and (mode is True or (
                mode == 'preserve' and self.preserved('matrix', entries))):
            return self.releases.check(config['matrix_source'])
        return None

    def apply(self, confirm, requested=None, matrix_only=False):
        machine, fingerprint = self.validate_checkout(requested)
        path = Updater(root=self.root, home=self.home, system=self.system, hostname=self.hostname).state_path(machine)
        with update_lock(path):
            report = self.inspect(machine)
            repairs = [item for item in report['repair_items'] if not matrix_only or item == 'matrix']
            if matrix_only:
                report['native_refresh'] = []
                report['retired_installed'] = []
                if not repairs:
                    return report
            print('Machine:', machine)
            print('Required setup repairs:', ', '.join(repairs) or 'none detected')
            if report['matrix_update']:
                print(report['matrix_update']['detail'])
                print('Matrix daemon activation/restart and prototype migration are not performed by setup.')
            print('Explicitly retired packages:', ', '.join(report['retired_installed']) or 'none installed')
            for destination in report['native_refresh']:
                print('Existing authentication bundle refresh:', destination)
            for entry in report['manual']:
                print('Separate review:', entry['id'], entry['reason'])
            if repairs:
                if not confirm('Apply these setup repairs? Existing installers preserve/back up configuration; package prompts remain interactive.'):
                    raise SetupError('Cancelled; no setup repairs were run.')
                if self.validate_checkout(machine)[1] != fingerprint:
                    raise SetupError('Sources or machine preferences changed after review. Review a new plan.')
                regular = [item for item in repairs if item != 'matrix']
                if regular:
                    result = self.run([str(self.root / 'setup.sh'), *regular], cwd=self.root,
                                      env=dict(os.environ, HYPR_MACHINE=machine))
                    if result.returncode:
                        raise SetupError('Setup stopped after an installer failure. Nothing was retried or removed.')
                if 'matrix' in repairs:
                    if self.validate_checkout(machine)[1] != fingerprint:
                        raise SetupError('Sources or preferences changed before Matrix installation. Review a new plan.')
                    _, config, _ = self.profile(machine)
                    if config['matrix_package'] is not None:
                        self.install_matrix(config['matrix_package'])
                    else:
                        try:
                            self.releases.install(report['matrix_update']['release'], confirm)
                        except ReleaseError as error:
                            raise SetupError(str(error)) from None
            if report['native_refresh'] and confirm(
                    'Refresh the listed existing login/lock bundle with sudo? No selection, enrollment or session restart.'):
                if self.validate_checkout(machine)[1] != fingerprint:
                    raise SetupError('Sources or preferences changed. Authentication files were not refreshed.')
                updater = Updater(root=self.root, home=self.home, system=self.system, hostname=self.hostname)
                try:
                    if updater.atelier_revision() != report['native_revision']:
                        raise SetupError('Atelier changed after review. Review a new plan.')
                    _, current = updater.access_status(updater.access_baseline(updater.deployment(machine)))
                except UpdateError as error:
                    raise SetupError(str(error)) from None
                if set(current) != set(report['native_refresh']):
                    raise SetupError('Authentication bundle changed after review. Review a new plan.')
                result = self.run(updater.access_install_command())
                if result.returncode:
                    raise SetupError('Authentication bundle refresh did not complete. No migration or restart was attempted.')
            # Reinspect before proposing removals. Never remove arbitrary extras.
            report = self.inspect(machine)
            if matrix_only:
                return report
            if report['retired_installed'] and confirm(
                    'Remove exactly these retired packages with pacman -R (no dependency cleanup): '
                    + ', '.join(report['retired_installed']) + '?'):
                if self.validate_checkout(machine)[1] != fingerprint:
                    raise SetupError('Sources or machine preferences changed. Removals were not attempted.')
                result = self.run(['sudo', 'pacman', '-R', '--', *report['retired_installed']])
                if result.returncode:
                    raise SetupError('Package removal was refused or failed. No recursive/forced fallback was attempted.')
            return self.inspect(machine)

    def configure(self, requested=None):
        if self.local_profile.exists() or self.local_profile.is_symlink():
            return self.local_profile
        machine, config, _ = self.profile(requested)
        self.local_profile.parent.mkdir(parents=True, exist_ok=True)
        with self.local_profile.open('x') as output:
            os.fchmod(output.fileno(), 0o600)
            json.dump(dict(version=1, machine=machine, components=dict(matrix=config['components']['matrix'])),
                      output, indent=2)
            output.write('\n')
        return self.local_profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--audit', action='store_true', help='read-only inspection, the default')
    mode.add_argument('--apply', action='store_true', help='review and repair the whole configured setup')
    mode.add_argument('--apply-matrix', action='store_true', help='review only detected Matrix Studio updates')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--machine', choices=MACHINES, default=os.environ.get('HYPR_MACHINE'))
    args = parser.parse_args()
    if args.json and (args.apply or args.apply_matrix):
        parser.error('--json is for read-only audit output')
    if (args.apply or args.apply_matrix) and os.geteuid() == 0:
        raise SetupError('Run setup as the normal desktop user, not with sudo.')
    manager = SetupManager()
    report = manager.apply(lambda message: input(message + ' [y/N] ').strip().lower() in ('y', 'yes'),
                           args.machine, matrix_only=args.apply_matrix) if args.apply or args.apply_matrix else manager.inspect(args.machine)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for component in report['components']:
            print(f"[{component['state']}] {component['id']}")
        for finding in report['findings']:
            if finding['state'] != 'OK':
                print(f"[{finding['state']}] {finding['component']}: {finding['label']} {finding['detail']}")
        print('Current setup:', 'verified' if report['healthy'] else 'needs repair or verification')
    counts = Counter(finding['state'] for finding in report['findings']
                     if not args.apply_matrix or finding['component'] == 'matrix')
    return 1 if counts.get('DRIFT') else 2 if counts.get('UNKNOWN') else 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (SetupError, OSError, EOFError, KeyboardInterrupt) as error:
        print('Setup stopped:', str(error))
        raise SystemExit(1)
