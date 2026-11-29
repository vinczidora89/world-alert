"""Gap tests a-k from C-028 (post-G3 analysis)."""
import os
import secrets
import smtplib
import subprocess
import sys
import time
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.mail.backends.base import BaseEmailBackend
from django.core.management import CommandError, call_command
from django.urls import reverse

from alerts.channels.base import DeliveryError, Message
from alerts.channels.email import EmailChannel
from alerts.channels.slack import SlackChannel
from alerts.dispatch import dispatch
from alerts.forms import AlertForm
from alerts.models import Alert, Event, Notification, SourceSetting

User = get_user_model()
BASE_DIR = Path(__file__).resolve().parent.parent
import tempfile  # noqa: E402

DB_DIR = Path(tempfile.mkdtemp(prefix="world-alert-test-"))
pytestmark = pytest.mark.django_db
MSG = Message("s", "b")


def make_event(title="Quake", ext="e1"):
    return Event.objects.create(
        source="s", external_id=ext, category="disasters", title=title,
        occurred_at=datetime(2026, 1, 1, tzinfo=UTC), severity=3,
    )


def make_notification(channel="email", destination="ana.kovacs@example.com", title="Quake"):
    u = User.objects.get_or_create(username="ana", defaults={"email": "ana@example.com"})[0]
    a = Alert.objects.create(user=u, category="disasters", channel=channel, destination=destination)
    return Notification.objects.create(alert=a, event=make_event(title))


# ---- (a) admin action needs change permission
def _view_only_client(client):
    u = User.objects.create_user("viewer", password="pw12345!", is_staff=True)  # scrub: allow
    u.user_permissions.add(Permission.objects.get(codename="view_sourcesetting"))
    client.force_login(u)
    return client


def test_a_view_only_user_is_not_offered_ingest_now(client):
    SourceSetting.objects.get_or_create(key="usgs")
    r = _view_only_client(client).get(reverse("admin:alerts_sourcesetting_changelist"))
    assert r.status_code == 200
    assert "ingest_now" not in r.content.decode()


def test_a_view_only_user_forced_post_ingests_nothing(client):
    s, _ = SourceSetting.objects.get_or_create(key="usgs")
    r = _view_only_client(client).post(
        reverse("admin:alerts_sourcesetting_changelist"),
        {"action": "ingest_now", "_selected_action": [s.pk]},
        follow=True,
    )
    assert not Event.objects.exists() and not Notification.objects.exists()
    s.refresh_from_db()
    assert s.last_run_at is None
    assert r.status_code == 200


def test_a_change_permission_user_is_offered_ingest_now(client):
    SourceSetting.objects.get_or_create(key="usgs")
    u = User.objects.create_user("editor", password="pw12345!", is_staff=True)  # scrub: allow
    u.user_permissions.add(*Permission.objects.filter(codename__in=["view_sourcesetting", "change_sourcesetting"]))
    client.force_login(u)
    assert "ingest_now" in client.get(reverse("admin:alerts_sourcesetting_changelist")).content.decode()


# ---- (b) email send failure never leaks the address
class RefusingBackend(BaseEmailBackend):
    """Raises an error that echoes the recipient, in the shape smtplib produces."""

    shout = False

    def send_messages(self, email_messages):
        dest = email_messages[0].to[0]
        dest = dest.upper() if self.shout else dest
        raise smtplib.SMTPRecipientsRefused({dest: (550, b"no such user")})


class RefusingLocalPartBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        local = email_messages[0].to[0].split("@")[0]
        raise smtplib.SMTPException(f"user {local} is unknown here; %s" % local.replace(".", "%2E"))


def _assert_no_address(error, dest="ana.kovacs@example.com"):
    low = error.lower()
    assert dest.lower() not in low and "ana.kovacs" not in low


def test_b_email_send_failure_does_not_leak_address(settings):
    settings.EMAIL_BACKEND = "tests.test_gaps.RefusingBackend"
    n = make_notification()
    dispatch()
    err = n.delivery_attempts.get().error
    assert err and "SMTPRecipientsRefused" in err
    _assert_no_address(err)


def test_b_email_failure_other_case_does_not_leak(settings, monkeypatch):
    settings.EMAIL_BACKEND = "tests.test_gaps.RefusingBackend"
    monkeypatch.setattr(RefusingBackend, "shout", True)
    n = make_notification()
    dispatch()
    _assert_no_address(n.delivery_attempts.get().error)


