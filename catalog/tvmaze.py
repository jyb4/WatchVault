"""Read-only TVmaze search support for WatchVault discovery."""

import json
import re
import hashlib
import logging
from datetime import date, timedelta
from html import unescape
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.template.defaultfilters import slugify
from django.utils import timezone

from .models import ExternalSearchCache, Genre, Show


logger = logging.getLogger(__name__)


class TVmazeRequestError(Exception):
    """An HTTP/network error with enough context for controlled backfills."""

    def __init__(self, status=None, message="TVmaze request failed"):
        self.status = status
        super().__init__(message)


def _plain_text(value):
    """Turn TVmaze's short HTML summaries into safe card text."""
    without_tags = re.sub(r"<[^>]+>", "", unescape(value or ""))
    return re.sub(r"\s+", " ", without_tags).strip()


def _bounded_text(value, max_length):
    """Keep external TVmaze strings within their destination field bounds."""
    return str(value or "")[:max_length]


def _show_slug(title, source_id):
    """Create a stable, source-qualified slug that fits the widened field."""
    suffix = f"-{source_id}"
    base = slugify(title) or "show"
    return f"{base[: 255 - len(suffix)]}{suffix}"


def search_shows(query):
    """Return a small, cached set of public TVmaze search matches."""
    # Version this cache shape so older entries without release dates do not
    # keep duplicate-title search results ambiguous for the next 15 minutes.
    cache_key = f"tvmaze-search:v2:{query.casefold()}"
    cached_results = cache.get(cache_key)
    if cached_results is not None:
        return cached_results

    normalized_query = query.casefold()
    persistent_cache = ExternalSearchCache.objects.filter(
        query=normalized_query,
        expires_at__gt=timezone.now(),
    ).first()
    if persistent_cache and all("premiered" in result for result in persistent_cache.results):
        cache.set(cache_key, persistent_cache.results, timeout=900)
        return persistent_cache.results

    url = f"{settings.TVMAZE_BASE_URL}/search/shows?{urlencode({'q': query})}"
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": settings.TVMAZE_USER_AGENT},
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return []

    results = []
    for match in payload:
        show = match.get("show", {})
        image = show.get("image") or {}
        results.append(
            {
                "id": str(show.get("id", "")),
                "title": show.get("name", "Untitled show"),
                "summary": _plain_text(show.get("summary")),
                "poster_url": image.get("medium") or image.get("original", ""),
                "rating": (show.get("rating") or {}).get("average"),
                "weight": show.get("weight", 0),
                "genres": show.get("genres", []),
                "premiered": show.get("premiered") or "",
                "source_url": show.get("url", ""),
            }
        )

    cache.set(cache_key, results, timeout=900)
    ExternalSearchCache.objects.update_or_create(
        query=normalized_query,
        defaults={"results": results, "expires_at": timezone.now() + timedelta(minutes=15)},
    )
    return results


def search_discover_shows(query):
    """Return a short V2 Discover result set without slowing local title search.

    This deliberately uses the normal Django cache only: V2 live search should
    never turn a temporary TVmaze problem into a user-facing error, and it does
    not need a durable cache record or another service to do that safely.
    """
    normalized_query = " ".join((query or "").casefold().split())
    if not normalized_query:
        return []
    cache_key = discover_search_cache_key(normalized_query)
    cached_results = cache.get(cache_key)
    if cached_results is not None:
        return cached_results

    url = f"{settings.TVMAZE_BASE_URL}/search/shows?{urlencode({'q': query})}"
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": settings.TVMAZE_USER_AGENT},
    )
    try:
        with urlopen(request, timeout=3) as response:
            payload = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return []

    results = []
    for match in payload:
        show = match.get("show", {})
        image = show.get("image") or {}
        results.append(
            {
                "id": str(show.get("id", "")),
                "title": show.get("name", "Untitled show"),
                "summary": _plain_text(show.get("summary")),
                "poster_url": image.get("medium") or image.get("original", ""),
                "rating": (show.get("rating") or {}).get("average"),
                "weight": show.get("weight", 0),
                "genres": show.get("genres", []),
                "premiered": show.get("premiered") or "",
                "source_url": show.get("url", ""),
            }
        )
    cache.set(cache_key, results, timeout=600)
    return results


def discover_search_cache_key(normalized_query):
    """Use a compact cache-safe key while keeping query text out of shared keys."""
    digest = hashlib.sha256(normalized_query.encode("utf-8")).hexdigest()
    return f"tvmaze-v2-discover-v1-{digest}"


def fetch_show(source_id):
    """Fetch one TVmaze show by ID, returning None if TVmaze is unavailable."""
    cache_key = f"tvmaze-show:{source_id}"
    cached_show = cache.get(cache_key)
    if cached_show is not None:
        return cached_show

    request = Request(
        f"{settings.TVMAZE_BASE_URL}/shows/{source_id}",
        headers={"Accept": "application/json", "User-Agent": settings.TVMAZE_USER_AGENT},
    )
    try:
        with urlopen(request, timeout=8) as response:
            show = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return None

    cache.set(cache_key, show, timeout=3600)
    return show


