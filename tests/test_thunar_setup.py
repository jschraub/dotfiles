"""Portable file-manager setup, action preservation, and registry regressions."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import configure_thunar as installer
sys.path.pop(0)


class ThunarSetupTest(unittest.TestCase):
    def test_merge_preserves_user_actions_and_replaces_managed_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'uca.xml'
            target.write_text('<actions><action><name>My action</name><unique-id>mine</unique-id>'
                              '<command>my-tool %F</command></action>'
                              '<action><unique-id>atelier-ghostty</unique-id>'
                              '<command>obsolete</command></action></actions>')
            with patch.object(installer.shutil, 'which', return_value='/usr/bin/zeditor'):
                installer.merge_actions(target, ROOT / 'thunar/uca.xml')
                installer.merge_actions(target, ROOT / 'thunar/uca.xml')
            actions = ET.parse(target).getroot()
            self.assertEqual([a.findtext('unique-id') for a in actions],
                             ['mine', 'atelier-ghostty', 'atelier-zed'])
            self.assertEqual(actions[0].findtext('command'), 'my-tool %F')
            self.assertEqual(actions[1].findtext('command'), 'ghostty --working-directory=%f')
            self.assertEqual(actions[2].findtext('command'), 'zeditor %F')
            self.assertTrue(list(target.parent.glob('uca.xml.pre-atelier.*')))

    def test_zed_executable_alias_and_malformed_xml_preservation(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'uca.xml'
            with patch.object(installer.shutil, 'which', return_value=None):
                installer.merge_actions(target, ROOT / 'thunar/uca.xml')
            self.assertEqual(ET.parse(target).getroot()[1].findtext('command'), 'zed %F')
            target.write_text('<broken')
            with self.assertRaises(ET.ParseError):
                installer.merge_actions(target, ROOT / 'thunar/uca.xml')
            self.assertEqual(target.read_text(), '<broken')

    def test_registry_replaces_nautilus_and_migration_is_opt_in(self):
        spec = importlib.util.spec_from_file_location('audit_thunar', ROOT / 'scripts/check_setup.py')
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)
        entries = audit.registry(ROOT)
        self.assertIn('thunar', entries)
        self.assertNotIn('nautilus', entries)
        script = (ROOT / 'setup-thunar.sh').read_text()
        self.assertIn('remove_others=false', script)
        self.assertIn('sudo pacman -R "${installed[@]}"', script)
        self.assertNotIn('pacman -Rs', script)
        self.assertLess(script.index('scripts/configure_thunar.py'), script.index('sudo pacman -R'))

    def test_preferences_do_not_enable_automatic_volume_actions(self):
        preferences = json.loads((ROOT / 'thunar/preferences.json').read_text())
        self.assertEqual(preferences['misc-volume-management'], ['bool', 'false'])
        self.assertEqual(preferences['default-view'], ['string', 'ThunarDetailsView'])
        self.assertEqual(preferences['misc-thumbnail-mode'],
                         ['string', 'THUNAR_THUMBNAIL_MODE_ONLY_LOCAL'])
