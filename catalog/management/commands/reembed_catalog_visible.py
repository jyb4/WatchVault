"""Refresh semantic documents for catalog-visible WatchVault shows in small batches."""

import math
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from catalog.models import Show, ShowEmbedding
from catalog.rag import EmbeddingError, create_embedding, document_hash, show_document


DEFAULT_BATCH_SIZE = 25
DEFAULT_PAUSE_SECONDS = 2
EMBEDDING_PRICE_PER_MILLION = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
}


class Command(BaseCommand):
    help = "Re-embed catalog-visible shows in small resumable batches, with a preflight cost estimate."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Print the estimate and planned work without saving.")
        parser.add_argument("--limit", type=int, help="Process at most this many visible shows.")
        parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="Shows per database/API batch (default: 25).")
        parser.add_argument("--pause", type=float, default=DEFAULT_PAUSE_SECONDS, help="Seconds between batches (default: 2).")

    def _batches(self, queryset, batch_size):
        last_pk = 0
        while True:
            batch = list(
                queryset.filter(pk__gt=last_pk).order_by("pk").prefetch_related("genres")[:batch_size]
            )
            if not batch:
                return
            yield batch
            last_pk = batch[-1].pk

    @staticmethod
    def _estimated_tokens(document):
        # A deliberate conservative approximation that needs no tokenizer service.
        return max(1, math.ceil(len(document) / 4))

    def _preflight(self, shows, batch_size, limit=None):
        candidates = stale = estimated_tokens = 0
        stale_ids = []
        for batch in self._batches(shows, batch_size):
            existing = {
                item.show_id: item.content_hash
                for item in ShowEmbedding.objects.filter(show__in=batch).only("show_id", "content_hash")
            }
            for show in batch:
                candidates += 1
                document = show_document(show)
                if existing.get(show.pk) == document_hash(document):
                    continue
                stale += 1
                stale_ids.append(show.pk)
                estimated_tokens += self._estimated_tokens(document)
                if limit is not None and stale >= limit:
                    return candidates, stale, estimated_tokens, stale_ids
        return candidates, stale, estimated_tokens, stale_ids

    def handle(self, *args, **options):
        if options["limit"] is not None and options["limit"] < 1:
            raise CommandError("--limit must be at least 1.")
        if options["batch_size"] < 1 or options["batch_size"] > DEFAULT_BATCH_SIZE:
            raise CommandError("--batch-size must be between 1 and 25 for this low-memory command.")
        if options["pause"] < 0:
            raise CommandError("--pause cannot be negative.")

        shows = Show.objects.catalog_visible().order_by("pk")
        candidates, stale, estimated_tokens, stale_ids = self._preflight(
            shows, options["batch_size"], options["limit"]
        )
        model = settings.OPENAI_EMBEDDING_MODEL
        price = EMBEDDING_PRICE_PER_MILLION.get(model)
        cost = (estimated_tokens / 1_000_000) * price if price is not None else None
        self.stdout.write(f"VISIBLE_CANDIDATES={candidates}")
        self.stdout.write(f"STALE_OR_MISSING={stale}")
        self.stdout.write(f"ESTIMATED_INPUT_TOKENS={estimated_tokens}")
        self.stdout.write(f"EMBEDDING_MODEL={model}")
        self.stdout.write(f"ESTIMATED_COST_USD={'{:.6f}'.format(cost) if cost is not None else 'unknown'}")
        if options["dry_run"]:
            self.stdout.write(self.style.SUCCESS("Dry run: no embeddings were created or updated."))
            return

        created = updated = skipped = failed = processed = 0
        selected = Show.objects.filter(pk__in=stale_ids).order_by("pk")
        for batch in self._batches(selected, options["batch_size"]):
            existing = {
                item.show_id: item
                for item in ShowEmbedding.objects.filter(show__in=batch)
            }
            for show in batch:
                document = show_document(show)
                fingerprint = document_hash(document)
                current = existing.get(show.pk)
                if current and current.content_hash == fingerprint:
                    skipped += 1
                    continue
                try:
                    embedding = create_embedding(document)
                except EmbeddingError as error:
                    failed += 1
                    self.stderr.write(self.style.WARNING(f"Failed {show.pk} ({show.title}): {error}"))
                    continue
                ShowEmbedding.objects.update_or_create(
                    show=show,
                    defaults={"source_text": document, "content_hash": fingerprint, "embedding": embedding},
                )
                processed += 1
                if current:
                    updated += 1
                else:
                    created += 1
            if options["pause"]:
                time.sleep(options["pause"])
        self.stdout.write(self.style.SUCCESS(
            f"Embeddings complete: {created} created, {updated} updated, {skipped} unchanged, {failed} failed."
        ))
