"""Property-based tests (task 8.3): invariants of the validators, masks and severity mappings.

Real code, no mocks. The Slack oracle below is written independently of `alerts.channels.slack`: URLs are
*built from known components*, so the expected verdict comes from the components, not from re-parsing.
"""
import math
import re
import string
from urllib.parse import quote, quote_plus

import pytest
from django.core.exceptions import ValidationError
from django.test import override_settings
from hypothesis import event, given, settings
from hypothesis import strategies as st

from alerts.channels.email import EmailChannel
from alerts.channels.slack import SlackChannel
from alerts.masking import mask_in_text, mask_urls
from alerts.models import Severity
from alerts.sources.fixture import FixtureMarketsSource
from alerts.sources.usgs import severity_for_magnitude

PROFILE = settings(max_examples=200, deadline=None)
SLACK = SlackChannel()
EMAIL = EmailChannel()

# ---------------------------------------------------------------- Slack validate_destination

ALLOWLISTS = [
    ["hooks.slack.com"],
    ["hooks.slack.com", "127.0.0.1"],
    ["hooks.slack.com", "localhost", "127.0.0.1"],
    ["HOOKS.slack.com"],  # operator typed upper case; matching is case-insensitive
]
LOOPBACK = {"127.0.0.1", "localhost"}  # documented http exception (design.md §8)

GOOD_HOSTS = ["hooks.slack.com", "HOOKS.Slack.COM", "Hooks.slack.com", "127.0.0.1", "localhost", "LocalHost"]
HOSTS = st.sampled_from(GOOD_HOSTS * 4 + [
    # look-alikes
    "hooks.slack.com.", "hooks.slack.com.evil.com", "evilhooks.slack.com", "evil-hooks.slack.com",
    "a.hooks.slack.com", "hooks.slack.com.attacker.io", "hooks.slack.co", "hooks.slack.comm",
    "hooks-slack.com", "slack.com", "hooks.slack.com。evil.com",
    "hоoks.slack.com",             # Cyrillic o
    "hooks.slacK.com",             # Kelvin sign: lowercases to ASCII k
    "hooks.slack.com．evil.com",    # fullwidth dot
    "127.0.0.2", "127.0.0.1.evil.com", "localhost.evil.com", "0x7f.0.0.1", "2130706433",
    "", "evil.com",
])
SCHEMES = st.sampled_from(["https", "HTTPS", "https", "http", "HtTp", "ftp", "javascript", "", "https+evil"])
USERINFO = st.one_of(
    st.none(), st.none(), st.none(), st.none(),
    st.sampled_from(["", "user", "user:pw", "hooks.slack.com", "hooks.slack.com:443", "evil.com"]),
    st.text(string.ascii_letters + string.digits + ":", min_size=1, max_size=8),
)
PORTS = st.sampled_from([None] * 6 + ["", "443", "80", "8443", "0", "65535", "70000", "99999999", "abc", "-1", "4 43"])
SEG = st.text(string.ascii_letters + string.digits + "-_.%@:", min_size=0, max_size=12)
PATHS = st.lists(SEG, max_size=4).map(lambda segs: "".join("/" + s for s in segs))
QUERY = st.one_of(st.none(), st.text(string.ascii_letters + string.digits + "=&@/?", max_size=10))
FRAGMENT = st.one_of(st.none(), st.text(string.ascii_letters + string.digits + "@/?#", max_size=10))


def oracle_accepts(allowlist, scheme, userinfo, host, port):
    """Verdict from the components alone (spec: design.md §8)."""
    if not host or any(c.isspace() or c in "/?#@[]\\" for c in host):
        return False  # not a usable authority at all
    if userinfo is not None:
        return False  # any "@" in the netloc, even an empty userinfo
    if port is not None:
        if port == "":
            port_num = None  # "host:" means no port
        elif port.isascii() and port.isdigit():
            port_num = int(port)
            if port_num > 65535:
                return False
        else:
            return False
    else:
        port_num = None
    h = host.lower()
    if h not in {a.lower() for a in allowlist}:
        return False
    if scheme.lower() == "https":
        return h in LOOPBACK or port_num in (None, 443)
    if scheme.lower() == "http":
        return h in LOOPBACK
    return False


