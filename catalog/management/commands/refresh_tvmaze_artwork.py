"""Refresh stored posters using the highest-resolution image available."""

import time

from django.core.management.base import BaseCommand

from catalog.models import Show
from catalog.tvmaze import fetch_show, upsert_show


class Command(BaseCommand):
    help = "Refresh TV show posters from TVmaze, preferring original-size artwork."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=40, help="Maximum number of shows to refresh")

    def handle(self, *args, **options):
        limit = max(1, options["limit"])
        shows = list(
            Show.objects.filter(source_name="TVmaze").exclude(source_id="").order_by("id")[:limit]
        )
        refreshed = 0
        unavailable = 0

        for index, show in enumerate(shows):
            data = fetch_show(show.source_id)
            if data is None:
                unavailable += 1
                continue
            upsert_show(data, publish=show.status == Show.Status.PUBLISHED)
            refreshed += 1
            if index < len(shows) - 1:
                time.sleep(0.55)

        self.stdout.write(self.style.SUCCESS(
            f"Refreshed artwork for {refreshed} shows ({unavailable} unavailable)."
        ))
