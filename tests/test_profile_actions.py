"""Local HTML and SQLite simulations for recipient checks and campaign safety."""
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from automation import StopRun, send_one, collect_results
from storage import Store
from logic import match_score, matching_signature

PROFILE = "https://www.linkedin.com/in/test-example/"
PERSON = {"url": PROFILE, "name": "Test Example"}


class LocalPage:
    url = PROFILE

    def __init__(self, page, html):
        self.page = page
        self.html = html

    def goto(self, url, **kwargs):
        if url != PROFILE:
            raise AssertionError(f"Unexpected navigation to {url}")
        self.page.set_content(self.html)

    def wait_for_timeout(self, ms):
        self.page.wait_for_timeout(min(ms, 10))

    def __getattr__(self, attr):
        return getattr(self.page, attr)


@unittest.skipIf(sync_playwright is None, "Playwright not installed")
class OfflineInvitationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Store(Path(directory.name) / "test.sqlite")
        self.db.add(PROFILE, PERSON["name"], "Research", 25)
        context = self.browser.new_context(offline=True)
        self.addCleanup(context.close)
        self.page = context.new_page()

    def run_case(self, panel, other="", **kwargs):
        html = f"""<title>Test Example | LinkedIn</title>
            <main><section><h1>Test Example</h1>{panel}</section>{other}</main>
            <script>
              window.actions = [];
              document.addEventListener('click', e => window.actions.push(e.target.id), true);
            </script>"""
        try:
            result = send_one(LocalPage(self.page, html), PERSON, self.db,
                              lambda _: None, **kwargs)
        except StopRun:
            if not kwargs.get("stop_event") or not kwargs["stop_event"].is_set():
                raise
            result = ("stopped", "Stop requested")
        return self.page.evaluate("window.actions"), result

    def test_named_action_must_match_the_person(self):
        actions, result = self.run_case("""
            <button id="other-person" aria-label="Connect with Other Person"
              onclick="this.setAttribute('aria-label','Pending')">Connect</button>""")
        self.assertEqual(actions, [], result)
        self.assertFalse(self.db.has_attempt(PROFILE))

    def test_unrelated_menu_cannot_supply_connect(self):
        actions, result = self.run_case("""
            <button id="more" aria-controls="own"
              onclick="document.getElementById('own').hidden=false">More</button>
            <div id="own" role="menu" hidden><button role="menuitem">Follow</button></div>""",
            """<aside><div role="menu" aria-label="Other Person">
            <button id="unrelated" role="menuitem"
              onclick="document.getElementById('more').textContent='Pending'">Connect</button>
            </div></aside>""")
        self.assertNotIn("unrelated", actions, result)
        self.assertFalse(self.db.has_attempt(PROFILE))

    def test_message_composer_send_now_is_never_clicked(self):
        actions, result = self.run_case("""
            <button id="connect" onclick="document.getElementById('composer').hidden=false">
              Connect</button>""", """
            <div role="dialog" id="composer" hidden>
              <h2>Compose a message</h2><textarea>Draft</textarea>
              <button id="send-message">Send now</button>
            </div>""")
        self.assertEqual(actions, ["connect"], result)
        self.assertEqual(result[0], "uncertain")
        self.assertTrue(self.db.has_attempt(PROFILE))

    def test_dialog_naming_a_different_recipient_is_never_submitted(self):
        actions, result = self.run_case("""
            <button id="connect" onclick="document.getElementById('invite').hidden=false">
              Connect</button>""", """
            <div role="dialog" id="invite" hidden>
              <h2>Invite Other Person to connect</h2>
              <button id="send-other">Send without a note</button>
            </div>""")
        self.assertEqual(actions, ["connect"], result)
        self.assertEqual(result[0], "uncertain")
        self.assertTrue(self.db.has_attempt(PROFILE))

    def check_interruption(self, event_name):
        event = threading.Event()
        mark = self.db.mark

        def interrupt_during_reservation(*args, **kwargs):
            event.set()
            return mark(*args, **kwargs)

        with patch.object(self.db, "mark", side_effect=interrupt_during_reservation):
            actions, result = self.run_case("""
                <button id="connect" onclick="this.textContent='Pending'">Connect</button>""",
                **{event_name: event})
        self.assertTrue(event.is_set())
        self.assertFalse(self.db.has_attempt(PROFILE))
        self.assertEqual(self.db.next_profile()["url"], PROFILE)
        self.assertEqual(actions, [], result)

    def test_pause_before_the_first_click(self):
        self.check_interruption("pause_event")

    def test_stop_before_the_first_click(self):
        self.check_interruption("stop_event")

    def test_article_text_is_not_a_confirmation(self):
        actions, result = self.run_case("""
            <button id="connect" onclick="document.getElementById('post').hidden=false">
              Connect</button>""", """
            <article id="post" hidden>My article about the "Invitation sent" notification</article>""")
        self.assertEqual(actions, ["connect"])
        self.assertEqual(result[0], "uncertain", result)
        self.assertTrue(self.db.has_attempt(PROFILE))

    def test_recommendation_cannot_satisfy_required_employer(self):
        actions, result = self.run_case("""
            <p>Research at Example University</p>
            <button id="connect" onclick="this.textContent='Pending'">Connect</button>""",
            """<aside><h2>People you may know</h2>
            <p>Other Person works at Acme Labs</p></aside>""",
            filters={"companies": "Acme Labs", "min_score": 25}, match_terms=["research"])
        self.assertEqual(actions, [], result)
        self.assertFalse(self.db.has_attempt(PROFILE))

    def test_degree_even_when_no_action_panel_exists(self):
        for badge in ('<span>1st</span>', '<span aria-label="1st degree connection">•</span>',
                      '<span>Test Example · 1st</span><p>Engineer</p>'):
            with self.subTest(badge=badge):
                actions, result = self.run_case(badge)
                self.assertEqual(actions, [])
                self.assertEqual(result[0], "connected", result)
                self.assertEqual(self.db.total_attempts(), 0)

    def test_more_can_reveal_a_connection_without_clicking_remove(self):
        actions, result = self.run_case("""
            <button>Message</button>
            <button id="more" aria-controls="owned" aria-label="More actions for Test Example"
              onclick="document.getElementById('owned').hidden=false">More</button>""",
            """<div role="menu" id="owned" hidden>
            <button role="menuitem" id="remove">Remove connection</button>
            </div>""", filters={"min_score": 100}, match_terms=["other"])
        self.assertEqual(actions, ["more"])
        self.assertEqual(result[0], "connected")
        self.db.mark(PROFILE, *result)
        self.assertEqual(self.db.dashboard_stats(), ({"connected": 1}, 0, 0, 0))
        self.assertEqual(self.db.retry_safe_skips(), 0)
        self.assertIsNone(self.db.next_profile())

    def test_withdraw_invitation_means_pending(self):
        actions, result = self.run_case("""
            <button id="more" onclick="document.querySelector('[role=menu]').hidden=false">
              More actions</button>
            <div role="menu" hidden><div role="menuitem">Withdraw invitation</div></div>""")
        self.assertEqual(actions, ["more"])
        self.assertEqual(result[0], "pending")
        self.db.mark(PROFILE, *result)
        self.assertEqual(self.db.dashboard_stats(), ({"pending": 1}, 0, 0, 0))
        self.assertEqual(self.db.retry_safe_skips(), 0)

    def test_message_alone_is_unknown(self):
        actions, result = self.run_case("<button>Message</button>")
        self.assertEqual(actions, [])
        self.assertEqual(result[0], "skipped")
        self.assertIn("unknown", result[1])
        self.assertEqual(self.db.total_attempts(), 0)

    def test_late_degree_badge_on_message_only_panel(self):
        actions, result = self.run_case("""
            <button>Message</button>
            <script>setTimeout(() => document.querySelector('section')
                .insertAdjacentHTML('beforeend', '<p>1st degree connection</p>'), 100)</script>""")
        self.assertEqual(actions, [])
        self.assertEqual(result[0], "connected")
        self.assertFalse(self.db.has_attempt(PROFILE))

    def test_pending_accessible_label_never_triggers_withdrawal(self):
        actions, result = self.run_case("""
            <button id="withdraw" aria-label="Pending, click to withdraw invitation sent to Test Example">
              Pending</button>""")
        self.assertEqual(actions, [])
        self.assertEqual(result[0], "pending")

    def test_menu_action_naming_another_member_is_rejected(self):
        actions, result = self.run_case("""
            <button id="more" onclick="document.getElementById('menu').hidden=false">More</button>
            <div id="menu" hidden role="menu">
             <button role="menuitem" id="unrelated">Invite Other Person to connect</button>
            </div>""")
        self.assertEqual(actions, ["more"])
        self.assertEqual(result[0], "skipped")
        self.assertFalse(self.db.has_attempt(PROFILE))

    def test_named_action_in_linked_menu_can_be_used(self):
        actions, result = self.run_case("""
            <button id="more" aria-controls="box"
              onclick="document.getElementById('box').hidden=false">More options</button>""",
            """<div id="box" hidden><button id="correct" role="menuitem"
              onclick="document.getElementById('more').textContent='Pending'">
              Invite Test Example to connect</button></div>
              <aside><div role="menu"><button role="menuitem">Connect</button></div></aside>""")
        self.assertEqual(actions, ["more", "correct"])
        self.assertEqual(result[0], "sent", result)
        self.assertEqual(self.db.total_attempts(), 1)

    def test_dialog_with_matching_name(self):
        actions, result = self.run_case("""
            <button id="connect" onclick="document.getElementById('invite').hidden=false">
              Connect</button>""", """
            <div role="dialog" id="invite" hidden>
              <h2>Invite Test Example to connect</h2>
              <button id="send" onclick="document.getElementById('connect').textContent='Pending'">
                Send now</button>
            </div>""")
        self.assertEqual(actions, ["connect", "send"])
        self.assertEqual(result[0], "sent", result)

    def test_another_members_notification_is_not_confirmation(self):
        actions, result = self.run_case("""
            <button id="connect" onclick="document.getElementById('toast').hidden=false">
              Connect</button>""",
            '<div id="toast" role="status" hidden>Invitation sent to Other Person</div>')
        self.assertEqual(actions, ["connect"])
        self.assertEqual(result[0], "uncertain")

    def test_partial_setting_does_not_lower_final_threshold(self):
        actions, result = self.run_case("""
            <p>Government</p>
            <button id="connect" onclick="this.textContent='Pending'">Connect</button>""",
            filters={"min_score": 50, "verify_partial": True},
            match_terms=["government", "public policy"])
        self.assertEqual(actions, [])
        self.assertEqual(result[0], "filtered")
        self.assertFalse(self.db.has_attempt(PROFILE))

    def test_partial_search_entries_still_exclude_other_people_and_exclusions(self):
        class Results:
            url = "https://www.linkedin.com/search/results/people/"

            def __init__(self, page):
                self.page = page

            def goto(self, url, **kwargs):
                self.page.set_content("""
                  <main>
                   <div><a href="/in/partial/">One Match</a><p>Public-policy</p></div>
                   <div><a href="/in/full/">Full Match</a><p>Public<br>policy and law</p></div>
                   <div><a href="/in/name/">Name Only</a></div>
                   <div><a href="/in/irrelevant/">Unrelated Person</a><p>Cooking</p></div>
                   <div><a href="/in/excluded/">Excluded Member</a><p>Law and finance</p></div>
                   <div><a href="/in/known/">Known Member</a><p>1st degree connection</p></div>
                   <aside><a href="/in/other/">Another Person</a><p>Law, public policy</p></aside>
                  </main>""")

            def __getattr__(self, name):
                return getattr(self.page, name)

        for option, expected in ((False, 1), (True, 3)):
            with self.subTest(verify_partial=option):
                self.db.clear_campaign_data()
                count = collect_results(
                    Results(self.page), self.db, ["law"], ["law", "public policy"],
                    threading.Event(), lambda _: None, 100,
                    {"min_score": 50, "verify_partial": option, "exclude": "finance"})
                self.assertEqual(count, expected)
                self.assertEqual(self.db.next_profile()["name"], "Full Match")
                if option:
                    with self.db._conn() as conn:
                        members = {r[0] for r in conn.execute("SELECT name FROM profiles")}
                    self.assertEqual(members, {"Name Only", "One Match", "Full Match"})

    def test_old_attempt_cannot_be_canceled_or_reserved_again(self):
        self.db.mark(PROFILE, "uncertain")
        with self.assertRaises(ValueError):
            self.db.mark(PROFILE, "uncertain", reserve=True)
        with self.assertRaises(ValueError):
            self.db.cancel_before_click(PROFILE, "some other reservation")
        self.assertTrue(self.db.has_attempt(PROFILE))


class MatchTests(unittest.TestCase):
    def test_wrapping_and_dashes_do_not_hide_or_inflate_a_term(self):
        self.assertEqual(match_score("Public\n  policy", ["public policy", "public-policy"]), 25)
        self.assertEqual(match_score("Public‑policy", ["public policy"]), 25)

    def test_discovery_setting_changes_the_saved_search_signature(self):
        terms = ["public policy"]
        default = matching_signature({}, terms)
        self.assertEqual(default, matching_signature({"verify_partial": False}, terms))
        self.assertNotEqual(default, matching_signature({"verify_partial": True}, terms))
