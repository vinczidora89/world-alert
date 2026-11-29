import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command

from alerts.models import ImportanceRule


def test_fresh_database_has_three_default_rules(db):
    rules = {r.category: r for r in ImportanceRule.objects.all()}
    assert set(rules) == {"news", "markets", "disasters"}
    assert all(r.enabled and r.min_severity == 3 for r in rules.values())


def test_default_rules_fixture_restores_after_flush(default_rules):
    assert ImportanceRule.objects.count() == 3


def test_seed_rules_is_idempotent(db):
    from alerts.defaults import seed_default_rules

    seed_default_rules(ImportanceRule)
    assert ImportanceRule.objects.count() == 3


def test_seed_command_twice_gives_two_users(db, dev_mode):
    call_command("seed")
    call_command("seed")
    User = get_user_model()
    assert User.objects.count() == 2
    admin = User.objects.get(username="admin")
    ana = User.objects.get(username="ana")
    assert admin.is_superuser and admin.is_staff
    assert not ana.is_staff and ana.email == "ana@example.com"
    assert admin.check_password("dev-admin-change-me")
    assert ana.check_password("dev-user-change-me")


def test_seed_does_not_reset_changed_password(db, dev_mode):
    call_command("seed")
    u = get_user_model().objects.get(username="ana")
    u.set_password("changed-by-user")
    u.save()
    call_command("seed")
    assert get_user_model().objects.get(username="ana").check_password("changed-by-user")


def test_seed_refuses_dev_passwords_when_debug_off(db, settings):
    """R-015: no superuser with a publicly known password outside DEBUG."""
    from django.core.management.base import CommandError

    settings.DEBUG = False
    with pytest.raises(CommandError, match="WORLD_ALERT_SEED"):
        call_command("seed")
    assert not get_user_model().objects.exists()


def test_seed_allowed_with_own_passwords_when_debug_off(db, settings):
    settings.DEBUG = False
    settings.WORLD_ALERT_SEED_ADMIN_PASSWORD = "own-admin-pw-1"  # scrub: allow
    settings.WORLD_ALERT_SEED_USER_PASSWORD = "own-user-pw-1"  # scrub: allow
    call_command("seed")
    assert get_user_model().objects.get(username="admin").check_password("own-admin-pw-1")
