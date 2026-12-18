"""Report incomplete TVmaze metadata with enough context to diagnose it."""

from django.core.management.base import BaseCommand
from django.db.models import Q

from catalog.models import Show


class Command(BaseCommand):
    help = "List TVmaze shows with missing metadata and identify the missing fields or terminal outcome."

    def handle(self, *args, **options):
        rows = Show.objects.filter(source_name="TVmaze").filter(
            Q(show_type="") | Q(language="") | Q(tvmaze_status="") | Q(popularity__isnull=True)
        ).order_by("pk")
        count = 0
        for show in rows:
            missing = []
            if not show.show_type:
                missing.append("show_type")
            if not show.language:
                missing.append("language")
            if not show.tvmaze_status:
                missing.append("tvmaze_status")
            if show.popularity is None:
                missing.append("popularity")
            outcome = show.tvmaze_metadata_error or ("checked_no_value" if show.tvmaze_metadata_checked_at else "not_checked")
            self.stdout.write(f"{show.pk}\t{show.source_id}\t{show.title}\tmissing={','.join(missing)}\toutcome={outcome}")
            count += 1
        self.stdout.write(self.style.SUCCESS(f"{count} TVmaze show(s) still have missing metadata."))