def fetch_show_strict(source_id):
    """Fetch one show while preserving 404/429 status for batch jobs."""
    request = Request(
        f"{settings.TVMAZE_BASE_URL}/shows/{source_id}",
        headers={"Accept": "application/json", "User-Agent": settings.TVMAZE_USER_AGENT},
    )
    try:
        with urlopen(request, timeout=8) as response:
            return json.load(response)
    except HTTPError as error:
        raise TVmazeRequestError(error.code, f"TVmaze returned HTTP {error.code}.") from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise TVmazeRequestError(message="TVmaze was temporarily unavailable.") from error


def fetch_show_episodes(source_id):
    """Return a cached, display-ready episode list for one TVmaze show."""
    cache_key = f"tvmaze-show-episodes:{source_id}"
    cached_episodes = cache.get(cache_key)
    if cached_episodes is not None:
        return cached_episodes

    request = Request(
        f"{settings.TVMAZE_BASE_URL}/shows/{source_id}/episodes",
        headers={"Accept": "application/json", "User-Agent": settings.TVMAZE_USER_AGENT},
    )
    try:
        with urlopen(request, timeout=8) as response:
            payload = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return []

    episodes = []
    for episode in payload:
        season = episode.get("season")
        number = episode.get("number")
        if not isinstance(season, int) or not isinstance(number, int) or season < 1 or number < 1:
            continue
        image = episode.get("image") or {}
        episodes.append({
            "season": season,
            "number": number,
            "title": episode.get("name") or f"Episode {number}",
            "summary": _plain_text(episode.get("summary")),
            "airdate": episode.get("airdate") or "",
            "runtime": episode.get("runtime"),
            "image_url": image.get("medium") or image.get("original") or "",
        })

    cache.set(cache_key, episodes, timeout=21600)
    return episodes


def fetch_web_schedule(on_date):
    """Return scheduled streaming episodes with their TVmaze show data embedded."""
    cache_key = f"tvmaze-web-schedule:{on_date.isoformat()}"
    cached_schedule = cache.get(cache_key)
    if cached_schedule is not None:
        return cached_schedule

    parameters = urlencode({"date": on_date.isoformat(), "embed": "show"})
    request = Request(
        f"{settings.TVMAZE_BASE_URL}/schedule/web?{parameters}",
        headers={"Accept": "application/json", "User-Agent": settings.TVMAZE_USER_AGENT},
    )
    try:
        with urlopen(request, timeout=12) as response:
            schedule = json.load(response)
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError):
        return []

    cache.set(cache_key, schedule, timeout=3600)
    return schedule


def upsert_show(data, publish=False):
    """Store TVmaze data as a WatchVault show while preserving editorial placement."""
    premiered = data.get("premiered")
    try:
        premiered_on = date.fromisoformat(premiered) if premiered else None
    except ValueError:
        premiered_on = None

    image = data.get("image") or {}
    source_id = _bounded_text(data.get("id"), 100)
    if not source_id:
        raise ValueError("TVmaze import payload is missing a show ID.")
    title = _bounded_text(data.get("name") or "Untitled show", 500)
    network = (data.get("network") or data.get("webChannel") or {}).get("name", "")
    defaults = {
        "title": title,
        "slug": _show_slug(title, source_id),
        "synopsis": _plain_text(data.get("summary")),
        "poster_url": _bounded_text(image.get("original") or image.get("medium", ""), 1000),
        "card_poster_url": _bounded_text(image.get("medium") or image.get("original", ""), 1000),
        "premiered_on": premiered_on,
        "show_type": _bounded_text(data.get("type"), 40),
        "language": _bounded_text(data.get("language"), 80),
        "tvmaze_status": _bounded_text(data.get("status"), 40),
        "popularity": data.get("weight"),
        "external_rating": (data.get("rating") or {}).get("average"),
        "network": _bounded_text(network, 500),
        "source_url": _bounded_text(data.get("url"), 1000),
        "import_updated_at": timezone.now(),
    }
    genre_names = [_bounded_text(name, 255) for name in data.get("genres", []) if _bounded_text(name, 255)]

    # A show and its genre links are one import unit. If TVmaze data ever
    # violates a database constraint, the transaction rolls everything back.
    try:
        with transaction.atomic():
            show, created = Show.objects.get_or_create(
                source_name="TVmaze",
                source_id=source_id,
                defaults={**defaults, "status": Show.Status.PUBLISHED if publish else Show.Status.DRAFT},
            )
            if not created:
                for field, value in defaults.items():
                    setattr(show, field, value)
                if publish:
                    show.status = Show.Status.PUBLISHED
                show.save()

            show.genres.set(
                [
                    Genre.objects.get_or_create(name=name, defaults={"slug": _bounded_text(slugify(name), 255)})[0]
                    for name in genre_names
                ]
            )
            return show, created
    except Exception as exc:
        logger.exception(
            "TVmaze import failed: source_id=%s title=%r reason=%s",
            source_id,
            title,
            exc,
        )
        raise
