from django.contrib.auth import login
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
import logging
import re
import hashlib
from difflib import SequenceMatcher
from datetime import timedelta
from types import SimpleNamespace

from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVector
from django.db.models import Case, F, IntegerField, Q, Value, When
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, ListView, TemplateView
from pgvector.django import CosineDistance
from .models import Genre, SearchIndexEntry, Show, ShowEmbedding, TasteProfile, WatchlistItem
from .forms import WatchVaultSignupForm
from .rag import (
    EmbeddingError, assess_catalog_constraint_support, choose_guide_candidate, create_embedding, describe_external_show,
    interpret_discovery_query, show_document,
)
from .tvmaze import (
    discover_search_cache_key, fetch_show, fetch_show_episodes, search_discover_shows,
    search_shows as search_tvmaze_shows, upsert_show,
)


EPISODE_PAGE_SIZE = 25
logger = logging.getLogger("watchvault.concierge.retrieval")

CONCIERGE_VECTOR_LIMIT = 16
CONCIERGE_KEYWORD_LIMIT = 16
CONCIERGE_MIN_SIMILARITY = 0.30
CONCIERGE_MIN_KEYWORD_RANK = 0.04
CONCIERGE_RRF_OFFSET = 40

CONCIERGE_KEYWORD_STOPWORDS = {
    "a", "an", "and", "about", "any", "for", "from", "find", "i", "in", "is", "it", "like", "me", "my",
    "looking", "of", "on", "please", "recommend", "recommendation", "series", "show", "shows", "similar",
    "something", "that", "the", "to", "tv", "two", "under", "want", "watch", "with",
}
CONCIERGE_CONSTRAINT_PHRASES = (
    "time travel", "vending machine", "haunted house", "space exploration",
    "crime thriller", "cozy mystery", "light comedy", "korean romance",
)
CONCIERGE_CONSTRAINT_ALIASES = {
    "anime": {"anime", "animation"},
    "korean": {"korean", "korea"},
}


class ConciergeView(TemplateView):
    """AI-first landing page for the reversible WatchVault V2 experiment."""

    template_name = "catalog/concierge.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_concierge"] = True
        context["concierge_taste_label"] = "Still learning your taste"
        context["concierge_taste_detail"] = "Choose a mood and a favorite show to personalize future picks."
        if self.request.user.is_authenticated:
            profile = TasteProfile.objects.filter(user=self.request.user).first()
            if profile and profile.preferred_vibe:
                context["concierge_taste_label"] = f"Leans {profile.get_preferred_vibe_display().lower()}"
                context["concierge_taste_detail"] = (
                    f"Based on your {profile.get_preferred_vibe_display().lower()} vibe"
                    + (f" and love for {profile.favorite_show.title}." if profile.favorite_show else ".")
                )
        return context

QUERY_GENRE_SIGNALS = {
    "horror": {"horror"},
    "comedy": {"comedy"},
    "crime": {"crime"},
    "drama": {"drama"},
    "fantasy": {"fantasy"},
    "sci-fi": {"science-fiction"},
    "science fiction": {"science-fiction"},
    "thriller": {"thriller"},
    "mystery": {"mystery"},
    "romance": {"romance"},
    "anime": {"anime"},
}

VIBE_PROMPTS = {
    TasteProfile.Vibe.FUNNY: "funny, uplifting comedy shows with an easy-to-enjoy tone",
    TasteProfile.Vibe.DARK: "dark, atmospheric, intense TV shows",
    TasteProfile.Vibe.MYSTERIOUS: "mysterious TV shows with suspense, secrets, or twists",
    TasteProfile.Vibe.ACTION: "fast-paced action and adventure TV shows",
    TasteProfile.Vibe.EMOTIONAL: "emotional, character-driven TV dramas",
    TasteProfile.Vibe.SCARY: "scary horror and thriller TV shows",
}

MOOD_SIGNALS = {
    "dark": {"dark", "murder", "killer", "evil", "violent", "death", "supernatural"},
    "horror": {"horror", "haunted", "demon", "ghost", "monster", "zombie", "vampire", "terror"},
    "funny": {"funny", "comedy", "humor", "humour", "hilarious"},
    "comedy": {"funny", "comedy", "humor", "humour", "hilarious"},
}

ALTERNATIVE_REQUESTS = (
    r"\bmore\b",
    r"\bother(?:s| options| picks)?\b",
    r"\bdifferent(?: ones| shows| picks)?\b",
    r"\bsomething else\b",
    r"\banother(?: one| show| pick)?\b",
    r"\bnot these\b",
    r"\bnot for me\b",
    r"\bnot my (?:thing|taste)\b",
    r"\bnot what (?:i|I)(?:'m| am) looking for\b",
    r"\bi (?:do not|don't|dont) like\b",
    r"\b(?:these|they) (?:are|were)? ?(?:trash|bad|boring)\b",
    r"\b(?:recommendations|picks|shows).{0,24}\b(?:trash|bad|boring)\b",
    r"\bhate (?:these|them)\b",
    r"\bskip (?:these|them)\b",
    r"\b(?:nope|meh|pass)\b",
    r"\btry again\b",
    r"\b(?:anything|something) better\b",
)

REFINEMENT_REQUESTS = (
    r"\bless (?:scary|dark|intense|violent|serious)\b",
    r"\bmore (?:funny|comedic|scary|dark|intense|violent)\b",
    r"\b(?:lighter|darker|funnier|scarier|shorter|longer)\b",
    r"\bmore like\b",
)


def _requested_guide_genres(query):
    normalized_query = query.casefold()
    return set().union(*(
        genres for signal, genres in QUERY_GENRE_SIGNALS.items() if signal in normalized_query
    )) if any(signal in normalized_query for signal in QUERY_GENRE_SIGNALS) else set()


def _cached_query_intent(query):
    """Interpret new free-form requests once, then reuse the safe cached result."""
    key = f"guide-intent:v2:{hashlib.sha256(query.casefold().encode()).hexdigest()}"
    cached = cache.get(key)
    if cached:
        return cached
    try:
        intent = interpret_discovery_query(query)
    except EmbeddingError:
        intent = {"expanded_query": query, "include_terms": [], "exclude_terms": []}
    cache.set(key, intent, timeout=86_400)
    return intent


def _viewer_taste_genres(user):
    items = WatchlistItem.objects.filter(
        user=user,
        status__in=[WatchlistItem.Status.WATCHING, WatchlistItem.Status.COMPLETED],
    ).select_related("show").prefetch_related("show__genres")
    return {
        genre.name.casefold()
        for item in items
        for genre in item.show.genres.all()
    }


def _hybrid_guide_score(match, query, intent=None, taste_genres=None):
    """Combine semantic similarity with explicit genre and mood evidence."""
    normalized_query = query.casefold()
    requested_genres = _requested_guide_genres(query)
    genres = {genre.name.casefold() for genre in match.show.genres.all()}
    semantic_score = max(0, 1 - float(match.distance)) * 0.6 if match.distance is not None else 0
    genre_score = 0.3 if requested_genres.intersection(genres) else 0
    show_text = match.source_text.casefold()
    mood_words = set().union(*(
        words for signal, words in MOOD_SIGNALS.items() if signal in normalized_query
    )) if any(signal in normalized_query for signal in MOOD_SIGNALS) else set()
    mood_score = 0.1 if any(word in show_text for word in mood_words) else 0
    discovery_tags = match.show.discovery_tags if isinstance(match.show.discovery_tags, dict) else {}
    tag_text = " ".join(
        str(tag) for group in (discovery_tags.get("topics", []), discovery_tags.get("tones", []))
        for tag in group
    ).casefold()
    include_terms = (intent or {}).get("include_terms", [])
    exclude_terms = (intent or {}).get("exclude_terms", [])
    direct_match_score = min(.18, .04 * sum(
        term.casefold() in f"{show_text} {tag_text}" for term in include_terms if len(term) > 2
    ))
    exclusion_penalty = min(.24, .06 * sum(
        term.casefold() in f"{show_text} {tag_text}" for term in exclude_terms if len(term) > 2
    ))
    taste_score = .07 if taste_genres and genres.intersection(taste_genres) else 0
    return semantic_score + genre_score + mood_score + direct_match_score + taste_score - exclusion_penalty


