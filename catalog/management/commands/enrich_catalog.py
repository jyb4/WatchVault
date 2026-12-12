"""Add catalog-grounded discovery tags to a small daily batch of WatchVault shows."""

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from catalog.models import Show
from catalog.rag import EmbeddingError, create_discovery_tags


class Command(BaseCommand):
    help = "Enrich published WatchVault records with compact discovery tags."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=18, help="Maximum untagged shows to enrich.")
        parser.add_argument("--force", action="store_true", help="Refresh tags that already exist.")

    def handle(self, *args, **options):
        limit = max(1, min(options["limit"], 50))
        shows = Show.objects.filter(status=Show.Status.PUBLISHED).prefetch_related("genres")
        if not options["force"]:
            shows = shows.filter(discovery_tags={})
        selected = list(shows.order_by("discovery_tagged_at", "id")[:limit])
        enriched = 0
        for show in selected:
            try:
                show.discovery_tags = create_discovery_tags(show)
            except EmbeddingError as error:
                raise CommandError(f"Enriching {show.title} failed: {error}") from error
            show.discovery_tagged_at = timezone.now()
            show.save(update_fields=["discovery_tags", "discovery_tagged_at", "updated_at"])
            enriched += 1
        self.stdout.write(self.style.SUCCESS(
            f"Discovery enrichment complete: {enriched} show(s) tagged."
        ))
