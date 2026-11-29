"""Behaviour tests added for the surviving mutants of the 8.5 mutmut run (documents/planning/evidence/mutmut-survivors-*)."""
import json
import socket
import urllib.request
from datetime import UTC, datetime, timedelta

import pytest
from django.contrib.auth import get_user_model

from alerts.channels.base import DeliveryError, Message
from alerts.channels.email import EmailChannel
from alerts.channels.registry import register_channel
from alerts.channels.slack import SlackChannel, _opener_for
from alerts.dispatch import dispatch
from alerts.forms import AlertForm
from alerts.masking import mask_in_text, mask_urls
from alerts.models import Alert, Event, Notification
from alerts.pipeline import ingest
from alerts.sources.base import BadItem, NormalisedEvent
from alerts.sources.fixture import FixtureDisastersSource, FixtureMarketsSource, FixtureNewsSource, parse_iso
from alerts.sources.usgs import UsgsSource

User = get_user_model()
S = Notification.Status


# ---- code fix 1: Slack opener built at send time
def _proxy_handlers(opener):
    return [h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)]


def test_opener_for_real_host_honours_env_proxy(monkeypatch):
    monkeypatch.setenv("https_proxy", "http://proxy.test:3128")
    monkeypatch.setenv("http_proxy", "http://proxy.test:3128")
    handlers = _proxy_handlers(_opener_for("https://hooks.slack.com/services/T000/B000/XXXXabcd"))
    assert len(handlers) == 1
    assert handlers[0].proxies["https"] == "http://proxy.test:3128"


@pytest.mark.parametrize("url", ["http://127.0.0.1:8765/", "http://LOCALHOST:8765/hook"])
def test_opener_for_loopback_ignores_env_proxy(monkeypatch, url):
    monkeypatch.setenv("https_proxy", "http://proxy.test:3128")
    monkeypatch.setenv("http_proxy", "http://proxy.test:3128")
    # ProxyHandler({}) has no *_open methods, so OpenerDirector does not list it; what matters is that the
    # default (env-reading) ProxyHandler is replaced, i.e. no handler carries a proxy.
    assert [h.proxies for h in _proxy_handlers(_opener_for(url)) if h.proxies] == []


def test_slack_loopback_send_bypasses_dead_proxy_but_real_host_does_not(mock_webhook, monkeypatch):
    """Meaningful now: the proxy env is read at send time, so a loopback send only works because of the bypass."""
    for name in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    SlackChannel().send(mock_webhook.url, Message("s", "b"))
    assert len(mock_webhook.received) == 1
    # the same dead proxy does intercept a non-loopback host: the request fails at the proxy, not the host
    with pytest.raises(DeliveryError):
        SlackChannel().send("https://hooks.slack.com/services/T000/B000/XXXXabcd", Message("s", "b"))


# ---- code fix 2: empty secret
@pytest.mark.parametrize("secret", ["", " ", "\t"])
def test_mask_in_text_empty_secret_is_noop(secret):
    text = "abc https://x.example/p"
    assert mask_in_text(text, secret) == mask_urls(text) == "abc https://x.example/…"


# ---- code fix 3: email mask on malformed values
@pytest.mark.parametrize("value", ["@example.com", "noat", ""])
def test_email_mask_malformed(value):
    assert EmailChannel().mask(value) == "[email]"


def test_email_mask_normal():
    assert EmailChannel().mask("ana@example.com") == "a***@example.com"


# ---- dispatch helpers
_n = {"i": 0}


def _user():
    _n["i"] += 1
    return User.objects.create_user(f"u{_n['i']}", f"u{_n['i']}@example.com", "pw")


def _notif(channel="ctl", dest="ok", active=True, attempts=0, status=S.PENDING):
    _n["i"] += 1
    ev = Event.objects.create(
        source="s", external_id=f"e{_n['i']}", category="disasters", title=f"T{_n['i']}",
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC), severity=3,
    )
    a = Alert.objects.create(user=_user(), category="disasters", channel=channel, destination=dest, active=active)
    return Notification.objects.create(alert=a, event=ev, attempts=attempts, status=status)


