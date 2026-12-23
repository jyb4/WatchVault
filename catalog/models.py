from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Trim
from django.utils import timezone
from django.urls import reverse
from pgvector.django import VectorField


class Genre(models.Model):
    # TVmaze genre and show names are external catalog data. Keep enough room
    # that an uncommon long value cannot make an import fail.
    name = models.CharField(max_length=255, unique=True)
    slug = models.SlugField(max_length=255, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


DEFAULT_CATALOG_VISIBLE_SHOW_TYPES = ("Scripted", "Animation", "Documentary")
CATALOG_PLACEHOLDER_SUMMARY = "A WatchVault catalog record."


def catalog_visible_show_types(allowed_types=None):
    """Resolve the configurable discovery type allow-list."""
    return tuple(
        allowed_types
        if allowed_types is not None
        else getattr(settings, "CATALOG_VISIBLE_SHOW_TYPES", DEFAULT_CATALOG_VISIBLE_SHOW_TYPES)
    )


class ShowQuerySet(models.QuerySet):
    """Database-level eligibility rules for public discovery surfaces."""

    def catalog_visible(self, allowed_types=None):
        """Return polished, published shows suitable for discovery and recommendations."""
        show_types = catalog_visible_show_types(allowed_types)
        if not show_types:
            return self.none()
        return (
            self.filter(
                status=Show.Status.PUBLISHED,
                poster_url__gt="",
                premiered_on__isnull=False,
                show_type__in=show_types,
            )
            .annotate(_catalog_summary=Trim("synopsis"))
            .exclude(_catalog_summary="")
            .exclude(_catalog_summary=CATALOG_PLACEHOLDER_SUMMARY)
        )


class ShowManager(models.Manager.from_queryset(ShowQuerySet)):
    pass


class Show(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    title = models.CharField(max_length=500)
    slug = models.SlugField(max_length=255, unique=True)
    synopsis = models.TextField(blank=True)
    poster_url = models.URLField(max_length=1000, blank=True)
    card_poster_url = models.URLField(
        max_length=1000,
        blank=True,
        help_text="Smaller TVmaze artwork used in compact cards and rails.",
    )
    premiered_on = models.DateField(null=True, blank=True)
    show_type = models.CharField(max_length=40, blank=True, help_text="TVmaze show type, such as Scripted or Animation.")
    language = models.CharField(max_length=80, blank=True, help_text="Primary language reported by TVmaze.")
    tvmaze_status = models.CharField(max_length=40, blank=True, help_text="TVmaze lifecycle status, such as Running or Ended.")
    popularity = models.FloatField(null=True, blank=True, help_text="TVmaze popularity weight used for catalog ranking.")
    tvmaze_metadata_checked_at = models.DateTimeField(null=True, blank=True, help_text="When TVmaze metadata was last checked.")
    tvmaze_metadata_error = models.CharField(max_length=80, blank=True, help_text="Last terminal TVmaze metadata result, such as not_found.")
    external_rating = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    network = models.CharField(max_length=500, blank=True)
    genres = models.ManyToManyField(Genre, blank=True)
    source_name = models.CharField(max_length=100, blank=True, null=True)
    source_id = models.CharField(max_length=100, blank=True, null=True)
    source_url = models.URLField(max_length=1000, blank=True)
    import_updated_at = models.DateTimeField(null=True, blank=True)
    latest_episode_airdate = models.DateField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Most recent episode air date seen in the TVmaze schedule.",
    )
    discovery_tags = models.JSONField(
        default=dict,
        blank=True,
        help_text="AI-derived, catalog-grounded topics and tone signals for discovery.",
    )
    discovery_tagged_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When WatchVault last enriched this show for semantic discovery.",
    )
    status = models.CharField(max_length=12, choices=Status, default=Status.DRAFT)
    featured_on_home = models.BooleanField(
        default=False,
        help_text="Show this published title in the curated homepage rows.",
    )
    homepage_trending = models.BooleanField(
        default=False,
        help_text="Editor-approved placement in the Top Trending rail.",
    )
    homepage_fresh = models.BooleanField(
        default=False,
        help_text="Editor-approved placement in the Freshly Added and New & Upcoming rows.",
    )
    homepage_discover = models.BooleanField(
        default=False,
        help_text="Editor-approved placement in the More to Discover row.",
    )
    editorial_priority = models.PositiveSmallIntegerField(
        default=0,
        help_text="Higher numbers appear first in curated homepage placements.",
    )
    editorial_reviewed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When an editor last reviewed this imported record for homepage use.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ShowManager()

    class Meta:
        ordering = ["title"]
        constraints = [models.UniqueConstraint(fields=["source_name", "source_id"], name="unique_show_source")]
        indexes = [GinIndex(fields=["title"], name="show_title_trgm_idx", opclasses=["gin_trgm_ops"])]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("show-detail", kwargs={"slug": self.slug})


