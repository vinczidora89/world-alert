from datetime import UTC, datetime

import pytest
from django.core.exceptions import ValidationError

from alerts.channels.base import DeliveryError, Message, build_message
from alerts.channels.email import EmailChannel
from alerts.channels.registry import all_channels, get_channel, register_channel
from alerts.channels.slack import SlackChannel
from alerts.models import Category, Event, Severity

SLACK = SlackChannel()
EMAIL = EmailChannel()
GOOD = "https://hooks.slack.com/services/T000/B000/XXXXabcd"


# ---- registry / message
def test_builtin_channels_registered():
    assert {c.key for c in all_channels()} >= {"email", "slack"}
    assert get_channel("email").label == "Email"


def test_duplicate_key_raises(channel_registry):
    with pytest.raises(ValueError):
        register_channel(EmailChannel())


def test_unknown_key_raises():
    with pytest.raises(KeyError):
        get_channel("pager")


def test_registry_fixture_restores(channel_registry):
    class Dummy:
        key, label = "dummy", "Dummy"

    register_channel(Dummy())
    assert "dummy" in {c.key for c in all_channels()}


def test_registry_restored_after_fixture():
    assert "dummy" not in {c.key for c in all_channels()}


@pytest.mark.django_db
def test_message_content():
    e = Event.objects.create(
        source="s", external_id="1", category=Category.DISASTERS, title="Quake\nnear X", summary="Big one",
        url="https://example.org/q", occurred_at=datetime(2026, 1, 1, 12, 30, tzinfo=UTC), severity=Severity.SEVERE,
    )
    m = build_message(e)
    assert isinstance(m, Message)
    assert "\n" not in m.subject
    assert m.subject == "[World Alert] SEVERE · disasters: Quake near X"  # design §4 format
    assert "SEVERE" in m.text and "Disasters" in m.text
    assert "Quake" in m.text and "https://example.org/q" in m.text and "Big one" in m.text
    assert m.url == "https://example.org/q"  # design §4 Message(subject, text, url), C-030


# ---- email validation
@pytest.mark.parametrize("value", ["Ana@Example.com", " ana@example.com "])
def test_email_accepts_company_domain(value):
    assert EMAIL.validate_destination(value).lower() == "ana@example.com"


@pytest.mark.parametrize(
    "value", ["ana@other.example", "ana@example.com.evil.example", "ana@sub.example.com", "nope", "", "a@b@example.com"]
)
def test_email_rejects(value):
    with pytest.raises(ValidationError):
        EMAIL.validate_destination(value)


def test_email_domain_follows_setting(settings):
    settings.WORLD_ALERT_EMAIL_DOMAIN = "corp.test"
    assert EMAIL.validate_destination("a@corp.test")
    with pytest.raises(ValidationError):
        EMAIL.validate_destination("a@example.com")


def test_email_mask():
    assert EMAIL.mask("ana@example.com") == "a***@example.com"


# ---- slack validation
def test_slack_accepts_real_webhook():
    assert SLACK.validate_destination(GOOD) == GOOD


@pytest.mark.parametrize(
    "value",
    [
        "http://169.254.169.254/latest/meta-data/",
        "https://169.254.169.254/",
        "http://hooks.slack.com/services/x",
        "https://evil.example/hook",
        "https://hooks.slack.com.evil.example/x",
        "https://hooks.slack.com@evil.example/x",
        "https://evil.example@hooks.slack.com/x",  # scrub: allow
        "http://127.0.0.1:8000/admin/",
        "http://localhost:6379/",
        "ftp://hooks.slack.com/x",
        "https://hooks.slack.com:notaport/x",
        "hooks.slack.com/services/x",
        "https://hooks.slack.com/a b",
        "",
    ],
)
def test_slack_rejects_with_default_settings(value):
    with pytest.raises(ValidationError):
        SLACK.validate_destination(value)


def test_slack_loopback_only_when_allowlisted(settings):
    url = "http://127.0.0.1:8765/hook"
    with pytest.raises(ValidationError):
        SLACK.validate_destination(url)
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com", "127.0.0.1"]
    assert SLACK.validate_destination(url) == url
    with pytest.raises(ValidationError):  # localhost is a different name; not allowlisted
        SLACK.validate_destination("http://localhost:8765/hook")


def test_slack_http_for_non_loopback_rejected_even_if_allowlisted(settings):
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com", "internal.example"]
    with pytest.raises(ValidationError):
        SLACK.validate_destination("http://internal.example/x")
    with pytest.raises(ValidationError):  # 169.254.169.254 allowlisted over https is the operator's choice, http is not
        SLACK.validate_destination("http://hooks.slack.com/x")


def test_slack_mask():
    assert SLACK.mask(GOOD) == "hooks.slack.com/…abcd"
    assert "T000" not in SLACK.mask(GOOD)


# ---- slack send
def test_slack_send_posts_json(mock_webhook):
    SLACK.send(mock_webhook.url, Message("subj", "body Quake"))
    assert len(mock_webhook.received) == 1
    assert "Quake" in mock_webhook.received[0]["text"]


def test_slack_loopback_ignores_proxy_env(mock_webhook, monkeypatch):
    """R-017: a dead http_proxy must not intercept the local mock."""
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    SLACK.send(mock_webhook.url, Message("subj", "body"))
    assert len(mock_webhook.received) == 1


def test_slack_non_2xx_is_delivery_error(mock_webhook):
    mock_webhook.status = 500
    with pytest.raises(DeliveryError, match="500"):
        SLACK.send(mock_webhook.url, Message("s", "b"))


def test_slack_redirect_not_followed(make_webhook):
    hook, target = make_webhook(), make_webhook()
    hook.redirect_to = target.url
    with pytest.raises(DeliveryError, match="302"):
        SLACK.send(hook.url, Message("s", "b"))
    assert len(hook.received) == 1
    assert target.received == [] and target.paths == []


def test_slack_connection_refused_is_delivery_error(settings):
    import socket

    with socket.socket() as s:  # grab a free port, then close it so nothing listens
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(DeliveryError):
        SLACK.send(f"http://127.0.0.1:{port}/x", Message("s", "b"))


# ---- email send
def test_email_send_to_outbox(mailoutbox):
    EMAIL.send("ana@example.com", Message("Subj", "Body"))
    assert len(mailoutbox) == 1 and mailoutbox[0].to == ["ana@example.com"] and mailoutbox[0].subject == "Subj"
