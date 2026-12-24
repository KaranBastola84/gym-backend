from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.contrib.postgres.fields.ranges import DateRangeField
from django.db import models
from django.db.models import F, Func, Q, Value

from core.models import TenantScopedModel


class Membership(TenantScopedModel):
    """One member's plan period (FR-14 to FR-16)."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CANCELLED = "cancelled", "Cancelled"

    member = models.ForeignKey(
        "members.Member", on_delete=models.PROTECT, related_name="memberships"
    )
    plan = models.ForeignKey("plans.Plan", on_delete=models.PROTECT, related_name="memberships")
    start_date = models.DateField()
    expiry_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    frozen_from = models.DateField(null=True, blank=True)
    frozen_until = models.DateField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="memberships_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(expiry_date__gte=models.F("start_date")),
                name="membership_expiry_not_before_start",
            ),
            ExclusionConstraint(
                name="membership_no_overlapping_active_dates",
                expressions=[
                    ("tenant", RangeOperators.EQUAL),
                    ("member", RangeOperators.EQUAL),
                    (
                        Func(
                            F("start_date"),
                            F("expiry_date"),
                            Value("[]"),
                            function="daterange",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(status="active"),
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "member"]),
            models.Index(fields=["tenant", "expiry_date"]),
            models.Index(fields=["tenant", "status", "expiry_date"]),
        ]
        ordering = ["-start_date", "-id"]

    def __str__(self):
        return f"{self.member} - {self.plan} ({self.start_date} to {self.expiry_date})"
