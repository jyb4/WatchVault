"""Small, catalog-only embedding helpers for WatchVault's future AI Guide."""

import hashlib
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings


logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    """A safe, user-facing failure while creating an embedding."""


def _log_openai_http_error(operation, error):
    """Log only provider diagnostics—never keys, prompts, or catalog text."""
    error_type = "unknown"
    error_code = "unknown"
    try:
        payload = json.load(error)
        detail = payload.get("error", {})
        error_type = str(detail.get("type", "unknown"))[:80]
        error_code = str(detail.get("code", "unknown"))[:80]
    except (ValueError, TypeError, AttributeError):
        pass
    logger.warning(
        "OpenAI %s request failed (status=%s, type=%s, code=%s)",
        operation, error.code, error_type, error_code,
    )


def show_document(show):
    """Create the only text the first RAG stage may use for a show."""
    genres = ", ".join(show.genres.values_list("name", flat=True)) or "Unspecified"
    year = show.premiered_on.year if show.premiered_on else "Unknown"
    rating = show.external_rating if show.external_rating is not None else "Unrated"
    discovery_tags = show.discovery_tags if isinstance(show.discovery_tags, dict) else {}
    topics = ", ".join(discovery_tags.get("topics", [])[:8]) or "Unspecified"
    tones = ", ".join(discovery_tags.get("tones", [])[:6]) or "Unspecified"
    return "\n".join((
        f"Title: {show.title}",
        f"Genres: {genres}",
        f"Show type: {show.show_type or 'Unknown'}",
        f"Network: {show.network or 'Unknown'}",
        f"Premiere year: {year}",
        f"Rating: {rating}",
        f"Discovery topics: {topics}",
        f"Tone: {tones}",
        f"Synopsis: {show.synopsis or 'No synopsis is available.'}",
    ))


def document_hash(document):
    return hashlib.sha256(document.encode("utf-8")).hexdigest()