@st.composite
def slack_urls(draw):
    allowlist = draw(st.sampled_from(ALLOWLISTS))
    scheme, userinfo, host, port = draw(SCHEMES), draw(USERINFO), draw(HOSTS), draw(PORTS)
    # Userinfo containing "@" would make the netloc ambiguous to build; keep it a plain component.
    netloc = (f"{userinfo}@" if userinfo is not None else "") + host + (f":{port}" if port is not None else "")
    url = (f"{scheme}:" if scheme else "") + "//" + netloc + draw(PATHS)
    q, f = draw(QUERY), draw(FRAGMENT)
    url += (f"?{q}" if q is not None else "") + (f"#{f}" if f is not None else "")
    return allowlist, (scheme, userinfo, host, port), url


def run_slack(allowlist, url):
    with override_settings(WORLD_ALERT_SLACK_ALLOWED_HOSTS=allowlist):
        try:
            return SLACK.validate_destination(url)
        except ValidationError:
            return None


@PROFILE
@given(slack_urls())
def test_slack_accepts_iff_oracle_says_so(case):
    allowlist, (scheme, userinfo, host, port), url = case
    got = run_slack(allowlist, url)
    expected = oracle_accepts(allowlist, scheme, userinfo, host, port)
    event("accepted" if expected else "rejected")  # shown with --hypothesis-show-statistics: both sides are exercised
    assert (got is not None) == expected, f"url={url!r} allowlist={allowlist} oracle={expected}"
    if got is not None:
        assert got == url.strip()


@PROFILE
@given(st.sampled_from(["hooks.slack.com", "HOOKS.slack.com", "127.0.0.1", "localhost"]),
       st.sampled_from(["https", "http"]), st.integers(0, 70000))
def test_slack_port_rule_over_the_whole_port_range(host, scheme, port):
    """Focused on the port: a real host takes only 443 over https; loopback (mock webhook) takes any valid port."""
    url = f"{scheme}://{host}:{port}/services/T/B/X"
    got = run_slack(["hooks.slack.com", "127.0.0.1", "localhost"], url)
    loop = host.lower() in LOOPBACK
    expected = port <= 65535 and ((scheme == "https" and (loop or port == 443)) or (scheme == "http" and loop))
    assert (got is not None) == expected, url


def test_slack_oracle_agrees_on_the_known_cases():
    """Guards the oracle itself: it must say yes/no for the textbook cases, so a wrong oracle cannot hide a bug."""
    al = ["hooks.slack.com", "127.0.0.1"]
    assert oracle_accepts(al, "https", None, "hooks.slack.com", None)
    assert oracle_accepts(al, "https", None, "HOOKS.slack.com", "443")
    assert oracle_accepts(al, "http", None, "127.0.0.1", "8080")
    assert not oracle_accepts(al, "http", None, "hooks.slack.com", None)
    assert not oracle_accepts(al, "https", "hooks.slack.com", "evil.com", None)
    assert not oracle_accepts(al, "https", None, "hooks.slack.com", "8443")
    assert not oracle_accepts(al, "https", None, "hooks.slack.com.", None)
    assert not oracle_accepts(al, "http", None, "localhost", None)  # loopback but not allowlisted


ARBITRARY = st.builds(
    lambda pre, body: pre + body,
    st.sampled_from(["https://", "http://", "HTTPS://", "//", ""]),
    st.text(string.ascii_letters + string.digits + ".:/@#?%[]\\-K．。 \t", max_size=40),
)


@PROFILE
@given(st.sampled_from(ALLOWLISTS), ARBITRARY)
def test_slack_nothing_accepted_has_host_outside_allowlist(allowlist, text):
    """Arbitrary text: if accepted, the authority host (found with a regex, not urlsplit) is allowlisted."""
    got = run_slack(allowlist, text)
    if got is None:
        return
    m = re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://([^/?#]*)", got)
    assert m, got
    authority = m.group(1)
    assert "@" not in authority
    host = re.sub(r":[0-9]*$", "", authority).lower()
    assert host in {a.lower() for a in allowlist}, got


# ---------------------------------------------------------------- Email validate_destination

DOMAINS = st.sampled_from(["example.com", "corp.test", "Example.COM"])
LOCALS = st.text(string.ascii_letters + string.digits + "._+-", min_size=1, max_size=12).filter(
    lambda s: not s.startswith(".") and not s.endswith(".") and ".." not in s
)
DOMAIN_OF_ADDRESS = st.sampled_from([
    "example.com", "EXAMPLE.COM", "corp.test", "sub.example.com", "example.com.evil.io", "evilexample.com",
    "example.co", "example.com.", "xn--exmple-cua.com", "exämple.com",
])


