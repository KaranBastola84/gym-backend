from django.conf import settings
from django.db import models

from core.models import TenantScopedModel


class Trainer(TenantScopedModel):
    """A trainer profile (FR-30). Trainers need a login only for front-desk work."""

    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    specialty = models.CharField(max_length=120, blank=True)
    working_hours = models.CharField(max_length=255, blank=True)
    bio = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="trainer_profiles",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="trainers_created",
        editable=False,
    )

    class Meta:
        indexes = [
            models.Index(fields=["tenant", "is_active"]),
            models.Index(fields=["tenant", "full_name"]),
        ]
        ordering = ["full_name", "id"]

    def __str__(self):
        return self.full_name
