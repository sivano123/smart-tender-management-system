from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count

from tender_app.models import Bid, Payment, Tender, Winner


class Command(BaseCommand):
    help = "Remove exact duplicate tender/payment-history rows while keeping the original valid tender."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Delete duplicate rows. Without this flag the command only reports what would be removed.",
        )

    def handle(self, *args, **options):
        apply_cleanup = options["apply"]
        duplicate_groups = (
            Tender.objects.values("user_id", "title", "budget", "deadline")
            .annotate(total=Count("id"))
            .filter(total__gt=1)
            .order_by("user_id", "title", "budget", "deadline")
        )

        delete_ids = []
        skipped_ids = []

        for group in duplicate_groups:
            tenders = list(
                Tender.objects.filter(
                    user_id=group["user_id"],
                    title=group["title"],
                    budget=group["budget"],
                    deadline=group["deadline"],
                ).prefetch_related("payments").select_related("winner_detail").order_by("id")
            )
            paid_tender_ids = set(
                Payment.objects.filter(
                    tender__in=tenders,
                    payment_status=Payment.STATUS_SUCCESS,
                ).values_list("tender_id", flat=True)
            )
            tenders.sort(key=lambda tender: (tender.id not in paid_tender_ids, tender.id))
            keeper = tenders[0]

            for tender in tenders[1:]:
                has_bids = Bid.objects.filter(tender=tender).exists()
                has_payment_history = Payment.objects.filter(tender=tender).exclude(
                    payment_status=Payment.STATUS_PENDING,
                    razorpay_order_id__isnull=True,
                    razorpay_payment_id__isnull=True,
                ).exists()
                has_winner = Winner.objects.filter(tender=tender).exists()
                is_safe_duplicate = (
                    tender.id not in paid_tender_ids
                    and not has_payment_history
                    and not has_winner
                    and not has_bids
                )
                if is_safe_duplicate:
                    delete_ids.append(tender.id)
                else:
                    skipped_ids.append(tender.id)

            self.stdout.write(
                f"Duplicate group user={group['user_id']} title={group['title']!r} "
                f"budget={group['budget']} deadline={group['deadline']} keep={keeper.id}"
            )

        if apply_cleanup and delete_ids:
            with transaction.atomic():
                deleted_count, _ = Tender.objects.filter(id__in=delete_ids).delete()
            self.stdout.write(self.style.SUCCESS(f"Deleted {deleted_count} safe duplicate tender records."))
        elif delete_ids:
            self.stdout.write(self.style.WARNING(f"Dry run: {len(delete_ids)} safe duplicate tender records would be deleted."))
        else:
            self.stdout.write(self.style.SUCCESS("No safe duplicate tender records found."))

        if skipped_ids:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipped {len(skipped_ids)} duplicate-looking records with payment, bid, or winner data: {skipped_ids}"
                )
            )
