"""Backfill recently added TVmaze metadata without overwhelming the public API."""

import time

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from catalog.models import Show
from catalog.tvmaze import TVmazeRequestError, fetch_show_strict, upsert_show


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

        base_queryset = Show.objects.filter(source_name="TVmaze").exclude(source_id__isnull=True).exclude(source_id="")
        if not options["force"]:
            candidates = base_queryset.filter(
                Q(show_type="") | Q(language="") | Q(tvmaze_status="") | Q(popularity__isnull=True),
                tvmaze_metadata_checked_at__isnull=True,
            )
        else:
            candidates = base_queryset
        skipped = 0 if options["force"] else base_queryset.exclude(pk__in=candidates.values("pk")).count()
        queryset = candidates.order_by("pk")
        if options["limit"]:
            queryset = queryset[:options["limit"]]

        processed = updated = unchanged = not_found = failed = 0
        total = queryset.count()
        for show in queryset.iterator():
            processed += 1
            payload = None
            error = None
            for attempt in range(1, options["retries"] + 1):
                try:
                    payload = fetch_show_strict(show.source_id)
                    break
                except TVmazeRequestError as request_error:
                    error = request_error
                    if request_error.status == 404:
                        break
                if attempt < options["retries"]:
                    # 429 and temporary failures are retried without ending the batch.
                    time.sleep(max(self.REQUEST_INTERVAL_SECONDS * attempt, 5 * attempt if error and error.status == 429 else 0))
            if not payload:
                if error and error.status == 404:
                    if not options["dry_run"]:
                        show.tvmaze_metadata_checked_at = timezone.now()
                        show.tvmaze_metadata_error = "not_found"
                        show.save(update_fields=["tvmaze_metadata_checked_at", "tvmaze_metadata_error", "updated_at"])
                    not_found += 1
                    self.stderr.write(self.style.WARNING(f"No TVmaze record for {show.pk} ({show.title}); marked not_found."))
                    if processed < total:
                        time.sleep(self.REQUEST_INTERVAL_SECONDS)
                    continue
                failed += 1
                reason = "rate_limited" if error and error.status == 429 else "temporary_failure"
                if not options["dry_run"]:
                    show.tvmaze_metadata_error = reason
                    show.save(update_fields=["tvmaze_metadata_error", "updated_at"])
                self.stderr.write(self.style.WARNING(f"Failed {show.pk} ({show.title}): {reason}; it will be retried next run."))
                if processed < total:
                    time.sleep(self.REQUEST_INTERVAL_SECONDS)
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
                Show.objects.filter(pk=show.pk).update(tvmaze_metadata_checked_at=timezone.now(), tvmaze_metadata_error="")
                updated += 1
                self.stdout.write(self.style.SUCCESS(f"Updated {show.pk}: {show.title}"))
            else:
                Show.objects.filter(pk=show.pk).update(tvmaze_metadata_checked_at=timezone.now(), tvmaze_metadata_error="")
                unchanged += 1
                self.stdout.write(f"Unchanged {show.pk}: {show.title}")

            # Each save is independent, so re-running automatically continues with incomplete rows.
            if processed < total:
                time.sleep(self.REQUEST_INTERVAL_SECONDS)

        message = f"Processed {processed}; updated {updated}; unchanged {unchanged}; skipped {skipped}; not_found {not_found}; failed {failed}."
        if options["dry_run"]:
            message += " Dry run: no records were saved."
        self.stdout.write(self.style.SUCCESS(message))
