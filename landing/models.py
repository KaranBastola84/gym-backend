from django.conf import settings
from django.db import models

from core.models import TenantScopedModel, TimeStampedModel


class LandingPage(TimeStampedModel):
    """Public landing page content for one gym (FR-78, FR-79, FR-82)."""

    tenant = models.OneToOneField(
        "core.Tenant", on_delete=models.CASCADE, related_name="landing_page"
    )
    headline = models.CharField(max_length=150, blank=True)
    subheadline = models.CharField(max_length=255, blank=True)
    about = models.TextField(blank=True)
    opening_hours = models.TextField(blank=True)
    location = models.TextField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    contact_email = models.EmailField(blank=True)
    show_stats = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="landing_pages_updated",
        editable=False,
    )

    def __str__(self):
        return f"Landing page for {self.tenant}"


class LandingSection(TenantScopedModel):
    """A reorderable content section on the landing page (FR-79)."""

    title = models.CharField(max_length=150)
    body = models.TextField(blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_visible = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=["tenant", "is_visible", "sort_order"])]
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.title


class LandingPhoto(TenantScopedModel):
    """A photo shown on the public landing page (FR-78, FR-79)."""

    image = models.FileField(upload_to="landing_photos/")
    caption = models.CharField(max_length=255, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_visible = models.BooleanField(default=True)

    class Meta:
        indexes = [models.Index(fields=["tenant", "is_visible", "sort_order"])]
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.caption or f"Photo {self.pk}"


class LandingReview(TenantScopedModel):
    """A genuine review published only with the reviewer's permission (FR-80, FR-84)."""

    reviewer_name = models.CharField(max_length=120)
    reviewer_role = models.CharField(max_length=120, blank=True)
    rating = models.PositiveSmallIntegerField(default=5)
    review_text = models.TextField()
    consent_given = models.BooleanField(default=False)
    is_published = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1) & models.Q(rating__lte=5),
                name="landing_review_rating_between_1_and_5",
            ),
        ]
        indexes = [models.Index(fields=["tenant", "is_published"])]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.reviewer_name} ({self.rating})"
