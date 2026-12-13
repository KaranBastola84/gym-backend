from django.conf import settings
from django.db import models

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
        related_name='plans_created',
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(duration_days__gte=1),
                name='plan_duration_at_least_one_day',
            ),
            models.CheckConstraint(
                condition=models.Q(price__gte=0),
                name='plan_price_not_negative',
            ),
            models.CheckConstraint(
                condition=models.Q(admission_fee__gte=0),
                name='plan_admission_fee_not_negative',
            ),
        ]
        indexes = [
            models.Index(fields=['tenant', 'is_active']),
            models.Index(fields=['tenant', 'name']),
        ]

    def __str__(self):
        return self.name