def test_b_email_failure_local_part_only_does_not_leak(settings):
    settings.EMAIL_BACKEND = "tests.test_gaps.RefusingLocalPartBackend"
    n = make_notification()
    dispatch()
    _assert_no_address(n.delivery_attempts.get().error)


# ---- (c) open redirect on login
def test_c_login_next_offsite_is_not_followed(client):
    User.objects.create_user("ana", password="pw12345!")  # scrub: allow
    r = client.post("/accounts/login/?next=https://evil.example/", {"username": "ana", "password": "pw12345!"})  # scrub: allow
    assert r.status_code == 302
    assert "evil.example" not in r["Location"] and r["Location"].startswith("/")


def test_c_login_next_local_is_followed(client):
    User.objects.create_user("ana", password="pw12345!")  # scrub: allow
    r = client.post("/accounts/login/?next=/alerts/", {"username": "ana", "password": "pw12345!"})  # scrub: allow
    assert r["Location"] == "/alerts/"


# ---- (d) admin escapes HTML in titles
XSS = "<script>alert(1)</script>"


def test_d_admin_escapes_event_title(admin_client):
    n = make_notification(title=XSS)
    for url in (
        reverse("admin:alerts_event_changelist"),
        reverse("admin:alerts_event_change", args=[n.event.pk]),
        reverse("admin:alerts_notification_changelist"),
        reverse("admin:alerts_notification_change", args=[n.pk]),
    ):
        html = admin_client.get(url).content.decode()
        assert XSS not in html, url
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html, url


# ---- (e), (f) startup and deploy settings, in subprocesses (settings load at import)
def run_django(args, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("DJANGO_", "WORLD_ALERT_", "EMAIL_"))}
    clean["WORLD_ALERT_DB"] = str(DB_DIR / "sub.sqlite3")
    clean.update(env)
    return subprocess.run(
        [sys.executable, *args], cwd=BASE_DIR, env=clean, capture_output=True, text=True, timeout=120, check=False
    )


def test_e_debug_off_without_secret_key_fails_at_startup():
    r = run_django(["-c", "import django; django.setup()"], DJANGO_SETTINGS_MODULE="worldalert.settings", DJANGO_DEBUG="False")
    assert r.returncode != 0 and "ImproperlyConfigured" in r.stderr and "DJANGO_SECRET_KEY" in r.stderr


def test_e_debug_off_with_secret_key_starts():
    r = run_django(
        ["-c", "import django; django.setup()"], DJANGO_SETTINGS_MODULE="worldalert.settings",
        DJANGO_DEBUG="False", DJANGO_SECRET_KEY=secrets.token_urlsafe(64),
    )
    assert r.returncode == 0, r.stderr


def _setting(name, **env):
    r = run_django(
        ["-c", f"import django; django.setup(); from django.conf import settings; print(settings.{name})"],
        DJANGO_SETTINGS_MODULE="worldalert.settings", **env,
    )
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


PROD = {"DJANGO_DEBUG": "False"}


def prod(**extra):
    return {**PROD, "DJANGO_SECRET_KEY": secrets.token_urlsafe(64), **extra}