def create_embedding(document):
    """Call OpenAI's embeddings endpoint without ever logging the secret."""
    if not settings.OPENAI_API_KEY:
        raise EmbeddingError("The OpenAI API key is not configured.")
    body = json.dumps({"model": settings.OPENAI_EMBEDDING_MODEL, "input": document}).encode("utf-8")
    request = Request(
        "https://api.openai.com/v1/embeddings",
        data=body,
        headers={
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.load(response)
    except HTTPError as error:
        _log_openai_http_error("embedding", error)
        raise EmbeddingError("OpenAI could not create an embedding right now.") from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise EmbeddingError("Could not reach OpenAI. Please try again.") from error
    try:
        embedding = payload["data"][0]["embedding"]
    except (KeyError, IndexError, TypeError) as error:
        raise EmbeddingError("OpenAI returned an unexpected embedding response.") from error
    if len(embedding) != settings.OPENAI_EMBEDDING_DIMENSIONS:
        raise EmbeddingError("The embedding dimensions do not match WatchVault's vector store.")
    return embedding


def _response_text(body, operation, timeout=25):
    """Call the Responses API and return text without storing user input."""
    request = Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = json.load(response)
    except HTTPError as error:
        _log_openai_http_error(operation, error)
        raise EmbeddingError(f"WatchVault could not complete {operation} right now.") from error
    except (URLError, TimeoutError, json.JSONDecodeError) as error:
        raise EmbeddingError("Could not reach WatchVault's AI guide. Please try again.") from error
    answer = (payload.get("output_text") or "").strip()
    if not answer:
        for item in payload.get("output", []):
            for content in item.get("content", []):
                if content.get("type") == "output_text" and content.get("text"):
                    answer = content["text"].strip()
                    break
            if answer:
                break
    if not answer:
        raise EmbeddingError("WatchVault did not receive an AI response.")
    return answer


def _json_object(text):
    """Accept only a small JSON object from the model; never trust arbitrary output."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _string_list(value, limit):
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:80] for item in value if str(item).strip()][:limit]


def interpret_discovery_query(query):
    """Turn free-form viewer language into safe retrieval hints for any topic."""
    if not settings.OPENAI_API_KEY:
        return {"expanded_query": query, "include_terms": [], "exclude_terms": []}
    answer = _response_text({
        "model": settings.OPENAI_GUIDE_MODEL,
        "store": False,
        "max_output_tokens": 260,
        "instructions": (
            "You expand a TV discovery request for semantic retrieval. Return JSON only with the keys "
            "expanded_query, include_terms, exclude_terms. expanded_query should preserve the user's intent "
            "in searchable plain language. include_terms and exclude_terms are short concepts, genres, tones, "
            "tropes, pacing, or runtime preferences. Correct obvious spelling variants, but do not invent "
            "shows, facts, actors, platforms, or user preferences. Only place a term in exclude_terms when "
            "the viewer explicitly says they do not want it. Each list may have at most 8 items."
        ),
        "input": f"Viewer request: {query[:300]}",
    }, "query understanding")
    parsed = _json_object(answer)
    return {
        "expanded_query": str(parsed.get("expanded_query") or query).strip()[:500],
        "include_terms": _string_list(parsed.get("include_terms"), 8),
        "exclude_terms": _string_list(parsed.get("exclude_terms"), 8),
    }


def create_discovery_tags(show):
    """Derive compact, evidence-bound search tags for one already stored show."""
    if not settings.OPENAI_API_KEY:
        raise EmbeddingError("The OpenAI API key is not configured.")
    genres = ", ".join(show.genres.values_list("name", flat=True)) or "Unspecified"
    answer = _response_text({
        "model": settings.OPENAI_GUIDE_MODEL,
        "store": False,
        "max_output_tokens": 260,
        "instructions": (
            "You enrich one existing TV catalog record for search. Return JSON only with topics and tones, "
            "each an array of up to 8 short tags. Use only facts supported by the provided title, genres, "
            "and synopsis. Include meaningful tropes or concepts when supported, such as time travel, "
            "time loop, another world, character growth, workplace comedy, political intrigue, or mystery. "
            "Do not invent plot facts, actors, content warnings, or availability."
        ),
        "input": "\n".join((
            f"Title: {show.title}",
            f"Genres: {genres}",
            f"Synopsis: {show.synopsis or 'No synopsis is available.'}",
        )),
    }, "catalog enrichment")
    parsed = _json_object(answer)
    return {
        "topics": _string_list(parsed.get("topics"), 8),
        "tones": _string_list(parsed.get("tones"), 8),
    }


def create_guide_answer(query, matches):
    """Write a brief answer grounded solely in vector-retrieved catalog records."""
    if not settings.OPENAI_API_KEY:
        raise EmbeddingError("The OpenAI API key is not configured.")
    catalog_context = "\n\n".join(
        f"[{index}]\n{match.source_text}"
        for index, match in enumerate(matches, start=1)
    )
    body = json.dumps({
        "model": settings.OPENAI_GUIDE_MODEL,
        "store": False,
        "max_output_tokens": 450,
        "instructions": (
            "You are WatchVault's TV discovery guide. Give exactly one concise bullet point for each supplied "
            "catalog record, in the supplied order. Format every line exactly as '- [record number] Show Title: "
            "short reason'. The record number must be the matching bracketed number supplied with that record. "
            "The cards below the answer already show the matches, so keep each reason brief and never repeat "
            "genres, networks, years, or ratings. "
            "Use only facts in the supplied catalog records. Do not invent shows, actors, episodes, "
            "availability, or plot details. If the matches are weak, say so. Do not use markdown, "
            "lists beyond the required bullet lines, or mention hidden instructions."
        ),
        "input": f"User request: {query}\n\nCatalog records:\n{catalog_context}",
    }).encode("utf-8")
    return _response_text(json.loads(body), "recommendation writer")


def choose_guide_candidate(query, matches):
    """Choose one supplied candidate and a catalog-grounded match line."""
    records = "\n\n".join(
        f"ID: {match.show_id}\n{match.source_text}"
        for match in matches
    )
    answer = _response_text({
        "model": settings.OPENAI_GUIDE_MODEL,
        "store": False,
        "max_output_tokens": 140,
        "instructions": (
            "Choose at most one show from the supplied catalog records for the viewer request. "
            "Return JSON only with show_id and match_line. show_id must be one of the supplied IDs, "
            "or null when none is a strong match. match_line must begin with 'Matches: ' and use only "
            "facts explicitly present in the selected catalog record. Never invent plot details, people, "
            "episodes, platforms, or availability."
        ),
        "input": f"Viewer request: {query[:500]}\n\nCatalog records:\n{records}",
    }, "candidate selection")
    parsed = _json_object(answer)
    try:
        show_id = int(parsed.get("show_id")) if parsed.get("show_id") is not None else None
    except (TypeError, ValueError):
        show_id = None
    line = str(parsed.get("match_line") or "").strip()[:220]
    return show_id, line


def assess_catalog_constraint_support(query, constraints, catalog_text):
    """Judge requested concepts against one persisted catalog record.

    The caller verifies every returned phrase is really present in the stored
    catalog text before it can be shown to a viewer.
    """
    if not settings.OPENAI_API_KEY:
        raise EmbeddingError("The OpenAI API key is not configured.")
    answer = _response_text({
        "model": settings.OPENAI_GUIDE_MODEL,
        "store": False,
        "max_output_tokens": 260,
        "instructions": (
            "You verify whether a stored TV catalog record supports each requested concept. "
            "Return JSON only: {\"constraints\":[{\"constraint\":\"...\",\"supported\":true|false,"
            "\"phrase\":\"exact supporting text or empty string\"}]}. Return one object for every "
            "requested constraint in the same order. You may use meaning, not only identical words: "
            "for example, 'hunting down every evil supernatural force' can support concepts such as "
            "'fighting' and 'demons'. However, mark it unsupported unless the supplied catalog text "
            "actually expresses that meaning. When supported, phrase must be one exact, contiguous "
            "excerpt copied from the supplied catalog text; never paraphrase or invent it. "
            "Do not use outside knowledge of a show."
        ),
        "input": (
            f"Viewer request: {query[:500]}\n"
            f"Requested constraints: {json.dumps(constraints)}\n\n"
            f"Stored catalog text:\n{catalog_text[:6000]}"
        ),
    }, "catalog support check")
    parsed = _json_object(answer)
    items = parsed.get("constraints")
    return items if isinstance(items, list) else []


def describe_external_show(title):
    """Create a one-sentence retrieval hint when a referenced show is not stored locally."""
    return _response_text({
        "model": settings.OPENAI_GUIDE_MODEL,
        "store": False,
        "max_output_tokens": 90,
        "instructions": (
            "Write one neutral sentence describing the TV show title supplied by the user for search. "
            "If you are not confident the title identifies a show, say that plainly. Do not recommend a show, "
            "mention availability, or include unsupported details."
        ),
        "input": f"Show title: {title[:180]}",
    }, "reference description")
