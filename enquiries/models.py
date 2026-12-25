from django.conf import settings
from django.db import models

from core.models import TenantScopedModel


class Enquiry(TenantScopedModel):
    """A person who asked about joining but has not joined yet (FR-12)."""

    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        JOINED = "joined", "Joined"
        LOST = "lost", "Lost"

    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    source = models.CharField(max_length=80, blank=True)
    interest = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    follow_up_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="enquiries_created",
        editable=False,
    )

    class Meta:
        indexes = [
            models.Index(fields=["tenant", "status"]),
            models.Index(fields=["tenant", "follow_up_date"]),
            models.Index(fields=["tenant", "phone"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.name} ({self.phone})"


class EnquiryFollowUp(TenantScopedModel):
    """One follow-up note on an enquiry (FR-12)."""

    enquiry = models.ForeignKey(Enquiry, on_delete=models.CASCADE, related_name="followups")
    note = models.TextField()
    next_follow_up_date = models.DateField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="enquiry_followups_created",
        editable=False,
    )

    class Meta:
        indexes = [models.Index(fields=["tenant", "enquiry"])]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Follow-up on {self.enquiry_id}"
