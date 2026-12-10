"""Bring recently aired TVmaze schedule shows into the public discovery catalog."""

from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from catalog.tvmaze import fetch_web_schedule, upsert_show


class Command(BaseCommand):
    help = "Import recently aired TVmaze schedule shows for homepage discovery."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7, help="Number of recent schedule days to inspect")
        parser.add_argument("--limit", type=int, default=36, help="Maximum number of unique shows to import")

    def handle(self, *args, **options):
        days = max(1, options["days"])
        limit = max(1, options["limit"])
        today = timezone.localdate()
        scheduled_shows = {}
        imported = 0
        created = 0

        for offset in range(days - 1, -1, -1):
            for episode in fetch_web_schedule(today - timedelta(days=offset)):
                show_data = (episode.get("_embedded") or {}).get("show") or episode.get("show")
                if not isinstance(show_data, dict) or not show_data.get("id"):
                    continue
                source_id = str(show_data["id"])
                try:
                    airdate = date.fromisoformat(episode.get("airdate") or "")
                except ValueError:
                    continue
                previous = scheduled_shows.get(source_id)
                if previous is None or airdate > previous[1]:
                    scheduled_shows[source_id] = (show_data, airdate)

        for show_data, airdate in sorted(
            scheduled_shows.values(), key=lambda item: item[1], reverse=True
        )[:limit]:
            _show, was_created = upsert_show(show_data, publish=True)
            _show.latest_episode_airdate = airdate
            _show.save(update_fields=("latest_episode_airdate",))
            imported += 1
            created += int(was_created)

        self.stdout.write(self.style.SUCCESS(
            f"Synchronized {imported} recently aired TV shows ({created} new)."
        ))
