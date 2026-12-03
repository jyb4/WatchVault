"""Small, catalog-only embedding helpers for WatchVault's future AI Guide."""

import hashlib
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings


class EmbeddingError(RuntimeError):
    """A safe, user-facing failure while creating an embedding."""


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
