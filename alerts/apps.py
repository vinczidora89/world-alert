from django.apps import AppConfig
from django.db.models.signals import post_migrate


class AlertsConfig(AppConfig):
    name = "alerts"

    def ready(self):
        # Built-in sources are registered here; channels likewise.
        from alerts.sources.fixture import FixtureDisastersSource, FixtureMarketsSource, FixtureNewsSource
        from alerts.sources.registry import register_source
        from alerts.sources.usgs import UsgsSource

        for source in (UsgsSource(), FixtureNewsSource(), FixtureMarketsSource(), FixtureDisastersSource()):
            register_source(source)

        from alerts.channels.email import EmailChannel
        from alerts.channels.registry import register_channel
        from alerts.channels.slack import SlackChannel

        for channel in (EmailChannel(), SlackChannel()):
            register_channel(channel)

        post_migrate.connect(_sync_source_settings, sender=self, dispatch_uid="alerts.sync_source_settings")


def _sync_source_settings(sender, using="default", **kwargs):
    """post_migrate: create SourceSetting rows for registered sources (D-026, C-034).

    Skipped when the table is absent, e.g. after `migrate alerts zero`.
    """
    from django.db import connections

    from alerts.models import SourceSetting
    from alerts.pipeline import sync_source_settings

    if SourceSetting._meta.db_table not in connections[using].introspection.table_names():
        return
    sync_source_settings(using=using)
