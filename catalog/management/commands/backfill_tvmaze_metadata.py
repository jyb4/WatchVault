"""Backfill recently added TVmaze metadata without overwhelming the public API."""

import time

from django.core.management.base import BaseCommand
from django.db.models import Q

from catalog.models import Show
from catalog.tvmaze import fetch_show, upsert_show


class Command(BaseCommand):
    help = "Backfill TVmaze type, language, status, and popularity for existing imported shows."

    # TVmaze asks clients to stay around 20 requests per 10 seconds.
    REQUEST_INTERVAL_SECONDS = 0.5

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Fetch and report changes without saving them.")
        parser.add_argument("--limit", type=int, help="Process no more than this many incomplete records.")
        parser.add_argument("--retries", type=int, default=3, help="Attempts for one unavailable record (default: 3).")
        parser.add_argument("--force", action="store_true", help="Refresh all TVmaze shows, including already-complete records.")

    def handle(self, *args, **options):
        if options["limit"] is not None and options["limit"] < 1:
            raise ValueError("--limit must be at least 1.")
        if options["retries"] < 1:
            raise ValueError("--retries must be at least 1.")

        queryset = Show.objects.filter(source_name="TVmaze").exclude(source_id__isnull=True).exclude(source_id="")
        if not options["force"]:
            queryset = queryset.filter(
                Q(show_type="") | Q(language="") | Q(tvmaze_status="") | Q(popularity__isnull=True)
            )
        queryset = queryset.order_by("pk")
        if options["limit"]:
            queryset = queryset[:options["limit"]]

        processed = updated = failed = 0
        for show in queryset.iterator():
            processed += 1
            payload = None
            for attempt in range(1, options["retries"] + 1):
                payload = fetch_show(show.source_id)
                if payload:
                    break
                if attempt < options["retries"]:
                    time.sleep(self.REQUEST_INTERVAL_SECONDS * attempt)
            if not payload:
                failed += 1
                self.stderr.write(self.style.WARNING(f"Skipped {show.pk} ({show.title}): TVmaze unavailable."))
                continue

            values = {
                "show_type": payload.get("type") or "",
                "language": payload.get("language") or "",
                "tvmaze_status": payload.get("status") or "",
                "popularity": payload.get("weight"),
            }
            changed = any(getattr(show, field) != value for field, value in values.items())
            if options["dry_run"]:
                self.stdout.write(f"Would {'update' if changed else 'keep'} {show.pk}: {show.title}")
            elif changed:
                # upsert preserves editorial placement and all existing imports.
                upsert_show(payload, publish=show.status == Show.Status.PUBLISHED)
                updated += 1
                self.stdout.write(self.style.SUCCESS(f"Updated {show.pk}: {show.title}"))
            else:
                self.stdout.write(f"Unchanged {show.pk}: {show.title}")

            # Each save is independent, so re-running automatically continues with incomplete rows.
            if processed < queryset.count():
                time.sleep(self.REQUEST_INTERVAL_SECONDS)

        message = f"Processed {processed}; updated {updated}; failed {failed}."
        if options["dry_run"]:
            message += " Dry run: no records were saved."
        self.stdout.write(self.style.SUCCESS(message))
