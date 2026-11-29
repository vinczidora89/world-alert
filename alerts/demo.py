"""Offline end-to-end demo (design.md §11). Assumes a freshly migrated DB; never flushes."""
from __future__ import annotations

import sys
from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings

from .channels.registry import get_channel
from .dispatch import dispatch
from .mock_webhook import MockWebhook
from .models import Alert, Category, Event, Notification
from .pipeline import ingest
from .sources.fixture import FIXTURE_DIR
from .sources.usgs import UsgsSource

REVISED_USGS = FIXTURE_DIR / "usgs-revised.geojson"
REVISED_EVENT_ID = "us6000ue4w"


@dataclass
class DemoResult:
    step4_ingest: object
    step4_dispatch: object
    step5_ingest: object
    step5_dispatch: object
    step6_ingest: object
    step6_dispatch: object
    slack_payloads: list


def _out(stdout, text=""):
    (stdout or sys.stdout).write(text + "\n")


def run_demo(stdout=None) -> DemoResult:
    allowed = [*settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS, "127.0.0.1"]
    hook = MockWebhook()
    try:
        # Loopback is allowlisted for this run only, never globally (C-015, C-022).
        with override_settings(WORLD_ALERT_SLACK_ALLOWED_HOSTS=allowed):
            return _run(hook, stdout)
    finally:
        hook.close()


def _run(hook, stdout) -> DemoResult:
    _out(stdout, "== 1. mock Slack webhook listening (local only, no network)")
    _out(stdout, "== 2. seed users and alerts")
    call_command("seed", stdout=stdout or sys.stdout)
    ana = get_user_model().objects.get(username="ana")
    for category in Category.values:
        # Same validation as the user form (design §8), so the demo exercises the real destination rules.
        for key, dest in (("email", ana.email), ("slack", hook.url)):
            Alert.objects.create(
                user=ana, category=category, channel=key, destination=get_channel(key).validate_destination(dest)
            )
    _out(stdout, f"alerts created: {Alert.objects.count()} (email + slack per category)")

    _out(stdout, "== 3. ingest + dispatch fixtures")
    i4 = ingest()
    d4 = dispatch()
    _out(stdout, f"events created={i4.created} notifications={i4.notifications} sent={d4.sent} failed={d4.failed}")
    important = Event.objects.filter(notifications__isnull=False).distinct().order_by("category", "-severity")
    for e in important:
        _out(stdout, f"  important: [{e.category}] severity {e.severity} {e.title}")
    _out(stdout, f"slack payloads received at mock: {len(hook.received)}")
    for p in hook.received:
        _out(stdout, f"  slack: {p}")

    _out(stdout, "== 4. ingest again (idempotency)")
    i5 = ingest()
    d5 = dispatch()
    _out(stdout, f"events created={i5.created} new notifications={i5.notifications} sent={d5.sent}")

    _out(stdout, f"== 5. revised USGS feed upgrades {REVISED_EVENT_ID}")
    before = Event.objects.get(external_id=REVISED_EVENT_ID).severity
    i6 = ingest([UsgsSource(path=REVISED_USGS)])
    d6 = dispatch()
    after = Event.objects.get(external_id=REVISED_EVENT_ID)
    _out(stdout, f"severity {before} -> {after.severity}; new notifications={i6.notifications} sent={d6.sent}")
    for n in Notification.objects.filter(event=after).select_related("alert"):
        _out(stdout, f"  {n.alert.channel}: {n.status}")
    _out(stdout, f"slack payloads received at mock (total): {len(hook.received)}")
    return DemoResult(i4, d4, i5, d5, i6, d6, list(hook.received))