def _grounded_guide_fallback(query, match):
    """Keep a useful, factual concierge result available if writing AI is down."""
    show = match.show
    genres = ", ".join(show.genres.values_list("name", flat=True)[:3]) or "TV series"
    rating = f" It is rated {show.external_rating}/10 in the catalog." if show.external_rating else ""
    return f"- [1] {show.title}: Its {genres} catalog record is the strongest available match for “{query[:120]}”.{rating}"


def signup(request):
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if request.method == "POST":
        form = WatchVaultSignupForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            if url_has_allowed_host_and_scheme(next_url, {request.get_host()}):
                return redirect(next_url)
            return redirect("home")
    else:
        form = WatchVaultSignupForm()
    return render(request, "registration/signup.html", {"form": form, "next": next_url, "is_auth_page": True})


def _error_page(request, template_name, status, heading, message):
    """Render a safe, database-free public error page."""
    return render(request, template_name, {"heading": heading, "message": message}, status=status)


def error_400(request, exception=None):
    return _error_page(request, "errors/400.html", 400, "That request did not work.", "Try again from WatchVault.")


def error_403(request, exception=None):
    return _error_page(request, "errors/403.html", 403, "You do not have access to this page.", "Sign in with the right account or return to the concierge.")


def error_404(request, exception=None):
    return _error_page(request, "errors/404.html", 404, "That page is not in WatchVault.", "Try the concierge or browse the catalog.")


def error_500(request):
    return _error_page(request, "errors/500.html", 500, "WatchVault hit a temporary problem.", "Nothing was changed. Please try again in a moment.")


def _guide_search_plan(query, context_query):
    """Use free, predictable rules to understand common in-chat follow-ups."""
    context_query = context_query.strip()[:300]
    if not context_query:
        return query, "new"

    normalized_query = query.casefold()
    normalized_context = context_query.casefold()
    query_genres = {signal for signal in QUERY_GENRE_SIGNALS if signal in normalized_query}
    context_genres = {signal for signal in QUERY_GENRE_SIGNALS if signal in normalized_context}
    if query_genres and not query_genres.issubset(context_genres):
        return query, "new"
    if any(re.search(pattern, normalized_query) for pattern in REFINEMENT_REQUESTS):
        return f"{context_query}. Preference: {query}", "refine"
    if any(re.search(pattern, normalized_query) for pattern in ALTERNATIVE_REQUESTS):
        return context_query, "alternatives"
    return query, "new"


def _concierge_candidate_shows(user, scope):
    """Keep public recommendations curated without hiding a member's own Vault."""
    if scope == "watchlist":
        return Show.objects.filter(saved_by__user=user).distinct()
    if scope == "watching":
        return Show.objects.filter(
            saved_by__user=user,
            saved_by__status=WatchlistItem.Status.WATCHING,
        ).distinct()
    return Show.objects.catalog_visible()


def _like_reference_title(query):
    match = re.search(r"\b(?:something\s+)?(?:like|similar\s+to)\s+['\"“”]?(.+?)['\"“”]?[?.!]*$", query, re.I)
    return match.group(1).strip()[:180] if match else ""


def _like_reference(query):
    """Resolve an in-catalog reference, or make one short external retrieval hint."""
    title = _like_reference_title(query)
    if not title:
        return None, "", None
    reference = Show.objects.catalog_visible().filter(title__iexact=title).first()
    if reference is None:
        reference = Show.objects.catalog_visible().filter(title__icontains=title).order_by(
            F("popularity").desc(nulls_last=True), "title"
        ).first()
    if reference:
        embedding = ShowEmbedding.objects.filter(show=reference).only("embedding", "source_text").first()
        return reference, (embedding.source_text if embedding else show_document(reference)), (
            embedding.embedding if embedding else None
        )
    return None, describe_external_show(title), None


def _concierge_keyword_terms(query):
    """Keep only meaningful natural-language terms for a cheap OR tsquery."""
    return [
        term for term in _normalized_words(query)
        if len(term) > 2 and term not in CONCIERGE_KEYWORD_STOPWORDS and term != "anime"
    ][:12]


def _request_constraints(query):
    """Extract explicit user requirements without asking a model to infer facts."""
    words = _normalized_words(query)
    reference_words = set(_normalized_words(_like_reference_title(query)))
    constraints = []
    consumed = set()
    for phrase in CONCIERGE_CONSTRAINT_PHRASES:
        phrase_words = phrase.split()
        if all(word in words for word in phrase_words):
            constraints.append(phrase)
            consumed.update(phrase_words)
    for word in words:
        if word in consumed or word in reference_words or word in CONCIERGE_KEYWORD_STOPWORDS or len(word) <= 2:
            continue
        # Generic request language is never a claim about the candidate.
        if word in {"looking", "find", "give", "have", "need", "tell", "tonight"}:
            continue
        if word not in constraints:
            constraints.append(word)
    return constraints[:8]


def _catalog_evidence_text(match):
    """Return the exact persisted text eligible to support a recommendation."""
    show = match.show
    genres = ", ".join(show.genres.values_list("name", flat=True))
    tags = show.discovery_tags if isinstance(show.discovery_tags, dict) else {}
    tag_text = ", ".join(
        str(item) for group in (tags.get("topics", []), tags.get("tones", [])) for item in group
    )
    return "\n".join((
        f"Title: {show.title}",
        f"Summary: {show.synopsis or ''}",
        f"Genres: {genres}",
        f"Discovery tags: {tag_text}",
    ))


