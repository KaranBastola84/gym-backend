from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TenantScopedModel


class Member(TenantScopedModel):
    """A gym member. Members are records only; they have no login."""

    class Gender(models.TextChoices):
        MALE = "male", "Male"
        FEMALE = "female", "Female"
        OTHER = "other", "Other"

    member_code = models.CharField(max_length=20, editable=False)
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    address = models.CharField(max_length=255, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=Gender.choices, blank=True)
    emergency_contact_name = models.CharField(max_length=150, blank=True)
    emergency_contact_phone = models.CharField(max_length=20, blank=True)
    join_date = models.DateField(default=timezone.localdate)
    health_notes = models.TextField(blank=True)
    photo = models.FileField(upload_to="member_photos/", blank=True)
    photo_consent = models.BooleanField(default=False)
    waiver_signed = models.BooleanField(default=False)
    waiver_signed_at = models.DateTimeField(null=True, blank=True)
    leaderboard_opt_out = models.BooleanField(default=False)
    trainer = models.ForeignKey(
        "trainers.Trainer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="members",
    )
    archived_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="members_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "member_code"], name="unique_member_code_per_tenant"
            )
        ]
        indexes = [
            models.Index(fields=["tenant", "phone"]),
            models.Index(fields=["tenant", "full_name"]),
            models.Index(fields=["tenant", "archived_at", "full_name"]),
        ]

    def __str__(self):
        return f"{self.member_code} - {self.full_name}"

    @property
    def status(self):
        return "archived" if self.archived_at else "active"
