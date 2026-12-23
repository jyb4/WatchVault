from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .views import error_500


@override_settings(
    DEBUG=False,
    SECURE_SSL_REDIRECT=False,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class SiteShellTests(TestCase):
    def test_missing_page_uses_the_branded_404_template(self):
        response = self.client.get("/not-a-watchvault-page/")

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "errors/404.html")
        self.assertContains(response, "That page is not in WatchVault.", status_code=404)
        self.assertContains(response, "Go to Concierge", status_code=404)

    def test_500_handler_renders_without_database_queries(self):
        request = RequestFactory().get("/forced-test-error/")
        with CaptureQueriesContext(connection) as queries:
            response = error_500(request)

        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "WatchVault hit a temporary problem.", status_code=500)
        self.assertEqual(len(queries), 0)

    def test_signup_redirects_to_the_v2_concierge(self):
        response = self.client.post(reverse("signup"), {
            "username": "new-member",
            "password1": "An-Uncommon-Password-839!",
            "password2": "An-Uncommon-Password-839!",
        })

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)

    def test_login_and_signup_skip_unused_legacy_scripts(self):
        for url_name in ("login", "signup"):
            response = self.client.get(reverse(url_name))
            self.assertNotContains(response, "js/live-search")
            self.assertNotContains(response, "js/home-cards")
            self.assertNotContains(response, "js/async-watchlist")
            self.assertNotContains(response, "data-search-open")
        self.assertEqual(
            self.client.get(reverse("signup")).content.count(b"js/signup-validation"),
            1,
        )
