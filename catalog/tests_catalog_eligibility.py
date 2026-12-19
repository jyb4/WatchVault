from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import CATALOG_PLACEHOLDER_SUMMARY, Show, WatchlistItem
from .views import _concierge_candidate_shows


@override_settings(
    SECURE_SSL_REDIRECT=False,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class CatalogEligibilityTests(TestCase):
    def make_show(self, title, **overrides):
        values = {
            "slug": title.lower().replace(" ", "-"),
            "status": Show.Status.PUBLISHED,
            "poster_url": "https://example.com/poster.jpg",
            "synopsis": "A meaningful WatchVault catalog summary.",
            "premiered_on": date(2024, 1, 1),
            "show_type": "Scripted",
            "language": "",
        }
        values.update(overrides)
        return Show.objects.create(title=title, **values)

    def test_catalog_visible_applies_all_rules_and_does_not_require_language(self):
        eligible = self.make_show("Eligible")
        ineligible = [
            self.make_show("Unpublished", status=Show.Status.DRAFT),
            self.make_show("No Poster", poster_url=""),
            self.make_show("Empty Summary", synopsis="   "),
            self.make_show("Placeholder Summary", synopsis=CATALOG_PLACEHOLDER_SUMMARY),
            self.make_show("No Premiere", premiered_on=None),
            self.make_show("Not Allowed Type", show_type="Reality"),
        ]

        visible_ids = set(Show.objects.catalog_visible().values_list("pk", flat=True))

        self.assertIn(eligible.pk, visible_ids)
        self.assertTrue(all(show.pk not in visible_ids for show in ineligible))

    def test_homepage_rows_exclude_ineligible_catalog_records(self):
        eligible = self.make_show("Homepage Eligible", featured_on_home=True)
        hidden = self.make_show(
            "Homepage Placeholder", featured_on_home=True,
            synopsis=CATALOG_PLACEHOLDER_SUMMARY,
        )

        response = self.client.get(reverse("discover"))
        hero_ids = {show.pk for show in response.context["hero_slides"]}

        self.assertIn(eligible.pk, hero_ids)
        self.assertNotIn(hidden.pk, hero_ids)

    def test_v2_discover_excludes_ineligible_catalog_records(self):
        eligible = self.make_show("V2 Eligible")
        hidden = self.make_show("V2 No Premiere", premiered_on=None)

        response = self.client.get(reverse("v2-discover"))

        self.assertContains(response, eligible.title)
        self.assertNotContains(response, hidden.title)
        self.assertContains(response, reverse("v2-show-detail", args=[eligible.slug]))
        self.assertNotContains(response, "Open profile")
        self.assertNotContains(response, "Ask Concierge")

    def test_concierge_default_candidates_exclude_ineligible_records(self):
        user = get_user_model().objects.create_user(username="concierge-eligibility", password="test-password")
        eligible = self.make_show("Concierge Eligible")
        hidden = self.make_show("Concierge News", show_type="News")

        candidate_ids = set(_concierge_candidate_shows(user, "").values_list("pk", flat=True))

        self.assertIn(eligible.pk, candidate_ids)
        self.assertNotIn(hidden.pk, candidate_ids)

    def test_saved_ineligible_show_stays_in_members_vault(self):
        user = get_user_model().objects.create_user(username="vault-eligibility", password="test-password")
        saved = self.make_show("Saved News", show_type="News")
        WatchlistItem.objects.create(user=user, show=saved)
        self.client.force_login(user)

        response = self.client.get(reverse("v2-watchlist"))

        self.assertContains(response, saved.title)
        self.assertIn(saved.pk, _concierge_candidate_shows(user, "watchlist").values_list("pk", flat=True))
