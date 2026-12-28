"""Drive the main worker with a fake browser to test bounded recovery loops."""
import threading
import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from automation import ProtectionScreen, StopRun, check_protection, collect_results, run_campaign, send_one
from logic import TZ
from storage import Store


class WorkerRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / 'test.sqlite3')
        self.config = {
            'data_dir': self.temp.name, 'browser_channel': 'chromium',
            'searches': ['political science'], 'match_terms': ['politic'],
            'target': 10, 'daily_limit': 100, 'cooldown': 1.0,
            'start_hour': 9, 'end_hour': 19, 'filters': {}
        }
        self.page = SimpleNamespace(url='https://www.linkedin.com/feed/')
        self.page.goto = MagicMock()
        self.browser = SimpleNamespace(pages=[self.page], close=MagicMock())
        self.context = MagicMock()
        # Simulate installed Chromium so the fake worker never searches the host
        # for Chrome or Edge. Real browser selection is tested in test_release.
        executable = Path(self.temp.name) / "chromium"
        executable.touch()
        self.context.chromium.executable_path = str(executable)
        self.context.chromium.launch_persistent_context.return_value = self.browser
        self.manager = MagicMock()
        self.manager.__enter__.return_value = self.context
        self.manager.__exit__.return_value = False
        self.status = []
        self.stop = threading.Event()
        self.pause = threading.Event()

    def tearDown(self):
        self.temp.cleanup()

    def run_fake(self, expected_error=StopRun):
        with patch('playwright.sync_api.sync_playwright', return_value=self.manager), \
             patch('automation.check_protection'), \
             patch('automation.local_now', return_value=datetime(2026, 11, 2, 10, tzinfo=TZ)), \
             patch('automation.wait_or_stop') as sleeper:
            with self.assertRaises(expected_error):
                run_campaign(self.store, self.config, self.stop, self.pause, self.status.append, lambda: None)
            return sleeper.call_count

    def test_http_access_denied_stops_search_and_profile_immediately(self):
        from types import SimpleNamespace
        for code in (401, 403, 429, 999):
            with self.subTest(code=code):
                self.page.goto.reset_mock()
                self.page.goto.return_value = SimpleNamespace(status=code)
                with self.assertRaises(ProtectionScreen):
                    collect_results(self.page, self.store,
                                    ['political science'], ['politic'],
                                    self.stop, self.status.append, 10)
                self.assertEqual(self.page.goto.call_count, 1)
                self.assertIsNone(self.store.setting('page:political science'))
                url = 'https://www.linkedin.com/in/denied-profile/'
                self.store.add(url, 'Denied Profile', 'politics', 25)
                with self.assertRaises(ProtectionScreen):
                    send_one(self.page, {'url': url, 'name': 'Denied Profile'},
                             self.store, self.status.append)
                self.assertFalse(self.store.has_attempt(url))
        self.page.goto.return_value = None

    def test_initial_feed_access_denial_stops_before_discovery(self):
        # Initial authentication/feed navigation needs the same fail-closed
        # HTTP restrictions as search and member-profile navigation.
        for code in (401, 403, 429, 999):
            with self.subTest(http_status=code):
                self.page.goto.reset_mock(return_value=True)
                self.page.goto.return_value = SimpleNamespace(status=code)
                with patch('automation.collect_results') as discover, \
                     patch('automation.send_one') as send:
                    self.run_fake(ProtectionScreen)
                self.page.goto.assert_called_once()
                discover.assert_not_called()
                send.assert_not_called()
                self.browser.close.assert_called()
                self.assertEqual(self.store.total_attempts(), 0)
        self.page.goto.return_value = None

    def test_worker_does_not_query_status_counts_until_goal_reached(self):
        with patch.object(self.store, "counts",
                          side_effect=AssertionError("Unexpected idle status scan")), \
             patch("automation.collect_results", side_effect=StopRun("stop")):
            self.run_fake()

    def test_search_collection_checks_only_queued_count_not_all_statuses(self):
        class Anchor:
            def is_visible(self, **kwargs): return True
            def get_attribute(self, name): return "/in/government-worker/"
            def inner_text(self, **kwargs): return "Government Worker"
            def evaluate(self, expression):
                return "Government Worker, public policy analyst in New Jersey"
        class Anchors:
            def count(self): return 1
            def nth(self, index): return Anchor()
        class Page:
            url = "https://www.linkedin.com/search/results/people/"
            def goto(self, *args, **kwargs): return SimpleNamespace(status=200)
            def locator(self, selector):
                if selector == 'main a[href*="/in/"]':
                    return Anchors()
                return SimpleNamespace(all=lambda: [], count=lambda: 0)

        # Exercise the successful discovery path, including the queue
        # threshold check. A full status GROUP BY would fail this test.
        with patch("automation.check_protection"), \
             patch.object(self.store, "counts",
                          side_effect=AssertionError("Unexpected GROUP BY")), \
             patch.object(self.store, "queued_count",
                          wraps=self.store.queued_count) as queued:
            added = collect_results(
                Page(), self.store, ["policy"], ["policy"],
                self.stop, self.status.append, 20)
        self.assertEqual(added, 1)
        queued.assert_called_once()
        self.assertEqual(self.store.counts().get("queued"), 1)

    def test_discovery_stops_loading_searches_once_remaining_goal_is_queued(self):
        # With nine attempted invitations out of a goal of ten, the next
        # matching candidate is enough. Don't load other search phrases just
        # to fill the old fixed batch of thirty.
        for i in range(9):
            url = f'https://www.linkedin.com/in/attempted-{i}/'
            self.store.add(url, f'Attempted {i}', 'policy', 25)
            self.store.mark(url, 'uncertain', 'Recorded prior invitation action')

        class Anchor:
            def is_visible(self, **kwargs): return True
            def get_attribute(self, key): return '/in/one-new-person/'
            def inner_text(self, **kwargs): return 'One New Person'
            def evaluate(self, script): return 'Government public policy analyst'

        class Anchors:
            def count(self): return 1
            def nth(self, index): return Anchor()

        class Page:
            url = 'https://www.linkedin.com/search/results/people/'
            def __init__(self): self.visited = []
            def goto(self, url, **kwargs):
                self.visited.append(url)
                return SimpleNamespace(status=200)
            def locator(self, selector):
                if selector == 'main a[href*="/in/"]':
                    return Anchors()
                return SimpleNamespace(all=lambda: [], count=lambda: 0)

        page = Page()
        with patch('automation.check_protection'):
            added = collect_results(
                page, self.store, ['government', 'public policy'], ['policy'],
                self.stop, self.status.append, 10)
        self.assertEqual(added, 1)
        self.assertEqual(len(page.visited), 1)
        self.assertIn('keywords=government', page.visited[0])
        self.assertIsNone(self.store.setting('page:public policy'))
        self.assertEqual(self.store.queued_count(), 1)

    def test_invalid_match_score_stops_without_visiting_linkedin(self):
        for invalid in ("not a number", -1, 101, None):
            with self.subTest(invalid=invalid):
                self.page.goto.reset_mock()
                with self.assertRaises(ValueError):
                    collect_results(
                        self.page, self.store, ['political science'], ['policy'],
                        self.stop, self.status.append, 10,
                        {'min_score': invalid})
                self.page.goto.assert_not_called()
                self.assertIsNone(self.store.setting('page:political science'))

    def test_discovery_at_target_does_not_open_any_search_page(self):
        url = 'https://www.linkedin.com/in/already-at-goal/'
        self.store.add(url, 'Already At Goal', 'government policy', 25)
        self.store.mark(url, 'uncertain', 'Potential invitation')
        with patch('automation.check_protection'):
            self.assertEqual(collect_results(
                self.page, self.store, ['government'], ['policy'],
                self.stop, self.status.append, 1), 0)
        self.page.goto.assert_not_called()

    def test_worker_reads_all_search_cursors_in_one_batch(self):
        self.config['searches'] = ['political science', 'government', 'public policy']
        with patch.object(self.store, 'settings_for',
                          wraps=self.store.settings_for) as batch, \
             patch.object(self.store, 'setting',
                          side_effect=AssertionError('Per-key read')) as individual, \
             patch('automation.collect_results', side_effect=StopRun('done')):
            self.run_fake()
        batch.assert_called_once_with([
            'page:political science', 'page:government', 'page:public policy'])
        individual.assert_not_called()

    def test_worker_uses_combined_pacing_snapshot_including_preclick(self):
        url = 'https://www.linkedin.com/in/pacing-worker/'
        self.store.add(url, 'Pacing Worker', 'policy', 25)

        def stop_after_preclick(*args):
            # The pre-click callback is the ninth positional argument.
            self.assertTrue(args[8]())
            raise StopRun('checked')

        with patch.object(self.store, 'pacing_state',
                          wraps=self.store.pacing_state) as snapshot, \
             patch.object(self.store, 'attempts_today',
                          side_effect=AssertionError('Separate count query')), \
             patch.object(self.store, 'last_attempt_at',
                          side_effect=AssertionError('Separate latest query')), \
             patch('automation.send_one', side_effect=stop_after_preclick):
            self.run_fake()
        self.assertEqual(snapshot.call_count, 2)
        self.assertFalse(self.store.has_attempt(url))

    def test_campaign_uses_chromium_sandbox(self):
        # Playwright defaults to --no-sandbox, even for real Chrome/Edge.
        # The app must explicitly enable browser sandboxing on Windows.
        with patch('automation.collect_results', side_effect=StopRun('done')):
            self.run_fake()
        settings = self.context.chromium.launch_persistent_context.call_args
        self.assertTrue(settings.kwargs['chromium_sandbox'])
        self.assertFalse(settings.kwargs['headless'])
        self.assertNotIn('--no-sandbox', settings.kwargs.get('args', []))

    def test_invalid_search_page_restarts_at_first_page(self):
        self.page.url = 'https://www.linkedin.com/search/results/people/'
        self.page.wait_for_timeout = MagicMock()
        anchors = MagicMock()
        anchors.count.return_value = 0
        anchors.first.wait_for.side_effect = TimeoutError("no results")
        self.page.locator = MagicMock(return_value=anchors)
        for saved in ("invalid", "-4", "1.5"):
            with self.subTest(saved=saved):
                self.store.set_setting("page:political science", saved)
                with patch('automation.check_protection'):
                    self.assertEqual(collect_results(
                        self.page, self.store, ['political science'], ['politic'],
                        self.stop, self.status.append, 10), 0)
                self.assertIn("page=1", self.page.goto.call_args.args[0])

    def test_failed_search_phrase_is_not_retried_when_another_cursor_advances(self):
        # A failed search can otherwise be reloaded on every discovery pass
        # while another phrase keeps progressing through fresh result pages.
        self.config['searches'] = ['political science', 'government']
        visited = []

        def discover(page, store, searches, match_terms, stop_event, notify,
                     target, filters, pause_event, deferred_searches,
                     last_search_request):
            visited.append(tuple(searches))
            if len(visited) == 1:
                deferred_searches.add('political science')
                store.set_setting('page:government', 2)
                return 0
            raise StopRun('done')

        with patch('automation.collect_results', side_effect=discover) as collect:
            self.run_fake()
        self.assertEqual(collect.call_count, 2)
        self.assertEqual(visited, [
            ('political science', 'government'), ('government',)])
        # A manual restart still has the original saved page available.
        self.assertIsNone(self.store.setting('page:political science'))
        self.assertEqual(self.store.setting('page:government'), '2')

    def test_all_deferred_searches_stop_without_a_second_discovery(self):
        self.config['searches'] = ['political science', 'government']

        def discover(page, store, searches, match_terms, stop_event, notify,
                     target, filters, pause_event, deferred_searches,
                     last_search_request):
            deferred_searches.update(searches)
            return 0

        with patch('automation.collect_results', side_effect=discover) as collect:
            self.run_fake()
        collect.assert_called_once()

    def test_empty_search_stops_after_first_attempt_without_reloading_page(self):
        with patch('automation.collect_results', return_value=0) as collect:
            self.assertEqual(self.run_fake(), 0)
            self.assertEqual(collect.call_count, 1)
            # StopRun reaches the UI worker, which supplies the final status;
            # this low-level fake intentionally observes only the worker call.
            self.assertFalse(any('retry' in msg.lower() for msg in self.status))

    def test_exhausted_discovery_pages_stop_without_empty_retries(self):
        self.store.set_setting('page:political science', 'exhausted')
        with patch('automation.collect_results',
                   side_effect=AssertionError('Nothing left to collect')) as collect:
            self.assertEqual(self.run_fake(), 0)
            collect.assert_not_called()
        self.assertEqual(self.store.total_attempts(), 0)

    def test_invalid_score_stops_before_feed_or_queued_profile_visit(self):
        # A corrupt saved setting must not load LinkedIn even when the local
        # queue already contains a candidate (bypassing search discovery).
        queued_url = 'https://www.linkedin.com/in/queued-invalid-score/'
        self.store.add(queued_url, 'Queued Invalid Score', 'government', 25)
        for invalid in ('invalid', -1, 101, None):
            with self.subTest(score=invalid):
                self.config['filters'] = {'min_score': invalid}
                self.page.goto.reset_mock()
                self.context.chromium.launch_persistent_context.reset_mock()
                with patch('automation.send_one') as send, \
                     patch('automation.collect_results') as discover:
                    self.assertEqual(self.run_fake(), 0)
                self.page.goto.assert_not_called()
                self.context.chromium.launch_persistent_context.assert_not_called()
                send.assert_not_called()
                discover.assert_not_called()
                self.assertFalse(self.store.has_attempt(queued_url))

    def test_missing_campaign_phrases_stop_before_browser_startup(self):
        for field in ('searches', 'match_terms'):
            with self.subTest(field=field):
                self.page.goto.reset_mock()
                self.context.chromium.launch_persistent_context.reset_mock()
                original = self.config[field]
                self.config[field] = []
                try:
                    self.assertEqual(self.run_fake(), 0)
                finally:
                    self.config[field] = original
                self.page.goto.assert_not_called()
                self.context.chromium.launch_persistent_context.assert_not_called()

    def test_exhausted_discovery_skips_feed_and_browser_entirely(self):
        self.store.set_setting('page:political science', 'exhausted')
        with patch('automation.collect_results') as collect:
            self.assertEqual(self.run_fake(), 0)
        collect.assert_not_called()
        self.page.goto.assert_not_called()
        self.context.chromium.launch_persistent_context.assert_not_called()

    def test_exhausted_search_still_processes_existing_queue(self):
        self.store.set_setting('page:political science', 'exhausted')
        url = 'https://www.linkedin.com/in/queued-when-exhausted/'
        self.store.add(url, 'Queued When Exhausted', 'public policy', 25)
        with patch('automation.send_one', side_effect=StopRun('checked')) as send:
            self.run_fake()
        send.assert_called_once()
        # The queued profile is a legitimate reason to launch the browser.
        self.page.goto.assert_called_once()
        self.context.chromium.launch_persistent_context.assert_called_once()

    def test_one_remaining_discovery_page_still_runs(self):
        self.config['searches'].append('government')
        self.store.set_setting('page:political science', 'exhausted')
        self.store.set_setting('page:government', '15')
        with patch('automation.collect_results', side_effect=StopRun('inspection')) as collect:
            self.run_fake()
            collect.assert_called_once()

    def test_page_sixteen_is_not_mistaken_for_exhaustion(self):
        # Previous versions stopped here; an upgraded installation should
        # continue from its existing saved page without clearing history.
        self.store.set_setting('page:political science', '16')
        with patch('automation.collect_results', side_effect=StopRun('inspection')) as collect:
            self.run_fake()
        collect.assert_called_once()

    def test_search_results_beyond_fifteen_stop_when_page_repeats(self):
        self.store.set_setting('page:government', '16')

        class Anchor:
            def is_visible(self, **kwargs): return True
            def get_attribute(self, key): return '/in/same-person/'
            def inner_text(self, **kwargs): return 'Same Person'
            def evaluate(self, script): return 'Same Person, government public policy'

        class Anchors:
            def count(self): return 1
            def nth(self, index): return Anchor()

        class Page:
            url = 'https://www.linkedin.com/search/results/people/'
            def __init__(self): self.visited = []
            def goto(self, url, **kwargs):
                self.visited.append(url)
                return SimpleNamespace(status=200)
            def locator(self, selector):
                if selector == 'main a[href*="/in/"]':
                    return Anchors()
                return SimpleNamespace(all=lambda: [], count=lambda: 0)

        page = Page()
        with patch('automation.check_protection'):
            self.assertEqual(collect_results(
                page, self.store, ['government'], ['policy'],
                self.stop, self.status.append, 200), 1)
            self.assertEqual(self.store.setting('page:government'), '17')
            deferred = set()
            self.assertEqual(collect_results(
                page, self.store, ['government'], ['policy'],
                self.stop, self.status.append, 200,
                deferred_searches=deferred), 0)
            self.assertEqual(self.store.setting('page:government'), '17')
            self.assertEqual(deferred, {'government'})

        self.assertEqual(len(page.visited), 2)
        self.assertIn('page=16', page.visited[0])
        self.assertIn('page=17', page.visited[1])
        self.assertEqual(self.store.queued_count(), 1)
        self.assertTrue(self.store.setting('page-links:government').startswith('16:'))

    def test_search_requests_are_spaced_across_discovery_passes(self):
        clock = [100.0]
        requests = []
        last_request = [None]

        class Anchor:
            def is_visible(self, **kwargs): return True
            def get_attribute(self, key): return '/in/policy-worker/'
            def inner_text(self, **kwargs): return 'Policy Worker'
            def evaluate(self, script): return 'Policy Worker, public policy'

        class Anchors:
            def count(self): return 1
            def nth(self, index): return Anchor()

        class Page:
            url = 'https://www.linkedin.com/search/results/people/'
            def goto(self, url, **kwargs):
                requests.append((url, clock[0]))
                return SimpleNamespace(status=200)
            def locator(self, selector):
                if selector == 'main a[href*="/in/"]':
                    return Anchors()
                return SimpleNamespace(all=lambda: [], count=lambda: 0)

        def advance(seconds):
            clock[0] += seconds
            return False

        with patch('automation.check_protection'), \
             patch('automation.time.monotonic', side_effect=lambda: clock[0]), \
             patch.object(self.stop, 'wait', side_effect=advance):
            page = Page()
            self.assertEqual(collect_results(
                page, self.store, ['government'], ['policy'],
                self.stop, self.status.append, 100,
                last_search_request=last_request), 1)
            self.assertEqual(collect_results(
                page, self.store, ['public policy'], ['policy'],
                self.stop, self.status.append, 100,
                last_search_request=last_request), 0)

        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0][1], 100.0)
        self.assertAlmostEqual(requests[1][1] - requests[0][1], 10.0)
        self.assertAlmostEqual(last_request[0], requests[1][1])

    def test_search_pause_during_interval_does_not_open_next_page(self):
        clock = [100.0]
        last_request = [100.0]
        visits = []

        class Page:
            def goto(self, url, **kwargs):
                visits.append(url)
                raise AssertionError('Paused search must not navigate')

        def pause_during_wait(seconds):
            clock[0] += seconds
            self.pause.set()
            return False

        with patch('automation.time.monotonic', side_effect=lambda: clock[0]), \
             patch.object(self.stop, 'wait', side_effect=pause_during_wait):
            self.assertEqual(collect_results(
                Page(), self.store, ['government'], ['policy'],
                self.stop, self.status.append, 100,
                pause_event=self.pause, last_search_request=last_request), 0)

        self.assertEqual(visits, [])
        self.assertEqual(last_request[0], 100.0)

    def test_search_fingerprint_renames_and_resets_with_phrase(self):
        self.store.set_settings({
            'page:Government': '23',
            'page-links:Government': 'last-page-signature',
        })
        self.store.rename_search_pages([('Government', 'government')])
        self.assertEqual(self.store.setting('page:government'), '23')
        self.assertEqual(self.store.setting('page-links:government'),
                         'last-page-signature')
        self.assertIsNone(self.store.setting('page-links:Government'))
        self.store.reset_search_pages(['government'])
        self.assertIsNone(self.store.setting('page:government'))
        self.assertIsNone(self.store.setting('page-links:government'))

    def test_invalid_discovery_cursor_still_tries_safe_recovery(self):
        self.store.set_setting('page:political science', 'bad saved cursor')
        with patch('automation.collect_results', side_effect=StopRun('inspection')) as collect:
            self.run_fake()
            collect.assert_called_once()

    def test_navigation_failure_is_not_revisited_automatically(self):
        url = 'https://www.linkedin.com/in/retry-person/'
        self.store.add(url, 'Retry Person', 'political science', 25)
        with patch('automation.send_one', side_effect=TimeoutError('slow page')) as send, \
             patch('automation.collect_results', side_effect=StopRun('done')):
            self.assertEqual(self.run_fake(), 1)  # Only the skipped-profile throttle.
            self.assertEqual(send.call_count, 1)
        self.assertEqual(self.store.counts().get('skipped'), 1)
        self.assertFalse(self.store.has_attempt(url))
        with self.store._conn() as db:
            row = db.execute("SELECT value FROM settings WHERE key=?",
                             ("inspect_fail:" + url,)).fetchone()
        self.assertIsNone(row)  # No redundant per-person failure bookkeeping.

    def test_restriction_halts_before_looking_at_next_profile(self):
        urls = [f"https://www.linkedin.com/in/restricted-{i}/" for i in range(2)]
        for i, url in enumerate(urls):
            self.store.add(url, f"Restricted {i}", "policy", 25)
        with patch('automation.send_one', side_effect=ProtectionScreen(
                'LinkedIn reports that this account is restricted')) as send:
            self.run_fake(ProtectionScreen)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.store.counts().get("queued"), 2)
        self.assertEqual(self.store.total_attempts(), 0)


