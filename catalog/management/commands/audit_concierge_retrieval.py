"""Read-only, no-model inspection of concierge keyword retrieval."""

from django.core.management.base import BaseCommand

from catalog.rag import create_embedding
from catalog.views import _hybrid_concierge_candidates, _requested_guide_genres


PROMPTS = (
    "two brothers fighting demons",
    "an anime about a vending machine",
    "something like Supernatural",
    "a serious time-travel show",
    "a light comedy under 30 minutes",
    "a gritty crime thriller",
    "a cozy mystery",
    "a show about a haunted house",
    "a Korean romance",
    "something about space exploration",
)


class Command(BaseCommand):
    help = "Print bounded concierge retrieval candidates without any OpenAI call or database write."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-embeddings", action="store_true",
            help="Make one embedding request per fixed prompt. Never makes a chat-completion request.",
        )

    def handle(self, *args, **options):
        use_embeddings = options["with_embeddings"]
        self.stdout.write(
            f"MODE={'embedding-plus-keyword' if use_embeddings else 'keyword-only'}; "
            f"EMBEDDING_CALLS={'10' if use_embeddings else '0'}; CHAT_COMPLETION_CALLS=0"
        )
        for prompt in PROMPTS:
            self.stdout.write(f"\nPROMPT: {prompt}")
            query_embedding = create_embedding(prompt) if use_embeddings else None
            matches = _hybrid_concierge_candidates(
                None, "", prompt, query_embedding, required_genres=_requested_guide_genres(prompt),
            )[:5]
            if not matches:
                self.stdout.write("  (no keyword candidates)")
                continue
            self.stdout.write("  order | title | vector_distance | keyword_rank | hybrid_score")
            for order, match in enumerate(matches, start=1):
                distance = "n/a" if match.distance is None else f"{match.distance:.4f}"
                self.stdout.write(
                    f"  {order} | {match.show.title} | {distance} | {match.keyword_rank:.4f} | {match.hybrid_score:.4f}"
                )
