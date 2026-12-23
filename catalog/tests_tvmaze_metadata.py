from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from .models import Show
from .tvmaze import TVmazeRequestError, upsert_show


class TVmazeMetadataTests(TestCase):
    def test_upsert_persists_tvmaze_metadata(self):
        show, _ = upsert_show({
            "id": 42, "name": "Metadata Show", "type": "Scripted", "language": "English",
            "status": "Running", "weight": 87.4, "image": {}, "genres": [], "rating": {},
        }, publish=True)
        show.refresh_from_db()
        self.assertEqual(show.show_type, "Scripted")
        self.assertEqual(show.language, "English")
        self.assertEqual(show.tvmaze_status, "Running")
        self.assertEqual(show.popularity, 87.4)

    @patch("catalog.tvmaze.Genre.objects.get_or_create", side_effect=RuntimeError("genre write failed"))
    def test_failed_import_rolls_back_the_new_show(self, _genre_create):
        with self.assertRaises(RuntimeError):
            upsert_show({
                "id": 987, "name": "Atomic Import", "image": {},
                "genres": ["Drama"], "rating": {},
            }, publish=True)
        self.assertFalse(Show.objects.filter(source_name="TVmaze", source_id="987").exists())

    @patch("catalog.management.commands.backfill_tvmaze_metadata.time.sleep")
    @patch("catalog.management.commands.backfill_tvmaze_metadata.fetch_show_strict")
    def test_backfill_updates_only_incomplete_records_and_is_resumable(self, fetch_show, _sleep):
        incomplete = Show.objects.create(title="Needs metadata", slug="needs-metadata", source_name="TVmaze", source_id="12")
        complete = Show.objects.create(title="Complete", slug="complete", source_name="TVmaze", source_id="13", show_type="Scripted", language="English", tvmaze_status="Ended", popularity=1)
        fetch_show.return_value = {"id": 12, "name": "Needs metadata", "type": "Animation", "language": "Japanese", "status": "Running", "weight": 42, "image": {}, "genres": [], "rating": {}}

        call_command("backfill_tvmaze_metadata", stdout=StringIO())
        incomplete.refresh_from_db()
        self.assertEqual(incomplete.show_type, "Animation")
        self.assertEqual(fetch_show.call_count, 1)
        self.assertIsNotNone(incomplete.tvmaze_metadata_checked_at)
        self.assertEqual(Show.objects.get(pk=complete.pk).show_type, "Scripted")

    @patch("catalog.management.commands.backfill_tvmaze_metadata.fetch_show_strict")
    def test_backfill_dry_run_does_not_save(self, fetch_show):
        show = Show.objects.create(title="Dry Run", slug="dry-run", source_name="TVmaze", source_id="14")
        fetch_show.return_value = {"id": 14, "name": "Dry Run", "type": "Documentary", "language": "English", "status": "Ended", "weight": 3, "image": {}, "genres": [], "rating": {}}
        call_command("backfill_tvmaze_metadata", "--dry-run", stdout=StringIO())
        show.refresh_from_db()
        self.assertEqual(show.show_type, "")

    @patch("catalog.management.commands.backfill_tvmaze_metadata.fetch_show_strict")
    def test_backfill_marks_not_found_without_crashing(self, fetch_show):
        show = Show.objects.create(title="Gone", slug="gone", source_name="TVmaze", source_id="404")
        fetch_show.side_effect = TVmazeRequestError(404, "TVmaze returned HTTP 404.")
        call_command("backfill_tvmaze_metadata", stdout=StringIO(), stderr=StringIO())
        show.refresh_from_db()
        self.assertEqual(show.tvmaze_metadata_error, "not_found")
        self.assertIsNotNone(show.tvmaze_metadata_checked_at)