def _normalized_evidence(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def _verified_constraint_support(query, constraints, evidence):
    """Accept a model support claim only when its quoted phrase is stored."""
    try:
        claims = assess_catalog_constraint_support(query, constraints, evidence)
    except EmbeddingError:
        # Fail closed: a support claim cannot be made without verified evidence.
        return {}
    evidence_normalized = _normalized_evidence(evidence)
    verified = {}
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        constraint = str(claim.get("constraint") or "").strip().casefold()
        phrase = str(claim.get("phrase") or "").strip()
        if (
            constraint in constraints
            and claim.get("supported") is True
            and phrase
            and _normalized_evidence(phrase) in evidence_normalized
        ):
            verified[constraint] = phrase
    return verified


def _honest_match_line(query, match):
    """Return a factual full or clearly-labelled partial match explanation."""
    constraints = _request_constraints(query)
    if not constraints:
        return "Matches: its catalog record is the closest available fit.", True
    evidence = _catalog_evidence_text(match)
    support_phrases = _verified_constraint_support(query, constraints, evidence)
    supported = [item for item in constraints if item in support_phrases]
    missing = [item for item in constraints if item not in supported]
    if not supported and len(constraints) > 1:
        return "", False
    if missing:
        support_text = "; ".join(
            f"“{support_phrases[item]}” supports {item}" for item in supported
        ) if supported else "a related catalog record"
        return (
            f"Closest available match: {support_text}, "
            f"but its catalog record does not verify {', '.join(missing)}.",
            False,
        )
    support_text = "; ".join(
        f"“{support_phrases[item]}” supports {item}" for item in supported
    )
    return f"Matches: {support_text}.", True


def _hybrid_concierge_candidates(
    user, scope, query_text, query_embedding, exclude_show_ids=(), required_genres=()
):
    """Fuse bounded vector and literal-keyword candidate queries in PostgreSQL."""
    shows = _concierge_candidate_shows(user, scope).exclude(pk__in=exclude_show_ids)
    if required_genres:
        genre_filter = Q()
        for genre_name in required_genres:
            genre_filter |= Q(genres__name__iexact=genre_name)
        shows = shows.filter(genre_filter).distinct()
    vector_matches = []
    if query_embedding is not None:
        vector_matches = list(
            ShowEmbedding.objects.filter(show__in=shows)
            .select_related("show").prefetch_related("show__genres")
            .annotate(distance=CosineDistance("embedding", query_embedding))
            .filter(distance__lte=1 - CONCIERGE_MIN_SIMILARITY)
            .order_by("distance")[:CONCIERGE_VECTOR_LIMIT]
        )
    keyword_terms = _concierge_keyword_terms(query_text)
    search_vector = SearchVector("title", weight="A") + SearchVector("synopsis", weight="B")
    keyword_matches = []
    if keyword_terms:
        # The terms are generated from word characters only. OR semantics find
        # descriptions naturally, while keyword_hits rewards candidates that
        # satisfy more of the request without loading the catalog into Python.
        search_query = SearchQuery(" OR ".join(keyword_terms), search_type="websearch")
        keyword_hits = sum(
            (
                Case(
                    When(Q(title__icontains=term) | Q(synopsis__icontains=term), then=Value(1)),
                    default=Value(0), output_field=IntegerField(),
                )
                for term in keyword_terms
            ),
            Value(0),
        )
        # Preserve OR recall, but let an explicitly requested multi-word
        # concept (for example "vending machine") outrank one isolated word.
        phrase_bonus = sum(
            (
                Case(
                    When(Q(title__icontains=phrase) | Q(synopsis__icontains=phrase), then=Value(2)),
                    default=Value(0), output_field=IntegerField(),
                )
                for phrase in CONCIERGE_CONSTRAINT_PHRASES
                if all(word in keyword_terms for word in phrase.split())
            ),
            Value(0),
        )
        keyword_matches = list(
            shows.annotate(
                keyword_rank=SearchRank(search_vector, search_query),
                keyword_hits=keyword_hits + phrase_bonus,
            )
            .filter(keyword_rank__gt=0)
            .prefetch_related("genres")
            .order_by("-keyword_hits", "-keyword_rank", "title")[:CONCIERGE_KEYWORD_LIMIT]
        )
    merged = {}
    for rank, match in enumerate(vector_matches, start=1):
        merged[match.show_id] = SimpleNamespace(
            show=match.show,
            show_id=match.show_id,
            source_text=match.source_text,
            distance=float(match.distance),
            keyword_rank=0.0,
            rank_fusion_score=1 / (CONCIERGE_RRF_OFFSET + rank),
        )
    for rank, show in enumerate(keyword_matches, start=1):
        match = merged.get(show.pk)
        if match is None:
            match = SimpleNamespace(
                show=show,
                show_id=show.pk,
                source_text=show_document(show),
                distance=None,
                keyword_rank=float(show.keyword_rank),
                rank_fusion_score=0.0,
            )
            merged[show.pk] = match
        match.keyword_rank = max(match.keyword_rank, float(show.keyword_rank))
        match.rank_fusion_score += 1 / (CONCIERGE_RRF_OFFSET + rank)
    ranked = []
    for match in merged.values():
        match.hybrid_score = match.rank_fusion_score + _hybrid_guide_score(match, query_text)
        match.match_percent = max(1, min(99, round(match.hybrid_score * 100)))
        ranked.append(match)
    return sorted(ranked, key=lambda match: match.hybrid_score, reverse=True)


def _guide_response_for(user, query, context_query="", shown_ids=None, preference_context="", scope=""):
    """Build a guarded, catalog-only AI Guide response for one member."""
    matches = []
    error = ""
    answer = ""
    search_query = query
    mode = "new"
    shown_ids = shown_ids or []
    intent = {"expanded_query": query, "include_terms": [], "exclude_terms": []}
    if query:
        if len(query) < 3:
            error = "Use at least three characters so WatchVault can understand the request."
        elif len(query) > 300:
            error = "Keep your question under 300 characters."
        elif (
            settings.AI_GUIDE_DAILY_LIMIT > 0
            and cache.get(f"ai-guide:{user.pk}:{timezone.localdate().isoformat()}", 0) >= settings.AI_GUIDE_DAILY_LIMIT
        ):
            error = "AI Guide is unavailable right now. Please try again tomorrow."
        else:
            try:
                search_query, mode = _guide_search_plan(query, context_query)
                if mode == "new":
                    intent = _cached_query_intent(search_query)
                    search_query = intent["expanded_query"] or search_query
                if preference_context and mode == "new":
                    search_query = f"{search_query}. Viewer taste: {preference_context}"
                reference_show, reference_text, reference_embedding = _like_reference(query)
                query_embedding = (
                    reference_embedding
                    if reference_embedding is not None
                    else create_embedding(reference_text or search_query)
                )
                required_genres = _requested_guide_genres(
                    context_query if mode != "new" else search_query
                )
                excluded_show_ids = set(shown_ids)
                if reference_show:
                    excluded_show_ids.add(reference_show.pk)
                if mode != "new" and shown_ids:
                    excluded_show_ids.update(shown_ids)
                elif not scope:
                    excluded_show_ids.update(WatchlistItem.objects.filter(
                        user=user,
                        status__in=[WatchlistItem.Status.COMPLETED, WatchlistItem.Status.DROPPED],
                    ).values_list("show_id", flat=True))
                candidates = _hybrid_concierge_candidates(
                    user, scope, reference_text or search_query, query_embedding,
                    excluded_show_ids, required_genres,
                )
                taste_genres = _viewer_taste_genres(user)
                for candidate in candidates:
                    candidate.hybrid_score += _hybrid_guide_score(
                        candidate, search_query, intent, taste_genres
                    )
                candidates.sort(key=lambda candidate: candidate.hybrid_score, reverse=True)
                if candidates:
                    try:
                        chosen_id, _model_match_line = choose_guide_candidate(search_query, candidates[:8])
                        chosen = next((candidate for candidate in candidates if candidate.show_id == chosen_id), None)
                        if chosen is None:
                            answer = "WatchVault could not find a strong enough match in the current catalog."
                        else:
                            match_line, is_full_match = _honest_match_line(query, chosen)
                            if not match_line:
                                answer = (
                                    "WatchVault could not find a strong enough match for every part of that request "
                                    "in the current catalog."
                                )
                            else:
                                matches = [chosen]
                                answer = f"- [1] {chosen.show.title}: {match_line}"
                            logger.info(
                                "concierge_retrieval selected_show_id=%s full_match=%s vector_distance=%s keyword_rank=%.4f hybrid_score=%.4f",
                                chosen.show_id, is_full_match,
                                "n/a" if chosen.distance is None else f"{chosen.distance:.4f}",
                                chosen.keyword_rank, chosen.hybrid_score,
                            )
                        usage_key = f"ai-guide:{user.pk}:{timezone.localdate().isoformat()}"
                        cache.add(usage_key, 0, timeout=172800)
                        cache.incr(usage_key)
                    except EmbeddingError:
                        # A ranking is still preferable to a blank chat when the
                        # model chooser is temporarily unavailable.
                        matches = [candidates[0]]
                        answer = _grounded_guide_fallback(search_query, candidates[0])
                elif scope == "watching":
                    answer = "You do not have an in-progress show with catalog data to continue yet."
                elif scope == "watchlist":
                    answer = "Your Watch Vault does not have a saved show with catalog data to pick from yet."
                elif mode == "alternatives":
                    answer = "You’ve seen the current matches for this search in WatchVault. Try a related mood or a new genre as the catalog grows."
                elif mode == "refine":
                    answer = "WatchVault does not have more unseen matches for that refinement yet. Try a new mood or genre."
                else:
                    answer = "WatchVault could not find a close match in the current catalog. Try a different mood or genre."
            except EmbeddingError as exception:
                error = str(exception)
    return answer, matches, error, (search_query if query and not error else query), (mode if query and not error else "new")


def _favorite_show_for_title(title):
    """Resolve an optional favorite-show chat reply without importing anything new."""
    title = title.strip()[:255]
    if not title:
        return None
    exact = Show.objects.filter(status=Show.Status.PUBLISHED, title__iexact=title).first()
    if exact:
        return exact
    return Show.objects.filter(status=Show.Status.PUBLISHED, title__icontains=title).order_by(
        F("external_rating").desc(nulls_last=True), "title"
    ).first()


def _taste_context(vibe="", favorite_title="", profile=None):
    """Create a concise retrieval hint from an explicit chat choice or saved profile."""
    selected_vibe = vibe if vibe in VIBE_PROMPTS else (profile.preferred_vibe if profile else "")
    parts = [VIBE_PROMPTS[selected_vibe]] if selected_vibe else []
    favorite = _favorite_show_for_title(favorite_title) if favorite_title else (profile.favorite_show if profile else None)
    if favorite:
        parts.append(f"similar in tone to {favorite.title}")
    elif favorite_title:
        parts.append(f"similar in tone to {favorite_title[:120]}")
    return "; ".join(parts), selected_vibe, favorite


@login_required
def semantic_guide(request):
    """Retain the legacy URL without presenting AI chat as its own page."""
    return redirect("home")


@login_required
@require_POST
def semantic_guide_api(request):
    query = request.POST.get("q", "").strip()
    context_query = request.POST.get("context_query", "").strip()
    shown_ids = [int(value) for value in request.POST.get("shown_ids", "").split(",") if value.isdigit()][:100]
    vibe = request.POST.get("vibe", "").strip()
    favorite_title = request.POST.get("favorite_title", "").strip()
    save_taste = request.POST.get("save_taste") == "1"
    scope = request.POST.get("scope", "").strip()
    if scope not in {"", "watchlist", "watching"}:
        return HttpResponseBadRequest("Choose a valid WatchVault scope.")
    profile = TasteProfile.objects.filter(user=request.user).select_related("favorite_show").first()
    preference_context, selected_vibe, favorite_show = _taste_context(vibe, favorite_title, profile)
    if save_taste and selected_vibe:
        profile, _created = TasteProfile.objects.get_or_create(user=request.user)
        profile.preferred_vibe = selected_vibe
        profile.favorite_show = favorite_show
        profile.save(update_fields=("preferred_vibe", "favorite_show", "updated_at"))
    answer, matches, error, topic_query, mode = _guide_response_for(
        request.user, query, context_query, shown_ids, preference_context, scope
    )
    cards = "".join(
        render_to_string(
            "catalog/partials/guide_result_row.html",
            {
                "show": match.show,
                "evidence_number": index,
                "recommendation": answer,
                "card_recommendation": re.sub(r"^\s*(?:[-*•]\s*)?\[\d+\]\s*", "", answer),
                "match_percent": getattr(
                    match, "match_percent", max(1, min(99, round((1 - float(match.distance)) * 100)))
                ),
                "telemetry": _guide_card_telemetry(match.show),
            },
            request=request,
        )
        for index, match in enumerate(matches, start=1)
    )
    return JsonResponse({
        "answer": answer,
        "cards": cards,
        "error": error,
        "topic_query": topic_query,
        "mode": mode,
        "show_ids": [match.show_id for match in matches],
        "taste_saved": bool(save_taste and selected_vibe),
        "favorite_found": bool(favorite_show),
    })


def _guide_card_telemetry(show):
    """Use cached TVmaze episode data only; never delay a chat response for display telemetry."""
    episodes = cache.get(f"tvmaze-show-episodes:{show.source_id}") if show.source_id else None
    runtimes = [entry.get("runtime") for entry in (episodes or []) if entry.get("runtime")]
    return {
        "episode_count": len(episodes) if episodes else None,
        "runtime": runtimes[0] if runtimes else None,
    }


def _search_result(show):
    return {
        "title": show.title,
        "meta": f"TV · {show.premiered_on.year}" if show.premiered_on else "TV series",
        "poster": show.card_poster_url or show.poster_url,
        "url": show.get_absolute_url(),
        "source": "In WatchVault",
    }


def _v2_search_result(show):
    """A V2-only search result that never sends a visitor into the legacy UI."""
    return {
        "title": show.title,
        "meta": f"TV show · {show.premiered_on.year}" if show.premiered_on else "TV show",
        "poster": show.card_poster_url or show.poster_url,
        "url": reverse("v2-show-detail", args=[show.slug]),
        "source": "In WatchVault",
        "dedupe_key": f"TVmaze:{show.source_id}" if show.source_name == "TVmaze" and show.source_id else f"local:{show.pk}",
    }


def _normalized_words(value):
    value = re.sub(r"['’]", "", (value or "").casefold())
    return re.findall(r"[a-z0-9]+", value)


def _ordered_word_match_count(title_words, query_words):
    position = 0
    matched_words = 0
    for query_word in query_words:
        while position < len(title_words) and not title_words[position].startswith(query_word):
            position += 1
        if position == len(title_words):
            break
        matched_words += 1
        position += 1
    return matched_words


def _match_score(title, query, rating=0, popularity_boost=0, weight=0):
    """Rank title relevance first, then TVmaze popularity and rating."""
    title_words = _normalized_words(title)
    query_words = _normalized_words(query)
    if not title_words or not query_words:
        return 0

    title_text = " ".join(title_words)
    query_text = " ".join(query_words)
    if title_text == query_text:
        relevance = 1_000_000
    else:
        matched_words = _ordered_word_match_count(title_words, query_words)
        if matched_words == len(query_words):
            relevance = 900_000
        else:
            similarity = SequenceMatcher(None, query_text, title_text).ratio()
            if similarity < 0.72:
                return 0
            relevance = 100_000 + int(similarity * 10_000)

    return relevance + int(float(weight or 0) * 100) + int(float(rating or 0) * 10) + popularity_boost


def _title_match_bucket(title, query):
    """Return exact, prefix, or substring priority for title-only V2 search."""
    title_text = " ".join(_normalized_words(title))
    query_text = " ".join(_normalized_words(query))
    if not title_text or not query_text:
        return None
    if title_text == query_text:
        return 0
    if title_text.startswith(query_text):
        return 1
    if query_text in title_text:
        return 2
    return None


def _v2_title_matches(query, *, limit=8):
    """Bounded, title-index-backed local lookup for the V2 Discover overlay."""
    return (
        Show.objects.filter(status=Show.Status.PUBLISHED, title__icontains=query)
        .annotate(
            _title_bucket=Case(
                When(title__iexact=query, then=Value(0)),
                When(title__istartswith=query, then=Value(1)),
                default=Value(2),
                output_field=IntegerField(),
            )
        )
        .prefetch_related("genres")
        .order_by("_title_bucket", F("popularity").desc(nulls_last=True), F("external_rating").desc(nulls_last=True), "title")[:limit]
    )


def _v2_search_rate_allowed(request, scope, *, limit=30, window=60):
    """Small cache-backed guard; no new service or persistent request log needed."""
    identity = request.session.session_key or request.META.get("REMOTE_ADDR", "anonymous")
    identity_hash = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    key = f"v2-discover-rate:{scope}:{identity_hash}"
    if cache.add(key, 1, timeout=window):
        return True
    try:
        return cache.incr(key) <= limit
    except ValueError:
        return False


def _v2_tvmaze_rate_allowed():
    """Keep uncached calls within TVmaze's documented pacing window."""
    key = "v2-discover-tvmaze-calls"
    if cache.add(key, 1, timeout=10):
        return True
    try:
        return cache.incr(key) <= 20
    except ValueError:
        return False


def _v2_external_search_results(query, *, limit=5):
    """TVmaze supplements local title hits; outages intentionally return no extras."""
    normalized_query = " ".join(query.casefold().split())
    cached = cache.get(discover_search_cache_key(normalized_query))
    if len(query) < 2 or (cached is None and not _v2_tvmaze_rate_allowed()):
        return []
    try:
        tvmaze_matches = cached if cached is not None else search_discover_shows(query)
    except (TimeoutError, OSError, ValueError):
        # The live UI must keep its local matches when a provider fails.
        return []
    matching = []
    for show in tvmaze_matches:
        bucket = _title_match_bucket(show.get("title", ""), query)
        if bucket is not None:
            matching.append((bucket, -float(show.get("weight") or 0), -float(show.get("rating") or 0), show))
    matching.sort(key=lambda item: item[:3])
    candidate_ids = [item[3]["id"] for item in matching if item[3].get("id")]
    local_ids = set(
        Show.objects.filter(
            status=Show.Status.PUBLISHED, source_name="TVmaze", source_id__in=candidate_ids,
        ).values_list("source_id", flat=True)
    )
    return [
        {
            "id": show["id"],
            "title": show["title"],
            "meta": f"TV show · {show['premiered'][:4]}" if show.get("premiered", "")[:4].isdigit() else "TV show",
            "poster": show.get("poster_url", ""),
            "url": reverse("v2-source-show", args=[int(show["id"])]),
            "source": "Available to add",
            "dedupe_key": f"TVmaze:{show['id']}",
        }
        for _bucket, _weight, _rating, show in matching
        if show.get("id") and show["id"] not in local_ids
    ][:limit]


def v2_discover_local_search(request):
    query = request.GET.get("q", "").strip()
    if len(query) < 2 or not _v2_search_rate_allowed(request, "local"):
        return JsonResponse({"query": query, "results": []})
    return JsonResponse({"query": query, "results": [_v2_search_result(show) for show in _v2_title_matches(query)]})


def v2_discover_tvmaze_search(request):
    query = request.GET.get("q", "").strip()
    if len(query) < 2 or not _v2_search_rate_allowed(request, "tvmaze"):
        return JsonResponse({"query": query, "results": []})
    return JsonResponse({"query": query, "results": _v2_external_search_results(query)})


def _index_result(entry):
    return {
        "title": entry.title,
        "meta": "TV show",
        "poster": entry.poster_url,
        "url": reverse("source-show", args=[int(entry.source_id)]),
        "source": "Available to add",
    }


def _index_match_score(entry, query):
    return max(
        _match_score(candidate, query, entry.external_rating, entry.popularity_boost)
        for candidate in [entry.title, *(entry.aliases or [])]
    )


def _episode_groups(_show, episodes):
    """Attach stable TVMaze season groups to the episode guide."""
    season_values = sorted({entry["season"] for entry in episodes})
    year_based_seasons = bool(season_values) and all(
        1900 <= season <= timezone.localdate().year + 1 for season in season_values
    )
    display_seasons = {
        season: index if year_based_seasons else season
        for index, season in enumerate(season_values, start=1)
    }
    for overall_number, entry in enumerate(
        sorted(episodes, key=lambda entry: (entry["season"], entry["number"])), start=1
    ):
        entry["overall_number"] = overall_number
        entry["display_season"] = display_seasons[entry["season"]]
    groups = []
    groups_by_key = {}
    for entry in episodes:
        key, label = f"season-{entry['season']}", f"Season {entry['display_season']}"
        entry["group_key"] = key
        entry["group_label"] = label
        if key not in groups_by_key:
            groups_by_key[key] = {"key": key, "label": label, "episodes": []}
            groups.append(groups_by_key[key])
        groups_by_key[key]["episodes"].append(entry)
    return groups


def _episode_progress_label(show, episodes, season, episode):
    _episode_groups(show, episodes)
    matching_episode = next((entry for entry in episodes if entry["season"] == season and entry["number"] == episode), None)
    return matching_episode["group_label"] if matching_episode else "Episode guide"


def local_search(request):
    """Return catalog matches immediately, without waiting for an external service."""
    query = request.GET.get("q", "").strip()
    local_shows = Show.objects.filter(status=Show.Status.PUBLISHED)
    if query:
        local_shows = local_shows.filter(Q(title__icontains=query)).distinct()
        local_shows = local_shows.order_by("-external_rating", "title")[:8]
    else:
        curated_shows = local_shows.filter(homepage_trending=True).order_by(
            "-editorial_priority", F("external_rating").desc(nulls_last=True), "title"
        )
        local_shows = curated_shows if curated_shows.exists() else local_shows.filter(
            featured_on_home=True
        ).order_by("-editorial_priority", F("external_rating").desc(nulls_last=True), "title")
        local_shows = local_shows[:8]
    ranked_results = [
        (_search_result(show), score)
        for show in Show.objects.filter(status=Show.Status.PUBLISHED)
        if (score := _match_score(show.title, query, show.external_rating))
    ]
    imported_source_ids = {
        (show.source_name, show.source_id)
        for show in local_shows
        if show.source_name and show.source_id
    }
    index_entries = SearchIndexEntry.objects.all()
    if query:
        index_entries = [
            entry for entry in index_entries
            if _index_match_score(entry, query)
        ]
    else:
        index_entries = []
    for entry in index_entries:
        if (entry.source_name, entry.source_id) not in imported_source_ids:
            ranked_results.append((
                _index_result(entry),
                _index_match_score(entry, query),
            ))
    ranked_results.sort(key=lambda candidate: candidate[1], reverse=True)
    return JsonResponse({"query": query, "results": [item for item, _score in ranked_results[:8]]})


def external_search(request):
    """Fetch supplemental TVmaze matches after the local catalog is already visible."""
    query = request.GET.get("q", "").strip()
    if len(query) < 2:
        return JsonResponse({"query": query, "results": []})

    tvmaze_matches = search_tvmaze_shows(query)[:12]
    existing_source_ids = set(
        Show.objects.filter(
            status=Show.Status.PUBLISHED,
            source_name="TVmaze",
            source_id__in=[show["id"] for show in tvmaze_matches],
        ).values_list("source_id", flat=True)
    )
    existing_source_ids.update(
        SearchIndexEntry.objects.filter(
            source_name="TVmaze",
            source_id__in=[show["id"] for show in tvmaze_matches],
        ).values_list("source_id", flat=True)
    )
    ranked_matches = [
        (show, _match_score(show["title"], query, show.get("rating"), weight=show.get("weight", 0)))
        for show in tvmaze_matches
        if show["id"] not in existing_source_ids
    ]
    ranked_matches = [(show, score) for show, score in ranked_matches if score]
    ranked_matches.sort(key=lambda candidate: candidate[1], reverse=True)
    results = [{
        "title": show["title"],
        "meta": f"TV show · {show['premiered'][:4]}" if show.get("premiered", "")[:4].isdigit() else "TV show",
        "poster": show["poster_url"],
        "url": reverse("source-show", args=[int(show["id"])]), "source": "Available to add",
    } for show, _score in ranked_matches]
    return JsonResponse({"query": query, "results": results[:8]})


class HomeView(ListView):
    template_name = "catalog/home.html"
    context_object_name = "featured_shows"

    def get_queryset(self):
        return self._homepage_ready().filter(featured_on_home=True).order_by(
            "-editorial_priority", F("external_rating").desc(nulls_last=True), "title"
        )[:5]

    @staticmethod
    def _homepage_ready():
        """Use the shared public-catalog eligibility rules for homepage placements."""
        return Show.objects.catalog_visible().prefetch_related("genres")

    @staticmethod
    def _decorate_up_next_item(item):
        """Attach lightweight episode-guide details used by the home tracker card."""
        item.current_episode_title = "Choose an episode"
        item.season_episode_total = 0
        item.progress_percent = 0
        item.is_season_finale = False
        item.episode_group_label = "Season"
        item.current_display_season = item.current_season or 0
        item.current_overall_episode = item.current_episode or 0
        show = item.show
        if not (show.source_name == "TVmaze" and show.source_id and item.current_season and item.current_episode):
            return item

        episodes = fetch_show_episodes(show.source_id)
        _episode_groups(show, episodes)
        season_episodes = [entry for entry in episodes if entry["season"] == item.current_season]
        if not season_episodes:
            return item
        selected_index = next((
            index for index, entry in enumerate(season_episodes)
            if entry["number"] == item.current_episode
        ), None)
        if selected_index is None:
            return item
        selected = season_episodes[selected_index]
        item.current_display_season = selected["display_season"]
        item.episode_group_label = f"Season {item.current_display_season}"
        item.current_overall_episode = selected["overall_number"]
        item.current_episode_title = selected["title"]
        item.season_episode_total = len(season_episodes)
        item.progress_percent = round((selected_index / len(season_episodes)) * 100) if season_episodes else 0
        item.is_season_finale = selected_index == len(season_episodes) - 1
        return item

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        shows = list(context["featured_shows"])
        hero_slides = shows[:5]
        hero_ids = {show.pk for show in hero_slides}
        context["hero_slides"] = hero_slides
        homepage_ready = self._homepage_ready()
        # A search/import timestamp is not a release date. Only the daily TVmaze
        # schedule sync may set latest_episode_airdate, so user searches cannot
        # push an old show into Latest Releases.
        fresh = list(homepage_ready.exclude(pk__in=hero_ids).filter(
            latest_episode_airdate__gte=timezone.localdate() - timedelta(days=14),
            latest_episode_airdate__lte=timezone.localdate(),
        ).order_by("-latest_episode_airdate", "-editorial_priority", F("external_rating").desc(nulls_last=True), "title")[:14])
        context["recently_added"] = fresh[:7]
        context["fresh_this_week"] = fresh[7:14]
        claimed_ids = hero_ids | {show.pk for show in fresh}
        trending = list(homepage_ready.filter(homepage_trending=True).exclude(pk__in=claimed_ids).order_by(
            "-editorial_priority", F("external_rating").desc(nulls_last=True), "title"
        )[:6])
        if len(trending) < 6:
            claimed = claimed_ids | {show.pk for show in trending}
            trending.extend(homepage_ready.exclude(pk__in=claimed).order_by(
                "-editorial_priority", F("external_rating").desc(nulls_last=True), "title"
            )[:6 - len(trending)])
        context["trending"] = trending
        claimed_ids |= {show.pk for show in trending}
        discover = list(homepage_ready.filter(homepage_discover=True).exclude(pk__in=claimed_ids).order_by(
            "-editorial_priority", F("external_rating").desc(nulls_last=True), "title"
        )[:6])
        if len(discover) < 6:
            claimed = claimed_ids | {show.pk for show in discover}
            discover.extend(homepage_ready.exclude(pk__in=claimed).order_by(
                "-editorial_priority", F("external_rating").desc(nulls_last=True), "title"
            )[:6 - len(discover)])
        context["more_to_discover"] = discover
        context["continue_watching_items"] = []
        context["watchlist_show_ids"] = set()
        if self.request.user.is_authenticated:
            context["watchlist_show_ids"] = set(WatchlistItem.objects.filter(
                user=self.request.user
            ).values_list("show_id", flat=True))
            items = WatchlistItem.objects.filter(
                user=self.request.user,
                status=WatchlistItem.Status.WATCHING,
                current_season__isnull=False,
            ).select_related("show").prefetch_related("show__genres").order_by("-last_updated_at")[:8]
            context["continue_watching_items"] = [self._decorate_up_next_item(item) for item in items]
        return context


class ShowListView(ListView):
    template_name = "catalog/show_list.html"
    context_object_name = "shows"

    def get_queryset(self):
        shows = Show.objects.catalog_visible().prefetch_related("genres")
        query = self.request.GET.get("q", "").strip()
        if query:
            shows = shows.filter(Q(title__icontains=query) | Q(synopsis__icontains=query) | Q(network__icontains=query) | Q(genres__name__icontains=query)).distinct()
        return shows.order_by("-external_rating", "title")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        context["query"] = query
        context["external_results"] = []
        if query:
            local_source_ids = set(
                Show.objects.filter(
                    status=Show.Status.PUBLISHED,
                    source_name="TVmaze",
                ).values_list("source_id", flat=True)
            )
            context["external_results"] = [
                result
                for result in search_tvmaze_shows(query)
                if result["id"] not in local_source_ids
            ]
        return context


class ShowDetailView(DetailView):
    template_name = "catalog/show_detail.html"
    queryset = Show.objects.filter(status=Show.Status.PUBLISHED).prefetch_related("genres")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["watchlist_item"] = None
        if self.request.user.is_authenticated:
            context["watchlist_item"] = WatchlistItem.objects.filter(
                user=self.request.user, show=self.object
            ).first()
        context["watchlist_statuses"] = WatchlistItem.Status.choices
        episodes = []
        if self.object.source_name == "TVmaze" and self.object.source_id:
            episodes = fetch_show_episodes(self.object.source_id)
        episodes.sort(key=lambda entry: (entry["season"], entry["number"]))
        for overall_number, episode in enumerate(episodes, start=1):
            episode["overall_number"] = overall_number
        context["episode_groups"] = _episode_groups(self.object, episodes)
        initial_group_key = context["episode_groups"][0]["key"] if context["episode_groups"] else ""
        if context["watchlist_item"] and context["watchlist_item"].current_season:
            initial_group_key = f"season-{context['watchlist_item'].current_season}"
        if initial_group_key not in {group["key"] for group in context["episode_groups"]}:
            initial_group_key = context["episode_groups"][0]["key"] if context["episode_groups"] else ""
        for group in context["episode_groups"]:
            group["season"] = group["episodes"][0]["season"]
            group["episode_total"] = len(group["episodes"])
            group["initial_offset"] = 0
            group["visible_episodes"] = group["episodes"][group["initial_offset"]:group["initial_offset"] + EPISODE_PAGE_SIZE]
            group["next_offset"] = group["initial_offset"] + len(group["visible_episodes"])
            group["has_more"] = group["initial_offset"] + EPISODE_PAGE_SIZE < group["episode_total"]
        context["initial_episode_group_key"] = initial_group_key
        context["episode_group_picker_label"] = "Season"
        context["episode_group_label"] = "Episode guide"
        if context["watchlist_item"] and context["watchlist_item"].current_season:
            context["episode_group_label"] = _episode_progress_label(
                self.object,
                episodes,
                context["watchlist_item"].current_season,
                context["watchlist_item"].current_episode,
            )
        context["episode_total"] = len(episodes)
        return context


class V2ShowDetailView(ShowDetailView):
    """Concierge-native show profile that reuses the existing detail data."""

    template_name = "catalog/show_detail_v2.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_concierge"] = True
        initial_group = next(
            (group for group in context["episode_groups"] if group["key"] == context["initial_episode_group_key"]),
            None,
        )
        context["v2_episode_group"] = initial_group
        return context


