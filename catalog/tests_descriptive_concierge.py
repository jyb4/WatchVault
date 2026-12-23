from datetime import date
from hashlib import sha256
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from .models import Genre, Show, ShowEmbedding
from .rag import show_document
from .views import (
    _concierge_keyword_terms, _guide_response_for, _honest_match_line, _hybrid_concierge_candidates,
    _like_reference_title, _requested_guide_genres,
)


@override_settings(
    AI_GUIDE_DAILY_LIMIT=0,
    SECURE_SSL_REDIRECT=False,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class DescriptiveConciergeTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="descriptive", password="test-password")

    def make_show(self, title, **overrides):
        values = {
            "slug": title.lower().replace(" ", "-").replace(":", ""),
            "status": Show.Status.PUBLISHED,
            "poster_url": "https://example.com/poster.jpg",
            "synopsis": "Two brothers travel across the country fighting demons.",
            "premiered_on": date(2005, 9, 13),
            "show_type": "Scripted",
        }
        values.update(overrides)
        return Show.objects.create(title=title, **values)

    def candidate(self, show):
        return SimpleNamespace(
            show=show, show_id=show.pk, source_text=show_document(show), distance=0.2,
            keyword_rank=0.2, hybrid_score=0.5, match_percent=80,
        )

    def guide_patches(self, candidate):
        def support_from_stored_text(_query, constraints, evidence):
            normalized = evidence.casefold()
            return [
                {"constraint": constraint, "supported": constraint in normalized, "phrase": constraint if constraint in normalized else ""}
                for constraint in constraints
            ]

        return (
            patch(
                "catalog.views._cached_query_intent",
                side_effect=lambda query: {"expanded_query": query, "include_terms": [], "exclude_terms": []},
            ),
            patch("catalog.views.create_embedding", return_value=[0.0] * 1536),
            patch("catalog.views._hybrid_concierge_candidates", return_value=[candidate]),
            patch("catalog.views.choose_guide_candidate", return_value=(candidate.show_id, "Matches: catalog summary evidence.")),
            patch("catalog.views.assess_catalog_constraint_support", side_effect=support_from_stored_text),
        )

    def test_plot_description_selects_catalog_candidate(self):
        show = self.make_show("Supernatural")
        patches = self.guide_patches(self.candidate(show))
        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            answer, matches, error, _query, _mode = _guide_response_for(
                self.user, "two brothers fighting demons"
            )
        self.assertFalse(error)
        self.assertEqual([match.show_id for match in matches], [show.pk])
        self.assertIn("Matches:", answer)

    def test_literal_keyword_description_uses_hybrid_candidate_path(self):
        show = self.make_show(
            "Reborn as a Vending Machine", show_type="Animation",
            synopsis="An anime about a vending machine in another world.",
        )
        patches = self.guide_patches(self.candidate(show))
        with patches[0], patches[1], patches[2] as hybrid, patches[3], patches[4]:
            _answer, matches, _error, _query, _mode = _guide_response_for(
                self.user, "an anime about a vending machine"
            )
        self.assertEqual(matches[0].show_id, show.pk)
        self.assertIn("vending machine", hybrid.call_args.args[2])

    def test_or_keyword_search_returns_partial_description_matches(self):
        brothers = self.make_show(
            "Brother Road", synopsis="Two brothers cross the country together.",
        )
        demons = self.make_show(
            "Demon Watch", synopsis="A team investigates demons in a small town.",
        )

        matches = _hybrid_concierge_candidates(
            self.user, "", "two brothers fighting demons", None,
        )

        matched_ids = {match.show_id for match in matches}
        self.assertIn(brothers.pk, matched_ids)
        self.assertIn(demons.pk, matched_ids)
        self.assertTrue(all(match.keyword_rank > 0 for match in matches))

    def test_generic_request_words_and_anime_do_not_become_text_keywords(self):
        terms = _concierge_keyword_terms("something like an anime series to watch about a vending machine")
        self.assertNotIn("something", terms)
        self.assertNotIn("like", terms)
        self.assertNotIn("anime", terms)
        self.assertNotIn("series", terms)
        self.assertNotIn("watch", terms)
        self.assertIn("vending", terms)
        self.assertIn("machine", terms)

    def test_anime_request_uses_genre_filter_instead_of_text_keyword(self):
        anime = Genre.objects.create(name="Anime", slug="anime")
        anime_show = self.make_show("Animated Mystery", synopsis="A mystery unfolds in a new world.")
        anime_show.genres.add(anime)
        other_show = self.make_show("Live Mystery", synopsis="A mystery unfolds in a new world.")

        matches = _hybrid_concierge_candidates(
            self.user, "", "anime mystery", None,
            required_genres=_requested_guide_genres("anime mystery"),
        )

        self.assertEqual([match.show_id for match in matches], [anime_show.pk])
        self.assertNotIn(other_show.pk, [match.show_id for match in matches])

    def test_partial_match_names_missing_explicit_constraint(self):
        show = self.make_show(
            "Brotherhood", synopsis="Two brothers struggle to repair their family.",
        )
        candidate = self.candidate(show)
        patches = self.guide_patches(candidate)

        with patches[0], patches[1], patches[2], patches[3], patches[4]:
            answer, matches, error, _query, _mode = _guide_response_for(
                self.user, "two brothers fighting demons"
            )

        self.assertFalse(error)
        self.assertEqual([match.show_id for match in matches], [show.pk])
        self.assertIn("Closest available match", answer)
        self.assertIn("demons", answer)
        self.assertNotIn("Matches:", answer)

    def test_like_catalog_show_uses_existing_reference_embedding_and_excludes_it(self):
        reference = self.make_show("Supernatural")
        ShowEmbedding.objects.create(
            show=reference, source_text=show_document(reference), content_hash="a" * 64,
            embedding=[0.0] * 1536,
        )
        alternative = self.make_show("Grimm", synopsis="A detective fights supernatural creatures.")
        candidate = self.candidate(alternative)
        patches = self.guide_patches(candidate)
        with patches[0], patch("catalog.views.create_embedding") as embed, patches[2] as hybrid, patches[3], patches[4]:
            _answer, matches, _error, _query, _mode = _guide_response_for(
                self.user, "something like Supernatural"
            )
        embed.assert_not_called()
        self.assertIn(reference.pk, hybrid.call_args.args[4])
        self.assertEqual(matches[0].show_id, alternative.pk)

    @patch("catalog.views.describe_external_show", return_value="A time-travel drama with a serious tone.")
    def test_like_external_show_uses_one_description_then_embedding(self, _describe):
        show = self.make_show("Dark")
        patches = self.guide_patches(self.candidate(show))
        with patches[0], patches[1] as embed, patches[2], patches[3], patches[4]:
            _guide_response_for(self.user, "similar to Unknown Reference Show")
        self.assertEqual(embed.call_args.args[0], "A time-travel drama with a serious tone.")

    @patch("catalog.views._cached_query_intent", return_value={"expanded_query": "impossible request", "include_terms": [], "exclude_terms": []})
    @patch("catalog.views.create_embedding", return_value=[0.0] * 1536)
    @patch("catalog.views._hybrid_concierge_candidates", return_value=[])
    def test_no_candidate_returns_honest_no_strong_match(self, _hybrid, _embed, _intent):
        answer, matches, error, _query, _mode = _guide_response_for(
            self.user, "a musical about an underwater courtroom"
        )
        self.assertFalse(error)
        self.assertEqual(matches, [])
        self.assertIn("could not find a close match", answer)

    def test_rich_embedding_document_includes_type_and_year(self):
        show = self.make_show("Catalog Record", show_type="Animation", premiered_on=date(2022, 1, 1))
        document = show_document(show)
        self.assertIn("Show type: Animation", document)
        self.assertIn("Premiere year: 2022", document)

    @patch("catalog.management.commands.reembed_catalog_visible.create_embedding")
    def test_reembed_dry_run_estimates_without_api_or_writes(self, embed):
        self.make_show("Dry Run Catalog Show")
        output = StringIO()
        call_command("reembed_catalog_visible", "--dry-run", "--limit", "1", stdout=output)
        embed.assert_not_called()
        self.assertFalse(ShowEmbedding.objects.exists())
        self.assertIn("ESTIMATED_COST_USD=", output.getvalue())
        self.assertIn("Dry run", output.getvalue())

    @patch("catalog.management.commands.reembed_catalog_visible.create_embedding")
    def test_reembed_limit_selects_next_stale_record_after_current_one(self, embed):
        current = self.make_show("Current Embedding")
        current_document = show_document(current)
        ShowEmbedding.objects.create(
            show=current, source_text=current_document,
            content_hash=sha256(current_document.encode("utf-8")).hexdigest(),
            embedding=[0.0] * 1536,
        )
        self.make_show("Next Stale Embedding")
        output = StringIO()
        call_command("reembed_catalog_visible", "--dry-run", "--limit", "1", stdout=output)
        embed.assert_not_called()
        self.assertIn("STALE_OR_MISSING=1", output.getvalue())
        self.assertIn("VISIBLE_CANDIDATES=2", output.getvalue())

    def test_like_phrase_parser(self):
        self.assertEqual(_like_reference_title("something like Supernatural"), "Supernatural")
        self.assertEqual(_like_reference_title("similar to Dark?"), "Dark")

    @patch("catalog.views.assess_catalog_constraint_support")
    def test_meaning_support_accepts_evil_supernatural_and_hunting(self, assess):
        show = self.make_show(
            "Supernatural",
            synopsis="Two brothers are hunting down every evil supernatural force they encounter.",
        )
        assess.return_value = [
            {"constraint": "brothers", "supported": True, "phrase": "Two brothers"},
            {"constraint": "fighting", "supported": True, "phrase": "hunting down every evil supernatural force"},
            {"constraint": "demons", "supported": True, "phrase": "evil supernatural force"},
        ]
        line, full_match = _honest_match_line("two brothers fighting demons", self.candidate(show))
        self.assertTrue(full_match)
        self.assertIn("evil supernatural force", line)
        self.assertIn("hunting down every evil supernatural force", line)

    @patch("catalog.views.assess_catalog_constraint_support")
    def test_unsupported_constraint_is_refused(self, assess):
        show = self.make_show("Supernatural", synopsis="Two brothers hunt supernatural forces.")
        assess.return_value = [
            {"constraint": "vending machine", "supported": False, "phrase": ""},
        ]
        line, full_match = _honest_match_line("a vending machine", self.candidate(show))
        self.assertFalse(full_match)
        self.assertIn("does not verify vending machine", line)

    @patch("catalog.views.assess_catalog_constraint_support")
    def test_fabricated_supporting_phrase_is_rejected(self, assess):
        show = self.make_show("Supernatural", synopsis="Two brothers hunt supernatural forces.")
        assess.return_value = [
            {"constraint": "demons", "supported": True, "phrase": "They fight demons in Hell"},
        ]
        line, full_match = _honest_match_line("demons", self.candidate(show))
        self.assertFalse(full_match)
        self.assertIn("does not verify demons", line)
