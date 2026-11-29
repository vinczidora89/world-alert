import time

from django.core.management.base import BaseCommand

from alerts.dispatch import dispatch
from alerts.pipeline import ingest


class Command(BaseCommand):
    help = "Ingest events from all enabled sources (--once, default) or repeatedly (--loop N seconds)."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--once", action="store_true", help="run once (default)")
        group.add_argument("--loop", type=int, metavar="N", help="repeat every N seconds; Ctrl-C exits")

    def run_once(self):
        r = ingest()
        d = dispatch()
        self.stdout.write(
            f"events created={r.created} updated={r.updated} notifications={r.notifications} "
            f"skipped={','.join(r.skipped) or '-'}"
        )
        self.stdout.write(
            f"delivery sent={d.sent} failed={d.failed} retry={d.retry} skipped={d.skipped}"
        )
        for key, n in r.bad_items.items():
            self.stdout.write(f"bad items {key}: {n}")
        for key, err in r.errors.items():
            self.stdout.write(f"error {key}: {err}")

    def handle(self, *args, **options):
        loop = options["loop"]
        if not loop:
            return self.run_once()
        try:
            while True:
                self.run_once()
                time.sleep(loop)
        except KeyboardInterrupt:
            self.stdout.write("stopped")
