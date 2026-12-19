"""Read-only, no-model inspection of concierge keyword retrieval."""

from django.core.management.base import BaseCommand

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

    def handle(self, *args, **options):
        self.stdout.write("MODE=keyword-only; EMBEDDING_CALLS=0; CHAT_COMPLETION_CALLS=0")
        for prompt in PROMPTS:
            self.stdout.write(f"\nPROMPT: {prompt}")
            matches = _hybrid_concierge_candidates(
                None, "", prompt, None, required_genres=_requested_guide_genres(prompt),
            )[:5]
            if not matches:
                self.stdout.write("  (no keyword candidates)")
                continue
            self.stdout.write("  title | vector_distance | keyword_rank | hybrid_score")
            for match in matches:
                distance = "n/a" if match.distance is None else f"{match.distance:.4f}"
                self.stdout.write(
                    f"  {match.show.title} | {distance} | {match.keyword_rank:.4f} | {match.hybrid_score:.4f}"
                )
