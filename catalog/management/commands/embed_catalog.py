"""Create or refresh pgvector embeddings for published WatchVault shows."""

from django.core.management.base import BaseCommand, CommandError

from catalog.models import Show, ShowEmbedding
from catalog.rag import EmbeddingError, create_embedding, document_hash, show_document


class Command(BaseCommand):
    help = "Create semantic embeddings for one published show, or every published show."

    def add_arguments(self, parser):
        parser.add_argument("slug", nargs="?", help="Published show slug to embed")
        parser.add_argument("--all", action="store_true", help="Embed every published show")
        parser.add_argument("--force", action="store_true", help="Refresh even unchanged documents")

    def handle(self, *args, **options):
        if bool(options["slug"]) == bool(options["all"]):
            raise CommandError("Provide one show slug or use --all.")
        shows = Show.objects.filter(status=Show.Status.PUBLISHED)
        if options["slug"]:
            shows = shows.filter(slug=options["slug"])
        show = shows.prefetch_related("genres").first()
        if not show:
            raise CommandError("No published show matched that selection.")
        selected = list(shows.prefetch_related("genres")) if options["all"] else [show]
        created = updated = skipped = 0
        for show in selected:
            document = show_document(show)
            fingerprint = document_hash(document)
            existing = ShowEmbedding.objects.filter(show=show).first()
            if existing and existing.content_hash == fingerprint and not options["force"]:
                skipped += 1
                continue
            try:
                embedding = create_embedding(document)
            except EmbeddingError as error:
                raise CommandError(f"Embedding {show.title} failed: {error}") from error
            ShowEmbedding.objects.update_or_create(
                show=show,
                defaults={"source_text": document, "content_hash": fingerprint, "embedding": embedding},
            )
            if existing:
                updated += 1
            else:
                created += 1
        self.stdout.write(self.style.SUCCESS(
            f"Embeddings complete: {created} created, {updated} updated, {skipped} unchanged."
        ))