class V2DiscoverView(ListView):
    """V2-native browsing page with a visibility-curated browse grid and full title search."""

    template_name = "catalog/discover_v2.html"
    context_object_name = "shows"
    paginate_by = 30

    def get_queryset(self):
        query = self.request.GET.get("q", "").strip()
        genre = self.request.GET.get("genre", "").strip()
        # Browsing stays curated. A submitted title search intentionally mirrors
        # the old search: any published local show can be found, even if it is
        # not polished enough for recommendations yet.
        shows = Show.objects.filter(status=Show.Status.PUBLISHED) if query else Show.objects.catalog_visible()
        shows = shows.prefetch_related("genres")
        if query:
            shows = shows.filter(title__icontains=query)
        if genre:
            shows = shows.filter(genres__name__iexact=genre)
        return shows.distinct().order_by("-external_rating", "-latest_episode_airdate", "title")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_concierge"] = True
        context["v2_active"] = "discover"
        context["query"] = self.request.GET.get("q", "").strip()
        context["selected_genre"] = self.request.GET.get("genre", "").strip()
        context["genres"] = Genre.objects.filter(
            show__in=Show.objects.catalog_visible()
        ).distinct().order_by("name")[:12]
        context["external_results"] = _v2_external_search_results(context["query"]) if len(context["query"]) >= 2 else []
        return context


