"""Read-only health fixtures. No host audit, systemd changes, network or secrets."""
from collections import namedtuple
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'quickshell/.config/quickshell/atelier'
spec = importlib.util.spec_from_file_location('atelier_health', CONFIG / 'health.py')
health = importlib.util.module_from_spec(spec)
with patch.object(sys, 'path', [str(CONFIG), *sys.path]):
    spec.loader.exec_module(health)
Usage = namedtuple('Usage', 'total used free')


class HealthTest(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.rows = [
            dict(component='matrix', label='package fw16-ledmatrix', state='DRIFT', detail='Required package is missing.'),
            dict(component='quickshell', label='Linked shell configuration', state='OK', detail=''),
        ]
        self.setup_result = 1
        self.unit_values = dict(LoadState='loaded', ActiveState='active', SubState='running', Result='success')
        self.failed = ''
        self.errors = '[]'
        self.checks = health.HealthChecks(root=ROOT, run=self.command,
            disk_usage=lambda _: Usage(100 * 1024**3, 50 * 1024**3, 50 * 1024**3))

    def command(self, argv, **kwargs):
        self.calls.append(argv)
        self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
        self.assertNotIn('shell', kwargs)
        if argv[0] == sys.executable:
            self.assertEqual(argv[1:], ['-B', str(ROOT / 'scripts/desktop_setup.py'), '--json'])
            return subprocess.CompletedProcess(argv, self.setup_result,
                json.dumps(dict(machine='mini-mecha', findings=self.rows, healthy=True)), 'SECRET STDERR')
        if argv == ['hyprctl', '-j', 'configerrors']:
            return subprocess.CompletedProcess(argv, 0, self.errors, '')
        self.assertEqual(argv[0], 'systemctl')
        self.assertIn('--user', argv)
        if 'show' in argv:
            return subprocess.CompletedProcess(argv, 0, '\n'.join(f'{key}={value}' for key, value in self.unit_values.items()), '')
        self.assertIn('--failed', argv)
        return subprocess.CompletedProcess(argv, 0, self.failed, '')

    def test_actual_required_package_drift_wins_over_health_flags_and_manual_checks_stay_unknown(self):
        result = self.checks.status()
        self.assertEqual(result['machine'], 'mini-mecha')
        self.assertEqual(result['counts']['DRIFT'], 1)
        self.assertEqual(result['counts']['UNKNOWN'], len(health.MANUAL))
        self.assertEqual(result['findings'][0]['label'], 'package fw16-ledmatrix')
        self.assertTrue(all(row['state'] == 'UNKNOWN' for row in result['findings'] if row['group'] == 'Manual verification'))
        self.assertNotIn('SECRET', json.dumps(result))
        for call in self.calls:
            self.assertFalse(any(value in ('sudo', 'restart', 'start', 'enable', 'reset-failed', 'journalctl') for value in call))

    def test_missing_or_incomplete_setup_audit_is_unknown_not_healthy_and_other_checks_survive(self):
        for rows, code in (([], 0), (self.rows, 7), ([dict(state='OK')], 0)):
            self.rows, self.setup_result = rows, code
            result = self.checks.status()
            self.assertTrue(any(row['group'] == 'Setup' and row['state'] == 'UNKNOWN' for row in result['findings']))
            self.assertTrue(any(row['label'] == 'PipeWire audio' and row['state'] == 'OK' for row in result['findings']))
        self.assertNotIn('SECRET', json.dumps(result))

    def test_missing_failed_inactive_and_activated_service_states_are_distinct(self):
        for load, active, expected in (('not-found', 'inactive', 'DRIFT'), ('masked', 'inactive', 'DRIFT'),
                                       ('loaded', 'failed', 'DRIFT'), ('loaded', 'inactive', 'DRIFT'),
                                       ('loaded', 'activating', 'UNKNOWN'), ('loaded', 'active', 'OK')):
            with self.subTest(load=load, active=active):
                self.unit_values.update(LoadState=load, ActiveState=active)
                self.assertEqual(self.checks.unit(health.UNITS[0])['state'], expected)
        self.unit_values.update(LoadState='loaded', ActiveState='inactive')
        self.assertEqual(self.checks.unit(health.UNITS[-1])['state'], 'UNKNOWN')
        self.unit_values = {}
        self.assertEqual(self.checks.unit(health.UNITS[0])['state'], 'UNKNOWN')

    def test_failed_unit_query_collects_counts_not_descriptions_or_logs(self):
        self.failed = 'private-job.service loaded failed failed SECRET ENVIRONMENT\n'
        row = self.checks.failed_units()
        self.assertEqual(row['state'], 'DRIFT')
        self.assertIn('1 failed', row['detail'])
        self.assertNotIn('SECRET', json.dumps(row))
        self.assertNotIn('private-job', json.dumps(row))
        self.failed = 'malformed response'
        self.assertEqual(self.checks.failed_units()['state'], 'UNKNOWN')

    def test_compositor_errors_and_low_disk_space_are_actionable_without_collecting_raw_errors(self):
        self.errors = '["SECRET expanded configuration error"]'
        row = self.checks.compositor()
        self.assertEqual(row['state'], 'DRIFT')
        self.assertIn('1 active', row['detail'])
        self.assertNotIn('SECRET', json.dumps(row))
        self.errors = '{}'
        self.assertEqual(self.checks.compositor()['state'], 'UNKNOWN')
        self.errors = json.dumps(['', '  \n'])
        self.assertEqual(self.checks.compositor()['state'], 'OK')
        for free in (1024**3, 4 * 1024**3):
            self.checks.disk_usage = lambda _, free=free: Usage(100 * 1024**3, 0, free)
            self.assertEqual(self.checks.disk()['state'], 'DRIFT')

    def test_unavailable_tools_and_timeouts_do_not_claim_success(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired(['systemctl'], 5)):
            def unavailable(*args, **kwargs):
                raise error
            self.checks.run = unavailable
            result = self.checks.status()
            self.assertEqual(result['counts'].get('DRIFT', 0), 0)
            self.assertGreater(result['counts']['UNKNOWN'], len(health.MANUAL))

    def test_protocol_has_no_mutating_action_and_does_not_run_checks_for_invalid_requests(self):
        requests = [dict(action='restart', unit='pipewire.service'), dict(action='repair'), [], dict(action='status', requestId=3)]
        with patch.object(health.HealthChecks, 'status', return_value=dict(findings=[])) as check, \
                patch.object(sys, 'stdin', [json.dumps(value) + '\n' for value in requests]), \
                patch('builtins.print') as output:
            health.main()
        check.assert_called_once()
        replies = [json.loads(call.args[0]) for call in output.call_args_list]
        self.assertEqual([reply['ok'] for reply in replies], [False, False, False, True])