@PROFILE
@given(st.sampled_from(["example.com", "Corp.Test"]), LOCALS, DOMAIN_OF_ADDRESS)
def test_email_accepts_only_the_configured_domain(configured, local, domain):
    addr = f"{local}@{domain}"
    with override_settings(WORLD_ALERT_EMAIL_DOMAIN=configured):
        try:
            EMAIL.validate_destination(addr)
            accepted = True
        except ValidationError:
            accepted = False
    if accepted:
        assert addr.rpartition("@")[2].lower() == configured.lower()
    if domain.lower() == configured.lower():
        assert accepted, f"{addr!r} is in the configured domain but was rejected"


@PROFILE
@given(
    LOCALS, st.sampled_from(["\n", "\r", ",", "\r\n", ",x@example.com"]), LOCALS,
    st.sampled_from(["local", "domain", "after"]),
)
def test_email_never_accepts_separators_inside_the_address(a, sep, b, where):
    """Header-injection / multi-recipient guard. Placed *inside* the value (not at its edges, which `strip()` removes)."""
    addr = {"local": f"{a}{sep}{b}@example.com", "domain": f"{a}@example{sep}{b}.com",
            "after": f"{a}@example.com{sep}{b}"}[where]
    with override_settings(WORLD_ALERT_EMAIL_DOMAIN="example.com"):
        with pytest.raises(ValidationError):
            EMAIL.validate_destination(addr)


@PROFILE
@given(LOCALS, st.text(" \t\n\r", max_size=4), st.text(" \t\n\r", max_size=4))
def test_email_returned_value_never_contains_separators(local, lead, trail):
    """Edge whitespace is normalised away by strip(); what comes back (and is stored) is always clean."""
    with override_settings(WORLD_ALERT_EMAIL_DOMAIN="example.com"):
        out = EMAIL.validate_destination(f"{lead}{local}@example.com{trail}")
    assert not any(c in out for c in "\n\r,") and out == f"{local}@example.com"


# ---------------------------------------------------------------- Masks

UPPER = string.ascii_uppercase + string.digits  # secrets never collide with the lower-case host/literal text


def windows(secret: str, n: int = 5):
    return {secret[i:i + n] for i in range(len(secret) - n + 1)}


@PROFILE
@given(
    st.sampled_from(["https", "http"]),
    st.one_of(st.none(), st.text(UPPER, min_size=5, max_size=10)),
    st.sampled_from(["hooks.slack.com", "127.0.0.1", "localhost"]),
    st.lists(st.text(UPPER, min_size=6, max_size=12), min_size=1, max_size=4),
    st.one_of(st.none(), st.text(UPPER, min_size=6, max_size=12)),
)
def test_slack_mask_hides_path_userinfo_and_query(scheme, userinfo, host, segs, query):
    url = f"{scheme}://{userinfo + '@' if userinfo else ''}{host}/" + "/".join(segs) + (f"?{query}" if query else "")
    masked = SLACK.mask(url)
    assert masked.startswith(host)
    path = "/".join(segs)
    # Only the last 4 characters of the URL may show: any 5-char run of the path/query/userinfo is a leak.
    for secret in [path, query or "", userinfo or ""]:
        assert not (windows(secret) & windows(masked)), (url, masked)
    assert userinfo is None or userinfo not in masked
    assert "?" not in masked and "@" not in masked


@PROFILE
@given(st.text(max_size=40))
def test_slack_mask_never_crashes_and_never_echoes_more_than_host_and_tail(value):
    masked = SLACK.mask(value)
    assert len(masked) <= len(value) + 5 or masked == "[url]"


@PROFILE
@given(st.text(string.ascii_letters + string.digits + "._+-", min_size=2, max_size=20), DOMAIN_OF_ADDRESS)
def test_email_mask_hides_the_local_part(local, domain):
    masked = EMAIL.mask(f"{local}@{domain}")
    head = masked.rpartition("@")[0]
    assert local not in head and head == local[0] + "***"
    assert masked.endswith("@" + domain)


@st.composite
def secrets_and_text(draw):
    kind = draw(st.sampled_from(["url", "email"]))
    if kind == "url":
        secret = "https://hooks.slack.com/services/" + "/".join(  # scrub: allow
            draw(st.lists(st.text(UPPER, min_size=4, max_size=10), min_size=1, max_size=3)))
    else:
        secret = draw(st.text(string.ascii_lowercase + string.digits, min_size=3, max_size=10)) + "@example.com"  # scrub: allow
    shown = draw(st.sampled_from([
        lambda s: s, lambda s: s.upper(), lambda s: s.lower(), lambda s: s.swapcase(),
        lambda s: quote(s, safe=""), lambda s: quote_plus(s), lambda s: quote(s, safe="").lower(),
    ]))(secret)
    pre, post = draw(st.text(max_size=30)), draw(st.text(max_size=30))
    return secret, f"{pre}{shown}{post}"


