"""Run the actual QML ranking library in JavaScript, without desktop actions."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = ROOT / 'quickshell/.config/quickshell/atelier/Commands.js'


@unittest.skipUnless(shutil.which('node'), 'node required for the actual command-ranking library')
class CommandRankingTest(unittest.TestCase):
    def run_js(self, assertions):
        script = """
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const context = vm.createContext({});
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8').replace(/^\\.pragma library\\s*/, ''), context);
const app = (id, name, description = '', keywords = '') => ({ id, name, description, keywords, actions: [] });
const result = (apps, query, controls = []) => context.results(apps, query, null, controls);
const first = (apps, query, controls = []) => result(apps, query, controls)[0]?.id;
""" + assertions
        result = subprocess.run(['node', '-e', script, str(COMMANDS)],
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_exact_application_beats_incidental_control_keywords_and_descriptions(self):
        self.run_js("""
const apps = [app('code.desktop', 'Code'), app('notes.desktop', 'Notebook', 'Open Code projects')];
const controls = [{ kind: 'control', id: 'use-code-speaker', name: 'Use Speakers',
                    description: 'Code audio device' }];
assert.equal(first(apps, 'code', controls), 'code.desktop');
""")

    def test_name_word_matches_beat_prefix_keywords_then_descriptions(self):
        self.run_js("""
const apps = [app('description', 'Notes', 'Read the terminal output'),
              app('keyword', 'Console', '', 'terminal'),
              app('prefix', 'Terminal Tools'),
              app('word', 'Ghostty Terminal')];
const ids = result(apps, 'terminal').map(r => r.id);
assert.ok(ids.indexOf('prefix') < ids.indexOf('keyword'));
assert.ok(ids.indexOf('word') < ids.indexOf('keyword'));
assert.ok(ids.indexOf('keyword') < ids.indexOf('description'));
""")

    def test_alias_actions_still_beat_their_panels_at_equal_relevance(self):
        self.run_js("""
const shell = { state: { audio: { percent: 40, muted: false }, network: { wifi: true } } };
const rows = context.controls(shell);
assert.equal(first([], 'volume', rows), 'volume-up');
assert.equal(first([], 'wifi', rows), 'wifi-off');
assert.equal(first([], 'shutdown', rows), 'shutdown');
const unavailable = rows.map(r => ({ ...r, disabled: true }));
assert.equal(first([], 'volume', unavailable), 'volume-up');
""")

    def test_typo_tolerance_handles_transpositions_insertions_and_missing_letters(self):
        self.run_js("""
const apps = [app('thunar.desktop', 'Thunar'), app('ghostty.desktop', 'Ghostty'),
              app('firefox.desktop', 'Firefox')];
assert.equal(first(apps, 'thnuar'), 'thunar.desktop');
assert.equal(first(apps, 'ghossty'), 'ghostty.desktop');
assert.equal(first(apps, 'firefx'), 'firefox.desktop');
assert.equal(first(apps, 'thunarr'), 'thunar.desktop');
""")

    def test_literal_match_always_beats_fuzzy_match_and_acronyms_are_discoverable(self):
        self.run_js("""
const apps = [app('ghostty.desktop', 'Ghostty'), app('literal.desktop', 'Ghossty'),
              app('code.desktop', 'Visual Studio Code')];
assert.equal(first(apps, 'ghossty'), 'literal.desktop');
assert.equal(first(apps, 'vsc'), 'code.desktop');
assert.equal(first([apps[0]], 'ghst'), 'ghostty.desktop');
""")

    def test_multiword_queries_match_each_word_without_unrelated_description_noise(self):
        self.run_js("""
const apps = [app('code.desktop', 'Visual Studio Code'),
              app('notes.desktop', 'Notes', 'A studio with code examples'),
              app('unrelated.desktop', 'Visual Media')];
assert.equal(first(apps, 'studio cod'), 'code.desktop');
assert.equal(first(apps, 'stduio code'), 'code.desktop');
assert.equal(result(apps, 'studio missingword').length, 0);
""")

    def test_equal_scores_are_stable_across_catalog_order_and_ignore_description_changes(self):
        self.run_js("""
const apps = [app('z.desktop', 'Example', 'z'), app('a.desktop', 'Example', 'a')];
assert.equal(first(apps, 'example'), 'a.desktop');
assert.equal(first([...apps].reverse(), 'example'), 'a.desktop');
apps[1].description = 'Changed runtime status';
assert.equal(first(apps, 'example'), 'a.desktop');
""")

    def test_short_typo_and_power_action_corrections_do_not_surface_unsafe_controls(self):
        self.run_js("""
const rows = context.controls({ state: {} });
assert.equal(result([app('zed.desktop', 'Zed')], 'zde').length, 0);
assert.ok(!result([], 'shutdwon', rows).some(r => r.id === 'shutdown'));
assert.ok(!result([], 'rebot', rows).some(r => r.id === 'reboot'));
assert.equal(result([], 'not a real command', rows).length, 0);
""")

    def test_normalization_empty_query_and_application_actions_keep_their_boundaries(self):
        self.run_js("""
assert.equal(first([app('cafe.desktop', 'Café')], 'CAFE'), 'cafe.desktop');
const shell = { state: { network: { wifi: true } } }, controls = context.controls(shell);
assert.equal(first([], 'Wi-Fi', controls), 'wifi-off');
assert.ok(!result([], '', controls).some(r => r.kind === 'control' || r.kind === 'action'));
assert.equal(result([], 'x'.repeat(500), controls).length, 0);
assert.equal(result([], '---', controls).length, 0);
const parent = { ...app('zen.desktop', 'Zen Browser'), actions: [
    { id: 'new-window', name: 'New Window' }, { id: 'private', name: 'New Private Window' }] };
assert.equal(context.results([], 'privte', parent, [])[0]?.action, 'private');
assert.equal(context.results([], '', parent, [])[0]?.kind, 'app');
""")

    def test_pins_lead_empty_results_without_overriding_relevance_or_duplicating_actions(self):
        self.run_js("""
const apps = [app('notes.desktop', 'Notes', 'Code examples'), app('code.desktop', 'Code'),
    {...app('zen.desktop', 'Zen'), actions: [{ id: 'private', name: 'Private Window' }]}];
const shell = {pinService: {pins: [{kind:'app', id:'notes.desktop'},
    {kind:'action', id:'zen.desktop', action:'private'}, {kind:'panel', id:'battery'}]}};
const run = q => context.results(apps, q, null, [], shell);
assert.equal(run('')[0].id, 'notes.desktop');
assert.equal(run('')[1].action, 'private');
assert.equal(run('code')[0].id, 'code.desktop');
assert.equal(run('private').filter(r => r.action === 'private').length, 1);
assert.equal(context.pinDescriptor({kind:'control', id:'shutdown'}), null);
assert.equal(context.pinDescriptor({kind:'file', id:'private.txt'}), null);
assert.equal(run('')[0].pinned, true);
const missing = context.results([], '', null, [], shell).find(r => r.id === 'notes.desktop');
assert.equal(missing.disabled, true);
assert.equal(missing.pin.id, 'notes.desktop');
assert.ok(!run('').some(r => r.kind === 'control'));
""")
