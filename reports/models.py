from django.conf import settings
from django.db import models

from core.models import TenantScopedModel


class ReminderLog(TenantScopedModel):
    """A reminder that was prepared through the message provider interface (FR-39).

    With the default mock provider, status is 'mock_sent': nothing leaves the server.
    """

    class Kind(models.TextChoices):
        EXPIRY = "expiry", "Membership expiry"
        DUE = "due", "Outstanding dues"

    class Channel(models.TextChoices):
        SMS = "sms", "SMS"
        EMAIL = "email", "Email"

    class Status(models.TextChoices):
        MOCK_SENT = "mock_sent", "Mock sent (not delivered)"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    member = models.ForeignKey(
        "members.Member", on_delete=models.PROTECT, related_name="reminder_logs"
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    recipient = models.CharField(max_length=150)
    message = models.TextField()
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.MOCK_SENT
    )
    provider = models.CharField(max_length=40, default="mock")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reminders_sent",
        editable=False,
    )

    class Meta:
        indexes = [
            models.Index(fields=["tenant", "created_at"]),
            models.Index(fields=["tenant", "member", "kind"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.kind} reminder for {self.member_id} ({self.status})"
