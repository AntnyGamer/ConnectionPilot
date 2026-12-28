"""Small, testable matching and scheduling helpers. No LinkedIn session is used here."""
from __future__ import annotations

import re
import math
import unicodedata
from datetime import datetime, timedelta, time, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit
from eastern_time import TZ

SEND_START_HOUR = 8
SEND_END_HOUR = 20

# Used by match_score when no terms are provided explicitly; not a default
# value for the application's search-term text field.
DEFAULT_MATCH_TERMS = [
    "politic", "government", "legislativ", "public policy", "public affairs",
    "diplomac", "international relations", "campaign", "congress", "civic",
    "rowan", "senat", "assembly", "public service", "council",
    "state department", "advocacy", "policy analyst", "staffer",
]

STOP_PHRASES = [
    "you've reached the invitation limit", "you’ve reached the invitation limit",
    "you've reached the weekly invitation limit", "you’ve reached the weekly invitation limit",
    "you're out of invitations", "you’re out of invitations",
    "invitation limit reached", "temporarily restricted", "your account has been restricted",
    "account restricted", "unusual activity", "security verification",
    "verify it's you", "verify it’s you", "captcha", "security challenge",
    "too many invitations",
]


def normalize_profile(url: str) -> str | None:
    """Allow genuine LinkedIn profile paths only (not posts, searches or tracking redirects)."""
    try:
        u = urlsplit(urljoin("https://www.linkedin.com", url.strip()))
        if u.scheme not in ("http", "https") or u.username or u.password or u.port not in (None, 80, 443) or u.hostname not in {"linkedin.com", "www.linkedin.com"}:
            return None
        parts = u.path.strip("/").split("/")
        if len(parts) != 2 or parts[0].lower() != "in":
            return None
        slug = parts[1]
        if not re.fullmatch(r"[A-Za-z0-9_%\-]+", slug) or len(slug) < 2:
            return None
        return urlunsplit(("https", "www.linkedin.com", f"/in/{slug}/", "", ""))
    except (TypeError, ValueError):
        return None


_PROFILE_ACTION_LABEL = re.compile(
    r"(?:connect(?: with .+)?|follow(?: .+)?|message(?: .+)?|"
    r"invite .+ to connect|pending|remove connection|send .+ a message)", re.I)
_GENERIC_PROFILE_LABEL = re.compile(
    r"(?:view|see|open)\s+(?:(?:full|public|member|linkedin|their|my|your|this)\s+)?profile", re.I)
_NAMED_PROFILE_LABEL = re.compile(
    r"(?:view|see|open)\s+(.+?)(?:['’]s)?\s+profile", re.I)


def is_profile_action_label(value: str) -> bool:
    """Reject explicit action captions that are not member names.

    Named buttons such as "Connect with Jane Example" previously looked like
    valid search-result names and led to unnecessary profile visits.
    """
    return bool(_PROFILE_ACTION_LABEL.fullmatch(" ".join((value or "").split())))


def search_result_name(text: str, label: str = "") -> str | None:
    """Read a visible member name or an explicit accessible profile-link label."""
    generic = {"connect", "follow", "message", "linkedin member"}
    lines = (text or "").splitlines()
    visible = next((" ".join(line.split()) for line in lines if line.strip()), "")
    if (visible.casefold() not in generic and not is_profile_action_label(visible)
            and not _GENERIC_PROFILE_LABEL.fullmatch(visible)):
        match = _NAMED_PROFILE_LABEL.fullmatch(visible)
        name = match.group(1).strip() if match else visible
        if name and len(name) <= 90 and name.casefold() not in generic:
            return name
    accessible_text = " ".join((label or "").split())
    if (accessible_text.casefold() not in generic
            and not is_profile_action_label(accessible_text)
            and not _GENERIC_PROFILE_LABEL.fullmatch(accessible_text)):
        accessible = _NAMED_PROFILE_LABEL.fullmatch(accessible_text)
        if accessible:
            name = accessible.group(1).strip()
            if name and len(name) <= 90 and name.casefold() not in generic:
                return name
    return None


