from django.core.management.base import BaseCommand

from tender_app.models import Tender


DEMO_PREFIX = "[DEMO]"


class Command(BaseCommand):
    help = "Delete only demo tenders whose titles start with [DEMO]."

    def handle(self, *args, **options):
        demo_tenders = Tender.objects.filter(title__startswith=DEMO_PREFIX)
        deleted_count = demo_tenders.count()
        demo_tenders.delete()

        self.stdout.write(self.style.SUCCESS(f"Deleted: {deleted_count} demo tenders"))