@pytest.fixture
def ctl(channel_registry):
    """Channel whose send fails when the destination starts with 'bad'."""
    sent = []

    class Ctl:
        key, label = "ctl", "Ctl"

        def validate_destination(self, v):
            return v

        def mask(self, v):
            return "[ctl]"

        def send(self, destination, message):
            if destination.startswith("bad"):
                raise DeliveryError("nope")
            sent.append(destination)

    register_channel(Ctl())
    return sent




@pytest.mark.django_db
def test_inactive_row_first_does_not_stop_the_run(ctl):
    skipped = _notif(dest="skipme", active=False)
    a, b = _notif(dest="a"), _notif(dest="b")
    report = dispatch()
    assert (report.skipped, report.sent) == (1, 2)
    assert sorted(ctl) == ["a", "b"]
    for n in (skipped, a, b):
        n.refresh_from_db()
    assert (skipped.status, a.status, b.status) == (S.SKIPPED, S.SENT, S.SENT)


@pytest.mark.django_db
def test_lost_claim_first_does_not_stop_the_run(ctl):
    stale = _notif(dest="stale", status=S.SENDING)  # another run already holds it
    a, b = _notif(dest="a"), _notif(dest="b")
    report = dispatch(notifications=[stale, a, b])
    assert (report.lost_claim, report.sent) == (1, 2)
    assert sorted(ctl) == ["a", "b"]


@pytest.mark.django_db
def test_report_counts_with_several_rows_of_each_outcome(ctl):
    sent = [_notif(dest="g1"), _notif(dest="g2"), _notif(dest="g3")]
    retry = [_notif(dest="bad1"), _notif(dest="bad2")]
    failed = [_notif(dest="bad3", attempts=2), _notif(dest="bad4", attempts=2)]
    skipped = [_notif(dest="s1", active=False), _notif(dest="s2", active=False)]
    lost = [_notif(dest="l1", status=S.SENDING), _notif(dest="l2", status=S.SENDING)]
    report = dispatch(max_attempts=3, notifications=[*sent, *retry, *failed, *skipped, *lost])
    assert (report.sent, report.retry, report.failed, report.skipped, report.lost_claim) == (3, 2, 2, 2, 2)
    for n in sent:
        n.refresh_from_db()
        assert (n.status, n.attempts) == (S.SENT, 1)
    for n in retry:
        n.refresh_from_db()
        assert (n.status, n.attempts) == (S.PENDING, 1)
    for n in failed:
        n.refresh_from_db()
        assert (n.status, n.attempts) == (S.FAILED, 3)


@pytest.mark.django_db
def test_explicit_max_attempts_overrides_setting(ctl, settings):
    settings.WORLD_ALERT_MAX_ATTEMPTS = 5
    n = _notif(dest="bad")
    report = dispatch(max_attempts=1)
    n.refresh_from_db()
    assert (report.failed, report.retry, n.status) == (1, 0, S.FAILED)


@pytest.mark.django_db
def test_setting_used_when_max_attempts_not_given(ctl, settings):
    settings.WORLD_ALERT_MAX_ATTEMPTS = 2
    n = _notif(dest="bad")
    assert dispatch().retry == 1
    assert dispatch().failed == 1
    n.refresh_from_db()
    assert n.status == S.FAILED


@pytest.mark.django_db
def test_masking_fallback_when_channel_mask_raises(channel_registry):
    class Broken:
        key, label = "broken", "Broken"

        def mask(self, v):
            raise RuntimeError("mask is broken")

        def send(self, destination, message):
            raise DeliveryError(f"cannot reach {destination} right now")

    register_channel(Broken())
    n = _notif("broken", "tok-SECRET-123")
    dispatch()
    n.refresh_from_db()
    err = n.delivery_attempts.get().error
    assert err == "cannot reach [masked] right now"
    assert "SECRET" not in err
    assert n.status == S.PENDING  # not stuck in `sending`


