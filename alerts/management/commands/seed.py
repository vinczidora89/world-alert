from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create the dev users `admin` (superuser) and `ana` (ana@example.com). Idempotent."

    def handle(self, *args, **options):
        if not settings.DEBUG and (
            settings.WORLD_ALERT_SEED_ADMIN_PASSWORD in settings.SEED_DEV_PASSWORDS.values()
            or settings.WORLD_ALERT_SEED_USER_PASSWORD in settings.SEED_DEV_PASSWORDS.values()
        ):
            raise CommandError("Set WORLD_ALERT_SEED_*_PASSWORD when DJANGO_DEBUG is off (R-015).")
        User = get_user_model()
        specs = [
            ("admin", "admin@example.com", settings.WORLD_ALERT_SEED_ADMIN_PASSWORD, True),
            ("ana", "ana@example.com", settings.WORLD_ALERT_SEED_USER_PASSWORD, False),
        ]
        for username, email, password, is_admin in specs:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={"email": email, "is_staff": is_admin, "is_superuser": is_admin},
            )
            if created:
                user.set_password(password)
                user.save()
            self.stdout.write(f"{'created' if created else 'exists '} {username}")
