from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TenantScopedModel


class Attendance(TenantScopedModel):
    """One member visit per day (FR-27, FR-63 to FR-66)."""

    class Method(models.TextChoices):
        MANUAL = 'manual', 'Manual'
        FINGERPRINT = 'fingerprint', 'Fingerprint'
        CARD = 'card', 'Card'

    member = models.ForeignKey(
        'members.Member', on_delete=models.PROTECT, related_name='attendance'
    )
    date = models.DateField(default=timezone.localdate)
    check_in_at = models.DateTimeField(default=timezone.now)
    check_out_at = models.DateTimeField(null=True, blank=True)
    method = models.CharField(
        max_length=15, choices=Method.choices, default=Method.MANUAL
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='attendance_recorded',
        editable=False,
    )
    override_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'member', 'date'],
                name='one_attendance_per_member_per_day',
            ),
        ]
        indexes = [
            models.Index(fields=['tenant', 'date']),
            models.Index(fields=['tenant', 'member', 'date']),
        ]
        ordering = ['-date', '-check_in_at', '-id']

    def __str__(self):
        return f'{self.member} on {self.date}'