# ---- email send really fails
@pytest.mark.django_db
def test_email_send_failure_is_delivery_error_and_failed_attempt(settings):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.EMAIL_HOST, settings.EMAIL_PORT = "127.0.0.1", port
    with pytest.raises(DeliveryError, match="email send failed"):
        EmailChannel().send("ana@example.com", Message("s", "b"))
    n = _notif("email", "ana@example.com")
    dispatch()
    att = n.delivery_attempts.get()
    assert att.ok is False and att.error
    assert "ana@example.com" not in att.error


# ---- pipeline
def _item(ext, severity=1, title="T", category="disasters"):
    return NormalisedEvent(
        external_id=ext, category=category, title=title, summary="", url="",
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC), severity=severity, raw={},
    )


class Stub:
    def __init__(self, key, items):
        self.key, self.items, self.category = key, items, "disasters"

    def fetch(self):
        return list(self.items)


@pytest.mark.django_db
def test_same_external_id_from_two_sources_is_two_events_and_idempotent():
    sources = [Stub("src_a", [_item("same")]), Stub("src_b", [_item("same")])]
    assert ingest(sources).created == 2
    assert Event.objects.filter(external_id="same").count() == 2
    again = ingest(sources)
    assert (again.created, again.updated) == (0, 0)
    assert Event.objects.filter(external_id="same").count() == 2


@pytest.mark.django_db
def test_report_counters_with_several_items():
    users = [_user(), _user()]
    for u in users:
        Alert.objects.create(user=u, category="disasters", channel="email", destination="x@example.com")
    quiet = Stub("src", [_item("e1", severity=1), _item("e2", severity=1)])
    first = ingest([quiet])
    assert (first.created, first.updated, first.notifications) == (2, 0, 0)
    loud = Stub("src", [_item("e1", severity=4), _item("e2", severity=4)])
    second = ingest([loud])
    assert (second.created, second.updated, second.notifications) == (0, 2, 4)
    fresh = ingest([Stub("other", [_item("f1", severity=4), _item("f2", severity=4)])])
    assert (fresh.created, fresh.updated, fresh.notifications) == (2, 0, 4)


@pytest.mark.django_db
def test_errors_hold_masked_text():
    class Boom(Stub):
        def fetch(self):
            raise RuntimeError("boom at https://hooks.slack.com/services/T000/B000/SECRETxyz9")

    report = ingest([Boom("boom", [])])
    assert report.errors == {"boom": "boom at https://hooks.slack.com/…"}


def _usgs_file(tmp_path, features):
    p = tmp_path / "u.geojson"
    p.write_text(json.dumps({"features": features}))
    return p


def _feature(fid="ok1", mag=5.5, place="Somewhere", url="https://e.example/1"):
    return {"id": fid, "properties": {"title": f"M {mag}", "mag": mag, "place": place, "url": url, "time": 1_700_000_000_000}}


@pytest.mark.django_db
def test_bad_items_exact(tmp_path):
    p = _usgs_file(tmp_path, [_feature(), {"id": "broken", "properties": {}}])
    report = ingest([UsgsSource(p)])
    assert report.bad_items == {"usgs": 1}
    assert report.created == 1


# ---- field mapping
@pytest.mark.django_db
def test_news_and_disasters_summary_and_url_from_item():
    ingest([FixtureNewsSource(), FixtureDisastersSource()])
    for src, path in (("fixture_news", FixtureNewsSource().path), ("fixture_disasters", FixtureDisastersSource().path)):
        items = json.loads(path.read_text())
        assert items
        for it in items:
            ev = Event.objects.get(source=src, external_id=it["id"])
            assert ev.summary == it["summary"] and ev.summary
            assert ev.url == it["url"] and ev.url


