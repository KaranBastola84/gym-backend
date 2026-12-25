from decimal import Decimal

from django.db import models

from core.models import TimeStampedModel


class GymSettings(TimeStampedModel):
    """Admin-editable settings of one gym (FR-42)."""

    tenant = models.OneToOneField(
        "core.Tenant", on_delete=models.CASCADE, related_name="gym_settings"
    )
    gym_name = models.CharField(max_length=150, blank=True)
    gym_address = models.CharField(max_length=255, blank=True)
    gym_phone = models.CharField(max_length=30, blank=True)
    gym_email = models.EmailField(blank=True)
    receipt_header = models.CharField(max_length=255, blank=True)
    receipt_footer = models.CharField(max_length=255, blank=True)
    grace_days = models.PositiveSmallIntegerField(default=0)
    expiring_days = models.PositiveSmallIntegerField(default=7)
    reminder_days = models.PositiveSmallIntegerField(default=3)
    inactive_days = models.PositiveSmallIntegerField(default=30)
    rest_days = models.PositiveSmallIntegerField(default=1)
    discount_max_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(discount_max_percent__gte=0)
                & models.Q(discount_max_percent__lte=100),
                name="settings_discount_percent_between_0_and_100",
            ),
        ]
        verbose_name_plural = "gym settings"

    def __str__(self):
        return f"Settings for {self.tenant}"
