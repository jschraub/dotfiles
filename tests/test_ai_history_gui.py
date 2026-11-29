"""Ask history UI exercises the actual service and a recording, isolated bridge."""
import os
import unittest
import test_ai_gui as ai_tests


@unittest.skipUnless(os.environ.get('ATELIER_GUI_TESTS') == '1', 'opt-in: isolated Ask history UI')
class AIHistoryGuiTest(unittest.TestCase):
    service_fixture = ai_tests.AIGuiTest.service_fixture

    def open_history(self, ipc, wait_for):
        ipc('prepare', '', 'false')
        wait_for(lambda s: s['canAsk'] and not s['refreshing'])
        ipc('key', 'Alt+H')
        return wait_for(lambda s: s['mode'] == 'history' and not s['historyBusy']
                        and len(s['history']['items']) >= 2)

    def activate(self, ipc, name):
        ipc('focusControl', name)
        ipc('key', 'Return')

    def test_history_browsing_review_cancel_and_explicit_delete_at_all_scales(self):
        for scale in ('1', '1.5', '2'):
            with self.subTest(scale=scale), self.service_fixture('history', scale) as (ipc, wait_for, requests):
                state = self.open_history(ipc, wait_for)
                self.assertEqual(state['historySelected'], 'sesHistoryOne')
                self.assertTrue(any('Titles only' in text for text in state['visibleText']))
                self.assertFalse(any(r['action'] in ('history-delete', 'ask', 'prompt') for r in requests()))
                self.activate(ipc, 'ask-history-more')
                wait_for(lambda s: len(s['history']['items']) == 3 and not s['historyBusy'])
                self.activate(ipc, 'ask-history-review-delete')
                state = wait_for(lambda s: bool(s['plan']) and not s['historyBusy'])
                self.assertEqual(state['plan']['items'][0]['id'], 'sesHistoryOne')
                self.assertFalse(any(r['action'] == 'history-delete' for r in requests()))
                ipc('key', 'Escape')
                wait_for(lambda s: s['plan'] is None and s['mode'] == 'history')
                self.assertFalse(any(r['action'] == 'history-delete' for r in requests()))
                self.activate(ipc, 'ask-history-review-delete')
                wait_for(lambda s: bool(s['plan']) and not s['historyBusy'])
                self.activate(ipc, 'ask-history-confirm-delete')
                ipc('key', 'Return')
                state = wait_for(lambda s: not s['historyBusy'] and s['plan'] is None
                                 and all(item['id'] != 'sesHistoryOne' for item in s['history']['items']))
                self.assertEqual(sum(r['action'] == 'history-delete' for r in requests()), 1)
                self.assertFalse(any(r['action'] in ('ask', 'prompt') for r in requests()))

    def test_archive_is_explicit_and_never_calls_permanent_deletion(self):
        with self.service_fixture('history') as (ipc, wait_for, requests):
            self.open_history(ipc, wait_for)
            self.activate(ipc, 'ask-history-archive')
            wait_for(lambda s: not s['historyBusy']
                     and all(item['id'] != 'sesHistoryOne' for item in s['history']['items']))
            actions = [r['action'] for r in requests()]
            self.assertEqual(actions.count('history-archive'), 1)
            self.assertNotIn('history-delete', actions)

    def test_cleanup_always_stops_at_review_until_confirmed(self):
        with self.service_fixture('history') as (ipc, wait_for, requests):
            self.open_history(ipc, wait_for)
            self.activate(ipc, 'ask-history-cleanup')
            wait_for(lambda s: bool(s['plan']) and not s['historyBusy'])
            ipc('close')
            self.assertFalse(any(r['action'] == 'history-delete' for r in requests()))

    def test_saving_retention_only_changes_preferences_not_conversations(self):
        with self.service_fixture('history') as (ipc, wait_for, requests):
            self.open_history(ipc, wait_for)
            self.activate(ipc, 'ai-settings')
            ipc('focusControl', 'ai-retention')
            ipc('key', 'Alt+Down')
            ipc('key', 'Home')
            ipc('key', 'Return')
            self.activate(ipc, 'ai-save-defaults')
            wait_for(lambda s: s['retentionDays'] == 0)
            self.assertTrue(any(r['action'] == 'preferences' and r['retentionDays'] == 0 for r in requests()))
            self.assertFalse(any(r['action'] in ('history-delete', 'history-archive', 'history-plan', 'ask', 'prompt')
                                 for r in requests()))

    def test_expired_review_clears_confirmation_without_retrying_delete(self):
        with self.service_fixture('history-expired') as (ipc, wait_for, requests):
            self.open_history(ipc, wait_for)
            self.activate(ipc, 'ask-history-review-delete')
            wait_for(lambda s: bool(s['plan']) and not s['historyBusy'])
            self.activate(ipc, 'ask-history-confirm-delete')
            state = wait_for(lambda s: not s['historyBusy'] and s['plan'] is None and 'expired' in s['message'])
            self.assertEqual(len(state['history']['items']), 2)
            ipc('refresh')
            wait_for(lambda s: not s['refreshing'] and not s['historyBusy'])
            self.assertEqual(sum(r['action'] == 'history-delete' for r in requests()), 1)

    def test_disconnect_during_deletion_requires_refresh_not_action_replay(self):
        with self.service_fixture('history-disconnect') as (ipc, wait_for, requests):
            self.open_history(ipc, wait_for)
            self.activate(ipc, 'ask-history-review-delete')
            wait_for(lambda s: bool(s['plan']) and not s['historyBusy'])
            self.activate(ipc, 'ask-history-confirm-delete')
            wait_for(lambda s: not s['started'] and not s['historyBusy'])
            ipc('refresh')
            state = wait_for(lambda s: s['connected'] and not s['refreshing'] and not s['historyBusy'])
            self.assertIsNone(state['plan'])
            self.assertEqual(sum(r['action'] == 'history-delete' for r in requests()), 1)
