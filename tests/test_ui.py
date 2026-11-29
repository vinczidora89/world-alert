import pytest
from django.contrib.auth import get_user_model

from alerts.channels.registry import register_channel
from alerts.models import Alert

pytestmark = pytest.mark.django_db
User = get_user_model()
HOOK = "https://hooks.slack.com/services/T000/B000/XXXXabcd"


@pytest.fixture
def ana():
    return User.objects.create_user("ana", password="pw12345!")  # scrub: allow


@pytest.fixture
def ben():
    return User.objects.create_user("ben", password="pw12345!")  # scrub: allow


@pytest.fixture
def client_a(client, ana):
    client.force_login(ana)
    return client


def test_anonymous_redirected_to_login(client):
    r = client.get("/alerts/")
    assert r.status_code == 302 and r["Location"].startswith("/accounts/login/")


def test_anonymous_toggle_redirected(client, ana):
    a = Alert.objects.create(user=ana, category="news", channel="email", destination="a@example.com")
    r = client.post(f"/alerts/{a.pk}/toggle/")
    assert r.status_code == 302 and "/accounts/login/" in r["Location"]
    a.refresh_from_db()
    assert a.active


def test_login_then_list(client, ana):
    Alert.objects.create(user=ana, category="news", channel="email", destination="ana@example.com")
    r = client.post("/accounts/login/", {"username": "ana", "password": "pw12345!"})  # scrub: allow
    assert r.status_code == 302 and r["Location"] == "/alerts/"
    assert "a***@example.com" in client.get("/alerts/").content.decode()


def test_logout_is_post(client_a):
    assert client_a.get("/accounts/logout/").status_code == 405
    assert client_a.post("/accounts/logout/").status_code == 302
    assert client_a.get("/alerts/").status_code == 302


def test_list_shows_only_own_and_masks(client_a, ana, ben):
    Alert.objects.create(user=ana, category="news", channel="slack", destination=HOOK)
    Alert.objects.create(user=ben, category="markets", channel="email", destination="ben@example.com")
    html = client_a.get("/alerts/").content.decode()
    assert "XXXXabcd" not in html and "T000/B000" not in html
    assert "hooks.slack.com" in html  # masked form keeps the host
    assert "ben@" not in html and "b***@" not in html


def test_create_valid_email(client_a, ana, settings):
    settings.WORLD_ALERT_EMAIL_DOMAIN = "example.com"
    r = client_a.post("/alerts/", {"category": "disasters", "channel": "email", "destination": "ana@example.com"})
    assert r.status_code == 302 and r["Location"] == "/alerts/"
    a = Alert.objects.get()
    assert (a.user, a.category, a.channel, a.destination, a.active) == (ana, "disasters", "email", "ana@example.com", True)


def test_duplicate_alert_rejected(client_a, ana, settings):
    """R-018: the same category + channel + destination twice would deliver every event twice."""
    settings.WORLD_ALERT_EMAIL_DOMAIN = "example.com"
    data = {"category": "disasters", "channel": "email", "destination": "ana@example.com"}
    assert client_a.post("/alerts/", data).status_code == 302
    r = client_a.post("/alerts/", data)
    assert r.status_code == 200 and b"You already have this alert." in r.content
    assert Alert.objects.count() == 1
    # Another category is a different alert.
    assert client_a.post("/alerts/", {**data, "category": "news"}).status_code == 302


def test_create_invalid_slack_rejected(client_a):
    r = client_a.post("/alerts/", {"category": "news", "channel": "slack", "destination": "http://169.254.169.254/"})
    assert r.status_code == 200
    assert r.context["form"].errors["destination"]
    assert Alert.objects.count() == 0


def test_create_wrong_domain_rejected(client_a, settings):
    settings.WORLD_ALERT_EMAIL_DOMAIN = "example.com"
    r = client_a.post("/alerts/", {"category": "news", "channel": "email", "destination": "x@evil.example"})
    assert r.status_code == 200 and Alert.objects.count() == 0


def test_create_unknown_channel_rejected(client_a):
    r = client_a.post("/alerts/", {"category": "news", "channel": "pager", "destination": "x"})
    assert r.status_code == 200 and Alert.objects.count() == 0


def test_owner_cannot_be_forged(client_a, ana, ben, settings):
    settings.WORLD_ALERT_EMAIL_DOMAIN = "example.com"
    client_a.post(
        "/alerts/",
        {"category": "news", "channel": "email", "destination": "ana@example.com", "user": ben.pk},
    )
    assert Alert.objects.get().user == ana


def test_registered_channel_appears_in_form(client_a, channel_registry):
    class Pager:
        key, label = "pager", "Pager"

        def validate_destination(self, value):
            return value.strip()

        def mask(self, value):
            return "[pager]"

        def send(self, destination, message):
            pass

    assert "Pager" not in client_a.get("/alerts/").content.decode()
    register_channel(Pager())
    html = client_a.get("/alerts/").content.decode()
    assert 'value="pager"' in html and "Pager" in html
    client_a.post("/alerts/", {"category": "news", "channel": "pager", "destination": "p-1"})
    a = Alert.objects.get()
    assert a.channel == "pager"
    assert "[pager]" in client_a.get("/alerts/").content.decode()


def test_toggle_off_and_on_stays_listed(client_a, ana):
    a = Alert.objects.create(user=ana, category="news", channel="email", destination="ana@example.com")
    assert client_a.post(f"/alerts/{a.pk}/toggle/").status_code == 302
    a.refresh_from_db()
    assert not a.active
    assert "Turn on" in client_a.get("/alerts/").content.decode()
    client_a.post(f"/alerts/{a.pk}/toggle/")
    a.refresh_from_db()
    assert a.active


def test_toggle_other_users_alert_404(client_a, ben):
    b = Alert.objects.create(user=ben, category="news", channel="email", destination="ben@example.com")
    assert client_a.post(f"/alerts/{b.pk}/toggle/").status_code == 404
    b.refresh_from_db()
    assert b.active


def test_get_does_not_toggle(client_a, ana):
    a = Alert.objects.create(user=ana, category="news", channel="email", destination="ana@example.com")
    assert client_a.get(f"/alerts/{a.pk}/toggle/").status_code == 405
    a.refresh_from_db()
    assert a.active


def test_csrf_enforced_on_toggle(ana):
    from django.test import Client

    c = Client(enforce_csrf_checks=True)
    c.force_login(ana)
    a = Alert.objects.create(user=ana, category="news", channel="email", destination="ana@example.com")
    assert c.post(f"/alerts/{a.pk}/toggle/").status_code == 403
    a.refresh_from_db()
    assert a.active
