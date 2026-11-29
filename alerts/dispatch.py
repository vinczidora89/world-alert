"""Dispatch pending notifications through channels (design.md §7, R-006, D-022)."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .channels.base import build_message
from .channels.registry import get_channel
from .masking import mask_in_text
from .models import DeliveryAttempt, Notification

log = logging.getLogger(__name__)


@dataclass
class DispatchReport:
    sent: int = 0
    failed: int = 0      # reached max attempts, terminal
    retry: int = 0       # failed attempt, back to pending
    skipped: int = 0     # alert or user inactive
    lost_claim: int = 0  # another run took the row


def _attempt(n: Notification) -> str:
    """Send one notification; return '' on success or the masked error text."""
    alert = n.alert
    try:
        channel = get_channel(alert.channel)
    except KeyError:
        return f"unknown channel {alert.channel!r}"
    try:
        channel.send(alert.destination, build_message(n.event))
    except Exception as exc:  # noqa: BLE001 - any channel failure is a failed attempt
        text = str(exc) or type(exc).__name__
        try:  # masking must never fail: an error here would leave the row stuck in `sending`
            masked = channel.mask(alert.destination)
        except Exception:  # noqa: BLE001
            masked = "[masked]"
        return mask_in_text(text, alert.destination, replacement=masked) or type(exc).__name__
    return ""


def dispatch(max_attempts: int | None = None, notifications=None) -> DispatchReport:
    """`notifications` lets a caller (tests) supply rows fetched earlier; the claim still guards each one."""
    max_attempts = settings.WORLD_ALERT_MAX_ATTEMPTS if max_attempts is None else max_attempts
    report = DispatchReport()
    if notifications is None:
        notifications = list(
            Notification.objects.filter(status=Notification.Status.PENDING)
            .select_related("alert__user", "event")
            .order_by("created_at", "pk")
        )
    for n in notifications:
        claimed = Notification.objects.filter(pk=n.pk, status=Notification.Status.PENDING).update(
            status=Notification.Status.SENDING
        )
        if not claimed:
            report.lost_claim += 1
            continue
        n.refresh_from_db()
        if not (n.alert.active and n.alert.user.is_active):
            n.status = Notification.Status.SKIPPED
            n.save(update_fields=["status"])
            report.skipped += 1
            continue
        error = _attempt(n)
        with transaction.atomic():
            DeliveryAttempt.objects.create(notification=n, attempt_no=n.attempts + 1, ok=not error, error=error)
            n.attempts += 1
            if not error:
                n.status, n.sent_at = Notification.Status.SENT, timezone.now()
                report.sent += 1
            elif n.attempts >= max_attempts:
                n.status = Notification.Status.FAILED
                report.failed += 1
            else:
                n.status = Notification.Status.PENDING
                report.retry += 1
            n.save(update_fields=["status", "attempts", "sent_at"])
        if error:
            log.warning("notification %s attempt %s failed: %s", n.pk, n.attempts, error)
    log.info("dispatch: %s", report)
    return report