def _name_parts(value):
    """Normalize a member name without dropping identity-distinguishing suffixes."""
    value = (value or "").strip()
    # LinkedIn result links sometimes append a connection badge. Never
    # mistake it for a part of the member's name.
    value = re.split(r"\s+[·•]\s+(?=(?:1st|2nd|3rd|premium|verified)\b)",
                     value, maxsplit=1, flags=re.I)[0]
    value = re.sub(
        r"\s*\((?:he|him|she|her|they|them)(?:\s*/\s*(?:he|him|she|her|they|them))+\)\s*$",
        "", value, flags=re.I)
    # Only remove unambiguous professional credentials. Keep Jr./Sr. and
    # numerals; they distinguish real people with otherwise equal names.
    credential = r"(?:esq\.?|esquire|j\.?\s*d\.?|ll\.?\s*m\.?|m\.?\s*b\.?\s*a\.?|ph\.?\s*d\.?|m\.?\s*d\.?|cpa|pmp)"
    value = re.sub(r"(?:\s*,?\s+" + credential + r")+\s*$", "", value, flags=re.I)
    value = unicodedata.normalize("NFKD", value).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    words = re.findall(r"[^\W_]+", value, flags=re.UNICODE)
    prefixes = {"assemblywoman", "assemblyman", "senator", "representative",
                "congresswoman", "congressman", "mayor", "governor", "councilmember",
                "councilwoman", "councilman", "dr", "professor", "hon", "honorable"}
    while len(words) >= 3 and words[0] in prefixes:
        words.pop(0)
    return words


def _name_parts_match(expected, actual):
    if not expected or not actual:
        return False
    if expected == actual:
        return True
    # Expand a middle initial only when *both* names give one: Sarah E.
    # Jones and Sarah Elizabeth Jones can be the same person, but Sarah
    # Jones and Sarah E. Jones remain ambiguous and must not be guessed.
    if len(expected) != len(actual) or len(expected) < 3:
        return False
    if expected[0] != actual[0] or expected[-1] != actual[-1]:
        return False
    return all(a == b or (min(len(a), len(b)) == 1 and a[0] == b[0])
               for a, b in zip(expected[1:-1], actual[1:-1]))


def names_match(discovered: str, displayed: str) -> bool:
    """Compare one person's name without mistaking credentials for identity."""
    return _name_parts_match(_name_parts(discovered), _name_parts(displayed))


def unique_phrases(values) -> list[str]:
    """Remove blank and repeated phrases without changing their original spelling."""
    seen = set()
    result = []
    for value in values:
        if not isinstance(value, str):
            continue
        value = value.strip()
        key = value.casefold()
        if key and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def keyword_text(value):
    """Use the same spacing for formatted cards, profiles and user keywords."""
    text = unicodedata.normalize("NFKC", value or "").casefold()
    return " ".join(re.sub(r"(?<=\w)[‐‑–—-](?=\w)", " ", text).split())


def _normalized_score_terms(terms):
    """Prepare fixed keyword terms once for a batch of profile cards."""
    return {keyword_text(term)
            for term in (DEFAULT_MATCH_TERMS if terms is None else terms)
            if isinstance(term, str) and term.strip()}


def _match_score_prepared(snippet, unique):
    words = keyword_text(snippet)
    # Four distinct matches already reach the 100-point ceiling.
    hits = 0
    for term in unique:
        if term in words:
            hits += 1
            if hits == 4:
                return 100
    return hits * 25


def match_score(snippet: str, terms: list[str] | None = None) -> int:
    """Count distinct matching interest terms, not repeated copies of one term."""
    return _match_score_prepared(snippet, _normalized_score_terms(terms))


def has_stop_signal(text: str) -> bool:
    s = (text or "").casefold()
    return any(phrase in s for phrase in STOP_PHRASES)


def local_now(now: datetime | None = None) -> datetime:
    return (now or datetime.now(TZ)).astimezone(TZ)


def in_work_hours(now: datetime, start: int, end: int) -> bool:
    d = local_now(now)
    return start <= d.hour < end


def seconds_until_work_hours(now: datetime, start: int, end: int) -> int:
    d = local_now(now)
    if in_work_hours(d, start, end):
        return 0
    next_day = d.date() if d.hour < start else (d + timedelta(days=1)).date()
    next_start = datetime.combine(next_day, time(start, 0), TZ)
    return max(0, math.ceil((next_start.astimezone(timezone.utc) - d.astimezone(timezone.utc)).total_seconds()))


def seconds_until_next_send(now: datetime, last_sent_iso: str | None, cooldown_seconds: float) -> float:
    """Return remaining seconds with sub-second precision."""
    if not last_sent_iso:
        return 0
    last = datetime.fromisoformat(last_sent_iso)
    if last.tzinfo is None:
        raise ValueError("Stored timestamps require a timezone")
    elapsed = (now.astimezone(timezone.utc) - last.astimezone(timezone.utc)).total_seconds()
    return max(0.0, cooldown_seconds - elapsed)


def seconds_until_tomorrow(now: datetime) -> int:
    d = local_now(now)
    nxt = datetime.combine((d + timedelta(days=1)).date(), time(0, 0), TZ)
    return max(0, math.ceil((nxt.astimezone(timezone.utc) - d.astimezone(timezone.utc)).total_seconds()))


