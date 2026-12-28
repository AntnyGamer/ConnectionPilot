"""Conservative interpretation of controls belonging to a single verified profile."""
from __future__ import annotations

import json
import re

from logic import connection_degree_visible, names_match, normalize_profile


CONNECT = re.compile(
    r"^(?:Connect(?: with (.+))?|Invite (.+?) to connect(?: on LinkedIn)?)$", re.I)
MORE = re.compile(r"^More(?: actions| options)?(?: for (.+))?$", re.I)
REMOVE = re.compile(r"^Remove (?:connection(?: with (.+))?|(.+) as a connection)$", re.I)
PENDING = re.compile(
    r"^(?:Pending,? click to withdraw invitation sent to (.+)|"
    r"(?:Pending|Invitation pending|Invitation sent|Withdraw invitation)(?: (?:to|for) (.+))?)$", re.I)
FIRST_DEGREE = re.compile(
    r"^(?:1st|(?:1st|first)[-\s]+degree(?:[-\s]+connection)?)$", re.I)
EXTRAS = ('aside, article, [role="complementary"], [role="article"], '
          '.recommendation, .pv-browsemap-section, .feed-shared-update-v2, '
          '.comments-comment-item, [data-view-name*="people-also"], '
          '[data-view-name*="recommendation"]')


def outside_profile(node):
    return node.evaluate("(el, selector) => !!el.closest(selector)", EXTRAS)


def controls(scope, pattern, *, menu=False):
    roles = scope.get_by_role("button", name=pattern).or_(scope.get_by_role("link", name=pattern))
    if menu:
        roles = roles.or_(scope.get_by_role("menuitem", name=pattern))
    return [item for item in roles.all() if item.is_visible()]


def matches_control(control, pattern, person):
    """Check both the accessible label and any explicit visible recipient."""
    labels = control.evaluate("""el => [
        (el.getAttribute('aria-labelledby') || '').split(/\\s+/)
          .map(id => document.getElementById(id)?.textContent || '').join(' '),
        el.getAttribute('aria-label'), el.innerText, el.title
    ]""")
    matched = False
    for label in labels:
        match = pattern.fullmatch(" ".join((label or "").split()))
        if not match:
            continue
        matched = True
        if any(name and not names_match(person, name) for name in match.groups()):
            return False
    return matched


def degree_badge(scope):
    """Also recognize standalone and accessible badges, including icon-only ones."""
    badges = scope.get_by_text(FIRST_DEGREE).or_(
        scope.locator('[aria-label*="1st" i], [title*="1st" i], '
                      '[aria-label*="first" i], [title*="first" i]'))
    for badge in badges.all():
        if not badge.is_visible() or outside_profile(badge):
            continue
        for label in (badge.get_attribute("aria-label"), badge.get_attribute("title"),
                      badge.inner_text(timeout=1500)):
            if label and FIRST_DEGREE.fullmatch(label.strip()):
                return True
    return False


def relationship(scope, person, intro_text=None):
    if intro_text is not None and (
            connection_degree_visible(intro_text, "1st") or degree_badge(scope)):
        return "connected", "Already a first-degree connection."
    for pattern, state, detail in (
        (REMOVE, "connected", "Already connected (Remove connection available)."),
        (PENDING, "pending", "Invitation already pending."),
    ):
        actions = controls(scope, pattern, menu=True)
        if actions:
            if not all(matches_control(item, pattern, person) for item in actions):
                return "skipped", "Relationship control identifies another member. Nothing clicked."
            return state, detail
    if intro_text is not None and re.search(
            r"^\s*(?:pending|invitation pending)\s*$", intro_text, re.I | re.M):
        return "pending", "Invitation already pending."
    return None


def open_profile_menu(page, header, more):
    """Use a menu controlled by this button or newly opened inside this panel."""
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    owner = more.get_attribute("aria-controls") or more.get_attribute("aria-owns")
    if owner:
        ids = owner.split()
        if len(ids) != 1:
            return None
        menus = page.locator('[id=' + json.dumps(ids[0]) + ']')
    else:
        menus = header.locator('[role="menu"], .artdeco-dropdown__content')
    visible_menus = menus.filter(visible=True)
    if visible_menus.count():
        return None
    more.click(timeout=3000)
    try:
        visible_menus.first.wait_for(state="visible", timeout=1600)
    except PlaywrightTimeoutError:
        return None
    shown = visible_menus.all()
    if len(shown) != 1 or outside_profile(shown[0]):
        return None
    return shown[0]


