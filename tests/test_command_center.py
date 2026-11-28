"""Command center safety and browser integration, without launching applications."""
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

CONFIG = Path(__file__).resolve().parents[1] / 'quickshell/.config/quickshell/atelier'
spec = importlib.util.spec_from_file_location('command_center', CONFIG / 'command_center.py')
commands = importlib.util.module_from_spec(spec)
spec.loader.exec_module(commands)


class CalculationTest(unittest.TestCase):
    def test_arithmetic_precedence_constants_functions_and_exponent(self):
        for expression, expected in {
            '(24 + 6) / 3': '10', '2 + 3 * 4': '14', '2^10': '1024',
            '-2^2': '-4', 'sqrt(144)': '12', 'round(pi, 2)': '3.14',
            'sin(pi / 2)': '1', 'log(8, 2)': '3', '10 // 3': '3',
            '10 % 3': '1', '0.1 + 0.2': '0.3', '-0.0': '0',
        }.items():
            with self.subTest(expression=expression):
                self.assertEqual(commands.calculate(expression), expected)

    def test_invalid_inputs_and_unbounded_operations_are_rejected(self):
        for expression in (
            '', '2 +', '1/0', 'sqrt(-1)', '1e101', '1e100 * 2', '9**99999',
            '2**2**100', '9' * 257, '+'.join(['1'] * 70),
            '__import__("os").system("id")', 'pi.__class__', '[1, 2]',
            '(x for x in [1])', 'True + 1', '"hello"', 'round(3, 1.2)',
            'abs(x=1)', 'math.sqrt(4)', '2 << 100', '(-1)^0.5',
        ):
            with self.subTest(expression=expression):
                with self.assertRaises(ValueError):
                    commands.calculate(expression)


class BrowserTest(unittest.TestCase):
    def test_search_uses_current_default_browser_provider_not_a_url(self):
        spawn = Mock()
        browser = {'available': True, 'executable': '/opt/zen/zen-bin'}
        with patch.object(commands, 'default_search', return_value=browser) as resolve:
            commands.search_web('  fish & chips; $(id)  ', spawn)
            resolve.assert_called_once()
        spawn.assert_called_once_with(['/opt/zen/zen-bin', '--search', 'fish & chips; $(id)'])

    def test_invalid_or_unsupported_search_does_not_launch_anything(self):
        spawn = Mock()
        for query in ('', '   ', '\0', 'x' * 2049, None):
            with self.subTest(query=str(query)[:20]), self.assertRaises(ValueError):
                commands.search_web(query, spawn)
        with patch.object(commands, 'default_search', return_value={
                'available': False, 'reason': 'No default-provider search API'}):
            with self.assertRaisesRegex(ValueError, 'No default-provider'):
                commands.search_web('hello', spawn)
        spawn.assert_not_called()

    def test_search_exclusions_cannot_be_normalized_as_browser_flags(self):
        spawn = Mock()
        with patch.object(commands, 'default_search', return_value={
                'available': True, 'executable': '/opt/zen/zen-bin'}):
            commands.search_web('-site:example.com fish', spawn)
        spawn.assert_called_once_with(['/opt/zen/zen-bin', '--search', ' -site:example.com fish'])

    def test_supported_and_unsupported_default_browser_capabilities(self):
        app = Mock()
        app.get_display_name.return_value = 'Browser'
        gio = SimpleNamespace(AppInfo=SimpleNamespace(get_default_for_uri_scheme=Mock(return_value=app)))
        with patch.dict(sys.modules, {'gi.repository': SimpleNamespace(Gio=gio)}):
            app.get_executable.return_value = '/opt/zen/zen-bin'
            self.assertTrue(commands.default_search()['available'])
            gio.AppInfo.get_default_for_uri_scheme.assert_called_with('https')
            app.get_executable.return_value = '/usr/bin/chromium'
            self.assertFalse(commands.default_search()['available'])
            gio.AppInfo.get_default_for_uri_scheme.return_value = None
            self.assertFalse(commands.default_search()['available'])

    def test_desktop_actions_are_resolved_and_validated_before_native_activation(self):
        app = Mock()
        app.list_actions.return_value = ['new-private-window']
        with patch.object(commands, 'desktop_app', return_value=app), \
                patch.object(commands.subprocess, 'run') as run:
            commands.launch_desktop_action('zen.desktop', 'new-private-window')
            argv = run.call_args.args[0]
            self.assertEqual(argv[-3:], ['--desktop-action', 'zen.desktop', 'new-private-window'])
            self.assertIs(run.call_args.kwargs['stdout'], commands.subprocess.DEVNULL)
            with self.assertRaises(ValueError):
                commands.launch_desktop_action('zen.desktop', 'invented-command')
            self.assertEqual(run.call_count, 1)

    def test_desktop_id_cannot_be_a_path(self):
        with patch.dict(sys.modules, {'gi.repository': SimpleNamespace(GioUnix=Mock())}):
            for identifier in ('/tmp/foo.desktop', '../foo.desktop', 'zen.desktop\n', 'zen'):
                with self.subTest(identifier=identifier), self.assertRaises(ValueError):
                    commands.desktop_app(identifier)

    @unittest.skipUnless(importlib.util.find_spec('gi'), 'PyGObject required')
    def test_native_action_helper_launches_only_the_selected_desktop_action(self):
        from gi.repository import GioUnix
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            applications = root / 'applications'
            applications.mkdir()
            marker = root / 'action-ran'
            wrong = root / 'main-ran'
            entry = applications / 'atelier-action-test.desktop'
            entry.write_text('[Desktop Entry]\nType=Application\nName=Action test\n'
                             f'Exec=/usr/bin/touch {wrong}\nActions=test;\n'
                             f'[Desktop Action test]\nName=Test action\nExec=/usr/bin/touch {marker}\n')
            app = GioUnix.DesktopAppInfo.new_from_filename(str(entry))
            with patch.object(commands, 'desktop_app', return_value=app), \
                    patch.dict(os.environ, {'XDG_DATA_HOME': directory}):
                commands.launch_desktop_action('atelier-action-test.desktop', 'test')
            deadline = time.monotonic() + 2
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(marker.exists())
            self.assertFalse(wrong.exists())


class ProtocolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('center_backend', CONFIG / 'backend.py')
        cls.backend = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.backend)

    def test_calculator_result_is_tagged_and_errors_are_inline(self):
        with patch.dict(sys.modules, {'command_center': commands}), \
                patch.object(self.backend, 'emit') as emit:
            self.backend.action({'action': 'calculate', 'expression': '2+2', 'requestId': 19})
            emit.assert_called_once_with('calculation', {'value': '4', 'error': '', 'requestId': 19})
            emit.reset_mock()
            self.backend.action({'action': 'calculate', 'expression': '1/0', 'requestId': 20})
            event, payload = emit.call_args.args
            self.assertEqual(event, 'calculation')
            self.assertEqual(payload['requestId'], 20)
            self.assertTrue(payload['error'])
            self.assertEqual(payload['value'], '')

    def test_copy_recalculates_and_does_not_accept_arbitrary_result_payload(self):
        with patch.dict(sys.modules, {'command_center': commands}), \
                patch.object(self.backend.subprocess, 'run') as run:
            self.backend.action({'action': 'copy-calculation', 'expression': '3*7', 'value': 'untrusted'})
            self.assertEqual(run.call_args.args[0], ['wl-copy'])
            self.assertEqual(run.call_args.kwargs['input'], '21')

    def test_calculations_do_not_trigger_system_polling_or_retain_queries(self):
        with patch.dict(sys.modules, {'command_center': commands}), \
                patch.object(self.backend, 'emit'), \
                patch.object(self.backend, 'REFRESH') as refresh, \
                patch.object(self.backend, 'REFRESH_SYSTEM') as system:
            request = {'action': 'calculate', 'expression': '3+4', 'requestId': 1}
            self.backend.handle(request)
            self.assertEqual(request, {})
            refresh.set.assert_not_called()
            system.set.assert_not_called()

    def test_control_vocabulary_is_fixed_and_volume_rejects_coercion_or_clamping(self):
        for identifier, expected in {
            'shutdown': {'action': 'power', 'choice': 'shutdown'},
            'suspend': {'action': 'power', 'choice': 'suspend'},
            'volume-up': {'action': 'volume-step', 'delta': 5},
            'volume-down': {'action': 'volume-step', 'delta': -5},
            'mute': {'action': 'mute', 'mode': 'on'},
            'unmute': {'action': 'mute', 'mode': 'off'},
            'mic-mute': {'action': 'mic-mute', 'mode': 'on'},
            'wifi-off': {'action': 'wifi', 'enabled': False},
        }.items():
            with self.subTest(identifier=identifier):
                self.assertEqual(commands.control_request(identifier), expected)
        for invalid in (True, -1, 101, 2.5, '40', float('nan'), None):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                commands.control_request('volume-set', invalid)
        for invalid in ('systemctl reboot', 'shutdown; id', 'firmware', None, {}):
            with self.subTest(identifier=invalid), self.assertRaises(ValueError):
                commands.control_request(invalid)

    def test_direct_audio_controls_reuse_panel_adapter_with_explicit_mute_states(self):
        with patch.dict(sys.modules, {'command_center': commands}), \
                patch.object(self.backend, 'command') as command:
            self.backend.action({'action': 'command-control', 'id': 'volume-set', 'value': 40})
            command.assert_called_with(['wpctl', 'set-volume', '-l', '1', '@DEFAULT_AUDIO_SINK@', '0.400'])
            self.backend.action({'action': 'command-control', 'id': 'mic-unmute'})
            command.assert_called_with(['wpctl', 'set-mute', '@DEFAULT_AUDIO_SOURCE@', '0'])
            self.backend.action({'action': 'command-control', 'id': 'mute'})
            command.assert_called_with(['wpctl', 'set-mute', '@DEFAULT_AUDIO_SINK@', '1'])

    def test_direct_power_has_one_exact_request_no_fallback_or_detached_failure(self):
        with patch.object(self.backend, 'command') as command, \
                patch.object(self.backend, 'detached') as detached:
            for identifier, operation in (('shutdown', 'poweroff'), ('reboot', 'reboot'), ('suspend', 'suspend')):
                with self.subTest(identifier=identifier):
                    self.backend.action({'action': 'command-control', 'id': identifier})
                    command.assert_called_with(['systemctl', operation], timeout=30,
                                               stdin=self.backend.subprocess.DEVNULL)
            detached.assert_not_called()
            command.reset_mock()
            command.side_effect = self.backend.subprocess.TimeoutExpired('systemctl', 30)
            with self.assertRaisesRegex(ValueError, 'No fallback or retry'):
                self.backend.action({'action': 'command-control', 'id': 'reboot'})
            self.assertEqual(command.call_count, 1)
            detached.assert_not_called()

    def test_known_connections_are_validated_by_uuid_and_never_prompt_on_protocol_input(self):
        saved = [{'uuid': 'saved-uuid', 'name': 'Office', 'type': '802-11-wireless'}]
        with patch.object(self.backend, 'connections', return_value=saved), \
                patch.object(self.backend, 'command') as command:
            self.backend.action({'action': 'command-control', 'id': 'connection-up', 'uuid': 'saved-uuid'})
            command.assert_called_once_with(
                ['nmcli', '--wait', '20', 'connection', 'up', 'uuid', 'saved-uuid'],
                timeout=25, stdin=self.backend.subprocess.DEVNULL)
            for invalid in ('unknown', '--help', None):
                with self.assertRaises(ValueError):
                    self.backend.action({'action': 'command-control', 'id': 'connection-up', 'uuid': invalid})
            self.assertEqual(command.call_count, 1)

    def test_control_acknowledgement_is_correlated_and_error_does_not_retry(self):
        with patch.object(self.backend, 'command', side_effect=OSError('unavailable')) as command, \
                patch.object(self.backend, 'emit') as emit:
            self.backend.handle({'action': 'command-control', 'id': 'shutdown', 'requestId': 29})
            result = emit.call_args.args[1]
            self.assertFalse(result['ok'])
            self.assertEqual(result['requestId'], 29)
            self.assertEqual(command.call_count, 1)

    def test_apps_only_read_saved_connections_and_preserve_proton_management(self):
        saved = [
            {'uuid': 'wifi', 'name': 'Office', 'type': '802-11-wireless'},
            {'uuid': 'vpn', 'name': 'VPN', 'type': 'vpn'},
            {'uuid': 'wired', 'name': 'Wired', 'type': '802-3-ethernet'},
        ]
        with patch.dict(sys.modules, {'command_center': commands}), \
                patch.object(commands, 'default_search', return_value={
                    'available': True, 'name': 'Browser', 'reason': ''}), \
                patch.object(self.backend, 'app_entries', return_value=[]), \
                patch.object(self.backend, 'connections', side_effect=lambda active=False: saved[:1] if active else saved), \
                patch.object(self.backend.shutil, 'which', return_value='/usr/bin/protonvpn-app'), \
                patch.object(self.backend, 'command') as command, \
                patch.object(self.backend, 'detached') as detached, \
                patch.object(self.backend, 'emit') as emit:
            self.backend.action({'action': 'apps'})
            context = next(call.args[1] for call in emit.call_args_list if call.args[0] == 'control-context')
            self.assertEqual(context, {'connections': [{**saved[0], 'active': True}], 'proton': True})
            command.assert_not_called()
            detached.assert_not_called()

    def test_direct_audio_controls_share_ordering_with_existing_panel_audio_writes(self):
        applied = []
        def apply(request):
            if request['sequence'] == 1:
                time.sleep(.04)
            applied.append(request['sequence'])
        requests = [
            {'action': 'command-control', 'id': 'volume-set', 'value': 40, 'sequence': 1},
            {'action': 'volume-step', 'delta': 5, 'sequence': 2},
            {'action': 'command-control', 'id': 'mic-mute', 'sequence': 3},
        ]
        with patch.dict(sys.modules, {'command_center': commands}), \
                patch('sys.argv', ['backend.py']), \
                patch('sys.stdin', io.StringIO('\n'.join(json.dumps(r) for r in requests) + '\n')), \
                patch.object(self.backend, 'handle', side_effect=apply), \
                patch.object(self.backend, 'status', return_value={}), \
                patch.object(self.backend, 'watch_hyprland'), patch.object(self.backend, 'emit'):
            self.backend.main()
        self.assertEqual(applied, [1, 2, 3])
