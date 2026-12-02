"""Seed editor-reviewed anime saga labels for the episode guide."""

from django.core.management.base import BaseCommand, CommandError

from catalog.models import AnimeArc, Show


ONE_PIECE_SAGAS = (
    ("East Blue Saga", 1, 61),
    ("Alabasta Saga", 62, 135),
    ("Sky Island Saga", 136, 206),
    ("Water 7 Saga", 207, 325),
    ("Thriller Bark Saga", 326, 384),
    ("Summit War Saga", 385, 516),
    ("Fish-Man Island Saga", 517, 574),
    ("Punk Hazard Saga", 575, 628),
    ("Dressrosa Saga", 629, 746),
    ("Whole Cake Island Saga", 747, 889),
    ("Wano Country Saga", 890, 1085),
    ("Egghead Saga", 1086, None),
)


class Command(BaseCommand):
    help = "Seed the curated One Piece saga guide. Existing labels are updated safely."

    def handle(self, *args, **options):
        show = Show.objects.filter(source_name="TVmaze", source_id="1505").first()
        if not show:
            raise CommandError("One Piece is not in the local catalog yet.")

        created = updated = 0
        for title, start, end in ONE_PIECE_SAGAS:
            _arc, was_created = AnimeArc.objects.update_or_create(
                show=show,
                title=title,
                defaults={"episode_start": start, "episode_end": end},
            )
            created += was_created
            updated += not was_created
        self.stdout.write(self.style.SUCCESS(
            f"One Piece saga guide is ready ({created} created, {updated} updated)."
        ))