@pytest.mark.django_db
def test_markets_summary_is_symbol_and_change():
    ingest([FixtureMarketsSource()])
    ev = Event.objects.get(source="fixture_markets", external_id="mkt-004")
    assert ev.summary == "TECHX -10.0%"
    assert ev.url == "https://markets.example.com/TECHX"
    for it in json.loads(FixtureMarketsSource().path.read_text()):
        e = Event.objects.get(source="fixture_markets", external_id=it["id"])
        assert e.summary == f"{it['symbol']} {it['change_pct']}%" and e.url == it["url"]


@pytest.mark.django_db
def test_usgs_null_place_and_url_become_empty_strings(tmp_path):
    ingest([UsgsSource(_usgs_file(tmp_path, [_feature(place=None, url=None)]))])
    ev = Event.objects.get(source="usgs")
    assert ev.summary == "" and ev.url == ""


@pytest.mark.django_db
def test_usgs_place_and_url_stored(tmp_path):
    ingest([UsgsSource(_usgs_file(tmp_path, [_feature()]))])
    ev = Event.objects.get(source="usgs")
    assert (ev.summary, ev.url) == ("Somewhere", "https://e.example/1")


# ---- naive timestamps
def test_parse_iso_naive_is_utc():
    dt = parse_iso("2026-01-01T12:00:00")
    assert dt == datetime(2026, 1, 1, 12, tzinfo=UTC) and dt.utcoffset() == timedelta(0)


def test_parse_iso_aware_keeps_its_offset():
    dt = parse_iso("2026-01-01T12:00:00+02:00")
    assert dt == datetime(2026, 1, 1, 10, tzinfo=UTC) and dt.utcoffset() == timedelta(hours=2)


@pytest.mark.django_db
def test_naive_fixture_timestamp_stored_as_utc(tmp_path):
    p = tmp_path / "n.json"
    p.write_text(json.dumps([{"id": "n1", "title": "t", "published_at": "2026-01-01T12:00:00", "priority": "routine"}]))
    ingest([FixtureNewsSource(p)])
    ev = Event.objects.get(external_id="n1")
    assert ev.occurred_at == datetime(2026, 1, 1, 12, tzinfo=UTC)


# ---- BadItem details
def test_fixture_bad_item_ref_and_error(tmp_path):
    p = tmp_path / "b.json"
    good = {"id": "g", "title": "t", "published_at": "2026-01-01T00:00:00Z"}
    p.write_text(json.dumps([good, {"id": "x-7", "title": "no date"}, {"title": "no id", "published_at": "x"}]))
    items = list(FixtureNewsSource(p).fetch())
    assert isinstance(items[0], NormalisedEvent)
    with_id, without_id = items[1], items[2]
    assert isinstance(with_id, BadItem) and with_id.ref == "x-7" and with_id.error.startswith("KeyError")
    assert isinstance(without_id, BadItem) and without_id.ref == "2" and without_id.error.startswith("KeyError")


def test_usgs_bad_item_ref_and_error(tmp_path):
    p = _usgs_file(tmp_path, [{"id": "x-7", "properties": {}}, _feature(), {"properties": {}}])
    items = list(UsgsSource(p).fetch())
    assert isinstance(items[1], NormalisedEvent)
    assert isinstance(items[0], BadItem) and items[0].ref == "x-7" and items[0].error.startswith("KeyError")
    assert isinstance(items[2], BadItem) and items[2].ref == "2" and items[2].error.startswith("KeyError")


# ---- USGS live URL: loopback accepted
class _Resp:
    def __init__(self, body):
        self.body = body

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


