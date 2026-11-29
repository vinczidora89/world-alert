from django.apps import AppConfig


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
