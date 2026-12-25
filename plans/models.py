from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.contrib.postgres.fields.ranges import DateRangeField
from django.db import models
from django.db.models import F, Func, Q, Value

from core.models import TenantScopedModel


class Plan(TenantScopedModel):
    """A membership plan a gym sells (FR-13). Prices are set by the admin."""

    name = models.CharField(max_length=120)
    duration_days = models.PositiveIntegerField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    admission_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    included_services = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="plans_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(duration_days__gte=1),
                name="plan_duration_at_least_one_day",
            ),
            models.CheckConstraint(
                condition=models.Q(price__gte=0),
                name="plan_price_not_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(admission_fee__gte=0),
                name="plan_admission_fee_not_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "is_active"]),
            models.Index(fields=["tenant", "name"]),
        ]

    def __str__(self):
        return self.name


class Offer(TenantScopedModel):
    """An occasion offer on top of a regular plan (FR-85, FR-86)."""

    class DiscountType(models.TextChoices):
        FIXED_PRICE = "fixed_price", "Fixed price"
        PERCENT = "percent", "Percent off"
        AMOUNT = "amount", "Amount off"

    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="offers")
    occasion_name = models.CharField(max_length=120)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)
    discount_type = models.CharField(
        max_length=15, choices=DiscountType.choices, default=DiscountType.FIXED_PRICE
    )
    value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    free_admission = models.BooleanField(default=False)
    bonus_days = models.PositiveSmallIntegerField(default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="offers_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="offer_end_not_before_start",
            ),
            models.CheckConstraint(
                condition=models.Q(value__gte=0), name="offer_value_not_negative"
            ),
            models.CheckConstraint(
                condition=~models.Q(discount_type="percent") | models.Q(value__lte=100),
                name="offer_percent_at_most_100",
            ),
            ExclusionConstraint(
                name="offer_no_overlapping_active_dates_per_plan",
                expressions=[
                    ("tenant", RangeOperators.EQUAL),
                    ("plan", RangeOperators.EQUAL),
                    (
                        Func(
                            F("start_date"),
                            F("end_date"),
                            Value("[]"),
                            function="daterange",
                            output_field=DateRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=Q(is_active=True),
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "plan", "is_active"]),
            models.Index(fields=["tenant", "start_date", "end_date"]),
        ]
        ordering = ["-start_date", "-id"]

    def __str__(self):
        return f"{self.occasion_name} on {self.plan}"
