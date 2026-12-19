"""Report database-level eligibility for WatchVault discovery surfaces."""

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.db.models.functions import Trim

from catalog.models import (
    CATALOG_PLACEHOLDER_SUMMARY,
    Show,
    catalog_visible_show_types,
)


class Command(BaseCommand):
    help = "Print catalog-visible and hidden show counts without loading catalog records into memory."

    def handle(self, *args, **options):
        total = Show.objects.count()
        visible = Show.objects.catalog_visible()
        visible_count = visible.count()
        hidden = Show.objects.exclude(pk__in=visible.values("pk"))
        allowed_types = catalog_visible_show_types()
        summary_missing = hidden.annotate(_summary=Trim("synopsis")).filter(
            Q(_summary="") | Q(_summary=CATALOG_PLACEHOLDER_SUMMARY)
        ).count()

        self.stdout.write(f"TOTAL_SHOWS={total}")
        self.stdout.write(f"CATALOG_VISIBLE={visible_count}")
        self.stdout.write(f"HIDDEN_SHOWS={total - visible_count}")
        self.stdout.write(f"HIDDEN_REASON_UNPUBLISHED={hidden.exclude(status=Show.Status.PUBLISHED).count()}")
        self.stdout.write(f"HIDDEN_REASON_TYPE_NOT_ALLOWED={hidden.exclude(show_type__in=allowed_types).count()}")
        self.stdout.write(f"HIDDEN_REASON_NO_POSTER={hidden.filter(poster_url='').count()}")
        self.stdout.write(f"HIDDEN_REASON_PLACEHOLDER_OR_EMPTY_SUMMARY={summary_missing}")
        self.stdout.write(f"HIDDEN_REASON_NO_PREMIERE_YEAR={hidden.filter(premiered_on__isnull=True).count()}")
        self.stdout.write("NOTE=Reason counts overlap; one hidden show can have more than one reason.")