def episode_page(request, slug):
    """Return one compact episode-guide page, or the page containing an overall episode."""
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    # Phones request a smaller page so the guide stays practical to scan.
    page_size = 12 if request.GET.get("limit") == "12" else EPISODE_PAGE_SIZE
    if not (show.source_name == "TVmaze" and show.source_id):
        return JsonResponse({"detail": "Episode information is not available."}, status=404)
    episodes = fetch_show_episodes(show.source_id)
    if not episodes:
        return JsonResponse({"detail": "Episode information is temporarily unavailable. Please try again."}, status=503)
    episodes.sort(key=lambda entry: (entry["season"], entry["number"]))
    groups = _episode_groups(show, episodes)
    overall = request.GET.get("overall", "").strip()
    selected_entry = None
    if overall:
        try:
            overall_number = int(overall)
        except ValueError:
            return HttpResponseBadRequest("Enter a valid overall episode number.")
        selected_entry = next((entry for entry in episodes if entry["overall_number"] == overall_number), None)
        if selected_entry is None:
            return JsonResponse({"detail": "That episode number is not available in this guide."}, status=404)
        selected_group = next(group for group in groups if group["key"] == selected_entry["group_key"])
        offset = (selected_group["episodes"].index(selected_entry) // page_size) * page_size
    else:
        try:
            season = int(request.GET.get("season", ""))
            offset = max(0, int(request.GET.get("offset", "0")))
        except ValueError:
            return HttpResponseBadRequest("Choose a valid season.")
        selected_group = next((group for group in groups if group["episodes"][0]["season"] == season), None)
        if selected_group is None:
            return JsonResponse({"detail": "That season is not available in this guide."}, status=404)
    offset = min(offset, max(0, len(selected_group["episodes"]) - 1))
    page_episodes = selected_group["episodes"][offset:offset + page_size]
    watchlist_item = None
    if request.user.is_authenticated:
        watchlist_item = WatchlistItem.objects.filter(user=request.user, show=show).first()
    return JsonResponse({
        "html": render_to_string("catalog/partials/episode_cards.html", {
            "episodes": page_episodes, "show": show, "watchlist_item": watchlist_item,
            "request": request, "user": request.user,
        }, request=request),
        "group_key": selected_group["key"],
        "season": selected_group["episodes"][0]["season"],
        "display_season": selected_group["episodes"][0]["display_season"],
        "offset": offset,
        "next_offset": offset + len(page_episodes),
        "has_more": offset + len(page_episodes) < len(selected_group["episodes"]),
        "episode": ({
            "overall_number": selected_entry["overall_number"], "number": selected_entry["number"],
            "title": selected_entry["title"], "group_label": selected_entry["group_label"],
        } if selected_entry else None),
    })


def show_from_source(request, source_id):
    """Open a searched TV show inside WatchVault instead of leaving the site."""
    existing_show = Show.objects.filter(
        source_name="TVmaze",
        source_id=str(source_id),
        status=Show.Status.PUBLISHED,
    ).first()
    if existing_show:
        return redirect(existing_show)

    show_data = fetch_show(source_id)
    if show_data is None:
        return redirect("show-list")

    show, _created = upsert_show(show_data, publish=True)
    return redirect(show)


def v2_show_from_source(request, source_id):
    """Import a V2 Discover result, then remain entirely inside the V2 shell."""
    existing_show = Show.objects.filter(
        source_name="TVmaze", source_id=str(source_id), status=Show.Status.PUBLISHED,
    ).first()
    if existing_show:
        return redirect("v2-show-detail", slug=existing_show.slug)
    show_data = fetch_show(source_id)
    if show_data is None:
        return redirect("v2-discover")
    show, _created = upsert_show(show_data, publish=True)
    return redirect("v2-show-detail", slug=show.slug)


class WatchlistView(LoginRequiredMixin, ListView):
    template_name = "catalog/watchlist.html"
    context_object_name = "items"

    def get_queryset(self):
        return WatchlistItem.objects.filter(user=self.request.user).select_related("show").prefetch_related("show__genres")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["items"] = [HomeView._decorate_up_next_item(item) for item in context["items"]]
        context["watchlist_statuses"] = WatchlistItem.Status.choices
        return context


class V2WatchlistView(WatchlistView):
    template_name = "catalog/watchlist_v2.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["is_concierge"] = True
        items = context["items"]
        context["watching_items"] = [item for item in items if item.status == WatchlistItem.Status.WATCHING]
        context["status_groups"] = [
            (value, label, [item for item in items if item.status == value])
            for value, label in WatchlistItem.Status.choices
        ]
        return context


@login_required
@require_POST
def accept_recommendation(request, slug):
    """Turn a concierge recommendation into an in-progress show in one action."""
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    item, _created = WatchlistItem.objects.get_or_create(user=request.user, show=show)
    item.status = WatchlistItem.Status.WATCHING
    item.last_updated_at = timezone.now()
    item.save(update_fields=["status", "last_updated_at"])
    return JsonResponse({
        "action": "accepted",
        "show_slug": show.slug,
        "status": item.status,
        "status_display": item.get_status_display(),
    })


@login_required
@require_POST
def add_to_watchlist(request, slug):
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    item, _created = WatchlistItem.objects.get_or_create(user=request.user, show=show)
    return _watchlist_response(request, show, "added", item)


@login_required
@require_POST
def remove_from_watchlist(request, slug):
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    WatchlistItem.objects.filter(user=request.user, show=show).delete()
    return _watchlist_response(request, show, "removed")


def _progress_value(request, field_name):
    value = request.POST.get(field_name, "").strip()
    if not value:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must be a whole number.")
    if number < 1:
        raise ValueError(f"{field_name.replace('_', ' ').capitalize()} must be at least 1.")
    return number


def _watchlist_redirect(request, show):
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, {request.get_host()}):
        return redirect(next_url)
    return redirect(show)