class SessionProtectionTests(unittest.TestCase):
    def test_long_profile_checks_only_read_bounded_main_text(self):
        class Intro:
            def evaluate(self, script, timeout=None):
                assert 'slice(0, 500)' in script
                assert timeout == 3000
                return 'A' * 500 + '…'
            def inner_text(self, **kwargs):
                raise AssertionError('Should not transfer an entire large profile')
        class Page:
            url = 'https://www.linkedin.com/in/test-profile/'
            def locator(self, selector):
                if selector == 'main':
                    return SimpleNamespace(count=lambda: 1, first=Intro())
                return SimpleNamespace(
                    all=lambda: [],
                    filter=lambda **kwargs: SimpleNamespace(all=lambda: []))
        check_protection(Page())

    def test_large_main_text_filter_window_is_bounded(self):
        # A full LinkedIn profile can contain much more than the
        # 12,000 characters the matching logic actually inspects.
        from unittest.mock import patch as mock_patch
        from automation import send_one
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        store = Store(Path(temporary.name) / 'filters.sqlite3')
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Playwright not installed")
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                large = 'a' * 15000
                document = ("<main><section><h1>Test Example</h1>" +
                            "<button id='c'>Connect</button><p>" + large +
                            "</p></section></main>")
                class MockPage:
                    url = 'https://www.linkedin.com/in/test-example/'
                    def goto(self, *args, **kwargs):
                        page.set_content(document)
                    def __getattr__(self, key):
                        return getattr(page, key)
                url = 'https://www.linkedin.com/in/test-example/'
                store.add(url, 'Test Example', 'policy', 25)
                captured = []
                def reject_filter(profile_text, header_text, filters, terms):
                    captured.append(profile_text)
                    return False, "Test rejection"
                with mock_patch('automation.passes_profile_filters', side_effect=reject_filter):
                    result, _ = send_one(MockPage(), {'url': url, 'name': 'Test Example'},
                                         store, lambda _: None, filters={'min_score': 0})
                self.assertEqual(result, 'filtered')
                self.assertEqual(len(captured), 1)
                self.assertEqual(len(captured[0]), 12000)
                self.assertFalse(store.has_attempt(url))
            finally:
                browser.close()

    def test_login_or_authwall_after_session_expiry_halts(self):
        for path in ('/login', '/authwall', '/checkpoint', '/challenge'):
            with self.subTest(path=path):
                with self.assertRaises(ProtectionScreen):
                    check_protection(SimpleNamespace(url='https://www.linkedin.com'+path))

    def test_normal_profile_slugs_named_login_or_challenge_not_blocked(self):
        for path in ('/in/login/', '/in/challenge/'):
            page = SimpleNamespace(url='https://www.linkedin.com'+path)
            page.locator = lambda selector: (SimpleNamespace(count=lambda: 0) if selector == 'main'
                                            else SimpleNamespace(
                                                all=lambda: [],
                                                filter=lambda **kwargs: SimpleNamespace(all=lambda: [])))
            check_protection(page)

if __name__ == '__main__':
    unittest.main()
