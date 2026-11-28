"""Home-only filename search, hidden scope, cancellation and safe activation."""
import importlib.util
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('file_search', ROOT / 'quickshell/.config/quickshell/atelier/file_search.py')
files = importlib.util.module_from_spec(spec)
spec.loader.exec_module(files)


class FileSearchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'home'
        self.home.mkdir()
        self.events = []
        self.index = files.HomeIndex(self.home, lambda kind, data: self.events.append(data))
        self.addCleanup(self.index.searches.shutdown, wait=True, cancel_futures=True)
        self.addCleanup(self.index.hide)
        for name in ('Documents/invoice.pdf', 'Documents/annual report.txt', '.ssh/config', '.bashrc',
                     'code/.git/config', 'code/app/config.py', 'Documents/.private.txt'):
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def result(self, query, hidden=False, request_id=1):
        self.index.query({'query': query, 'hidden': hidden, 'requestId': request_id})
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if self.events and self.events[-1]['requestId'] == request_id and not self.events[-1]['scanning']:
                return self.events[-1]
            time.sleep(.005)
        self.fail('Index did not finish')

    def test_normal_search_never_descends_into_hidden_folders_or_lists_hidden_files(self):
        with patch('builtins.open', side_effect=AssertionError('Contents must never be read')):
            self.result('config')
        paths = [relative for relative, _ in self.index.entries]
        self.assertIn('code/app/config.py', paths)
        self.assertFalse(any(part.startswith('.') for name in paths for part in Path(name).parts))

    def test_hidden_search_includes_dotfiles_and_is_purged_on_hide(self):
        data = self.result('ssh config', True)
        self.assertIn(str(self.home / '.ssh/config'), [r['path'] for r in data['rows']])
        self.index.hide()
        self.assertEqual(self.index.entries, [])
        self.assertFalse(self.index.hidden)
        self.assertNotIn(str(self.home / '.bashrc'), [r['path'] for r in self.result('bashrc', False, 2)['rows']])

    def test_fuzzy_subsequences_and_basename_ranking(self):
        self.assertIsNotNone(files.fuzzy_score('invc', 'Documents/invoice.pdf'))
        self.assertIsNotNone(files.fuzzy_score('ann rpt', 'Documents/annual report.txt'))
        self.assertIsNone(files.fuzzy_score('xyznotfound', 'Documents/invoice.pdf'))
        self.assertGreater(files.fuzzy_score('invoice', 'Documents/invoice.pdf'),
                           files.fuzzy_score('invoice', 'invoice/archive/data.txt'))

    def test_directory_symlinks_are_not_followed_and_external_open_is_rejected(self):
        outside = Path(self.temp.name) / 'outside'
        outside.mkdir()
        (outside / 'external.txt').touch()
        (self.home / 'external').symlink_to(outside, target_is_directory=True)
        (self.home / 'cycle').symlink_to(self.home, target_is_directory=True)
        self.result('external')
        self.assertNotIn('external/external.txt', [name for name, _ in self.index.entries])
        self.assertNotIn('cycle/Documents', [name for name, _ in self.index.entries])
        with self.assertRaises(ValueError):
            files.checked_path(self.home, str(self.home / 'external/external.txt'))
        with self.assertRaises(OSError):
            fd = files.directory_fd(self.home, Path('external'))
            files.os.close(fd)

    def test_hidden_symlink_targets_and_parent_traversal_require_explicit_scope(self):
        (self.home / 'config-link').symlink_to(self.home / '.ssh/config')
        for path in (self.home / '.ssh/config', self.home / 'config-link', self.home / 'Documents/../.ssh/config'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                files.checked_path(self.home, str(path), False)
        self.assertEqual(files.checked_path(self.home, str(self.home / '.ssh/config'), True), self.home / '.ssh/config')

    def test_index_limit_is_reported_and_latest_query_wins(self):
        self.index.max_entries = 3
        result = self.result('a', request_id=8)
        self.assertTrue(result['limited'])
        self.assertLessEqual(result['count'], 3)
        self.index.query({'query': 'invoice', 'requestId': 9})
        self.index.query({'query': 'report', 'requestId': 10})
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline and self.events[-1]['requestId'] != 10:
            time.sleep(.005)
        self.assertEqual(self.events[-1]['requestId'], 10)

    @unittest.skipUnless(importlib.util.find_spec('gi'), 'PyGObject required')
    def test_file_actions_use_argv_or_clipboard_stdin_never_a_shell(self):
        from gi.repository import Gio
        path = self.home / 'Documents/annual report.txt'
        request = {'path': str(path), 'choice': 'reveal'}
        with patch.object(Gio.DBusProxy, 'new_for_bus_sync') as create, patch.object(files.subprocess, 'Popen') as spawn:
            files.file_action(self.home, request)
            self.assertEqual(create.call_args.args[3], 'org.freedesktop.FileManager1')
            self.assertEqual(create.return_value.call_sync.call_args.args[0], 'ShowItems')
            self.assertEqual(create.return_value.call_sync.call_args.args[1].unpack(), ([path.as_uri()], ''))
            spawn.assert_not_called()
        request['choice'] = 'copy'
        with patch.object(files.subprocess, 'run') as run:
            files.file_action(self.home, request)
            self.assertEqual(run.call_args.args[0], ['wl-copy'])
            self.assertEqual(run.call_args.kwargs['input'], str(path))

    def test_executable_files_are_not_run_and_outside_paths_never_reach_app_launcher(self):
        executable = self.home / 'script.sh'
        executable.write_text('#!/bin/sh\nexit 0\n')
        executable.chmod(0o700)
        with patch.object(files.subprocess, 'Popen') as spawn:
            for path in (executable, self.home / '../outside', Path('/etc/passwd')):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    files.file_action(self.home, {'path': str(path), 'choice': 'open'})
            spawn.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec('gi'), 'PyGObject required')
    def test_default_application_launches_through_gio_with_detached_protocol_streams(self):
        from gi.repository import Gio, GioUnix
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'opened'
            entry = Path(directory) / 'test.desktop'
            entry.write_text('[Desktop Entry]\nType=Application\nName=File test\n'
                             f'Exec=/usr/bin/touch {marker} %f\nTerminal=false\n')
            app = GioUnix.DesktopAppInfo.new_from_filename(str(entry))
            with patch.object(Gio.AppInfo, 'get_default_for_type', return_value=app):
                files.file_action(self.home, {'path': str(self.home / 'Documents/invoice.pdf'), 'choice': 'open'})
            deadline = time.monotonic() + 2
            while not marker.exists() and time.monotonic() < deadline:
                time.sleep(.005)
            self.assertTrue(marker.exists())