def _watchlist_response(request, show, action, item=None, episodes=None):
    """Keep form redirects as a fallback while supporting in-place UI updates."""
    if "application/json" not in request.headers.get("Accept", ""):
        return _watchlist_redirect(request, show)

    payload = {"action": action, "show_slug": show.slug}
    if item is not None:
        payload.update({
            "status": item.status,
            "status_display": item.get_status_display(),
            "season": item.current_season,
            "episode": item.current_episode,
        })
        if episodes and item.current_season and item.current_episode:
            _episode_groups(show, episodes)
            season_episodes = [entry for entry in episodes if entry["season"] == item.current_season]
            if not season_episodes:
                return JsonResponse(payload)
            current_index = next((
                index for index, entry in enumerate(season_episodes)
                if entry["number"] == item.current_episode
            ), None)
            if current_index is not None:
                current_episode = season_episodes[current_index]
                payload.update({
                    "display_season": current_episode["display_season"],
                    "episode_group_label": f"Season {current_episode['display_season']}",
                    "overall_episode": current_episode["overall_number"],
                    "episode_title": current_episode["title"],
                    "season_episode_total": len(season_episodes),
                    "progress_percent": round((current_index / len(season_episodes)) * 100) if season_episodes else 0,
                    "is_season_finale": current_index == len(season_episodes) - 1,
                })
    return JsonResponse(payload)


