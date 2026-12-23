import json
from datetime import date
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Show
from .tvmaze import search_discover_shows


def make_show(title, slug, **kwargs):
    defaults = {
        "status": Show.Status.PUBLISHED,
        "poster_url": "https://example.test/poster.jpg",
        "synopsis": "A complete catalog summary.",
        "premiered_on": date(2024, 1, 1),
        "show_type": "Scripted",
    }
    defaults.update(kwargs)
    return Show.objects.create(title=title, slug=slug, **defaults)


@override_settings(
    SECURE_SSL_REDIRECT=False,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class V2DiscoverSearchTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_exact_then_prefix_then_substring_title_ranking(self):
        make_show("Flashpoint", "flashpoint", popularity=999)
        make_show("The Flash", "the-flash", popularity=999)
        make_show("Flash", "flash", popularity=1)

        response = self.client.get(reverse("v2-discover-local-search"), {"q": "flash"}, secure=True)

        self.assertEqual(
            [item["title"] for item in response.json()["results"]],
            ["Flash", "Flashpoint", "The Flash"],
        )

    def test_non_visible_published_show_remains_title_searchable(self):
        make_show(
            "Hidden News Hour", "hidden-news-hour", poster_url="", synopsis="",
            premiered_on=None, show_type="News",
        )

        response = self.client.get(reverse("v2-discover-local-search"), {"q": "hidden"}, secure=True)

        self.assertEqual(response.json()["results"][0]["title"], "Hidden News Hour")

    def test_live_title_endpoint_returns_only_matching_results(self):
        make_show("The Flash", "the-flash")
        make_show("Unrelated Catalog Show", "unrelated-catalog-show")

        response = self.client.get(reverse("v2-discover-local-search"), {"q": "flash"}, secure=True)

        self.assertEqual([item["title"] for item in response.json()["results"]], ["The Flash"])

    def test_discover_template_has_no_legacy_live_results_panel(self):
        response = self.client.get(reverse("v2-discover"), secure=True)

        self.assertContains(response, "data-v2-discover-grid")
        self.assertNotContains(response, "data-v2-discover-live")
        self.assertNotContains(response, "data-v2-discover-results")

    @patch("catalog.views.search_discover_shows")
    def test_local_and_tvmaze_results_are_merged_without_duplicates(self, tvmaze_search):
        make_show("The Flash", "the-flash", source_name="TVmaze", source_id="1")
        tvmaze_search.return_value = [
            {"id": "1", "title": "The Flash", "premiered": "2014-10-07", "poster_url": ""},
            {"id": "2", "title": "Flashpoint", "premiered": "2011-01-01", "poster_url": ""},
        ]

        local = self.client.get(reverse("v2-discover-local-search"), {"q": "flash"}, secure=True).json()["results"]
        external = self.client.get(reverse("v2-discover-tvmaze-search"), {"q": "flash"}, secure=True).json()["results"]

        self.assertEqual([item["title"] for item in local], ["The Flash"])
        self.assertEqual([item["title"] for item in external], ["Flashpoint"])
        self.assertEqual(local[0]["dedupe_key"], "TVmaze:1")

    @patch("catalog.views.search_discover_shows", return_value=[])
    def test_tvmaze_failure_degrades_to_an_empty_supplement(self, _search):
        make_show("The Flash", "the-flash")

        local = self.client.get(reverse("v2-discover-local-search"), {"q": "flash"}, secure=True)
        external = self.client.get(reverse("v2-discover-tvmaze-search"), {"q": "flash"}, secure=True)

        self.assertEqual(local.json()["results"][0]["title"], "The Flash")
        self.assertEqual(external.status_code, 200)
        self.assertEqual(external.json()["results"], [])

    @patch("catalog.tvmaze.urlopen")
    def test_tvmaze_repeated_query_uses_ten_minute_cache(self, urlopen):
        payload = [{"show": {"id": 88, "name": "Cached Title", "image": {}, "rating": {}, "genres": []}}]
        response = MagicMock()
        response.__enter__.return_value = response
        response.__exit__.return_value = False
        urlopen.return_value = response
        with patch("catalog.tvmaze.json.load", return_value=payload):
            self.assertEqual(search_discover_shows("cached title")[0]["title"], "Cached Title")
            self.assertEqual(search_discover_shows(" Cached Title ")[0]["title"], "Cached Title")
        urlopen.assert_called_once()

    @patch("catalog.views.search_discover_shows", side_effect=TimeoutError)
    def test_tvmaze_timeout_degrades_gracefully(self, _search):
        response = self.client.get(reverse("v2-discover-tvmaze-search"), {"q": "flash"}, secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], [])

    @patch("catalog.views.search_discover_shows")
    def test_v2_source_result_imports_and_stays_in_v2(self, tvmaze_search):
        # The endpoint is deliberately separate from old source-show, which
        # keeps V2 navigation isolated from legacy detail pages.
        tvmaze_search.return_value = []
        with patch("catalog.views.fetch_show", return_value={
            "id": 456, "name": "A New Result", "summary": "<p>Summary</p>",
            "image": {}, "genres": [], "rating": {},
        }):
            response = self.client.get(reverse("v2-source-show", args=[456]), secure=True)
        self.assertRedirects(response, reverse("v2-show-detail", args=["a-new-result-456"]), fetch_redirect_response=False)

    @patch("catalog.views.fetch_show")
    def test_v2_source_imports_a_title_longer_than_legacy_slug_limit(self, fetch_show):
        """Long TVmaze titles must not overflow the former 50-character slug."""
        title = "Reborn as a Vending Machine, I Now Wander the Dungeon"
        fetch_show.return_value = {
            "id": 69453,
            "name": title,
            "summary": "<p>A person becomes a vending machine.</p>",
            "image": {},
            "genres": ["Anime"],
            "rating": {},
        }

        response = self.client.get(reverse("v2-source-show", args=[69453]), secure=True)

        show = Show.objects.get(source_name="TVmaze", source_id="69453")
        self.assertEqual(show.title, title)
        self.assertGreater(len(show.title), 50)
        self.assertLessEqual(len(show.slug), 255)
        self.assertRedirects(
            response,
            reverse("v2-show-detail", args=[show.slug]),
            fetch_redirect_response=False,
        )