@pytest.mark.parametrize("url", ["http://localhost:8765/feed", "http://LOCALHOST:8765/feed", "http://127.0.0.1:8765/feed"])
def test_usgs_live_loopback_url_accepted(monkeypatch, settings, url):
    settings.WORLD_ALERT_USGS_LIVE = True
    settings.WORLD_ALERT_USGS_URL = url
    calls = []

    def fake(u, timeout=None):
        calls.append(u)
        return _Resp(json.dumps({"features": [_feature()]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    events = list(UsgsSource().fetch())
    assert calls == [url] and len(events) == 1 and events[0].external_id == "ok1"


# ---- form error text
@pytest.mark.django_db
@pytest.mark.parametrize(
    "channel, dest, message",
    [
        ("slack", "https://evil.example/hook", "Enter an allowed Slack webhook URL."),
        ("email", "ana@evil.test", "Only @example.com addresses are allowed."),
        ("email", "not-an-email", "Enter a valid email address."),  # C-033: survivor of the clean rerun
    ],
)
def test_form_shows_channels_actual_error_message(channel, dest, message):
    form = AlertForm(data={"category": "news", "channel": channel, "destination": dest}, owner=_user())
    assert not form.is_valid()
    assert form.errors["destination"] == [message]


# ---- second pass: survivors found by the re-run
def test_both_openers_use_no_redirect_handler():
    from alerts.channels.slack import NoRedirect

    for url in ("https://hooks.slack.com/services/T000/B000/XXXXabcd", "http://127.0.0.1:8765/"):
        kinds = [type(h) for h in _opener_for(url).handlers]
        assert NoRedirect in kinds and urllib.request.HTTPRedirectHandler not in kinds, url


def test_email_mask_uses_last_at_sign():
    assert EmailChannel().mask("a@b@example.com") == "a***@example.com"
    assert EmailChannel().mask("ab@cd@example.com") == "a***@example.com"


def test_mask_in_text_url_encoded_whole_secret_gets_the_masked_form():
    from urllib.parse import quote

    url = "https://hooks.slack.com/services/T000/B000/SECRETxyz9"
    text = f"failed for {quote(url, safe='')} today"
    assert mask_in_text(text, url, replacement="hooks.slack.com/…xyz9") == "failed for hooks.slack.com/…xyz9 today"


def test_mask_in_text_local_part_fragment_is_generic_but_whole_address_is_masked_form():
    out = mask_in_text("hello ana, ana@example.com", "ana@example.com", replacement="a***@example.com")
    assert out == "hello [masked], a***@example.com"


@pytest.mark.django_db
def test_bad_items_counted_when_source_then_raises():
    class BadThenBoom(Stub):
        def fetch(self):
            yield BadItem(ref="r1", error="KeyError: 'x'")
            raise RuntimeError("died")

    report = ingest([BadThenBoom("bb", [])])
    assert report.bad_items == {"bb": 1} and report.errors == {"bb": "died"}


@pytest.mark.django_db
def test_fixture_defaults_for_missing_summary_url_symbol(tmp_path):
    def write(name, items):
        p = tmp_path / name
        p.write_text(json.dumps(items))
        return p

    news = write("n.json", [{"id": "a", "title": "t", "published_at": "2026-01-01T00:00:00Z"}])
    dis = write("d.json", [{"id": "b", "title": "t", "at": "2026-01-01T00:00:00Z"}])
    mkt = write("m.json", [{"id": "c", "title": "t", "at": "2026-01-01T00:00:00Z", "change_pct": 3}])
    ingest([FixtureNewsSource(news), FixtureDisastersSource(dis), FixtureMarketsSource(mkt)])
    for ext in ("a", "b"):
        ev = Event.objects.get(external_id=ext)
        assert (ev.summary, ev.url) == ("", "")
    ev = Event.objects.get(external_id="c")
    assert (ev.summary, ev.url) == ("3%", "")


def test_usgs_non_dict_feature_is_bad_item_with_index_ref(tmp_path):
    p = _usgs_file(tmp_path, [_feature(), "garbage"])
    items = list(UsgsSource(p).fetch())
    assert isinstance(items[1], BadItem) and items[1].ref == "1"