@login_required
@require_POST
def update_watchlist_item(request, slug):
    """Save one member's tracking status and optional viewing progress."""
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    item = get_object_or_404(WatchlistItem, user=request.user, show=show)
    status = request.POST.get("status", "").strip()
    if status not in WatchlistItem.Status.values:
        return HttpResponseBadRequest("Choose a valid watchlist status.")
    try:
        season = _progress_value(request, "current_season")
        episode = _progress_value(request, "current_episode")
    except ValueError as error:
        return HttpResponseBadRequest(str(error))
    if episode is not None and season is None:
        return HttpResponseBadRequest("Add a season before saving an episode.")

    item.status = status
    if (item.current_season, item.current_episode) != (season, episode):
        item.current_episode_image_url = ""
    item.current_season = season
    item.current_episode = episode
    item.last_updated_at = timezone.now()
    item.save(update_fields=["status", "current_season", "current_episode", "current_episode_image_url", "last_updated_at"])
    return _watchlist_response(request, show, "updated", item)


@login_required
@require_POST
def set_episode_progress(request, slug):
    """Set the selected, verified episode as a member's current progress."""
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    try:
        season = _progress_value(request, "season")
        episode = _progress_value(request, "episode")
    except ValueError as error:
        return HttpResponseBadRequest(str(error))
    if season is None or episode is None:
        return HttpResponseBadRequest("Choose both a season and an episode.")
    if show.source_name != "TVmaze" or not show.source_id:
        return HttpResponseBadRequest("Episode tracking is unavailable for this show.")
    episodes = fetch_show_episodes(show.source_id)
    selected_episode = next((
        entry for entry in episodes
        if entry["season"] == season and entry["number"] == episode
    ), None)
    if selected_episode is None:
        return HttpResponseBadRequest("That episode is not available for this show.")

    item, _created = WatchlistItem.objects.get_or_create(user=request.user, show=show)
    if (item.current_season, item.current_episode) == (season, episode):
        item.current_season = None
        item.current_episode = None
        item.current_episode_image_url = ""
        item.last_updated_at = timezone.now()
        item.save(update_fields=["current_season", "current_episode", "current_episode_image_url", "last_updated_at"])
        return _watchlist_response(request, show, "episode-cleared", item, episodes)
    item.status = WatchlistItem.Status.WATCHING
    item.current_season = season
    item.current_episode = episode
    item.current_episode_image_url = selected_episode["image_url"]
    item.last_updated_at = timezone.now()
    item.save(update_fields=["status", "current_season", "current_episode", "current_episode_image_url", "last_updated_at"])
    return _watchlist_response(request, show, "episode-set", item, episodes)


