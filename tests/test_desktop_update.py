"""Updater integration tests: disposable Git repos/homes and recorded OS commands."""
from collections import Counter
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import update_desktop as update
import desktop_setup
sys.path.pop(0)


class RecordedUpdater(update.Updater):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.commands = []
        self.missing = []
        self.fail_on = None
        self.audit_failure = False

    def run(self, argv, **kwargs):
        argv = list(map(str, argv))
        self.commands.append(argv)
        if argv[0] == 'git':
            return super().run(argv, **kwargs)
        if self.fail_on and self.fail_on in ' '.join(argv):
            raise update.UpdateError('injected failure')
        if argv[:2] == ['pacman', '-T']:
            return subprocess.CompletedProcess(argv, 127 if self.missing else 0, '\n'.join(self.missing), '')
        if '-S' in argv:
            self.missing = []
        return subprocess.CompletedProcess(argv, 0, 'ready\n' if argv[0] == 'qs' else '', '')

    def audit(self, plan):
        self.commands.append(['AUDIT'])
        if self.audit_failure:
            raise update.UpdateError('audit failed')


class DesktopUpdateTest(unittest.TestCase):
    def setUp(self):
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'repo'
        self.home = self.base / 'home'
        self.system = self.base / 'system'
        self.root.mkdir()
        self.home.mkdir()
        self.atelier = self.home / 'code/atelier'
        self.env = patch.dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / '.config'),
                              XDG_STATE_HOME=str(self.home / '.local/state'), HYPR_MACHINE='mini-mecha',
                              ATELIER_DIR=str(self.atelier),
                              WAYLAND_DISPLAY='fixture', HYPRLAND_INSTANCE_SIGNATURE='fixture')
        self.env.start()
        self.addCleanup(self.env.stop)
        shutil.copyfile(ROOT / 'setup.sh', self.root / 'setup.sh')
        for item, anchors in update.ANCHORS.items():
            if item == 'quickshell':
                source = self.atelier / 'shell/.config/quickshell/atelier/shell.qml'
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text('quickshell\n')
                target = self.home / '.config/quickshell/atelier/shell.qml'
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(os.path.relpath(source, target.parent))
                continue
            anchor = anchors[0].format(machine='mini-mecha')
            # Directory anchors include one representative tracked file.
            if item in ('backgrounds', 'avatars', 'opencode'):
                anchor += '/fixture.txt'
            source = self.root / anchor
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(item + '\n')
            target = self.home / Path(anchor).relative_to(Path(anchor).parts[0])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.symlink_to(os.path.relpath(source, target.parent))
        # Seed standalone Atelier access fixtures so access_files() can verify both repos.
        (self.atelier / 'access/auth-setup/pam-method').mkdir(parents=True, exist_ok=True)
        (self.atelier / 'access/auth-setup/pam').mkdir(parents=True, exist_ok=True)
        (self.atelier / 'access/auth-setup/qmldir').write_text('singleton Theme 1.0 Theme.qml\n')
        (self.atelier / 'access/auth-setup/pam-method/pam_atelier_method.c').write_text('/* fixture */\n')
        (self.atelier / 'access/build_auth_method.py').write_text('# fixture\n')
        for name in ('atelier-lock', 'atelier-fingerprint', 'atelier-login', 'greetd'):
            (self.atelier / 'access/auth-setup/pam' / name).write_text(f'# {name}\n')
        for name in update.ACCESS_UI_FILES:
            p = self.atelier / 'shell/.config/quickshell/atelier' / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f'// {name}\n')
        for rel in ('backgrounds/.config/backgrounds/tolkien/balrog.jpg',
                    'greetd-setup/greeter-avatar.png',
                    'greetd-setup/etc/greetd/hyprland.lua',
                    'atelier-theme/.config/atelier/theme.json'):
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / rel).read_bytes())
        self.updater = RecordedUpdater(self.root, self.home, self.system, hostname='mini-mecha')
        self.git('init', '-b', 'main')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.git('config', 'user.name', 'Fixture')
        self.commit('initial')
        self.remote = self.base / 'remote.git'
        subprocess.run(['git', 'clone', '--bare', str(self.root), str(self.remote)], check=True, capture_output=True)
        self.git('remote', 'add', 'origin', str(self.remote))
        self.git('fetch', 'origin')
        self.git('branch', '--set-upstream-to=origin/main')
        self.agit('init', '-b', 'main')
        self.agit('config', 'user.email', 'fixture@example.invalid')
        self.agit('config', 'user.name', 'Fixture')
        self.agit('add', '.')
        self.agit('commit', '-m', 'standalone')
        self.agit('clone', '--bare', '.', str(self.base / 'atelier.git'))
        self.agit('remote', 'add', 'origin', str(self.base / 'atelier.git'))
        self.agit('fetch', 'origin')
        self.agit('branch', '--set-upstream-to=origin/main')

    def agit(self, *args):
        return self.git('-C', str(self.atelier), *args)

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-m', message)
        return self.git('rev-parse', 'HEAD')

    def plan(self):
        machine, items, entries = self.updater.preflight('mini-mecha')
        return self.updater.plan(machine, items, entries)

    def seed_state(self):
        path = self.updater.state_path('mini-mecha')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(machine='mini-mecha', checkout=str(self.root),
                                        revision=self.git('rev-parse', 'HEAD'), items=list(update.ANCHORS),
                                        atelier_checkout=str(self.atelier), atelier_revision=self.agit('rev-parse', 'HEAD'))))
        return path

    def remote_commit(self, relative, text):
        checkout = self.base / 'publisher'
        subprocess.run(['git', 'clone', str(self.remote), str(checkout)], check=True, capture_output=True)
        def git(*args):
            return subprocess.run(['git', *args], cwd=checkout, check=True, capture_output=True, text=True).stdout.strip()
        git('config', 'user.email', 'fixture@example.invalid')
        git('config', 'user.name', 'Fixture')
        path = checkout / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        git('add', '-A')
        git('commit', '-m', 'remote update')
        git('push', 'origin', 'main')
        return git('rev-parse', 'HEAD')

    def invoke(self, *args, answers=True):
        with patch.object(update, 'Updater', return_value=self.updater), patch.object(update.os, 'geteuid', return_value=1000), \
                patch.object(update, 'confirm', return_value=answers):
            return update.main(list(args))

    def stage_access(self):
        for source, destination in self.updater.access_files().items():
            contents = source.read_bytes()
            if source == self.root / 'greetd-setup/etc/greetd/hyprland.lua':
                contents = update.greeter_config(contents.decode()).encode()
            target = self.system / destination.lstrip('/')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)

    def test_status_distinguishes_last_verified_checkout_and_cached_incoming_changes(self):
        state = self.seed_state()
        recorded = state.read_bytes()
        revision = self.git('rev-parse', 'HEAD')
        incoming = self.remote_commit('install-atelier.sh', '#!/bin/sh\necho fixture\n')
        self.git('fetch', 'origin')
        output = io.StringIO()
        self.updater.commands.clear()
        with redirect_stdout(output):
            self.assertEqual(self.invoke('--status', '--json'), 0)
        status = json.loads(output.getvalue())
        self.assertEqual(status['checkout_revision'], revision)
        self.assertEqual(status['last_verified_revision'], revision)
        self.assertEqual(status['remote']['revision'], incoming)
        self.assertEqual(status['remote']['behind'], 1)
        self.assertTrue(status['remote']['cached'])
        self.assertIn('install-atelier.sh', status['incoming_changes'])
        self.assertIn('./setup.sh ai', [step['command'] for step in status['manual_steps']])
        self.assertEqual(state.read_bytes(), recorded)
        commands = '\n'.join(' '.join(command) for command in self.updater.commands)
        for forbidden in ('git fetch ', 'git merge ', 'stow --', 'hyprctl', 'sudo', 'setup.sh'):
            self.assertNotIn(forbidden, commands)
        self.assertFalse(state.with_suffix('.lock').exists())

    def test_status_reports_dirty_checkout_without_claiming_it_is_verified(self):
        state = self.seed_state()
        recorded = state.read_bytes()
        config = self.root / 'ghostty/.config/ghostty/config'
        config.write_text('keep this local edit\n')
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(self.invoke('--status', '--json'), 0)
        status = json.loads(output.getvalue())
        self.assertFalse(status['verified_current_checkout'])
        self.assertFalse(status['last_verified_checked'])
        self.assertTrue(any('local changes' in blocker for blocker in status['blockers']))
        self.assertEqual(config.read_text(), 'keep this local edit\n')
        self.assertEqual(state.read_bytes(), recorded)

    def test_ui_open_is_cached_only_and_check_fetches_without_deploying(self):
        state = self.seed_state()
        before = state.read_bytes()
        ui = update.UpdateController(self.updater)
        ui.handle('status')
        self.assertFalse(any(command[:2] == ['git', 'fetch'] for command in self.updater.commands))
        self.updater.commands.clear()
        reply = ui.handle('check')
        self.assertEqual(reply['status']['checkout_revision'], self.git('rev-parse', 'HEAD'))
        self.assertTrue(reply['checked_at'])
        self.assertEqual(sum(command[:2] == ['git', 'fetch'] for command in self.updater.commands), 1)
        self.assertEqual(state.read_bytes(), before)
        for command in self.updater.commands:
            self.assertNotIn(command[0], ('sudo', 'stow', 'hyprctl', 'ghostty'))
            self.assertNotEqual(command[:2], ['git', 'merge'])

    def test_ui_update_hands_off_once_to_reviewed_terminal_without_applying_in_worker(self):
        terminal = Mock()
        terminal.poll.return_value = None
        spawn = Mock(return_value=terminal)
        ui = update.UpdateController(self.updater, spawn=spawn)
        reply = ui.handle('update')
        self.assertTrue(reply['terminal_active'])
        argv = spawn.call_args.args[0]
        self.assertEqual(argv, [
            'ghostty', '--gtk-single-instance=false', '-e', sys.executable, '-B',
            str(self.root / 'scripts/run_desktop_update.py')
        ])
        with self.assertRaisesRegex(update.UpdateError, 'already open'):
            ui.handle('update')
        self.assertEqual(spawn.call_count, 1)
        self.assertFalse(self.updater.state_path('mini-mecha').exists())
        self.assertFalse(any(command[:2] == ['git', 'fetch'] for command in self.updater.commands))
        self.assertFalse(any(command[0] in ('sudo', 'stow', 'hyprctl') for command in self.updater.commands))

    def test_ui_setup_uses_fixed_action_id_and_requires_pulling_changed_sources_first(self):
        self.seed_state()
        self.remote_commit('install-atelier.sh', '#!/bin/sh\necho fixture\n')
        self.git('fetch', 'origin')
        terminal = Mock()
        terminal.poll.return_value = None
        spawn = Mock(return_value=terminal)
        ui = update.UpdateController(self.updater, spawn=spawn)
        step = ui.handle('status')['status']['manual_steps'][0]
        self.assertEqual(step['id'], 'setup-ai')
        self.assertFalse(step['ready'])
        with self.assertRaisesRegex(update.UpdateError, 'Pull|update'):
            ui.handle('setup-ai')
        spawn.assert_not_called()
        self.git('merge', '--ff-only', 'origin/main')
        step = ui.handle('status')['status']['manual_steps'][0]
        self.assertTrue(step['ready'])
        ui.handle('setup-ai')
        self.assertEqual(spawn.call_args.args[0][-2:], ['--action', 'setup-ai'])
        with self.assertRaisesRegex(update.UpdateError, 'already open'):
            ui.handle('setup-thunar')
        self.assertEqual(spawn.call_count, 1)

    def run_setup_terminal(self, action, exit_code=0, change_source=False):
        helper = self.root / 'scripts/run_desktop_update.py'
        helper.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / 'scripts/run_desktop_update.py', helper)
        setup = self.root / 'setup.sh'
        original = setup.read_text()
        # Only direct setup invocations are stubbed. Registry sourcing is real.
        setup.write_text(
            '#!/usr/bin/env bash\n'
            'if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then '
            + ('printf "# changed during setup\\n" >> install-atelier.sh; ' if change_source else '')
            + 'exit '
            + str(exit_code) + '; fi\n' + original)
        setup.chmod(0o700)
        self.commit('setup terminal fixture')
        self.git('push', 'origin', 'main')
        self.seed_state()
        source = self.root / ('install-atelier.sh' if action == 'setup-ai' else 'thunar/preferences.json')
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text('changed setup source\n')
        self.commit('changed setup source')
        self.git('push', 'origin', 'main')
        before = self.updater.state_path('mini-mecha').read_bytes()
        with patch.dict(sys.modules, update_desktop=update), \
                patch.object(update, 'Updater', return_value=self.updater), \
                patch.object(sys, 'argv', [str(helper), '--action', action]), \
                patch('builtins.input', return_value=''):
            runpy.run_path(str(helper), run_name='__main__')
        self.assertEqual(self.updater.state_path('mini-mecha').read_bytes(), before,
                         'Individual setup must not advance the verified desktop record')
        return source

    def test_successful_setup_clears_its_source_notice_without_advancing_desktop_verification(self):
        self.run_setup_terminal('setup-ai')
        status = self.updater.status()
        self.assertFalse(any(step['id'] == 'setup-ai' for step in status['manual_steps']))
        option = next(step for step in status['setup_options'] if step['id'] == 'setup-ai')
        self.assertIn('Optional setup', option['reason'])
        self.assertNotIn('install-atelier.sh', status['manual_review'])

    def test_setup_completion_survives_unrelated_commits_but_new_sources_restore_notice(self):
        source = self.run_setup_terminal('setup-ai')
        (self.root / 'notes.txt').write_text('unrelated change\n')
        self.commit('unrelated change')
        self.git('push', 'origin', 'main')
        self.assertFalse(any(step['id'] == 'setup-ai' for step in self.updater.status()['manual_steps']))
        source.write_text('new setup version\n')
        self.commit('new setup source')
        self.git('push', 'origin', 'main')
        self.assertTrue(any(step['id'] == 'setup-ai' for step in self.updater.status()['manual_steps']))

    def test_failed_or_cancelled_setup_does_not_clear_notice(self):
        self.run_setup_terminal('setup-ai', exit_code=130)
        self.assertFalse(self.updater.setup_state_path('mini-mecha').exists())
        self.assertTrue(any(step['id'] == 'setup-ai' for step in self.updater.status()['manual_steps']))

    def test_thunar_completion_does_not_clear_ai_followups(self):
        self.run_setup_terminal('setup-thunar')
        source = self.root / 'install-atelier.sh'
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text('# pending AI setup\n')
        self.commit('pending AI setup')
        self.git('push', 'origin', 'main')
        status = self.updater.status()
        self.assertEqual([step['id'] for step in status['manual_steps']], ['setup-ai'])
        self.assertNotIn('thunar/preferences.json', status['manual_review'])

    def test_corrupt_setup_receipt_is_preserved_and_never_claims_completion(self):
        self.run_setup_terminal('setup-ai')
        receipt = self.updater.setup_state_path('mini-mecha')
        receipt.write_text('invalid receipt')
        status = self.updater.status()
        self.assertFalse(status['can_update'])
        self.assertTrue(any('Invalid setup completion record' in reason for reason in status['blockers']))
        self.assertEqual(receipt.read_text(), 'invalid receipt')

    def test_setup_source_change_during_installation_does_not_create_completion(self):
        self.run_setup_terminal('setup-ai', change_source=True)
        self.assertFalse(self.updater.setup_state_path('mini-mecha').exists())
        self.assertIn('install-atelier.sh', self.git('status', '--porcelain'))

    def test_ui_update_revalidates_local_edits_instead_of_trusting_cached_status(self):
        spawn = Mock()
        ui = update.UpdateController(self.updater, spawn=spawn)
        self.assertTrue(ui.handle('status')['status']['can_update'])
        config = self.root / 'ghostty/.config/ghostty/config'
        config.write_text('keep local edit\n')
        with self.assertRaisesRegex(update.UpdateError, 'local changes'):
            ui.handle('update')
        spawn.assert_not_called()
        self.assertEqual(config.read_text(), 'keep local edit\n')

    def test_ui_fetch_failure_is_not_retried_and_does_not_echo_remote_credentials(self):
        self.updater.fail_on = 'git fetch'
        original = self.updater.run
        attempts = []

        def run(argv, **kwargs):
            if argv[:2] == ['git', 'fetch']:
                attempts.append(argv)
                raise update.UpdateError('DO_NOT_EMIT_REMOTE_CREDENTIAL')
            return original(argv, **kwargs)

        self.updater.run = run
        ui = update.UpdateController(self.updater)
        with self.assertRaises(update.UpdateError) as error:
            ui.handle('check')
        self.assertIn('Nothing was installed or retried', str(error.exception))
        self.assertNotIn('DO_NOT_EMIT', str(error.exception))
        self.assertEqual(len(attempts), 1)
        self.assertIsNone(ui.checked_at)

    def test_ui_status_detects_a_running_updater_without_creating_success(self):
        spawn = Mock()
        ui = update.UpdateController(self.updater, spawn=spawn)
        with update.update_lock(self.updater.state_path('mini-mecha')):
            status = ui.handle('status')['status']
            self.assertTrue(status['update_active'])
            self.assertFalse(status['can_update'])
            with self.assertRaises(update.UpdateError):
                ui.handle('update')
        spawn.assert_not_called()

    def test_success_record_distinguishes_automated_checks_from_untested_runtime(self):
        plan = self.plan()
        with patch.dict(os.environ, WAYLAND_DISPLAY='', HYPRLAND_INSTANCE_SIGNATURE=''), \
                update.update_lock(self.updater.state_path('mini-mecha')):
            self.updater.apply(plan)
        state = json.loads(self.updater.state_path('mini-mecha').read_text())
        self.assertTrue(state['verified_at'])
        self.assertEqual(state['checks']['configuration'], 'passed')
        self.assertEqual(state['checks']['installed_scope'], 'passed')
        self.assertEqual(state['checks']['quickshell'], 'not-tested')
        self.assertEqual(state['checks']['hyprland_runtime'], 'not-tested')
        self.assertEqual(state['checks']['hardware_and_authentication'], 'manual')

    def test_first_run_reconciles_only_installed_items_without_bootstraps(self):
        plan = self.plan()
        self.assertIsNone(plan['baseline'])
        self.assertEqual(set(plan['items']), set(update.ANCHORS))
        self.assertNotIn('greetd', plan['items'])
        self.seed_state().unlink()
        self.updater.apply(plan)
        commands = '\n'.join(' '.join(command) for command in self.updater.commands)
        for forbidden in ('fisher', 'setup.sh', 'setup-thunar.sh', '--activate-greeter', 'systemctl', 'kill', '-Syu'):
            self.assertNotIn(forbidden, commands)
        self.assertIn('stow --restow --no-folding', commands)
        zed = next(command for command in self.updater.commands if 'scripts/setup_zed.py' in command)
        self.assertIn('--no-runtime', zed, 'Routine updates must not rewrite editor associations')
        state = json.loads(self.updater.state_path('mini-mecha').read_text())
        self.assertEqual(state['revision'], plan['revision'])

    def test_selects_only_changed_installed_modules_and_tracks_manual_changes(self):
        self.seed_state()
        installer = self.root / 'install-atelier.sh'
        installer.write_text('#!/bin/sh\necho changed\n')
        plugins = self.root / 'fish/.config/fish/fish_plugins'
        plugins.write_text('new-plugin\n')
        self.commit('desktop change')
        plan = self.plan()
        self.assertEqual(plan['selected'], ['quickshell', 'fish'])
        self.assertEqual(plan['manual'], ['fish/.config/fish/fish_plugins'])
        self.assertNotIn('hyprland-oki-mecha', plan['stow'])

    def test_other_machine_changes_do_not_apply_to_laptop(self):
        self.seed_state()
        path = self.root / 'hyprland-oki-mecha/.config/hypr/hyprland.lua'
        path.parent.mkdir(parents=True)
        path.write_text('desktop-specific\n')
        self.commit('other machine')
        self.assertEqual(self.plan()['selected'], [])

    def test_refuses_dirty_tracked_files_wrong_machine_and_untracked_stow_sources(self):
        source = self.root / 'ghostty/.config/ghostty/config'
        original = source.read_bytes()
        source.write_text('local settings\n')
        with self.assertRaisesRegex(update.UpdateError, 'local changes'):
            self.plan()
        self.assertEqual(source.read_text(), 'local settings\n')
        source.write_bytes(original)
        with self.assertRaisesRegex(update.UpdateError, 'disagrees'):
            self.updater.preflight('oki-mecha')
        backup = source.with_name('config.backup')
        backup.write_text('keep me')
        with self.assertRaisesRegex(update.UpdateError, 'Untracked files'):
            self.plan()
        self.assertEqual(backup.read_text(), 'keep me')

    def test_generated_bytecode_does_not_block_preflight_and_is_not_deleted(self):
        (self.root / '.gitignore').write_text('__pycache__/\n*.py[co]\n*.keyring\n')
        self.commit('ignore generated bytecode')
        caches = [
            'hyprland-common/.config/hypr/scripts/__pycache__/keybindings.cpython-314.pyc',
            'hyprland-common/.local/bin/__pycache__/desktop-polkitcpython-314.pyc',
            'keyring/.local/lib/atelier-keyring/__pycache__/credentials.cpython-314.pyc',
            'quickshell/.config/quickshell/atelier/__pycache__/backend.cpython-314.pyc',
            'quickshell/.config/quickshell/atelier/legacy.pyo',
        ]
        for name in caches:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'generated-bytecode-fixture')
        machine, _, _ = self.updater.preflight('mini-mecha')
        self.assertEqual(machine, 'mini-mecha')
        for name in caches:
            self.assertEqual((self.root / name).read_bytes(), b'generated-bytecode-fixture')
        secret = self.root / 'keyring/.local/lib/atelier-keyring/private.keyring'
        secret.write_text('private-fixture')
        with self.assertRaisesRegex(update.UpdateError, 'Untracked files'):
            self.updater.preflight('mini-mecha')
        self.assertEqual(secret.read_text(), 'private-fixture')

    def test_real_stow_excludes_bytecode_in_both_simulation_and_deployment(self):
        if not shutil.which('stow'):
            self.skipTest('GNU Stow unavailable')
        self.seed_state()
        path = self.root / 'ghostty/.config/ghostty/config'
        path.write_text('changed-ghostty-fixture\n')
        self.commit('changed ghostty')
        self.git('push', 'origin', 'main')
        cache = path.parent / '__pycache__/helper.cpython-314.pyc'
        cache.parent.mkdir()
        cache.write_bytes(b'generated-fixture')
        self.assertEqual(self.invoke('--non-interactive'), 0)
        stow = [command for command in self.updater.commands if command[0] == 'stow']
        self.assertGreaterEqual(len(stow), 2)
        self.assertEqual(sum('--simulate' not in command for command in stow), 1)
        for command in stow:
            self.assertIn('--ignore=' + update.STOW_IGNORE, command)
        real = update.Updater(self.root, self.home, self.system, hostname='mini-mecha')
        for command in stow:
            real.run(command, capture=True)
        self.assertEqual(cache.read_bytes(), b'generated-fixture')
        target = self.home / '.config/ghostty/__pycache__'
        self.assertFalse(target.exists())
        self.assertIn(update.STOW_IGNORE, (ROOT / 'setup.sh').read_text())


    def test_check_and_dry_run_do_not_fetch_write_state_or_apply(self):
        for option in ('--check', '--dry-run'):
            self.updater.commands.clear()
            before = sorted(str(path.relative_to(self.base)) for path in self.base.rglob('*'))
            self.assertEqual(self.invoke(option), 0)
            after = sorted(str(path.relative_to(self.base)) for path in self.base.rglob('*'))
            self.assertEqual(before, after)
            for command in self.updater.commands:
                self.assertNotIn('fetch', command)
                self.assertNotIn('merge', command)
                self.assertNotIn('sudo', command)
                self.assertNotIn('--restow', command if '--simulate' not in command else [])
            self.assertFalse(self.updater.state_path('mini-mecha').exists())

    def test_authentication_refresh_requires_separate_consent_and_never_activates(self):
        self.stage_access()
        path = self.system / 'etc/atelier/access/Theme.qml'
        path.write_text('older theme')
        plan = self.plan()
        self.assertEqual(plan['access'], ['/etc/atelier/access/Theme.qml'])
        record = self.seed_state()
        before = record.read_bytes()
        with patch.object(update, 'confirm', return_value=False), self.assertRaisesRegex(update.UpdateError, 'deferred'):
            self.updater.apply(plan)
        self.assertEqual(record.read_bytes(), before)
        self.updater.commands.clear()
        with patch.object(update, 'confirm', return_value=True):
            self.updater.apply(plan)
        commands = [command for command in self.updater.commands if command[0] == 'sudo']
        self.assertEqual(len(commands), 1)
        self.assertIn('--account', commands[0])
        self.assertNotIn('--activate-greeter', commands[0])

    def test_failures_do_not_advance_last_success(self):
        path = self.seed_state()
        before = path.read_bytes()
        source = self.root / 'ghostty/.config/ghostty/config'
        source.write_text('update\n')
        self.commit('update')
        plan = self.plan()
        self.updater.fail_on = 'stow --restow'
        with self.assertRaisesRegex(update.UpdateError, 'injected'):
            self.updater.apply(plan)
        self.assertEqual(path.read_bytes(), before)
        self.updater.fail_on = None
        self.updater.audit_failure = True
        with self.assertRaisesRegex(update.UpdateError, 'audit failed'):
            self.updater.apply(plan)
        self.assertEqual(path.read_bytes(), before)

    def test_provider_dependencies_and_native_locker_do_not_reinstall_hyprlock(self):
        selector = self.home / '.config/dotfiles/lock-screen'
        selector.parent.mkdir(parents=True, exist_ok=True)
        selector.write_text('atelier\n')
        self.updater.missing = ['wl-clipboard']
        plan = self.plan()
        query = next(command for command in self.updater.commands if command[:2] == ['pacman', '-T'])
        self.assertNotIn('hyprlock', query)
        self.assertEqual(plan['missing'], ['wl-clipboard'])

    def test_invalid_success_record_is_not_silently_replaced(self):
        path = self.seed_state()
        path.write_text('{invalid json')
        with self.assertRaisesRegex(update.UpdateError, 'Invalid/unrelated'):
            self.plan()
        self.assertEqual(path.read_text(), '{invalid json')

    def test_normal_run_fetches_fast_forwards_and_records_success(self):
        self.seed_state()
        revision = self.remote_commit('quickshell/.config/quickshell/atelier/shell.qml', 'new remote UI\n')
        self.assertEqual(self.invoke(), 0)
        self.assertIn(['git', 'fetch', 'origin'], self.updater.commands)
        self.assertIn(['git', 'merge', '--ff-only', 'origin/main'], self.updater.commands)
        self.assertEqual(json.loads(self.updater.state_path('mini-mecha').read_text())['revision'], revision)

    def test_updated_updater_requires_fresh_process_before_any_installation(self):
        record = self.seed_state()
        original = record.read_bytes()
        self.remote_commit('scripts/update_desktop.py', '# new updater implementation\n')
        with self.assertRaisesRegex(update.UpdateError, 'Updater code changed'):
            self.invoke()
        self.assertEqual(record.read_bytes(), original)
        self.assertFalse(any(command[0] == 'stow' for command in self.updater.commands))

    def test_ahead_local_main_is_rejected_without_resetting(self):
        path = self.root / 'local.txt'
        path.write_text('local commit\n')
        revision = self.commit('unpublished local work')
        with self.assertRaisesRegex(update.UpdateError, 'ahead of or diverged'):
            self.invoke()
        self.assertEqual(self.git('rev-parse', 'HEAD'), revision)
        self.assertEqual(path.read_text(), 'local commit\n')

    def test_cancel_before_fetch_leaves_checkout_and_success_untouched(self):
        path = self.seed_state()
        before = path.read_bytes()
        with self.assertRaisesRegex(update.UpdateError, 'Cancelled'):
            self.invoke(answers=False)
        self.assertNotIn(['git', 'fetch', 'origin'], self.updater.commands)
        self.assertEqual(path.read_bytes(), before)

    def test_non_interactive_updates_without_any_confirmation(self):
        self.seed_state()
        with patch.object(update, 'confirm', side_effect=AssertionError('must not prompt')):
            with patch.object(update, 'Updater', return_value=self.updater), patch.object(update.os, 'geteuid', return_value=1000):
                self.assertEqual(update.main(['--non-interactive']), 0)
        self.assertIn(['git', 'fetch', 'origin'], self.updater.commands)
        self.assertFalse(any(command[0] == 'sudo' for command in self.updater.commands))

    def test_non_interactive_defers_privileged_work_without_prompt_or_success(self):
        for kind in ('dependencies', 'authentication'):
            with self.subTest(kind=kind):
                self.updater.non_interactive = True
                record = self.seed_state()
                before = record.read_bytes()
                plan = self.plan()
                plan['missing'] = ['wl-clipboard'] if kind == 'dependencies' else []
                plan['access'] = ['/etc/atelier/access/Theme.qml'] if kind == 'authentication' else []
                self.updater.commands.clear()
                with patch.object(update, 'confirm', side_effect=AssertionError('must not prompt')):
                    with self.assertRaisesRegex(update.UpdateError, 'Run ./update.sh interactively'):
                        self.updater.apply(plan)
                self.assertEqual(record.read_bytes(), before)
                self.assertEqual(self.updater.commands, [])

    def test_non_interactive_commands_disable_stdin_and_git_authentication_prompts(self):
        self.updater.non_interactive = True
        result = subprocess.CompletedProcess(['git'], 0, '', '')
        with patch.object(update.subprocess, 'run', return_value=result) as run:
            update.Updater.run(self.updater, ['git', 'fetch', 'origin'])
        options = run.call_args.kwargs
        self.assertEqual(options['stdin'], subprocess.DEVNULL)
        self.assertEqual(options['env']['GIT_TERMINAL_PROMPT'], '0')
        self.assertIn('-oBatchMode=yes', options['env']['GIT_SSH_COMMAND'])

    def test_update_lock_excludes_concurrent_runs(self):
        path = self.updater.state_path('mini-mecha')
        with update.update_lock(path):
            with self.assertRaisesRegex(update.UpdateError, 'Another updater'):
                with update.update_lock(path):
                    self.fail('lock should not be acquired')

    def publish_atelier_change(self):
        publisher = self.base / 'atelier-publisher'
        self.agit('clone', str(self.base / 'atelier.git'), str(publisher))
        (publisher / 'shell/new.qml').write_text('fixture')
        self.git('-C', str(publisher), 'add', '.')
        self.git('-C', str(publisher), '-c', 'user.name=Fixture', '-c', 'user.email=f@example.invalid',
                 'commit', '-m', 'standalone change')
        self.git('-C', str(publisher), 'push', 'origin', 'main')
        return self.git('-C', str(publisher), 'rev-parse', 'HEAD')

    def install_plugins(self):
        from atelier_plugins import PluginInstall
        source = self.base / 'publisher'
        source.mkdir()
        self.git('-C', str(source), 'init', '-b', 'main')
        for name in ('weather', 'codex-usage', 'keep-awake'):
            folder = source / name
            folder.mkdir()
            manifest = dict(version=1, id=name, name=name)
            if name == 'keep-awake':
                manifest.update(binding='idle-inhibitor', active='ON', inactive='OFF')
            else:
                manifest.update(panel='Panel.qml', provider='read.py')
                (folder / 'Panel.qml').write_text('import QtQuick\nItem {}')
                (folder / 'read.py').write_text('#!/usr/bin/env python3\nraise RuntimeError()')
                (folder / 'read.py').chmod(0o755)
            (folder / 'plugin.json').write_text(json.dumps(manifest))
        self.git('-C', str(source), 'add', '.')
        self.git('-C', str(source), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 'commit', '-m', 'plugins')
        os.environ.update(ATELIER_PLUGINS_REPO=str(source), XDG_DATA_HOME=str(self.home / 'data'))
        self.updater = RecordedUpdater(self.root, self.home, self.system, hostname='mini-mecha')
        installation = PluginInstall(self.home)
        installation.install()
        return installation, source

    @unittest.skipUnless(os.access('/usr/lib/qt6/bin/qmlformat', os.X_OK), 'Qt 6 qmlformat unavailable')
    def test_plugins_prefer_qt6_and_reject_invalid_panel(self):
        tools = self.base / 'qt5'
        tools.mkdir()
        formatter = tools / 'qmlformat'
        formatter.write_text('#!/bin/sh\nexit 1\n')
        formatter.chmod(0o755)
        with patch.dict(os.environ, PATH=f'{tools}:{os.environ["PATH"]}'):
            installation, _ = self.install_plugins()
            (installation.repo / 'weather/Panel.qml').write_text('import QtQuick\nItem {')
            with self.assertRaisesRegex(update.PluginError, 'weather.*qmlformat'):
                installation.validate_files()

    def test_plugin_formatter_fallback_checks_qt_version(self):
        import atelier_plugins
        with (patch.object(os, 'access', return_value=False),
              patch.object(shutil, 'which', side_effect=lambda name: '/usr/bin/qmlformat' if name == 'qmlformat' else None),
              patch.object(subprocess, 'run') as run):
            for version, expected in [(b'5.15.18', None), (b'6.12.1', '/usr/bin/qmlformat')]:
                run.return_value = subprocess.CompletedProcess([], 0, b'qmlformat ' + version, b'')
                self.assertEqual(atelier_plugins.qt6_formatter(), expected)

    def test_plugin_only_update_records_verified_revision_and_preserves_settings(self):
        installation, source = self.install_plugins()
        path = self.seed_state()
        state = json.loads(installation.config.read_text())
        self.assertEqual({p['id'] for p in state['plugins']}, {'weather', 'keep-awake'})
        state['plugins'] = []
        installation.config.write_text(json.dumps(state))
        before = installation.config.read_bytes()
        installation.install()
        self.assertFalse(self.updater.status()['verified_current_checkout'])
        self.updater.apply(self.plan())
        old = json.loads(path.read_text())
        (source / 'weather/Panel.qml').write_text('import QtQuick\nRectangle {}')
        self.git('-C', str(source), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 'commit', '-am', 'weather')
        status = update.UpdateController(self.updater).handle('check')['status']
        self.assertEqual(status['plugins_remote']['behind'], 1)
        self.assertEqual(status['plugins_revision'], old['plugins_revision'])
        self.assertEqual(self.invoke('--non-interactive'), 0)
        new = json.loads(path.read_text())
        self.assertEqual(new['plugins_revision'], self.git('-C', str(source), 'rev-parse', 'HEAD'))
        self.assertEqual(new['atelier_revision'], old['atelier_revision'])
        self.assertEqual(installation.config.read_bytes(), before)
        self.assertTrue(self.updater.status()['verified_current_checkout'])

    def test_plugin_edit_and_missing_installation_block_updates(self):
        installation, _ = self.install_plugins()
        path = self.seed_state()
        self.updater.apply(self.plan())
        before = path.read_bytes()
        panel = installation.repo / 'weather/Panel.qml'
        panel.write_text('local')
        self.assertFalse(self.updater.status()['can_update'])
        with self.assertRaises(update.UpdateError):
            self.invoke('--non-interactive')
        self.assertEqual(panel.read_text(), 'local')
        installation.repo.rename(self.base / 'moved')
        self.assertFalse(self.updater.status()['can_update'])
        self.assertEqual(path.read_bytes(), before)

    def test_invalid_incoming_plugin_is_not_deployed_or_recorded(self):
        installation, source = self.install_plugins()
        path = self.seed_state()
        self.updater.apply(self.plan())
        before = path.read_bytes()
        head = installation.revision()
        (source / 'weather/read.py').write_text('if incomplete')
        self.git('-C', str(source), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 'commit', '-am', 'broken provider')
        with self.assertRaisesRegex(update.UpdateError, 'broken weather'):
            self.invoke('--non-interactive')
        self.assertEqual(installation.revision(), head)
        self.assertEqual(path.read_bytes(), before)

    def test_plugin_setup_preserves_local_settings_and_refuses_invalid_configuration(self):
        installation, _ = self.install_plugins()
        config = json.loads(installation.config.read_text())
        config['plugins'][1]['settings'] = dict(latitude=0, longitude=0, unit='F')
        config['wallpaper'] = dict(path='example')
        original = json.dumps(config)
        installation.config.write_text(original)
        installation.install()
        self.assertEqual(installation.config.read_text(), original)
        findings = []
        installation.audit(lambda *row: findings.append(row))
        self.assertEqual({row[0] for row in findings}, {'OK'})
        installation.config.write_text('{')
        with self.assertRaisesRegex(update.PluginError, 'Invalid Atelier'):
            installation.install()
        self.assertEqual(installation.config.read_text(), '{')

    def test_codex_login_check_is_explicit_and_redacted(self):
        import atelier_plugins
        installation, _ = self.install_plugins()
        installation.config.write_text(json.dumps(dict(version=1, plugins=[dict(id='codex-usage')])))
        with patch.object(atelier_plugins, 'codex_status') as login:
            installation.audit(lambda *row: None)
            login.assert_not_called()
        with patch.object(shutil, 'which', return_value='/fixture/codex'), patch.object(subprocess, 'run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, b'', b'Logged in using ChatGPT\nPRIVATE')
            state, message = atelier_plugins.codex_status()
            self.assertEqual(run.call_args.args[0], ['codex', 'login', 'status'])
            self.assertEqual(state, 'OK')
            self.assertNotIn('PRIVATE', message)
            run.return_value = subprocess.CompletedProcess([], 0, b'Logged in using an API key PRIVATE', b'')
            self.assertEqual(atelier_plugins.codex_status()[0], 'UNKNOWN')

    def test_plugin_record_must_match_history_and_audit_must_pass(self):
        installation, _ = self.install_plugins()
        path = self.seed_state()
        before = path.read_bytes()
        self.updater.audit_failure = True
        with self.assertRaisesRegex(update.UpdateError, 'audit failed'):
            self.updater.apply(self.plan())
        self.assertEqual(path.read_bytes(), before)
        state = json.loads(before)
        state.update(plugins_revision=state['revision'], plugins_checkout=str(installation.repo))
        path.write_text(json.dumps(state))
        with self.assertRaisesRegex(update.UpdateError, 'Invalid/unrelated'):
            self.plan()

    @unittest.skipUnless(shutil.which('fish'), 'Fish unavailable')
    def test_upall_desktop_stage_fetches_atelier_even_when_dotfiles_is_current(self):
        revision = self.publish_atelier_change()
        installation, source = self.install_plugins()
        (source / 'weather/Panel.qml').write_text('import QtQuick\nRectangle {}')
        self.git('-C', str(source), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                 'commit', '-am', 'update plugin')
        # Run the actual Fish handoff and updater planner. Only fixture Git
        # commands execute. Stow, package, audit and runtime calls are recorded.
        wrapper = self.root / 'update.sh'
        wrapper.write_text(f'''#!{sys.executable} -B
from pathlib import Path
import sys
sys.path.insert(0, {str(ROOT / 'tests')!r})
from test_desktop_update import RecordedUpdater, update
root = Path(__file__).parent
fixture = RecordedUpdater(root, root.parent / 'home', root.parent / 'system', hostname='mini-mecha')
update.Updater = lambda: fixture
assert sys.argv[1:] == ['--non-interactive']
raise SystemExit(update.main())
''')
        wrapper.chmod(0o700)
        self.commit('fixture updater entry point')
        self.git('push', 'origin', 'main')
        path = self.seed_state()
        dotfiles = self.git('rev-parse', 'HEAD')
        fn = ROOT / 'fish/.config/fish/functions/upall.fish'
        result = subprocess.run(['fish', '--no-config', '-c', 'source "$argv[1]"; __upall_desktop_update', str(fn)],
                                env=dict(os.environ, DOTFILES_DIR=str(self.root)), capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        state = json.loads(path.read_text())
        self.assertEqual(state['revision'], dotfiles)
        self.assertEqual(state['atelier_revision'], revision)
        self.assertEqual(self.agit('rev-parse', 'HEAD'), revision)
        self.assertEqual(state['plugins_revision'], self.git('-C', str(source), 'rev-parse', 'HEAD'))
        self.assertEqual(installation.revision(), state['plugins_revision'])

    def test_standalone_only_update_checks_both_origins_and_pins_the_reviewed_revision(self):
        path = self.seed_state()
        self.publish_atelier_change()
        before = self.agit('rev-parse', 'HEAD')
        status = update.UpdateController(self.updater).handle('check')['status']
        self.assertEqual(status['atelier_remote']['behind'], 1)
        self.assertEqual(self.agit('rev-parse', 'HEAD'), before)
        self.assertEqual(self.invoke(), 0)
        after = self.agit('rev-parse', 'HEAD')
        self.assertNotEqual(before, after)
        self.assertEqual(json.loads(path.read_text())['atelier_revision'], after)
        self.assertTrue(any('--revision' in cmd and after in cmd for cmd in self.updater.commands))
        self.assertTrue(self.updater.status()['verified_current_checkout'])

    def test_atelier_runtime_changes_invalidate_only_ai_completion(self):
        self.run_setup_terminal('setup-ai')
        (self.atelier / 'ai').mkdir()
        (self.atelier / 'ai/client.mjs').write_text('fixture')
        self.agit('add', 'ai')
        self.agit('commit', '-m', 'runtime')
        self.agit('push', 'origin', 'main')
        status = self.updater.status()
        self.assertEqual(status['atelier_local_changes'], ['ai/client.mjs'])
        self.assertEqual([step['id'] for step in status['manual_steps']], ['setup-ai'])
        self.assertEqual(status['refresh'], ['quickshell'])

    def test_ignored_atelier_deployment_file_blocks_without_removing_it(self):
        (self.atelier / '.git/info/exclude').write_text('*.private\n')
        local = self.atelier / 'shell/fixture.private'
        local.write_text('fixture')
        self.assertFalse(self.updater.status()['can_update'])
        with self.assertRaisesRegex(update.UpdateError, 'Untracked files in Atelier'):
            self.invoke()
        self.assertTrue(local.exists())

    def test_atelier_ahead_blocks_both_merges(self):
        path = self.seed_state()
        before = path.read_bytes()
        self.agit('commit', '--allow-empty', '-m', 'unpublished')
        self.assertFalse(self.updater.status()['can_update'])
        with self.assertRaisesRegex(update.UpdateError, 'Atelier main is ahead'):
            self.invoke()
        self.assertFalse(any('merge' in cmd for cmd in self.updater.commands))
        self.assertEqual(path.read_bytes(), before)

    def test_unrelated_or_invalid_atelier_baseline_blocks_verification(self):
        path = self.seed_state()
        state = json.loads(path.read_text())
        for invalid in ({'atelier_revision': state['revision']}, {'atelier_checkout': '/other'},
                        {'atelier_revision': 'HEAD'}, {'checks': None}):
            path.write_text(json.dumps(state | invalid))
            with self.assertRaisesRegex(update.UpdateError, 'Invalid/unrelated'):
                self.plan()
            self.assertEqual(json.loads(path.read_text()), state | invalid)

    def test_pam_refresh_requires_verified_access_at_previous_atelier_revision(self):
        self.stage_access()
        path = self.seed_state()
        old = path.read_text()
        self.updater.apply(self.plan())
        verified = path.read_text()
        source = self.atelier / 'access/auth-setup/pam/atelier-lock'
        source.write_text('# revised policy\n')
        self.agit('commit', '-am', 'new policy')
        self.agit('push', 'origin', 'main')
        self.assertEqual(self.plan()['access'], ['/etc/pam.d/atelier-lock'])
        self.assertFalse(self.updater.status()['verified_current_checkout'])
        path.write_text(old)
        with self.assertRaisesRegex(update.UpdateError, 'PAM policy differs'):
            self.plan()
        path.write_text(verified)
        plan = self.plan()
        (self.system / 'etc/pam.d/atelier-lock').write_text('local policy\n')
        with patch.object(update, 'confirm', return_value=True), self.assertRaisesRegex(update.UpdateError, 'PAM policy differs'):
            self.updater.apply(plan)
        self.assertEqual(path.read_text(), verified)
        self.assertFalse(any(cmd[0] == 'sudo' for cmd in self.updater.commands))

    def test_legacy_record_needs_reconciliation_and_dirty_atelier_blocks_apply(self):
        path = self.seed_state()
        state = json.loads(path.read_text())
        del state['atelier_revision'], state['atelier_checkout']
        path.write_text(json.dumps(state))
        plan = self.plan()
        self.assertIn('quickshell', plan['selected'])
        self.assertFalse(self.updater.status()['verified_current_checkout'])
        (self.atelier / 'shell/local.qml').write_text('local')
        with self.assertRaises(update.UpdateError):
            self.updater.apply(plan)
        self.assertFalse(self.updater.status()['can_update'])
        self.assertEqual(json.loads(path.read_text()), state)

    def test_local_pam_customizations_are_never_automatically_replaced(self):
        self.stage_access()
        target = self.system / 'etc/pam.d/atelier-lock'
        target.write_text('local authentication policy\n')
        with self.assertRaisesRegex(update.UpdateError, 'PAM policy differs'):
            self.plan()
        self.assertEqual(target.read_text(), 'local authentication policy\n')

    def test_stow_simulation_preserves_foreign_configuration(self):
        if not shutil.which('stow'):
            self.skipTest('GNU Stow unavailable')
        target = self.home / '.config/quickshell/atelier/Theme.qml'
        target.write_text('foreign configuration\n')
        real = update.Updater(self.root, self.home, self.system, hostname='mini-mecha')
        with self.assertRaises(update.UpdateError):
            real.simulate_stow(['quickshell'])
        self.assertEqual(target.read_text(), 'foreign configuration\n')
        self.assertFalse(target.is_symlink())

    def test_stow_handles_folded_directories_without_modifying_checkout(self):
        if not shutil.which('stow'):
            self.skipTest('GNU Stow unavailable')
        target = self.home / '.config/ghostty'
        (target / 'config').unlink()
        target.rmdir()
        target.symlink_to(os.path.relpath(self.root / 'ghostty/.config/ghostty', target.parent), target_is_directory=True)
        real = update.Updater(self.root, self.home, self.system, hostname='mini-mecha')
        real.simulate_stow(['ghostty'])
        real.run(['stow', '--restow', '--no-folding', '--dir', self.root, '--target', self.home, 'ghostty'])
        self.assertEqual(self.git('status', '--porcelain', '--untracked-files=no'), '')
        self.assertEqual((target / 'config').resolve(), self.root / 'ghostty/.config/ghostty/config')

    def test_source_change_during_confirmation_stops_before_applying(self):
        plan = self.plan()
        path = self.root / 'ghostty/.config/ghostty/config'
        path.write_text('concurrent edit\n')
        self.updater.commands.clear()
        with self.assertRaisesRegex(update.UpdateError, 'changed after planning'):
            self.updater.apply(plan)
        self.assertTrue(all(command[0] == 'git' for command in self.updater.commands))

    def test_only_expected_manual_unknowns_allow_success(self):
        class FixtureAudit:
            unknown = 'runtime appearance'

            def __init__(self, **kwargs):
                self.counts = Counter()

            def packages(self, packages):
                pass

            def item(self, item, entries):
                self.report('UNKNOWN', self.unknown)

            def report(self, state, label, detail=''):
                self.counts[state] += 1

        plan = self.plan()
        with patch.object(update, 'Audit', FixtureAudit):
            update.Updater.audit(self.updater, plan)
            FixtureAudit.unknown = 'unreadable system configuration'
            with self.assertRaisesRegex(update.UpdateError, 'Audit needs attention'):
                update.Updater.audit(self.updater, plan)
