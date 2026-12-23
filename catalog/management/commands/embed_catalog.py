"""Create or refresh pgvector embeddings without exhausting a small server."""

import logging
import time

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from catalog.models import Show, ShowEmbedding
from catalog.rag import EmbeddingError, create_embedding, document_hash, show_document


logger = logging.getLogger(__name__)
MAX_BATCH_SIZE = 25
PAUSE_SECONDS = 2
MIN_AVAILABLE_MEMORY_MB = 150


def available_memory_mb():
    """Read Linux MemAvailable without adding a monitoring dependency."""
    try:
        with open("/proc/meminfo", encoding="utf-8") as memory_info:
            values = dict(line.split(":", 1) for line in memory_info if ":" in line)
        return int(values["MemAvailable"].strip().split()[0]) // 1024
    except (OSError, KeyError, ValueError, IndexError):
        return None


class Command(BaseCommand):
    help = "Create semantic embeddings for one published show, or every published show."

    def add_arguments(self, parser):
        parser.add_argument("slug", nargs="?", help="Published show slug to embed")
        parser.add_argument("--all", action="store_true", help="Embed every published show")
        parser.add_argument("--force", action="store_true", help="Refresh even unchanged documents")

    @staticmethod
    def _batches(queryset):
        """Keyset-page at most 25 records, including their genres, at once."""
        last_pk = 0
        while True:
            batch = list(
                queryset.filter(pk__gt=last_pk)
                .order_by("pk")
                .prefetch_related("genres")[:MAX_BATCH_SIZE]
            )
            if not batch:
                return
            yield batch
            last_pk = batch[-1].pk

    def handle(self, *args, **options):
        if bool(options["slug"]) == bool(options["all"]):
            raise CommandError("Provide one show slug or use --all.")
        shows = Show.objects.filter(status=Show.Status.PUBLISHED)
        if options["slug"]:
            shows = shows.filter(slug=options["slug"])
        if not shows.exists():
            raise CommandError("No published show matched that selection.")

        selection = "all" if options["all"] else options["slug"]
        started_at = timezone.now().isoformat()
        self.stdout.write(f"embed_catalog start={started_at} selection={selection}")
        logger.info("embed_catalog start=%s selection=%s", started_at, selection)

        created = updated = skipped = failed = processed = 0
        stopped_low_memory = False
        for batch in self._batches(shows):
            available_mb = available_memory_mb()
            if available_mb is not None and available_mb < MIN_AVAILABLE_MEMORY_MB:
                stopped_low_memory = True
                message = (
                    f"embed_catalog stopped: available_memory_mb={available_mb} "
                    f"below minimum={MIN_AVAILABLE_MEMORY_MB}"
                )
                self.stderr.write(self.style.WARNING(message))
                logger.warning(message)
                break

            existing = {
                item.show_id: item
                for item in ShowEmbedding.objects.filter(show__in=batch).only("show_id", "content_hash")
            }
            for show in batch:
                processed += 1
                document = show_document(show)
                fingerprint = document_hash(document)
                current = existing.get(show.pk)
                if current and current.content_hash == fingerprint and not options["force"]:
                    skipped += 1
                    continue
                try:
                    embedding = create_embedding(document)
                except EmbeddingError as error:
                    failed += 1
                    message = f"embed_catalog failed show_id={show.pk} title={show.title!r}: {error}"
                    self.stderr.write(self.style.WARNING(message))
                    logger.warning(message)
                    continue
                ShowEmbedding.objects.update_or_create(
                    show=show,
                    defaults={"source_text": document, "content_hash": fingerprint, "embedding": embedding},
                )
                if current:
                    updated += 1
                else:
                    created += 1
            if options["all"]:
                time.sleep(PAUSE_SECONDS)

        ended_at = timezone.now().isoformat()
        summary = (
            f"embed_catalog end={ended_at} processed={processed} created={created} "
            f"updated={updated} skipped={skipped} failed={failed} "
            f"stopped_low_memory={str(stopped_low_memory).lower()}"
        )
        self.stdout.write(self.style.SUCCESS(summary))
        logger.info(summary)
