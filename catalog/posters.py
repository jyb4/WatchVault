"""Small, reusable homepage-card artwork generated from TVmaze originals."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError


CARD_WIDTH = 320
CARD_HEIGHT = 456
MAX_SOURCE_BYTES = 8 * 1024 * 1024


def _is_tvmaze_image(url):
    return urlparse(url).hostname == "static.tvmaze.com"


def home_card_poster_path(show):
    """Return a cached middle-resolution WebP image, or None on a safe fallback."""
    if not show.poster_url or not _is_tvmaze_image(show.poster_url):
        return None

    fingerprint = sha256(show.poster_url.encode("utf-8")).hexdigest()[:12]
    destination = Path(settings.MEDIA_ROOT) / "home-cards" / f"{show.pk}-{fingerprint}.webp"
    if destination.exists():
        return destination

    try:
        request = Request(show.poster_url, headers={"User-Agent": settings.TVMAZE_USER_AGENT})
        with urlopen(request, timeout=10) as response:
            source = response.read(MAX_SOURCE_BYTES + 1)
        if len(source) > MAX_SOURCE_BYTES:
            return None
        with Image.open(BytesIO(source)) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((CARD_WIDTH, CARD_HEIGHT), Image.Resampling.LANCZOS)
            destination.parent.mkdir(parents=True, exist_ok=True)
            image.save(destination, "WEBP", quality=88, method=6)
    except (HTTPError, URLError, TimeoutError, OSError, UnidentifiedImageError):
        return None

    return destination
