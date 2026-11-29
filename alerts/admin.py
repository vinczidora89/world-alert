"""Admin console (design.md §9, D-011, D-019 item 2, D-023).

Destinations are only ever shown through the channel's `mask()`; the raw value is excluded from every form
and column. Events/notifications/attempts are read-only; the built-in User admin is left as Django ships it.
"""
from django.contrib import admin, messages

from .channels.registry import get_channel
from .dispatch import dispatch
from .masking import mask_urls
from .models import Alert, Category, DeliveryAttempt, Event, ImportanceRule, Notification, SourceSetting
from .pipeline import ingest
from .sources.registry import all_sources


def mask_destination(channel_key: str, destination: str) -> str:
    try:
        return get_channel(channel_key).mask(destination)
    except KeyError:  # channel plugin removed: never fall back to the raw value
        return "[masked]"


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Event)
class EventAdmin(ReadOnlyAdmin):
    list_display = ("title", "source", "category", "severity", "occurred_at", "first_seen_at")
    list_filter = ("category", "source", "severity")
    search_fields = ("title",)


@admin.register(Notification)
class NotificationAdmin(ReadOnlyAdmin):
    list_display = ("id", "event", "alert_owner", "channel", "masked_destination", "status", "attempts", "sent_at")
    list_filter = ("status", "alert__channel")
    fields = ("event", "alert_owner", "channel", "masked_destination", "status", "attempts", "created_at", "sent_at")
    readonly_fields = fields
    list_select_related = ("event", "alert", "alert__user")

    @admin.display(description="alert owner")
    def alert_owner(self, obj):
        return obj.alert.user.get_username()

    @admin.display(description="channel")
    def channel(self, obj):
        return obj.alert.channel

    @admin.display(description="destination")
    def masked_destination(self, obj):
        return mask_destination(obj.alert.channel, obj.alert.destination)


@admin.register(DeliveryAttempt)
class DeliveryAttemptAdmin(ReadOnlyAdmin):
    list_display = ("id", "notification", "attempt_no", "at", "ok", "masked_error")
    list_filter = ("ok",)
    fields = ("notification", "attempt_no", "at", "ok", "masked_error")
    readonly_fields = fields

    @admin.display(description="error")
    def masked_error(self, obj):
        return mask_urls(obj.error)  # already masked on save; defence in depth


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "category", "channel", "masked_destination", "active")
    list_display_links = ("id",)
    list_editable = ("active",)
    list_filter = ("category", "channel", "active")
    fields = ("user", "category", "channel", "masked_destination", "active", "created_at")
    readonly_fields = ("user", "category", "channel", "masked_destination", "created_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False  # alerts are history (R-013)

    @admin.display(description="destination")
    def masked_destination(self, obj):
        return mask_destination(obj.channel, obj.destination)


@admin.register(SourceSetting)
class SourceSettingAdmin(admin.ModelAdmin):
    list_display = ("key", "enabled", "last_run_at", "last_error")
    list_editable = ("enabled",)
    readonly_fields = ("last_run_at", "last_error")
    actions = ["ingest_now"]

    @admin.action(description="Ingest now (and dispatch) for selected sources", permissions=["change"])
    def ingest_now(self, request, queryset):
        registered = {s.key: s for s in all_sources()}
        chosen = [registered[k] for k in queryset.values_list("key", flat=True) if k in registered]
        unknown = [k for k in queryset.values_list("key", flat=True) if k not in registered]
        if unknown:
            self.message_user(request, f"Not registered, ignored: {', '.join(unknown)}", messages.WARNING)
        r = ingest(chosen)
        if r.skipped:
            self.message_user(request, f"Disabled, skipped: {', '.join(r.skipped)}", messages.WARNING)
        for key, err in r.errors.items():
            self.message_user(request, f"Source {key} failed: {err}", messages.ERROR)
        for key, n in r.bad_items.items():
            self.message_user(request, f"Source {key}: {n} bad item(s) skipped", messages.WARNING)
        d = dispatch()
        self.message_user(
            request,
            f"Ingest: {r.created} events created, {r.updated} updated, {r.notifications} notifications. "
            f"Dispatch: {d.sent} sent, {d.failed} failed, {d.retry} to retry, {d.skipped} skipped.",
            messages.SUCCESS,
        )


@admin.register(ImportanceRule)
class ImportanceRuleAdmin(admin.ModelAdmin):
    list_display = ("category", "min_severity", "enabled", "updated_by", "updated_at")
    fields = ("category", "min_severity", "enabled", "updated_by", "updated_at")
    readonly_fields = ("category", "updated_by", "updated_at")

    def has_add_permission(self, request):
        return False  # exactly one seeded rule per category (S7)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def changelist_view(self, request, extra_context=None):
        enabled = set(ImportanceRule.objects.filter(enabled=True).values_list("category", flat=True))
        for value, _label in Category.choices:
            if value not in enabled:
                self.message_user(
                    request,
                    f"No enabled importance rule for '{value}': its events will not alert.",
                    messages.WARNING,
                )
        return super().changelist_view(request, extra_context)