@login_required
@require_POST
def set_overall_episode_progress(request, slug):
    """Map an overall episode number to TVmaze's season and episode numbering."""
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    try:
        overall_episode = _progress_value(request, "overall_episode")
    except ValueError as error:
        return HttpResponseBadRequest(str(error))
    mode = request.POST.get("mode", "").strip()
    if overall_episode is None:
        return HttpResponseBadRequest("Enter an overall episode number.")
    if mode not in {"current", "watched"}:
        return HttpResponseBadRequest("Choose whether you are starting or finished with that episode.")
    if show.source_name != "TVmaze" or not show.source_id:
        return HttpResponseBadRequest("Episode tracking is unavailable for this show.")

    episodes = sorted(
        fetch_show_episodes(show.source_id),
        key=lambda entry: (entry["season"], entry["number"]),
    )
    if overall_episode > len(episodes):
        return HttpResponseBadRequest(
            f"This guide has {len(episodes)} numbered episodes. Choose a number within that range."
        )

    selected_index = overall_episode - 1
    selected_episode = episodes[selected_index]
    item, _created = WatchlistItem.objects.get_or_create(user=request.user, show=show)
    if mode == "watched" and selected_index == len(episodes) - 1:
        item.status = WatchlistItem.Status.COMPLETED
        item.current_season = selected_episode["season"]
        item.current_episode = selected_episode["number"]
        item.current_episode_image_url = selected_episode["image_url"]
    else:
        current_episode = episodes[selected_index + 1] if mode == "watched" else selected_episode
        item.status = WatchlistItem.Status.WATCHING
        item.current_season = current_episode["season"]
        item.current_episode = current_episode["number"]
        item.current_episode_image_url = current_episode["image_url"]
    item.last_updated_at = timezone.now()
    item.save(update_fields=["status", "current_season", "current_episode", "current_episode_image_url", "last_updated_at"])
    return _watchlist_response(request, show, "overall-episode-set", item, episodes)


@login_required
@require_POST
def mark_episode_watched(request, slug):
    """Advance a member to the next TVMaze episode, or complete a finale."""
    show = get_object_or_404(Show, slug=slug, status=Show.Status.PUBLISHED)
    item = get_object_or_404(WatchlistItem, user=request.user, show=show)
    if not (show.source_name == "TVmaze" and show.source_id and item.current_season and item.current_episode):
        return HttpResponseBadRequest("Choose an episode before marking it watched.")
    episodes = fetch_show_episodes(show.source_id)
    current_index = next((
        index for index, entry in enumerate(episodes)
        if entry["season"] == item.current_season and entry["number"] == item.current_episode
    ), None)
    if current_index is None:
        return HttpResponseBadRequest("That episode is no longer available for this show.")

    next_episode = episodes[current_index + 1] if current_index + 1 < len(episodes) else None
    if next_episode is None:
        item.status = WatchlistItem.Status.COMPLETED
    else:
        item.current_season = next_episode["season"]
        item.current_episode = next_episode["number"]
        item.current_episode_image_url = next_episode["image_url"]
    item.last_updated_at = timezone.now()
    item.save(update_fields=["status", "current_season", "current_episode", "current_episode_image_url", "last_updated_at"])
    return _watchlist_response(request, show, "episode-watched", item, episodes)


@login_required
@require_POST
def import_to_watchlist(request, source_id):
    """Import one TVmaze match, then save it to the member's watchlist."""
    data = fetch_show(source_id)
    if data is None:
        return redirect("show-list")

    show, _created = upsert_show(data, publish=True)
    WatchlistItem.objects.get_or_create(user=request.user, show=show)
    return redirect(show)
