"""Real pin persistence in isolated directories, without launching applications."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('command_pins', ROOT / 'quickshell/.config/quickshell/atelier/command_pins.py')
pins = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pins)


class CommandPinsTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'config with spaces/command-pins.json'
        self.store = pins.PinStore(self.path)

    def toggle(self, pin, revision=None):
        return self.store.handle(dict(action='toggle', pin=pin,
            revision=self.store.read()['revision'] if revision is None else revision))

    def test_read_does_not_create_files_and_explicit_toggles_persist_only_identities(self):
        self.assertEqual(self.store.handle(dict(action='status'))['pins'], [])
        self.assertFalse(self.path.parent.exists())
        app = dict(kind='app', id='com.mitchellh.ghostty.desktop')
        action = dict(kind='action', id='zen.desktop', action='private-window')
        self.toggle(app)
        self.toggle(action)
        self.assertEqual(pins.PinStore(self.path).read()['pins'], [app, action])
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(json.loads(self.path.read_text())), {'version', 'pins'})
        self.assertEqual(self.toggle(app)['pins'], [action])

    def test_stale_revision_cannot_overwrite_another_writer(self):
        old = self.store.read()['revision']
        self.toggle(dict(kind='panel', id='battery'))
        with self.assertRaisesRegex(ValueError, 'changed elsewhere'):
            self.toggle(dict(kind='panel', id='power'), old)
        self.assertEqual(len(self.store.read()['pins']), 1)

    def test_invalid_commands_controls_paths_and_arbitrary_metadata_are_refused(self):
        for pin in (None, {}, dict(kind='control', id='shutdown'),
                    dict(kind='file', id='private.txt'), dict(kind='app', id='../bad.desktop'),
                    dict(kind='app', id='app.desktop', command='sh -c reboot'),
                    dict(kind='action', id='app.desktop', action='bad\ncommand'),
                    dict(kind='panel', id='power', action='shutdown')):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                self.toggle(pin)
        self.assertFalse(self.path.exists())

    def test_corrupt_future_linked_and_oversized_files_are_never_overwritten(self):
        self.path.parent.mkdir()
        for raw in ('', 'invalid', '{"version":2,"pins":[]}', '{"version":1,"pins":{}}', 'x' * 32769):
            self.path.write_text(raw)
            with self.assertRaises(ValueError):
                self.toggle(dict(kind='panel', id='battery'))
            self.assertEqual(self.path.read_text(), raw)
        self.path.unlink()
        foreign = self.path.parent / 'foreign'
        foreign.write_text('preserve')
        self.path.symlink_to(foreign)
        with self.assertRaises(ValueError):
            self.toggle(dict(kind='panel', id='battery'))
        self.assertEqual(foreign.read_text(), 'preserve')

    def test_limit_and_duplicates_are_bounded_but_stale_entries_can_be_removed(self):
        self.path.parent.mkdir()
        entries = [dict(kind='panel', id=f'missing-{i}') for i in range(pins.LIMIT)]
        self.path.write_text(json.dumps(dict(version=1, pins=entries)))
        with self.assertRaisesRegex(ValueError, 'at most'):
            self.toggle(dict(kind='panel', id='battery'))
        self.assertEqual(len(self.toggle(entries[0])['pins']), pins.LIMIT - 1)
        self.path.write_text(json.dumps(dict(version=1, pins=[entries[1], entries[1]])))
        with self.assertRaises(ValueError):
            self.store.read()
