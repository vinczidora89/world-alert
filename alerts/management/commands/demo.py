from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from alerts.demo import run_demo
from alerts.models import Event


class Command(BaseCommand):
    help = "Run the offline demo on a fresh, migrated DB (use scripts/demo.sh). Refuses a non-empty DB; never flushes."

    def handle(self, *args, **options):
        if get_user_model().objects.exists() or Event.objects.exists():
            raise CommandError(
                "Database already has users or events; the demo never flushes. Use scripts/demo.sh (throwaway DB)."
            )
        run_demo(self.stdout)
