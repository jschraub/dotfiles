"""Desired-state setup plans use explicit profiles and actual read-only findings."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
try:
    import desktop_setup as setup
except ImportError:
    setup = None
sys.path.pop(0)


class DesktopSetupTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'home'
        self.home.mkdir()
        self.system = Path(self.temp.name) / 'system'
        self.system.mkdir()
        self.states = {}
        self.installed = set()
        self.commands = []
        self.assertIsNotNone(setup, 'desktop_setup module must provide the shared inspect/plan/apply interface')
        states = self.states

        class FixtureAudit:
            def __init__(self, **kwargs):
                self.findings = []
            def item(self, item, entries):
                self.findings.append(dict(state=states.get(item, 'OK'), label=item, detail='fixture'))

        def run(argv, **kwargs):
            self.commands.append(list(map(str, argv)))
            if argv[:2] == ['git', 'rev-parse']:
                value = str(ROOT) if '--show-toplevel' in argv else 'origin/main' if '--abbrev-ref' in argv else 'a' * 40
                return subprocess.CompletedProcess(argv, 0, value + '\n', '')
            if argv[:2] == ['git', 'symbolic-ref']:
                return subprocess.CompletedProcess(argv, 0, 'main\n', '')
            if argv[:2] == ['pacman', '-Q']:
                name = argv[-1]
                return subprocess.CompletedProcess(argv, 0 if name in self.installed else 1,
                    name + ' 1.0\n' if name in self.installed else '',
                    '' if name in self.installed else f"error: package '{name}' was not found")
            return subprocess.CompletedProcess(argv, 0, '', '')

        self.manager = setup.SetupManager(
            root=ROOT, home=self.home, system=self.system, hostname='mini-mecha',
            run=run, audit_factory=FixtureAudit)
        self.env = patch.dict(os.environ, HOME=str(self.home),
                              XDG_CONFIG_HOME=str(self.home / '.config'),
                              XDG_DATA_HOME=str(self.home / '.local/share'),
                              XDG_STATE_HOME=str(self.home / '.local/state'))
        self.env.start()
        self.addCleanup(self.env.stop)

    def override(self, data):
        path = self.home / '.config/atelier/machine.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(version=1, **data)))
        return path

    def test_required_missing_components_are_audited_even_when_never_installed(self):
        self.states['ai'] = 'DRIFT'
        report = self.manager.inspect()
        self.assertIn('ai', report['required'])
        self.assertIn('ai', report['repair_items'])
        self.assertTrue(any(f['component'] == 'ai' and f['state'] == 'DRIFT' for f in report['findings']))
        self.assertFalse(report['healthy'])
        self.assertFalse(any(command[0] in ('sudo', 'stow') for command in self.commands))

    def test_reviewed_setup_allows_only_stow_ignored_bytecode_not_other_ignored_files(self):
        original = self.manager.run
        files = 'quickshell/.config/quickshell/atelier/__pycache__/backend.cpython-314.pyc\0'
        def run(argv, **kwargs):
            if argv[:2] == ['git', 'ls-files']:
                return subprocess.CompletedProcess(argv, 0, files, '')
            return original(argv, **kwargs)
        self.manager.run = run
        self.assertEqual(self.manager.validate_checkout()[0], 'mini-mecha')
        for name in ('hyprland-common/.config/hypr/local.lua',
                     'keyring/.local/lib/atelier-keyring/private.keyring'):
            files = name + '\0'
            with self.subTest(name=name), self.assertRaisesRegex(setup.SetupError, 'Untracked files'):
                self.manager.validate_checkout()

    def test_profiles_require_matrix_on_laptop_but_not_desktop(self):
        laptop = self.manager.inspect()
        self.assertIn('matrix', laptop['required'])
        self.manager.hostname = 'oki-mecha'
        desktop = self.manager.inspect()
        self.assertNotIn('matrix', desktop['required'])

    def test_machine_local_overrides_change_intent_without_changing_shared_defaults(self):
        self.override({'components': {'matrix': False, 'gaming': True}})
        report = self.manager.inspect()
        self.assertNotIn('matrix', report['required'])
        self.assertIn('gaming', report['required'])

    def test_only_explicit_retired_packages_are_removal_candidates(self):
        self.installed.update(('nautilus', 'unrelated-app'))
        report = self.manager.inspect()
        self.assertIn('nautilus', report['retired_installed'])
        self.assertNotIn('unrelated-app', report['retired_installed'])
        self.assertFalse(any(command[0] == 'sudo' for command in self.commands))

    def test_unknown_checks_remain_unknown_not_healthy_or_automatic_repairs(self):
        self.states['ai'] = 'UNKNOWN'
        report = self.manager.inspect()
        self.assertFalse(report['healthy'])
        self.assertNotIn('ai', report['repair_items'])
        self.assertGreater(report['counts'].get('UNKNOWN', 0), 0)

    def test_invalid_or_conflicting_profile_is_rejected(self):
        path = self.override({'components': {'unknown-feature': True}})
        with self.assertRaises(setup.SetupError):
            self.manager.inspect()
        path.write_text(json.dumps({'version': 1, 'machine': 'oki-mecha'}))
        with self.assertRaises(setup.SetupError):
            self.manager.inspect()

    def test_apply_repairs_all_detected_safe_components_and_reaudits_actual_state(self):
        self.states.update(ai='DRIFT', thunar='DRIFT')
        original = self.manager.run
        def run(argv, **kwargs):
            result = original(argv, **kwargs)
            if argv[0] == str(ROOT / 'setup.sh'):
                self.states.update(ai='OK', thunar='OK')
            return result
        self.manager.run = run
        report = self.manager.apply(confirm=lambda message: True)
        setup_calls = [argv for argv in self.commands if argv[0] == str(ROOT / 'setup.sh')]
        self.assertEqual(setup_calls, [[str(ROOT / 'setup.sh'), 'ai', 'thunar']])
        self.assertFalse(report['repair_items'])
        self.assertFalse(any(f['state'] == 'DRIFT' for f in report['findings']))

    def test_package_removal_requires_its_own_approval_and_never_uses_recursive_flags(self):
        self.installed.add('nautilus')
        report = self.manager.apply(confirm=lambda message: False)
        self.assertIn('nautilus', report['retired_installed'])
        self.assertFalse(any(argv[0] == 'sudo' for argv in self.commands))
        original = self.manager.run
        def run(argv, **kwargs):
            result = original(argv, **kwargs)
            if argv[:3] == ['sudo', 'pacman', '-R']:
                self.installed.discard('nautilus')
            return result
        self.manager.run = run
        report = self.manager.apply(confirm=lambda message: True)
        self.assertFalse(report['retired_installed'])
        self.assertIn(['sudo', 'pacman', '-R', '--', 'nautilus'], self.commands)

    def test_authentication_drift_is_reported_but_never_enrolled_or_reset_by_apply(self):
        self.override({'components': {'access': True, 'keyring': True}})
        self.states.update(access='DRIFT', keyring='DRIFT')
        report = self.manager.apply(confirm=lambda message: True)
        self.assertEqual({row['id'] for row in report['manual']}, {'access', 'keyring'})
        self.assertFalse(any(argv[0] == str(ROOT / 'setup.sh') for argv in self.commands))

    def test_changed_profile_after_review_stops_before_installation(self):
        self.states['ai'] = 'DRIFT'
        def approve(message):
            self.override({'components': {'gaming': True}})
            return True
        with self.assertRaisesRegex(setup.SetupError, 'changed after review'):
            self.manager.apply(confirm=approve)
        self.assertFalse(any(argv[0] == str(ROOT / 'setup.sh') for argv in self.commands))

    def test_failed_installer_does_not_remove_packages_or_claim_repair(self):
        self.states['ai'] = 'DRIFT'
        self.installed.add('nautilus')
        original = self.manager.run
        def run(argv, **kwargs):
            result = original(argv, **kwargs)
            if argv[0] == str(ROOT / 'setup.sh'):
                return subprocess.CompletedProcess(argv, 1)
            return result
        self.manager.run = run
        with self.assertRaisesRegex(setup.SetupError, 'installer failure'):
            self.manager.apply(confirm=lambda message: True)
        self.assertFalse(any(argv[0] == 'sudo' for argv in self.commands))
        self.assertIn('ai', self.manager.inspect()['repair_items'])

    def test_matrix_missing_without_reviewed_source_is_manual_not_an_obsolete_script_call(self):
        self.states['matrix'] = 'DRIFT'
        report = self.manager.apply(confirm=lambda message: True)
        self.assertIn('matrix', [entry['id'] for entry in report['manual']])
        self.assertNotIn('matrix', report['repair_items'])
        self.assertFalse(any('install-matrix.sh' in ' '.join(argv) for argv in self.commands))

    def test_matrix_package_checksum_failure_never_reaches_sudo(self):
        artifact = Path(self.temp.name) / 'matrix.pkg.tar.zst'
        artifact.write_bytes(b'not the reviewed package')
        self.override({'matrix_package': {'path': str(artifact), 'sha256': '0' * 64}})
        self.states['matrix'] = 'DRIFT'
        with self.assertRaisesRegex(setup.SetupError, 'checksum mismatch'):
            self.manager.apply(confirm=lambda message: True)
        self.assertFalse(any(argv[0] == 'sudo' for argv in self.commands))

    def test_existing_native_bundle_can_refresh_only_after_separate_approval(self):
        self.override({'components': {'access': True}})
        self.states['access'] = 'DRIFT'
        (self.system / 'etc/atelier/access').mkdir(parents=True)
        helper = Mock()
        helper.state_path.return_value = self.home / '.local/state/setup-fixture.json'
        helper.access_status.side_effect = lambda baseline: (True, ['/etc/atelier/access/Theme.qml'] if self.states['access'] == 'DRIFT' else [])
        helper.access_install_command.return_value = ['sudo', 'python3', '-B', '/fixture/atelier/access/install_access.py', '--account', 'fixture']
        original = self.manager.run
        def run(argv, **kwargs):
            result = original(argv, **kwargs)
            if 'access/install_access.py' in ' '.join(map(str, argv)):
                self.states['access'] = 'OK'
            return result
        self.manager.run = run
        with patch.object(setup, 'Updater', return_value=helper):
            self.manager.apply(confirm=lambda message: False)
            self.assertFalse(any(argv[0] == 'sudo' for argv in self.commands))
            report = self.manager.apply(confirm=lambda message: True)
        self.assertFalse(any(f['component'] == 'access' and f['state'] == 'DRIFT' for f in report['findings']))
        commands = ' '.join(' '.join(argv) for argv in self.commands)
        self.assertIn('access/install_access.py', commands)
        for forbidden in ('--activate-greeter', 'systemctl', 'setup-oo7', 'enroll'):
            self.assertNotIn(forbidden, commands)

    def test_retirement_rejects_options_core_packages_and_required_components(self):
        for packages in (['--help'], ['sudo'], ['thunar'], ['fw16-ledmatrix']):
            with self.subTest(packages=packages):
                self.override({'retired_packages': packages})
                with self.assertRaises(setup.SetupError):
                    self.manager.inspect()

    def test_package_providers_and_version_constraints_use_dependency_queries(self):
        audit = setup.CollectedAudit(root=ROOT, home=self.home, machine='mini-mecha')
        with patch.object(setup.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '', '')) as run:
            audit.packages(['hyprland', 'quickshell>=0.3.2'])
        self.assertEqual([call.args[0] for call in run.call_args_list],
                         [['pacman', '-T', 'hyprland'], ['pacman', '-T', 'quickshell>=0.3.2']])
        self.assertEqual([f['state'] for f in audit.findings], ['OK', 'OK'])

    def test_newer_matrix_release_is_a_repair_even_when_existing_install_audits_ok(self):
        releases = Mock()
        update = dict(state='DRIFT', label='Matrix Studio version',
                      detail='Installed: 1.0.0-1; available: 1.1.0-1', release={'version': '1.1.0-1'})
        releases.status.return_value = update
        self.manager.releases = releases
        self.assertIn('matrix', self.manager.inspect()['repair_items'])
        def install(release, confirm):
            self.assertEqual(release['version'], '1.1.0-1')
            releases.status.return_value = dict(update, state='OK', detail='Installed: 1.1.0-1')
        releases.install.side_effect = install
        report = self.manager.apply(confirm=lambda message: True)
        self.assertNotIn('matrix', report['repair_items'])
        releases.install.assert_called_once()
        self.assertFalse(any(argv[0] == str(ROOT / 'setup.sh') for argv in self.commands))

    def test_matrix_only_update_never_repairs_other_components_or_removes_packages(self):
        self.states['ai'] = 'DRIFT'
        self.installed.add('nautilus')
        self.manager.releases = Mock()
        self.manager.releases.status.return_value = dict(
            state='DRIFT', label='Matrix Studio version', detail='Available: 1.1.0-1',
            release={'version': '1.1.0-1'})
        self.manager.apply(confirm=lambda message: True, matrix_only=True)
        self.manager.releases.install.assert_called_once()
        self.assertFalse(any(argv[0] in ('sudo', str(ROOT / 'setup.sh')) for argv in self.commands))

    def test_matrix_disabled_machine_never_checks_remote_or_offers_package_update(self):
        self.manager.hostname = 'oki-mecha'
        self.manager.releases = Mock()
        self.assertIsNone(self.manager.check_updates())
        report = self.manager.inspect()
        self.assertIsNone(report['matrix_update'])
        self.manager.releases.status.assert_not_called()
        self.manager.releases.check.assert_not_called()
