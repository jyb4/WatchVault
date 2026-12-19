from unittest.mock import patch
from datetime import date, timedelta
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from .models import ExternalSearchCache, Genre, SearchIndexEntry, Show, TasteProfile, WatchlistItem
from .rag import document_hash, show_document
from .tvmaze import search_shows


@override_settings(
    SECURE_SSL_REDIRECT=False,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class CatalogVisibilityTests(TestCase):
    def test_rag_document_contains_only_show_catalog_details(self):
        show = Show.objects.create(
            title="Semantic Show", slug="semantic-show", status=Show.Status.PUBLISHED,
            synopsis="A smart comedy.", network="Example Network",
        )
        show.genres.add(Genre.objects.create(name="Comedy", slug="comedy"))

        document = show_document(show)

        self.assertIn("Title: Semantic Show", document)
        self.assertIn("Genres: Comedy", document)
        self.assertIn("Synopsis: A smart comedy.", document)
        self.assertEqual(len(document_hash(document)), 64)

    def test_ai_guide_requires_sign_in(self):
        response = self.client.get(reverse("semantic-guide"))

        self.assertRedirects(response, f"{reverse('login')}?next={reverse('semantic-guide')}")

    def test_homepage_is_the_ai_concierge_and_discover_keeps_browsing(self):
        user = get_user_model().objects.create_user(username="concierge-member", password="test-password")
        self.client.force_login(user)
        concierge = self.client.get(reverse("home"))
        discover = self.client.get(reverse("discover"))

        self.assertContains(concierge, "What are you in the mood to watch?")
        self.assertContains(concierge, "1-Show Precision Engine")
        self.assertContains(discover, "Latest Releases")

    @patch("catalog.views._guide_response_for")
    def test_ai_guide_cards_are_numbered_catalog_evidence(self, guide_response):
        user = get_user_model().objects.create_user(username="evidence-member", password="test-password")
        first = Show.objects.create(
            title="Evidence One", slug="evidence-one", status=Show.Status.PUBLISHED,
            synopsis="A stored catalog summary for the first recommendation.",
        )
        second = Show.objects.create(
            title="Evidence Two", slug="evidence-two", status=Show.Status.PUBLISHED,
            synopsis="A stored catalog summary for the second recommendation.",
        )
        guide_response.return_value = (
            "- [1] Evidence One: a close match\n- [2] Evidence Two: another close match",
            [SimpleNamespace(show=first, show_id=first.pk), SimpleNamespace(show=second, show_id=second.pk)],
            "", "test query", "new",
        )
        self.client.force_login(user)

        response = self.client.post(reverse("semantic-guide-api"), {"q": "test query"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"].splitlines()[0], "- [1] Evidence One: a close match")
        self.assertIn('id="catalog-evidence-1"', response.json()["cards"])
        self.assertIn('id="catalog-evidence-2"', response.json()["cards"])
        self.assertIn("CATALOG EVIDENCE", response.json()["cards"])
        self.assertIn("stored catalog summary", response.json()["cards"])
        self.assertIn(reverse("v2-show-detail", args=[first.slug]), response.json()["cards"])

    def test_v2_show_detail_keeps_concierge_results_in_v2(self):
        show = Show.objects.create(
            title="V2 Evidence", slug="v2-evidence", status=Show.Status.PUBLISHED,
            synopsis="A show profile rendered inside the concierge design.", external_rating=8.1,
        )

        response = self.client.get(reverse("v2-show-detail", args=[show.slug]))

        self.assertContains(response, "Show profile · WatchVault catalog")
        self.assertContains(response, "V2 Evidence")
        self.assertContains(response, "Back to Concierge")

    def test_v2_watchlist_uses_the_concierge_shell(self):
        user = get_user_model().objects.create_user(username="vault-member", password="test-password")
        self.client.force_login(user)

        response = self.client.get(reverse("v2-watchlist"))

        self.assertContains(response, "vault-member’s saved shows")
        self.assertContains(response, "Your Vault is empty.")
        self.assertContains(response, "Ask WatchVault")

    @patch("catalog.views._guide_response_for")
    def test_chat_vibe_and_favorite_save_a_taste_profile(self, guide_response):
        user = get_user_model().objects.create_user(username="taste-member", password="test-password")
        favorite = Show.objects.create(
            title="Favorite Mystery", slug="favorite-mystery", status=Show.Status.PUBLISHED,
        )
        guide_response.return_value = ("- [1] Pick: a match", [], "", "dark TV shows", "new")
        self.client.force_login(user)

        response = self.client.post(reverse("semantic-guide-api"), {
            "q": "dark TV shows", "vibe": "dark", "favorite_title": "Favorite Mystery", "save_taste": "1",
        })

        profile = TasteProfile.objects.get(user=user)
        self.assertEqual(profile.preferred_vibe, TasteProfile.Vibe.DARK)
        self.assertEqual(profile.favorite_show, favorite)
        self.assertTrue(response.json()["taste_saved"])
        self.assertTrue(response.json()["favorite_found"])
        self.assertIn("dark, atmospheric", guide_response.call_args.args[4])
        self.assertIn("Favorite Mystery", guide_response.call_args.args[4])

    def test_drafts_are_not_visible_in_public_catalog(self):
        Show.objects.create(title="Unpublished Show", slug="unpublished-show")
        response = self.client.get(reverse("show-list"))
        self.assertNotContains(response, "Unpublished Show")

    def test_published_show_is_visible_in_public_catalog(self):
        Show.objects.create(
            title="Published Show", slug="published-show", status=Show.Status.PUBLISHED,
            poster_url="https://example.com/published.jpg", synopsis="A complete catalog summary.",
            premiered_on=date(2024, 1, 1), show_type="Scripted",
        )
        response = self.client.get(reverse("show-list"))
        self.assertContains(response, "Published Show")

    def test_embedding_document_includes_catalog_discovery_tags(self):
        show = Show.objects.create(
            title="Tagged Discovery", slug="tagged-discovery", status=Show.Status.PUBLISHED,
            discovery_tags={"topics": ["time travel", "time loop"], "tones": ["mysterious"]},
        )

        document = show_document(show)

        self.assertIn("Discovery topics: time travel, time loop", document)
        self.assertIn("Tone: mysterious", document)

    @patch("catalog.views.search_tvmaze_shows", return_value=[])
    def test_catalog_search_matches_a_genre(self, _tvmaze_search):
        genre = Genre.objects.create(name="Science-Fiction", slug="science-fiction")
        show = Show.objects.create(
            title="The Signal", slug="the-signal", status=Show.Status.PUBLISHED,
            poster_url="https://example.com/signal.jpg", synopsis="A complete catalog summary.",
            premiered_on=date(2024, 1, 1), show_type="Scripted",
        )
        show.genres.add(genre)
        self.assertContains(self.client.get(reverse("show-list"), {"q": "science"}), "The Signal")

    @patch("catalog.views.search_tvmaze_shows")
    def test_catalog_search_includes_tvmaze_matches_not_in_local_catalog(self, tvmaze_search):
        tvmaze_search.return_value = [{"id": "999", "title": "Unimported Match", "summary": "A show found by TVmaze.", "poster_url": "", "rating": 8.5, "genres": ["Drama"], "source_url": "https://www.tvmaze.com/shows/999/unimported-match"}]
        response = self.client.get(reverse("show-list"), {"q": "unimported"})
        self.assertContains(response, "Unimported Match")
        self.assertContains(response, "Available to add")

    @patch("catalog.views.fetch_show")
    def test_signed_in_member_can_import_a_tvmaze_match_to_watchlist(self, fetch_show):
        user = get_user_model().objects.create_user(
            username="member", password="test-password"
        )
        fetch_show.return_value = {
            "id": 999,
            "name": "Imported on Demand",
            "summary": "A show saved from search.",
            "image": {},
            "premiered": "2026-01-01",
            "rating": {"average": 8.2},
            "genres": ["Drama"],
            "url": "https://www.tvmaze.com/shows/999/imported-on-demand",
        }
        self.client.force_login(user)

        response = self.client.post(reverse("tvmaze-import-watchlist", args=[999]))

        show = Show.objects.get(source_name="TVmaze", source_id="999")
        self.assertRedirects(response, show.get_absolute_url())
        self.assertEqual(show.status, Show.Status.PUBLISHED)
        self.assertFalse(show.featured_on_home)
        self.assertTrue(WatchlistItem.objects.filter(user=user, show=show).exists())

    def test_member_can_create_an_account(self):
        response = self.client.post(
            reverse("signup"),
            {"username": "new-member", "password1": "Secur3-passphrase!", "password2": "Secur3-passphrase!"},
        )

        self.assertRedirects(response, reverse("watchlist"))
        self.assertTrue(get_user_model().objects.filter(username="new-member").exists())

    def test_watchlist_uses_the_signed_in_members_name_and_count(self):
        user = get_user_model().objects.create_user(username="Jordan", password="test-password")
        show = Show.objects.create(title="Saved Show", slug="saved-show", status=Show.Status.PUBLISHED)
        WatchlistItem.objects.create(user=user, show=show)
        self.client.force_login(user)

        response = self.client.get(reverse("watchlist"))

        self.assertContains(response, "Jordan's Watchlist")
        self.assertContains(response, "1</strong><span data-watchlist-saved-label>saved show")

    def test_member_can_track_status_and_progress_for_own_show(self):
        user = get_user_model().objects.create_user(username="viewer", password="test-password")
        show = Show.objects.create(title="Tracked Show", slug="tracked-show", status=Show.Status.PUBLISHED)
        item = WatchlistItem.objects.create(user=user, show=show)
        previous_update = item.last_updated_at
        self.client.force_login(user)

        response = self.client.post(reverse("watchlist-update", args=[show.slug]), {
            "status": WatchlistItem.Status.WATCHING,
            "current_season": "2",
            "current_episode": "4",
        })

        self.assertRedirects(response, show.get_absolute_url())
        item.refresh_from_db()
        self.assertEqual(item.status, WatchlistItem.Status.WATCHING)
        self.assertEqual(item.current_season, 2)
        self.assertEqual(item.current_episode, 4)
        self.assertGreaterEqual(item.last_updated_at, previous_update)

    def test_member_cannot_update_someone_elses_watchlist_item(self):
        owner = get_user_model().objects.create_user(username="owner", password="test-password")
        other_user = get_user_model().objects.create_user(username="other", password="test-password")
        show = Show.objects.create(title="Private Tracking", slug="private-tracking", status=Show.Status.PUBLISHED)
        item = WatchlistItem.objects.create(user=owner, show=show)
        self.client.force_login(other_user)

        response = self.client.post(reverse("watchlist-update", args=[show.slug]), {"status": "completed"})

        self.assertEqual(response.status_code, 404)
        item.refresh_from_db()
        self.assertEqual(item.status, WatchlistItem.Status.PLAN_TO_WATCH)

    def test_tracking_rejects_an_episode_without_a_season(self):
        user = get_user_model().objects.create_user(username="validator", password="test-password")
        show = Show.objects.create(title="Validated Show", slug="validated-show", status=Show.Status.PUBLISHED)
        WatchlistItem.objects.create(user=user, show=show)
        self.client.force_login(user)

        response = self.client.post(reverse("watchlist-update", args=[show.slug]), {
            "status": "watching", "current_episode": "3",
        })

        self.assertEqual(response.status_code, 400)

    @patch("catalog.views.fetch_show_episodes")
    def test_show_detail_displays_public_episode_guide(self, fetch_show_episodes):
        show = Show.objects.create(
            title="Episode Guide", slug="episode-guide", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="401",
        )
        fetch_show_episodes.return_value = [{
            "season": 1, "number": 1, "title": "Pilot", "summary": "The story begins.",
            "airdate": "2026-01-01", "runtime": 45, "image_url": "https://example.com/pilot.jpg",
        }]

        response = self.client.get(show.get_absolute_url())

        self.assertContains(response, "Explore the episode guide")
        self.assertContains(response, "Pilot")
        self.assertContains(response, "Sign in to track")

    @patch("catalog.views.fetch_show_episodes")
    def test_show_detail_uses_seasons_for_calendar_year_groups(self, fetch_show_episodes):
        show = Show.objects.create(
            title="Long Running Guide", slug="long-running-guide", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4011",
        )
        fetch_show_episodes.return_value = [{
            "season": 2007, "number": 10, "title": "Chapter", "summary": "",
            "airdate": "2007-03-01", "runtime": 24, "image_url": "",
        }]

        response = self.client.get(show.get_absolute_url())

        self.assertContains(response, "Season 1")
        self.assertNotContains(response, "Season 2007")

    @patch("catalog.views.fetch_show_episodes")
    def test_show_detail_initially_renders_only_25_episodes(self, fetch_show_episodes):
        show = Show.objects.create(
            title="Paged Guide", slug="paged-guide", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4012",
        )
        fetch_show_episodes.return_value = [{
            "season": 1, "number": number, "title": f"Episode {number}", "summary": "",
            "airdate": "2026-01-01", "runtime": 24, "image_url": "",
        } for number in range(1, 31)]

        response = self.client.get(show.get_absolute_url())

        self.assertContains(response, "Episode 25")
        self.assertNotContains(response, "Episode 26")
        self.assertContains(response, "Load 25 more episodes")

    @patch("catalog.views.fetch_show_episodes")
    def test_tracked_show_still_starts_its_guide_at_episode_one(self, fetch_show_episodes):
        user = get_user_model().objects.create_user(username="first-page-member", password="test-password")
        show = Show.objects.create(
            title="First Page Guide", slug="first-page-guide", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4015",
        )
        WatchlistItem.objects.create(
            user=user, show=show, status=WatchlistItem.Status.WATCHING,
            current_season=1, current_episode=31,
        )
        fetch_show_episodes.return_value = [{
            "season": 1, "number": number, "title": f"Episode {number}", "summary": "",
            "airdate": "2026-01-01", "runtime": 24, "image_url": "",
        } for number in range(1, 42)]
        self.client.force_login(user)

        response = self.client.get(show.get_absolute_url())

        self.assertContains(response, "Episode 1")
        self.assertContains(response, "Episode 25")
        self.assertNotContains(response, "Episode 26")

    @patch("catalog.views.fetch_show_episodes")
    def test_episode_page_finds_an_overall_episode_beyond_first_25(self, fetch_show_episodes):
        user = get_user_model().objects.create_user(username="guide-member", password="test-password")
        show = Show.objects.create(
            title="Finder Guide", slug="finder-guide", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4013",
        )
        fetch_show_episodes.return_value = [{
            "season": 1, "number": number, "title": f"Episode {number}", "summary": "",
            "airdate": "2026-01-01", "runtime": 24, "image_url": "",
        } for number in range(1, 51)]
        self.client.force_login(user)

        response = self.client.get(reverse("episode-page", args=[show.slug]), {"overall": "28"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["episode"]["number"], 28)
        self.assertContains(response, "Episode 28")
        self.assertContains(response, "Set as current")
        self.assertContains(response, "csrfmiddlewaretoken")

    @patch("catalog.views.fetch_show_episodes")
    def test_episode_page_loads_the_next_batch_without_duplicates(self, fetch_show_episodes):
        show = Show.objects.create(
            title="Next Batch Guide", slug="next-batch-guide", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4014",
        )
        fetch_show_episodes.return_value = [{
            "season": 1, "number": number, "title": f"Episode {number}", "summary": "",
            "airdate": "2026-01-01", "runtime": 24, "image_url": "",
        } for number in range(1, 42)]

        response = self.client.get(
            reverse("episode-page", args=[show.slug]), {"season": 1, "offset": 25}
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("Episode 26", payload["html"])
        self.assertNotIn("Episode 25</h3>", payload["html"])
        self.assertEqual(payload["next_offset"], 41)
        self.assertFalse(payload["has_more"])

    @patch("catalog.views.fetch_show_episodes", return_value=[])
    def test_episode_page_offers_a_retryable_error_when_tvmaze_is_unavailable(self, _episodes):
        show = Show.objects.create(
            title="Unavailable Guide", slug="unavailable-guide", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4016",
        )

        response = self.client.get(reverse("episode-page", args=[show.slug]), {"season": 1, "offset": 0})

        self.assertEqual(response.status_code, 503)
        self.assertIn("temporarily unavailable", response.json()["detail"])

    @patch("catalog.views.fetch_show_episodes")
    def test_member_can_set_progress_from_a_verified_episode(self, fetch_show_episodes):
        user = get_user_model().objects.create_user(username="episode-viewer", password="test-password")
        show = Show.objects.create(
            title="Episode Progress", slug="episode-progress", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="402",
        )
        fetch_show_episodes.return_value = [{
            "season": 2, "number": 6, "title": "Chapter Six", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/chapter-six.jpg",
        }]
        self.client.force_login(user)

        response = self.client.post(reverse("watchlist-episode-progress", args=[show.slug]), {"season": "2", "episode": "6"})

        self.assertRedirects(response, show.get_absolute_url())
        item = WatchlistItem.objects.get(user=user, show=show)
        self.assertEqual(item.status, WatchlistItem.Status.WATCHING)
        self.assertEqual((item.current_season, item.current_episode), (2, 6))
        self.assertEqual(item.current_episode_image_url, "https://example.com/chapter-six.jpg")

    @patch("catalog.views.fetch_show_episodes")
    def test_member_can_clear_the_current_episode_by_selecting_it_again(self, fetch_show_episodes):
        user = get_user_model().objects.create_user(username="episode-toggle", password="test-password")
        show = Show.objects.create(
            title="Episode Toggle", slug="episode-toggle", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4020",
        )
        WatchlistItem.objects.create(
            user=user, show=show, status=WatchlistItem.Status.WATCHING,
            current_season=2, current_episode=6, current_episode_image_url="https://example.com/chapter-six.jpg",
        )
        fetch_show_episodes.return_value = [{
            "season": 2, "number": 6, "title": "Chapter Six", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/chapter-six.jpg",
        }]
        self.client.force_login(user)

        response = self.client.post(reverse("watchlist-episode-progress", args=[show.slug]), {"season": "2", "episode": "6"})

        self.assertRedirects(response, show.get_absolute_url())
        item = WatchlistItem.objects.get(user=user, show=show)
        self.assertEqual(item.status, WatchlistItem.Status.WATCHING)
        self.assertIsNone(item.current_season)
        self.assertIsNone(item.current_episode)

    @patch("catalog.views.fetch_show_episodes")
    def test_member_can_map_an_overall_episode_number_to_season_progress(self, fetch_show_episodes):
        user = get_user_model().objects.create_user(username="overall-viewer", password="test-password")
        show = Show.objects.create(
            title="Overall Progress", slug="overall-progress", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4021",
        )
        fetch_show_episodes.return_value = [
            {"season": 2, "number": 1, "title": "Third", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/three.jpg"},
            {"season": 1, "number": 2, "title": "Second", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/two.jpg"},
            {"season": 1, "number": 1, "title": "First", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/one.jpg"},
        ]
        self.client.force_login(user)

        response = self.client.post(
            reverse("watchlist-overall-episode-progress", args=[show.slug]),
            {"overall_episode": "3", "mode": "current"},
        )

        self.assertRedirects(response, show.get_absolute_url())
        item = WatchlistItem.objects.get(user=user, show=show)
        self.assertEqual((item.current_season, item.current_episode), (2, 1))
        self.assertEqual(item.status, WatchlistItem.Status.WATCHING)

    @patch("catalog.views.fetch_show_episodes")
    def test_finished_overall_episode_advances_to_the_next_numbered_episode(self, fetch_show_episodes):
        user = get_user_model().objects.create_user(username="overall-finisher", password="test-password")
        show = Show.objects.create(
            title="Finished Overall", slug="finished-overall", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="4022",
        )
        fetch_show_episodes.return_value = [
            {"season": 1, "number": 1, "title": "First", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/one.jpg"},
            {"season": 2, "number": 1, "title": "Second", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/two.jpg"},
        ]
        self.client.force_login(user)

        response = self.client.post(
            reverse("watchlist-overall-episode-progress", args=[show.slug]),
            {"overall_episode": "1", "mode": "watched"},
        )

        self.assertRedirects(response, show.get_absolute_url())
        item = WatchlistItem.objects.get(user=user, show=show)
        self.assertEqual((item.current_season, item.current_episode), (2, 1))

    @patch("catalog.views.fetch_show_episodes", return_value=[])
    def test_episode_progress_rejects_an_episode_not_returned_by_tvmaze(self, _episodes):
        user = get_user_model().objects.create_user(username="episode-validator", password="test-password")
        show = Show.objects.create(
            title="No Episode", slug="no-episode", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="403",
        )
        self.client.force_login(user)

        response = self.client.post(reverse("watchlist-episode-progress", args=[show.slug]), {"season": "1", "episode": "1"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(WatchlistItem.objects.filter(user=user, show=show).exists())

    def test_home_up_next_only_includes_watching_items_in_update_order(self):
        user = get_user_model().objects.create_user(username="home-viewer", password="test-password")
        older = Show.objects.create(title="Older Progress", slug="older-progress", status=Show.Status.PUBLISHED, poster_url="https://example.com/older.jpg", synopsis="A complete show.")
        newer = Show.objects.create(title="Newer Progress", slug="newer-progress", status=Show.Status.PUBLISHED, poster_url="https://example.com/newer.jpg", synopsis="A complete show.")
        planned = Show.objects.create(title="Planned Only", slug="planned-only", status=Show.Status.PUBLISHED, poster_url="https://example.com/planned.jpg", synopsis="A complete show.")
        WatchlistItem.objects.create(user=user, show=older, status=WatchlistItem.Status.WATCHING, current_season=1, current_episode=2, last_updated_at=timezone.now() - timedelta(days=1))
        WatchlistItem.objects.create(user=user, show=newer, status=WatchlistItem.Status.WATCHING, current_season=3, current_episode=5)
        WatchlistItem.objects.create(user=user, show=planned, status=WatchlistItem.Status.PLAN_TO_WATCH)
        self.client.force_login(user)

        response = self.client.get(reverse("discover"))

        self.assertContains(response, "Continue Watching")
        self.assertContains(response, "S3 · Ep5 - Overall Ep:5")
        self.assertContains(response, "Remove Newer Progress from my watchlist")
        self.assertEqual(
            [item.show.title for item in response.context["continue_watching_items"]],
            ["Newer Progress", "Older Progress"],
        )
        self.assertLess(response.content.find(b"Newer Progress"), response.content.find(b"Older Progress"))

    @patch("catalog.views.fetch_show_episodes")
    def test_mark_watched_advances_to_the_next_episode(self, fetch_show_episodes):
        user = get_user_model().objects.create_user(username="episode-marker", password="test-password")
        show = Show.objects.create(
            title="Advance Progress", slug="advance-progress", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="404",
        )
        WatchlistItem.objects.create(
            user=user, show=show, status=WatchlistItem.Status.WATCHING,
            current_season=1, current_episode=1,
        )
        fetch_show_episodes.return_value = [
            {"season": 1, "number": 1, "title": "Start", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/one.jpg"},
            {"season": 1, "number": 2, "title": "Next", "summary": "", "airdate": "", "runtime": None, "image_url": "https://example.com/two.jpg"},
        ]
        self.client.force_login(user)

        response = self.client.post(reverse("watchlist-mark-watched", args=[show.slug]))

        self.assertRedirects(response, show.get_absolute_url())
        item = WatchlistItem.objects.get(user=user, show=show)
        self.assertEqual((item.current_season, item.current_episode), (1, 2))
        self.assertEqual(item.current_episode_image_url, "https://example.com/two.jpg")

    def test_watchlist_cards_do_not_render_inline_tracking_controls(self):
        user = get_user_model().objects.create_user(username="clean-list", password="test-password")
        show = Show.objects.create(title="Clean Card", slug="clean-card", status=Show.Status.PUBLISHED)
        WatchlistItem.objects.create(
            user=user, show=show, status=WatchlistItem.Status.WATCHING,
            current_season=2, current_episode=7,
        )
        self.client.force_login(user)

        response = self.client.get(reverse("watchlist"))

        self.assertContains(response, "Clean Card")
        self.assertContains(response, 'S2:E7 "Choose an episode"')
        self.assertContains(response, "Overall Ep: 7")
        self.assertContains(response, "Remove Clean Card from my watchlist")
        self.assertNotContains(response, 'name="current_season"')
        self.assertNotContains(response, 'name="status"')

    @patch("catalog.views.search_tvmaze_shows")
    def test_local_search_returns_matching_catalog_shows_without_calling_tvmaze(self, tvmaze_search):
        Show.objects.create(title="The Flash", slug="the-flash", status=Show.Status.PUBLISHED)

        response = self.client.get(reverse("local-search"), {"q": "flash"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["title"], "The Flash")
        tvmaze_search.assert_not_called()

    def test_local_search_never_fills_results_with_unrelated_catalog_shows(self):
        Show.objects.create(title="ABC News Live", slug="abc-news-live", status=Show.Status.PUBLISHED)
        Show.objects.create(title="10's Late News", slug="10s-late-news", status=Show.Status.PUBLISHED)

        response = self.client.get(reverse("local-search"), {"q": "tracker"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], [])

    def test_empty_local_search_returns_curated_trending_titles(self):
        Show.objects.create(title="Alphabetical News", slug="alphabetical-news", status=Show.Status.PUBLISHED)
        Show.objects.create(
            title="Curated Series", slug="curated-series", status=Show.Status.PUBLISHED,
            homepage_trending=True, editorial_priority=20,
        )

        response = self.client.get(reverse("local-search"))

        self.assertEqual([result["title"] for result in response.json()["results"]], ["Curated Series"])
        self.assertEqual(response.json()["results"][0]["source"], "In WatchVault")

    def test_homepage_visible_rows_do_not_repeat_a_show(self):
        for number in range(18):
            Show.objects.create(
                title=f"Homepage Show {number}", slug=f"homepage-show-{number}",
                status=Show.Status.PUBLISHED, featured_on_home=True,
                homepage_trending=5 <= number < 11,
                homepage_discover=number >= 11,
                editorial_priority=18 - number,
                poster_url=f"https://example.com/{number}.jpg", synopsis="A complete show.",
                premiered_on=date(2024, 1, 1), show_type="Scripted",
            )

        response = self.client.get(reverse("discover"))

        hero_ids = {show.pk for show in response.context["hero_slides"]}
        latest_ids = {show.pk for show in response.context["recently_added"]}
        trending_ids = {show.pk for show in response.context["trending"]}
        discover_ids = {show.pk for show in response.context["more_to_discover"]}
        self.assertFalse(hero_ids & latest_ids)
        self.assertFalse(hero_ids & trending_ids)
        self.assertFalse(hero_ids & discover_ids)
        self.assertFalse(latest_ids & trending_ids)
        self.assertFalse(latest_ids & discover_ids)
        self.assertFalse(trending_ids & discover_ids)
        self.assertFalse(Show.objects.filter(pk__in=discover_ids, homepage_discover=False).exists())

    def test_latest_releases_use_episode_airdate_not_search_import_time(self):
        old_search = Show.objects.create(
            title="Old Search Result", slug="old-search-result", status=Show.Status.PUBLISHED,
            poster_url="https://example.com/old.jpg", synopsis="An old show searched today.",
            premiered_on=date(1994, 1, 1), show_type="Scripted", import_updated_at=timezone.now(),
        )
        recent_release = Show.objects.create(
            title="Actually Recent", slug="actually-recent", status=Show.Status.PUBLISHED,
            poster_url="https://example.com/recent.jpg", synopsis="A show with a recently aired episode.",
            premiered_on=date(2024, 1, 1), show_type="Scripted", latest_episode_airdate=timezone.localdate(),
        )

        response = self.client.get(reverse("discover"))

        latest_ids = {show.pk for show in response.context["recently_added"]}
        self.assertIn(recent_release.pk, latest_ids)
        self.assertNotIn(old_search.pk, latest_ids)

    def test_local_search_uses_popular_title_index_for_prefixes(self):
        SearchIndexEntry.objects.create(
            source_name="TVmaze", source_id="13", title="The Flash",
            source_url="https://example.com/the-flash", external_rating=7.6,
        )

        response = self.client.get(reverse("local-search"), {"q": "fla"})

        self.assertEqual(response.json()["results"][0]["title"], "The Flash")

    def test_local_search_does_not_match_only_one_word_of_a_multiword_query(self):
        SearchIndexEntry.objects.create(source_name="TVmaze", source_id="52", title="How to Get Away with Murder")

        response = self.client.get(reverse("local-search"), {"q": "how its made"})

        self.assertEqual(response.json()["results"], [])

    def test_local_search_normalizes_punctuation_in_indexed_titles(self):
        SearchIndexEntry.objects.create(source_name="TVmaze", source_id="999", title="How It's Made")

        response = self.client.get(reverse("local-search"), {"q": "how its made"})

        self.assertEqual(response.json()["results"][0]["title"], "How It's Made")

    @patch("catalog.views.search_tvmaze_shows")
    def test_external_search_excludes_titles_already_imported(self, tvmaze_search):
        Show.objects.create(
            title="The Flash", slug="the-flash", status=Show.Status.PUBLISHED,
            source_name="TVmaze", source_id="1",
        )
        tvmaze_search.return_value = [
            {"id": "1", "title": "The Flash", "poster_url": "", "source_url": "https://example.com/flash"},
            {"id": "2", "title": "Flashpoint", "poster_url": "", "source_url": "https://example.com/flashpoint"},
        ]

        response = self.client.get(reverse("external-search"), {"q": "flash"})

        self.assertEqual(response.json()["results"], [{
            "title": "Flashpoint", "meta": "TV show", "poster": "",
            "url": reverse("source-show", args=[2]), "source": "Available to add",
        }])

    @patch("catalog.views.search_tvmaze_shows")
    def test_external_search_prioritizes_popularity_after_prefix_match(self, tvmaze_search):
        tvmaze_search.return_value = [
            {"id": "1", "title": "Flash Gordon", "poster_url": "", "source_url": "https://example.com/gordon", "rating": 7.0, "weight": 10},
            {"id": "2", "title": "The Flash", "poster_url": "", "source_url": "https://example.com/flash", "rating": 7.6, "weight": 100},
        ]

        response = self.client.get(reverse("external-search"), {"q": "fla"})

        self.assertEqual(response.json()["results"][0]["title"], "The Flash")

    @patch("catalog.views.search_tvmaze_shows")
    def test_external_search_shows_release_year_for_duplicate_titles(self, tvmaze_search):
        tvmaze_search.return_value = [
            {"id": "1", "title": "Tracker", "poster_url": "", "source_url": "https://example.com/tracker-2024", "rating": 7.0, "weight": 100, "premiered": "2024-02-11"},
            {"id": "2", "title": "Tracker", "poster_url": "", "source_url": "https://example.com/tracker-2001", "rating": 7.0, "weight": 10, "premiered": "2001-10-01"},
        ]

        response = self.client.get(reverse("external-search"), {"q": "tracker"})

        self.assertEqual(
            [item["meta"] for item in response.json()["results"]],
            ["TV show · 2024", "TV show · 2001"],
        )

    @patch("catalog.views.search_tvmaze_shows")
    def test_external_search_excludes_titles_already_in_popular_index(self, tvmaze_search):
        SearchIndexEntry.objects.create(source_name="TVmaze", source_id="13", title="The Flash")
        tvmaze_search.return_value = [{
            "id": "13", "title": "The Flash", "poster_url": "",
            "source_url": "https://example.com/the-flash", "rating": 7.6,
        }]

        response = self.client.get(reverse("external-search"), {"q": "flash"})

        self.assertEqual(response.json()["results"], [])

    @patch("catalog.tvmaze.urlopen")
    def test_tvmaze_search_reuses_shared_database_cache(self, urlopen):
        ExternalSearchCache.objects.create(
            query="shared-cache-check",
            results=[{"id": "1", "title": "The Flash", "premiered": "2014-10-07"}],
            expires_at=timezone.now() + timedelta(minutes=5),
        )

        self.assertEqual(search_shows("shared-cache-check"), [{"id": "1", "title": "The Flash", "premiered": "2014-10-07"}])
        urlopen.assert_not_called()
