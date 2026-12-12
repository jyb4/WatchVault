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
    return "\n".join((
        f"Title: {show.title}",
        f"Genres: {genres}",
        f"Network: {show.network or 'Unknown'}",
        f"Premiere year: {year}",
        f"Rating: {rating}",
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
        "reasoning": {"effort": "minimal"},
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
    request = Request(
        "https://api.openai.com/v1/responses",
        data=body,
        headers={
            "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=25) as response:
            payload = json.load(response)
    except HTTPError as error:
        _log_openai_http_error("recommendation writer", error)
        raise EmbeddingError("WatchVault could not write a recommendation right now. Please try again.") from error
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
        raise EmbeddingError("WatchVault did not receive a recommendation. Please try again.")
    return answer
