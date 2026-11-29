"""SourceSetting rows exist after `migrate`, before any ingest (D-026, C-034)."""
import pytest
from django.apps import apps
from django.core.management import call_command
from django.urls import reverse

from alerts.apps import _sync_source_settings
from alerts.models import SourceSetting

pytestmark = pytest.mark.django_db
BUILTIN = {"usgs", "fixture_news", "fixture_markets", "fixture_disasters"}


class Late:
    key = "late_source"
    category = "news"

    def fetch(self):
        return []


def test_rows_exist_after_migrate_without_ingest():
    assert set(SourceSetting.objects.values_list("key", flat=True)) == BUILTIN
    assert SourceSetting.objects.filter(enabled=True).count() == len(BUILTIN)


def test_migrate_restores_missing_rows_and_keeps_existing_state():
    SourceSetting.objects.filter(key="usgs").update(enabled=False)
    SourceSetting.objects.filter(key="fixture_news").delete()
    call_command("migrate", verbosity=0)
    assert set(SourceSetting.objects.values_list("key", flat=True)) == BUILTIN
    assert SourceSetting.objects.get(key="usgs").enabled is False  # sync never resets an admin's choice


def test_source_registered_after_install_gets_row_on_next_migrate(source_registry):
    source_registry.register_source(Late())
    _sync_source_settings(sender=apps.get_app_config("alerts"), using="default")
    assert SourceSetting.objects.get(key="late_source").enabled is True


def test_handler_skips_when_table_absent(monkeypatch):
    from django.db import connections

    SourceSetting.objects.all().delete()
    monkeypatch.setattr(connections["default"].introspection, "table_names", lambda *a, **k: [])
    _sync_source_settings(sender=apps.get_app_config("alerts"), using="default")
    assert not SourceSetting.objects.exists()


def test_admin_lists_sources_on_fresh_install(admin_client):
    r = admin_client.get(reverse("admin:alerts_sourcesetting_changelist"))
    assert r.status_code == 200
    body = r.content.decode()
    assert all(key in body for key in BUILTIN)
    assert "ingest_now" in body