class ExternalSearchCache(models.Model):
    """Short-lived shared cache for supplemental TVmaze search results."""

    query = models.CharField(max_length=255, unique=True)
    results = models.JSONField(default=list)
    expires_at = models.DateTimeField(db_index=True)
    updated_at = models.DateTimeField(auto_now=True)


class SearchIndexEntry(models.Model):
    """A lightweight, high-confidence title index for instant autocomplete."""

    source_name = models.CharField(max_length=100)
    source_id = models.CharField(max_length=100)
    title = models.CharField(max_length=500)
    aliases = models.JSONField(default=list, blank=True)
    poster_url = models.URLField(max_length=1000, blank=True)
    source_url = models.URLField(max_length=1000, blank=True)
    external_rating = models.DecimalField(max_digits=3, decimal_places=1, null=True, blank=True)
    popularity_boost = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source_name", "source_id"], name="unique_search_index_source")]
        indexes = [GinIndex(fields=["title"], name="search_index_title_trgm_idx", opclasses=["gin_trgm_ops"])]


class ShowEmbedding(models.Model):
    """One catalog-grounded semantic document per published show."""

    show = models.OneToOneField(Show, on_delete=models.CASCADE, related_name="semantic_document")
    source_text = models.TextField()
    content_hash = models.CharField(max_length=64, db_index=True)
    embedding = VectorField(dimensions=1536)
    embedded_at = models.DateTimeField(auto_now=True)


class AnimeArc(models.Model):
    """Editor-curated anime grouping based on a show's overall episode numbers."""

    show = models.ForeignKey(Show, on_delete=models.CASCADE, related_name="anime_arcs")
    title = models.CharField(max_length=120)
    episode_start = models.PositiveSmallIntegerField()
    episode_end = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        ordering = ("episode_start", "title")
        constraints = [models.UniqueConstraint(fields=("show", "title"), name="unique_anime_arc_title")]

    def clean(self):
        if self.episode_end is not None and self.episode_end < self.episode_start:
            raise ValidationError("The final episode must not come before the first episode.")

    def __str__(self):
        end = self.episode_end or "current"
        return f"{self.show}: {self.title} ({self.episode_start}–{end})"


class WatchlistItem(models.Model):
    class Status(models.TextChoices):
        PLAN_TO_WATCH = "plan", "Plan to Watch"
        WATCHING = "watching", "Watching"
        COMPLETED = "completed", "Completed"
        DROPPED = "dropped", "Dropped"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="watchlist_items")
    show = models.ForeignKey(Show, on_delete=models.CASCADE, related_name="saved_by")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLAN_TO_WATCH)
    current_season = models.PositiveSmallIntegerField(null=True, blank=True)
    current_episode = models.PositiveSmallIntegerField(null=True, blank=True)
    current_episode_image_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "show"], name="unique_watchlist_item")]
        ordering = ["-last_updated_at", "-created_at"]


class TasteProfile(models.Model):
    """Small, user-controlled preference signal used by Ask WatchVault."""

    class Vibe(models.TextChoices):
        FUNNY = "funny", "Funny"
        DARK = "dark", "Dark"
        MYSTERIOUS = "mysterious", "Mysterious"
        ACTION = "action", "Action-packed"
        EMOTIONAL = "emotional", "Emotional"
        SCARY = "scary", "Scary"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="taste_profile")
    preferred_vibe = models.CharField(max_length=20, choices=Vibe.choices, blank=True)
    favorite_show = models.ForeignKey(Show, null=True, blank=True, on_delete=models.SET_NULL, related_name="favorite_for_profiles")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Taste profile for {self.user}"