def profile_text(main):
    """Bound transfer and omit recommendations, authored posts and hidden content."""
    return main.evaluate("""(root, extras) => {
        const omit = extras + ', nav, [role="dialog"], [role="menu"], button, script, style';
        const parts = [];
        let size = 0;
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
          acceptNode(node) {
            if (node.nodeType === Node.TEXT_NODE) return NodeFilter.FILTER_ACCEPT;
            if (node.matches(omit) || node.hidden || getComputedStyle(node).display === 'none')
              return NodeFilter.FILTER_REJECT;
            if (node.matches('section, [role="region"], [role="list"]')) {
              const heading = node.querySelector('h1,h2,h3,[role="heading"]');
              if (/^(people you may know|people also viewed|more profiles for you|similar profiles|recommended for you|activity|recommendations)$/i
                    .test(heading?.innerText?.trim() || node.getAttribute('aria-label') || ''))
                return NodeFilter.FILTER_REJECT;
            }
            return NodeFilter.FILTER_SKIP;
          }
        });
        while (size < 12000 && walker.nextNode()) {
          const n = walker.currentNode, value = n.data.trim();
          if (value && getComputedStyle(n.parentElement).visibility === 'visible') {
            parts.push(value);
            size += value.length + 1;
          }
        }
        return parts.join(' ').slice(0, 12000);
    }""", EXTRAS, timeout=8000)


_RECIPIENT = re.compile(
    r"\b(?:invite (.+?) to connect|(?:connect with|(?:send (?:an? |your )?)?invitation to) "
    r"(?!connect\b)([^\n?!]+?)(?: to connect)?[.?!]?$)", re.I | re.M)


def invitation_dialog_action(dialog, person, url):
    """Only submit one unambiguous invitation for the verified recipient."""
    content = dialog.inner_text(timeout=3000)
    text = "\n".join([dialog.get_attribute("aria-label") or "", content])
    if re.search(r"How do you know|don.t know each other|enter.*email|email address|verify.*relationship", text, re.I):
        return None, "LinkedIn requires relationship or email confirmation; skipped automatically."
    if (re.search(r"\b(message|inmail|chat|compose)\b", text, re.I)
            or dialog.locator('textarea:visible, [contenteditable="true"]:visible').count()):
        return None, "Message composer or editable dialog. No confirmation clicked."
    for match in _RECIPIENT.finditer(text):
        named = match.group(1) or match.group(2)
        if not names_match(person, named):
            return None, "Invitation dialog names a different recipient."
    for link in dialog.locator('a[href*="/in/"]:visible').all():
        if normalize_profile(link.get_attribute("href") or "") != url:
            return None, "Invitation dialog links to another member."
    explicit = re.compile(r"^Send (?:without (?:a )?note|invitation)$", re.I)
    contextual = re.compile(r"^Send(?: now| request)?$", re.I)
    actions = dialog.get_by_role("button", name=explicit)
    if re.search(r"\b(invitation|invite|connect)\b", text, re.I):
        actions = actions.or_(dialog.get_by_role("button", name=contextual))
    choices = [a for a in actions.all() if a.is_visible() and a.is_enabled()]
    if len(choices) == 1:
        return choices[0], ""
    return None, "No unambiguous invitation confirmation. No second click."


def confirmation_count(page, person):
    """Only consider notices from status surfaces, never quotes in posts or bios."""
    pattern = re.compile(r"^(?:Your invitation has been sent|Invitation sent|Invitation pending)"
                         r"(?: to (.+?))?[.!]?$", re.I)
    notices = page.locator('[role="status"], [role="alert"], .artdeco-toast-item, '
                           '.artdeco-inline-feedback, [aria-live="polite"], [aria-live="assertive"]')
    texts = notices.evaluate_all("""(nodes, extras) => nodes
        .filter(n => !n.closest(extras) && n.getClientRects().length &&
                       getComputedStyle(n).visibility === 'visible')
        .map(n => n.innerText.slice(0, 400))""", EXTRAS)
    count = 0
    for text in texts:
        for line in text.splitlines():
            match = pattern.fullmatch(line.strip())
            if match and (not match[1] or names_match(person, match[1])):
                count += 1
    return count
