from django.core.management.base import BaseCommand

from accounts.presidency import finalize_due_transfers


class Command(BaseCommand):
    help = "End presidency handovers whose 14-day grace period is over."

    def handle(self, *args, **options):
        if finalize_due_transfers():
            self.stdout.write("presidency handover finalized")
