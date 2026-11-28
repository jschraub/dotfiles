"""Advanced reboot requests with mocked commands only. Never writes EFI variables."""
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('advanced_power_backend',
    ROOT / 'quickshell/.config/quickshell/atelier/backend.py')
backend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)


class AdvancedPowerTest(unittest.TestCase):
    def capabilities(self, value='yes'):
        return {choice: {'available': value in ('yes', 'challenge'), 'status': value, 'reason': 'Not supported'}
                for choice in backend.BOOT_ACTIONS}

    def test_capability_queries_are_read_only_and_bounded(self):
        with patch.object(backend, 'command', return_value=json.dumps({'data': ['yes']})) as run:
            result = backend.boot_options()
        self.assertTrue(all(c['available'] for c in result.values()))
        self.assertEqual(run.call_count, 2)
        self.assertEqual({call.args[0][-1] for call in run.call_args_list},
                         {'CanRebootToFirmwareSetup', 'CanRebootToBootLoaderMenu'})
        for call in run.call_args_list:
            self.assertEqual(call.args[0][0], 'busctl')
            self.assertEqual(call.kwargs['timeout'], 3)

    def test_capabilities_distinguish_authorization_and_support(self):
        for value, expected in [('yes', True), ('challenge', True), ('no', False), ('na', False), ('other', False)]:
            with self.subTest(value=value), patch.object(backend, 'command', return_value=json.dumps({'data': [value]})):
                self.assertEqual(backend.boot_options()['firmware']['available'], expected)
        for failure in (ValueError(), OSError(), subprocess.TimeoutExpired('busctl', 2)):
            with patch.object(backend, 'command', side_effect=failure):
                result = backend.boot_options()
            self.assertFalse(result['firmware']['available'])
            self.assertIn('Unable to check', result['boot-menu']['reason'])

    def test_advanced_actions_use_exact_one_shot_flags_without_force_or_sudo(self):
        for choice, flag in [('firmware', '--firmware-setup'), ('boot-menu', '--boot-loader-menu=60s')]:
            with self.subTest(choice=choice), patch.object(backend, 'boot_options', return_value=self.capabilities()), \
                    patch.object(backend, 'command') as run, patch.object(backend, 'detached') as detached:
                backend.action({'action': 'power', 'choice': choice})
            run.assert_called_once_with(['systemctl', 'reboot', flag], timeout=60, stdin=subprocess.DEVNULL)
            detached.assert_not_called()

    def test_capability_is_rechecked_before_reboot(self):
        with patch.object(backend, 'boot_options', return_value=self.capabilities('na')), \
                patch.object(backend, 'command') as run:
            with self.assertRaisesRegex(ValueError, 'Not supported'):
                backend.advanced_reboot('firmware')
        run.assert_not_called()

    def test_failed_authorization_or_command_never_falls_back_to_plain_restart(self):
        with patch.object(backend, 'boot_options', return_value=self.capabilities()), \
                patch.object(backend, 'command', side_effect=subprocess.CalledProcessError(1, ['systemctl'])) as run, \
                patch.object(backend, 'detached') as detached:
            with self.assertRaisesRegex(ValueError, 'No fallback restart'):
                backend.advanced_reboot('boot-menu')
        self.assertEqual(run.call_count, 1)
        detached.assert_not_called()
        self.assertFalse(backend.POWER_LOCK.locked())

    def test_duplicate_and_unknown_requests_do_not_run_commands(self):
        with patch.object(backend, 'command') as run:
            backend.POWER_LOCK.acquire()
            try:
                with self.assertRaisesRegex(ValueError, 'already in progress'):
                    backend.advanced_reboot('firmware')
            finally:
                backend.POWER_LOCK.release()
            with self.assertRaisesRegex(ValueError, 'Unknown advanced'):
                backend.advanced_reboot('--force')
        run.assert_not_called()

    def test_failure_result_retains_choice_and_reports_error(self):
        request = {'action': 'power', 'choice': 'firmware'}
        with patch.object(backend, 'action', side_effect=ValueError('Authorization cancelled')), \
                patch.object(backend, 'emit') as emit:
            backend.handle(request)
        self.assertEqual(emit.call_args.args,
                         ('result', {'action': 'power', 'choice': 'firmware', 'ok': False,
                                     'message': 'Authorization cancelled'}))
        self.assertEqual(request, {})

    def test_opening_options_does_not_request_reboot(self):
        with patch.object(backend, 'boot_options', return_value=self.capabilities()) as read, \
                patch.object(backend, 'advanced_reboot') as reboot, patch.object(backend, 'emit') as emit:
            backend.action({'action': 'boot-options'})
        read.assert_called_once()
        reboot.assert_not_called()
        self.assertEqual(emit.call_args.args[0], 'boot-options')