# Optional strict keyword filters on visible profile text. Each field accepts
# alternatives (OR); nonempty fields must ALL match (AND). These are not
# verified LinkedIn metadata fields; missing information is a non-match.
FILTER_FIELDS = ("locations", "titles", "companies", "schools", "industries")


def clean_terms(value) -> list[str]:
    """Accept a list or comma-separated text. Case-insensitive, no empty filters."""
    if isinstance(value, str):
        value = value.split(",")
    seen = set()
    result = []
    for item in value or []:
        if isinstance(item, str):
            term = keyword_text(item)
            if term and term not in seen:
                seen.add(term)
                result.append(term)
    return result


def matching_signature(filters: dict, terms: list[str]) -> tuple:
    """Canonicalize only settings with order- and case-insensitive semantics.

    This is for deciding whether old search cursors need resetting. It does
    not change the user's displayed filters or the actual matching rules.
    """
    if not isinstance(filters, dict) or not isinstance(terms, list):
        raise ValueError("Invalid matching configuration")
    threshold = int(filters.get("min_score", 0))
    return (
        tuple(sorted(_normalized_score_terms(terms))),
        tuple((field, tuple(sorted(clean_terms(filters.get(field)))))
              for field in (*FILTER_FIELDS, "exclude")),
        str(filters.get("degree", "Any")),
        threshold,
        filters.get("verify_partial") is True,
    )


def connection_degree_visible(header_text: str, ordinal: str) -> bool:
    """Require a relationship label or standalone badge, not a ranking."""
    ordinal = re.escape(ordinal)
    return bool(
        re.search(r"\b" + ordinal + r"[-\s]+degree[-\s]+connection\b",
                  header_text, re.I)
        or re.search(r"(?m)^\s*" + ordinal + r"(?:[-\s]+degree)?\s*$",
                     header_text, re.I)
        or re.search(r"[·•]\s*" + ordinal
                     + r"(?:[-\s]+degree)?(?=\s*(?:[·•]|$))",
                     header_text, re.I | re.M)
    )


def passes_profile_filters(profile_text: str, header_text: str, filters: dict | None,
                           match_terms: list[str] | None = None) -> tuple[bool, str]:
    """Strictly require visible evidence for every enabled filter group."""
    f = filters or {}
    text = keyword_text(profile_text)
    if not text:
        return False, "Profile text unavailable; cannot verify filters."
    threshold = int(f.get("min_score", 0))
    if match_score(text, match_terms) < threshold:
        return False, "Profile below the minimum interest match score."
    header = keyword_text(header_text)
    for field in FILTER_FIELDS:
        raw_terms = f.get(field)
        if not raw_terms:
            continue
        terms = clean_terms(raw_terms)
        # Check location and role in the person's introduction, not references
        # to earlier employers, schools, or unrelated people later on the page.
        source = header if field in ("locations", "titles") else text
        if terms and not any(term in source for term in terms):
            return False, f"No visible match for {field} filter."
    if f.get("exclude") and any(term in text for term in clean_terms(f["exclude"])):
        return False, "Profile contains an excluded keyword."
    degree = str(f.get("degree", "Any"))
    if degree != "Any":
        # Inspect intro/header only; don't mistake other members in recommendations.
        allowed = ("2nd",) if degree == "2nd only" else ("2nd", "3rd")
        if not any(connection_degree_visible(header_text or "", x) for x in allowed):
            return False, "Connection degree not confirmed in profile header."
    return True, "Visible profile matches enabled filters."


def safe_saved_int(value, default: int, minimum: int, maximum: int) -> int:
    """Recover from malformed or out-of-range saved UI values at startup."""
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return parsed if minimum <= parsed <= maximum else default


MIN_COOLDOWN_SECONDS = 10.0
MAX_COOLDOWN_SECONDS = 6 * 3600


def valid_cooldown_seconds(value) -> bool:
    """Reject non-finite or out-of-range intervals, including user-entered NaN."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(seconds) and MIN_COOLDOWN_SECONDS <= seconds <= MAX_COOLDOWN_SECONDS


def theoretical_daily_capacity(cooldown_seconds: float, start_hour=SEND_START_HOUR, end_hour=SEND_END_HOUR) -> int:
    """Arithmetic pacing upper bound only; browsing takes additional time."""
    total_seconds = (end_hour - start_hour) * 3600
    if total_seconds <= 0 or not valid_cooldown_seconds(cooldown_seconds):
        return 0
    return math.ceil(total_seconds / cooldown_seconds)
