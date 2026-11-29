from django.conf import settings
from django.db import models


class Category(models.TextChoices):
    NEWS = "news", "News"
    MARKETS = "markets", "Markets"
    DISASTERS = "disasters", "Disasters"


class Severity(models.IntegerChoices):
    MINOR = 1, "MINOR"
    MODERATE = 2, "MODERATE"
    SEVERE = 3, "SEVERE"
    EXTREME = 4, "EXTREME"


class SourceSetting(models.Model):
    key = models.CharField(max_length=64, unique=True)
    enabled = models.BooleanField(default=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    def __str__(self):
        return self.key


class Event(models.Model):
    source = models.CharField(max_length=64)
    external_id = models.CharField(max_length=255)
    category = models.CharField(max_length=20, choices=Category.choices)
    title = models.CharField(max_length=500)
    summary = models.TextField(blank=True)
    url = models.URLField(max_length=1000, blank=True)
    occurred_at = models.DateTimeField()
    severity = models.IntegerField(choices=Severity.choices)
    raw = models.JSONField(default=dict, blank=True)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "external_id"], name="uniq_event_source_external_id"),
        ]
        indexes = [models.Index(fields=["category", "severity"], name="event_category_severity_idx")]

    def __str__(self):
        return f"{self.source}:{self.external_id} {self.title}"


class ImportanceRule(models.Model):
    category = models.CharField(max_length=20, choices=Category.choices, unique=True)
    min_severity = models.IntegerField(choices=Severity.choices, default=Severity.SEVERE)
    enabled = models.BooleanField(default=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.category} >= {self.min_severity}"


class Alert(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="alerts")
    category = models.CharField(max_length=20, choices=Category.choices)
    # Registry key. Choices are applied on the form, so a new channel needs no migration.
    channel = models.CharField(max_length=32)
    destination = models.TextField()
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        # Never include the destination: it can be a secret webhook URL (R-009).
        return f"Alert #{self.pk} · {self.user.get_username()} · {self.category} · {self.channel}"


class Notification(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending"
        SENDING = "sending"
        SENT = "sent"
        FAILED = "failed"
        SKIPPED = "skipped"

    alert = models.ForeignKey(Alert, on_delete=models.PROTECT, related_name="notifications")
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="notifications")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["alert", "event"], name="uniq_notification_alert_event"),
        ]
        indexes = [models.Index(fields=["status"], name="notification_status_idx")]

    def __str__(self):
        return f"Notification #{self.pk} · alert {self.alert_id} · event {self.event_id} · {self.status}"


class DeliveryAttempt(models.Model):
    notification = models.ForeignKey(Notification, on_delete=models.PROTECT, related_name="delivery_attempts")
    attempt_no = models.PositiveIntegerField()
    at = models.DateTimeField(auto_now_add=True)
    ok = models.BooleanField()
    error = models.TextField(blank=True)  # masked before saving

    def __str__(self):
        return f"Attempt {self.attempt_no} of notification {self.notification_id} · {'ok' if self.ok else 'failed'}"