@pytest.mark.parametrize("name", ["SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "SECURE_SSL_REDIRECT"])
def test_f_secure_defaults_when_debug_off(name):
    assert _setting(name, **prod()) == "True"


@pytest.mark.parametrize("name", ["SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", "SECURE_SSL_REDIRECT"])
def test_f_dev_mode_keeps_http_usable(name):
    assert _setting(name, DJANGO_DEBUG="True") == "False"


def test_f_ssl_redirect_and_hsts_are_env_driven():
    assert _setting("SECURE_SSL_REDIRECT", **prod(DJANGO_SECURE_SSL_REDIRECT="False")) == "False"
    assert _setting("SECURE_HSTS_SECONDS", **prod()) == "0"
    assert _setting("SECURE_HSTS_SECONDS", **prod(DJANGO_SECURE_HSTS_SECONDS="3600")) == "3600"


def test_f_check_deploy_only_leaves_hsts():
    r = run_django(["manage.py", "check", "--deploy"], **prod())
    assert r.returncode == 0, r.stderr
    out = r.stdout + r.stderr
    assert "security.W004" in out
    for warning in ("W008", "W012", "W016", "W009", "W018", "W020"):
        assert f"security.{warning}" not in out, out


# ---- (g) Slack timeout
def test_g_slack_timeout_is_delivery_error(make_webhook, settings):
    settings.WORLD_ALERT_HTTP_TIMEOUT = 0.2
    hook = make_webhook()
    hook.delay = 1.0
    start = time.monotonic()
    with pytest.raises(DeliveryError) as e:
        SlackChannel().send(hook.url, MSG)
    assert time.monotonic() - start < 0.9
    assert "timed out" in str(e.value)


def test_g_slack_timeout_through_dispatch_is_retry(make_webhook, settings):
    settings.WORLD_ALERT_HTTP_TIMEOUT = 0.2
    hook = make_webhook()
    hook.delay = 1.0
    n = make_notification("slack", hook.url)
    report = dispatch()
    n.refresh_from_db()
    assert report.retry == 1 and report.sent == 0
    assert n.status == Notification.Status.PENDING and n.attempts == 1
    att = n.delivery_attempts.get()
    assert att.ok is False and "XXXXabcd" not in att.error and "T000/B000" not in att.error


# ---- (h) Slack host boundaries
SLACK = SlackChannel()
GOOD_PATH = "/services/T000/B000/XXXXabcd"


@pytest.mark.parametrize(
    "url",
    [
        "https://hooks.slack.com./x",
        "https://hooks.slаck.com/x",  # Cyrillic a
        "https://xn--hooks.slck-9ve.com/x",
        "https://xn--hooks.slack-bpf.com/x",
        "https://hooks.slack.com\\@evil.example/",
        "https://hooks.slack.com:8443/x",
        "https://hooks.slack.com.evil.example/x",
        "https://evil.example/hooks.slack.com",
        "https://hooks.slack.com@evil.example/x",
    ],
)
def test_h_rejected_hosts(url):
    with pytest.raises(ValidationError):
        SLACK.validate_destination(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://HOOKS.SLACK.COM" + GOOD_PATH,
        "https://hooks.slack.com:443" + GOOD_PATH,
    ],
)
def test_h_accepted_hosts(url):
    assert SLACK.validate_destination(url) == url


def test_h_punycode_form_of_lookalike_is_really_the_idn():
    assert "hooks.slаck.com".encode("idna").decode() != "hooks.slack.com"


# ---- (i) ingest --loop
def test_i_loop_runs_then_stops_cleanly_on_interrupt(monkeypatch):
    calls = []

    def fake_sleep(n):
        calls.append(n)
        raise KeyboardInterrupt

    monkeypatch.setattr(time, "sleep", fake_sleep)
    out = StringIO()
    call_command("ingest", "--loop", "1", stdout=out)
    text = out.getvalue()
    assert calls == [1]
    assert text.count("events created=") == 1 and text.rstrip().endswith("stopped")


def test_i_once_and_loop_together_is_usage_error():
    with pytest.raises(CommandError, match="not allowed with argument"):
        call_command("ingest", "--once", "--loop", "1")


# ---- (j) alert whose channel plugin was removed
def test_j_unregistered_channel_never_shows_destination(admin_client, channel_registry, client):
    class Pager:
        key, label = "pager", "Pager"

        def validate_destination(self, v):
            return v

        def mask(self, v):
            return "p***"

        def send(self, d, m):
            pass

    channel_registry.register_channel(Pager())
    secret = "SECRET-PAGER-ID-9917"  # scrub: allow
    n = make_notification("pager", secret)
    channel_registry._CHANNELS.pop("pager")

    pages = [
        reverse("admin:alerts_alert_changelist"),
        reverse("admin:alerts_alert_change", args=[n.alert.pk]),
        reverse("admin:alerts_notification_changelist"),
        reverse("admin:alerts_notification_change", args=[n.pk]),
    ]
    for url in pages:
        html = admin_client.get(url).content.decode()
        assert secret not in html and "[masked]" in html, url

    client.force_login(n.alert.user)
    html = client.get("/alerts/").content.decode()
    assert secret not in html and "[hidden]" in html

    dispatch()
    n.refresh_from_db()
    err = n.delivery_attempts.get().error
    assert "unknown channel" in err and secret not in err


# ---- (k) header injection in email destinations
BAD_EMAILS = [
    "ana@example.com\nBcc: x@example.com",
    "ana@example.com\r\nBcc: x@example.com",
    "ana@example.com,second@example.com",
    "ana@example.com;second@example.com",
    "ana@example.com second@example.com",
    "ana\n@example.com",
]


@pytest.mark.parametrize("value", BAD_EMAILS)
def test_k_validate_destination_rejects(value):
    with pytest.raises(ValidationError):
        EmailChannel().validate_destination(value)


@pytest.mark.parametrize("value", BAD_EMAILS)
def test_k_form_rejects(value):
    form = AlertForm({"category": "news", "channel": "email", "destination": value})
    assert not form.is_valid() and "destination" in form.errors