@PROFILE
@given(secrets_and_text())
def test_mask_in_text_removes_the_secret_in_every_form(case):
    secret, text = case
    out = mask_in_text(text, secret)
    for form in {secret, quote(secret, safe=""), quote_plus(secret)}:
        assert form.lower() not in out.lower(), (text, out)


@PROFILE
@given(
    st.lists(
        st.tuples(
            st.sampled_from(["https", "http"]),
            st.one_of(st.none(), st.text(UPPER, min_size=6, max_size=10)),
            st.sampled_from(["hooks.slack.com", "example.org", "10.0.0.1:8080"]),
            st.lists(st.text(UPPER, min_size=6, max_size=12), min_size=1, max_size=3),
            st.one_of(st.none(), st.text(UPPER, min_size=6, max_size=12)),
        ),
        min_size=1, max_size=3,
    ),
    st.lists(st.sampled_from(["failed: ", "error ", " -> ", " and ", "("]), min_size=1, max_size=3),
)
def test_mask_urls_drops_every_path_segment_query_and_userinfo(urls, glue):
    built, secrets = [], []
    for scheme, userinfo, host, segs, query in urls:
        built.append(f"{scheme}://{userinfo + '@' if userinfo else ''}{host}/" + "/".join(segs)
                     + (f"?{query}" if query else ""))
        secrets += segs + ([query] if query else []) + ([userinfo] if userinfo else [])
    text = "".join(g + u for g, u in zip(glue * 3, built, strict=False))
    out = mask_urls(text)
    for secret in secrets:
        assert secret not in out, (text, out)


# ---------------------------------------------------------------- Severity mappings

S = Severity
FLOATS = st.floats(allow_nan=False, allow_infinity=True, width=64)


@PROFILE
@given(FLOATS, FLOATS)
def test_usgs_severity_is_monotone_and_in_range(a, b):
    lo, hi = sorted((a, b))
    assert 1 <= severity_for_magnitude(lo) <= severity_for_magnitude(hi) <= 4


@PROFILE
@given(FLOATS, FLOATS)
def test_market_severity_is_monotone_in_absolute_move(a, b):
    lo, hi = sorted((abs(a), abs(b)))
    sev = FixtureMarketsSource.severity_for
    assert 1 <= sev(lo) <= sev(hi) <= 4
    assert sev(a) == sev(-a)  # direction does not matter


@pytest.mark.parametrize("mag,expected", [
    (5.0, S.MODERATE), (6.0, S.SEVERE), (7.0, S.EXTREME),
    (math.nextafter(5.0, 0), S.MINOR), (math.nextafter(6.0, 0), S.MODERATE), (math.nextafter(7.0, 0), S.SEVERE),
])
def test_usgs_band_boundaries_land_on_the_higher_band(mag, expected):
    assert severity_for_magnitude(mag) == expected


@pytest.mark.parametrize("move,expected", [
    (2, S.MODERATE), (5, S.SEVERE), (10, S.EXTREME), (2.0, S.MODERATE), (5.0, S.SEVERE), (10.0, S.EXTREME),
    (-2, S.MODERATE), (-5.0, S.SEVERE), (-10, S.EXTREME), ("-5", S.SEVERE),
    (math.nextafter(2.0, 0), S.MINOR), (math.nextafter(5.0, 0), S.MODERATE), (math.nextafter(10.0, 0), S.SEVERE),
])
def test_market_band_boundaries_land_on_the_higher_band(move, expected):
    assert FixtureMarketsSource.severity_for(move) == expected


def test_non_finite_values_never_crash_and_never_over_alert():
    """Behaviour, as implemented and intended: NaN compares false against every threshold, so it is MINOR (no alert).
    +inf is the largest possible move/magnitude, so it is EXTREME. -inf: USGS treats it as a tiny magnitude (MINOR);
    markets use |move|, so -inf is EXTREME like +inf. None (no magnitude) is MINOR."""
    nan, inf = float("nan"), float("inf")
    assert severity_for_magnitude(nan) == S.MINOR
    assert severity_for_magnitude(-inf) == S.MINOR
    assert severity_for_magnitude(inf) == S.EXTREME
    assert severity_for_magnitude(None) == S.MINOR
    sev = FixtureMarketsSource.severity_for
    assert sev(nan) == S.MINOR and sev("nan") == S.MINOR
    assert sev(inf) == S.EXTREME and sev(-inf) == S.EXTREME
    assert sev(None) == S.MINOR and sev("not a number") == S.MINOR
