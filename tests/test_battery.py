"""Laptop capability fixtures. No host settings, package installs or real sudo."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'quickshell/.config/quickshell/atelier/battery.py'
spec = importlib.util.spec_from_file_location('atelier_battery', MODULE)
battery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(battery)


class BatteryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.calls = []
        self.active = 'balanced'
        self.controller = battery.BatteryController(root=self.root, run=self.command, spawn=Mock())

    def device(self, name='BAT1', **values):
        path = self.root / name
        path.mkdir(exist_ok=True)
        for key, value in dict(type='Battery', capacity='50', status='Discharging', **values).items():
            (path / key).write_text(str(value))
        return path

    def command(self, argv, **kwargs):
        self.calls.append((argv, kwargs))
        output = ''
        if argv == ['powerprofilesctl', 'list']:
            output = '  power-saver:\n    CpuDriver: amd_pstate\n* balanced:\n  performance:\n    Degraded: high-operating-temperature\n'
        elif argv == ['powerprofilesctl', 'get']:
            output = self.active + '\n'
        elif argv[:2] == ['powerprofilesctl', 'set']:
            self.active = argv[2]
        elif argv[:4] == ['sudo', '--', '/usr/bin/tee', '--']:
            Path(argv[-1]).write_text(kwargs['input'])
        return subprocess.CompletedProcess(argv, 0, output, '')

    def test_desktop_has_no_fake_battery_and_status_is_read_only(self):
        state = self.controller.status()
        self.assertEqual(state['batteries'], [])
        self.assertEqual(state['profiles']['active'], 'balanced')
        self.assertFalse(any(call[0][0] == 'sudo' for call in self.calls))
        self.controller.spawn.assert_not_called()

    def test_multiple_batteries_and_ac_exclude_peripherals_and_absent_devices(self):
        self.device('BAT1')
        self.device('BAT0')
        self.device('mouse', scope='Device')
        self.device('absent', present='0')
        ac = self.root / 'AC'
        ac.mkdir()
        (ac / 'type').write_text('Mains')
        (ac / 'online').write_text('1')
        state = battery.scan(self.root)
        self.assertEqual([b['name'] for b in state['batteries']], ['BAT0', 'BAT1'])
        self.assertEqual(state['chargers'], [dict(name='AC', online=True)])

    def test_energy_units_health_and_discharge_estimate(self):
        self.device(energy_now=30_000_000, energy_full=60_000_000,
                    energy_full_design=80_000_000, power_now=10_000_000, cycle_count=120)
        row = battery.scan(self.root)['batteries'][0]
        self.assertEqual(row['health'], 75)
        self.assertEqual(row['watts'], 10)
        self.assertEqual(row['seconds'], 3 * 3600)
        self.assertEqual(row['cycles'], 120)

    def test_charge_based_estimate_uses_charge_units_and_current_not_power(self):
        self.device(charge_now=2_000_000, charge_full=4_000_000, charge_full_design=5_000_000,
                    current_now=1_000_000)
        row = battery.scan(self.root)['batteries'][0]
        self.assertEqual(row['seconds'], 7200)
        self.assertEqual(row['health'], 80)
        self.assertIsNone(row['watts'])

    def test_charging_estimate_respects_existing_charge_cap(self):
        path = self.device(energy_now=30_000_000, energy_full=60_000_000,
                           power_now=6_000_000, charge_control_end_threshold=80)
        (path / 'status').write_text('Charging')
        self.assertEqual(battery.scan(self.root)['batteries'][0]['seconds'], 3 * 3600)

    def test_missing_invalid_and_zero_rate_never_fabricate_estimates_or_health(self):
        path = self.device(power_now=0, energy_now='bad', cycle_count=-1)
        (path / 'capacity').write_text('150')
        row = battery.scan(self.root)['batteries'][0]
        for field in ('percent', 'health', 'seconds', 'cycles'):
            self.assertIsNone(row[field])
        self.assertFalse(row['limit_supported'])

    def test_profile_change_requires_supported_explicit_choice_and_verified_readback(self):
        self.controller.status()
        self.assertFalse(any(call[0][:2] == ['powerprofilesctl', 'set'] for call in self.calls))
        state = self.controller.handle(dict(action='set-profile', profile='power-saver'))
        self.assertEqual(state['profiles']['active'], 'power-saver')
        for value in ('unknown', 'balanced; reboot', None):
            with self.assertRaises(battery.BatteryError):
                self.controller.handle(dict(action='set-profile', profile=value))

    def test_unavailable_profile_service_stays_unavailable_without_installing_or_enabling_it(self):
        def missing(*args, **kwargs):
            raise FileNotFoundError()
        self.controller.run = missing
        self.assertFalse(self.controller.status()['profiles']['available'])
        with self.assertRaises(battery.BatteryError):
            self.controller.handle(dict(action='set-profile', profile='balanced'))

    def test_charge_limit_handoff_is_fixed_reviewed_and_never_duplicated(self):
        self.device(charge_control_end_threshold=100)
        self.controller.spawn.return_value.poll.return_value = None
        self.controller.handle(dict(action='set-limit', battery='BAT1', limit=80))
        argv = self.controller.spawn.call_args.args[0]
        self.assertEqual(argv[-3:], ['--set-charge-limit', 'BAT1', '80'])
        self.assertFalse(any(call[0][0] == 'sudo' for call in self.calls))
        with self.assertRaises(battery.BatteryError):
            self.controller.handle(dict(action='set-limit', battery='BAT1', limit=60))
        self.controller.spawn.assert_called_once()

    def test_unsupported_limits_paths_types_and_lower_start_threshold_conflicts_are_rejected(self):
        path = self.device(charge_control_end_threshold=100, charge_control_start_threshold=70)
        for name, value in (('../BAT1', 80), ('BAT1', '80'), ('BAT1', True), ('BAT1', 10), ('BAT1', 60)):
            with self.subTest(name=name, value=value), self.assertRaises(battery.BatteryError):
                battery.threshold_device(name, value, self.root)
        (path / 'charge_control_end_threshold').unlink()
        with self.assertRaises(battery.BatteryError):
            self.controller.handle(dict(action='set-limit', battery='BAT1', limit=80))
        self.controller.spawn.assert_not_called()

    def test_charge_limit_cancel_noop_and_approved_write_all_check_actual_state(self):
        path = self.device(charge_control_end_threshold=100)
        with self.assertRaises(battery.BatteryError):
            battery.set_limit('BAT1', 80, lambda message: False, self.command, self.root)
        self.assertFalse(self.calls)
        battery.set_limit('BAT1', 100, lambda message: self.fail('No-op must not ask'), self.command, self.root)
        battery.set_limit('BAT1', 80, lambda message: True, self.command, self.root)
        self.assertEqual((path / 'charge_control_end_threshold').read_text(), '80\n')
        self.assertEqual(self.calls[0][0], ['sudo', '--', '/usr/bin/tee', '--',
                                         str(path / 'charge_control_end_threshold')])

    def test_settings_changed_during_review_stop_without_writing(self):
        path = self.device(charge_control_end_threshold=100)
        def approve(message):
            (path / 'charge_control_end_threshold').write_text('90')
            return True
        with self.assertRaisesRegex(battery.BatteryError, 'changed during review'):
            battery.set_limit('BAT1', 80, approve, self.command, self.root)
        self.assertFalse(self.calls)

    def test_failed_authorization_or_driver_readback_never_claims_success(self):
        self.device(charge_control_end_threshold=100)
        for code in (0, 1):
            def fail(argv, **kwargs):
                return subprocess.CompletedProcess(argv, code)
            with self.assertRaises(battery.BatteryError):
                battery.set_limit('BAT1', 80, lambda message: True, fail, self.root)
