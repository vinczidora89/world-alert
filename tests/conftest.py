import pytest


@pytest.fixture
def default_rules(transactional_db):
    """Re-seed the default rules for tests using transactional_db (it flushes migration data)."""
    from alerts.defaults import seed_default_rules
    from alerts.models import ImportanceRule

    seed_default_rules(ImportanceRule)


@pytest.fixture
def source_registry():
    """Yield the source registry module; restore its contents afterwards."""
    from alerts.sources import registry

    saved = dict(registry._SOURCES)
    yield registry
    registry._SOURCES.clear()
    registry._SOURCES.update(saved)


@pytest.fixture
def channel_registry():
    """Yield the channel registry module; restore its contents afterwards."""
    from alerts.channels import registry

    saved = dict(registry._CHANNELS)
    yield registry
    registry._CHANNELS.clear()
    registry._CHANNELS.update(saved)


from alerts.mock_webhook import MockWebhook  # noqa: E402


@pytest.fixture
def make_webhook(settings):
    """Factory for local mock webhooks (loopback allowlisted); all closed afterwards."""
    settings.WORLD_ALERT_SLACK_ALLOWED_HOSTS = ["hooks.slack.com", "127.0.0.1"]
    hooks = []

    def make():
        hooks.append(MockWebhook())
        return hooks[-1]

    yield make
    for hook in hooks:
        hook.close()


@pytest.fixture
def mock_webhook(make_webhook):
    return make_webhook()


@pytest.fixture(autouse=True)
def _fast_password_hasher(settings):
    """Tests only: PBKDF2 is deliberately slow; MD5 keeps the suite fast (Django testing docs). Never in settings.py."""
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def dev_mode(settings):
    """Django's test runner forces DEBUG=False; seed/demo are dev tools that refuse dev passwords outside DEBUG (R-015)."""
    settings.DEBUG = True
