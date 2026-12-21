from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TenantScopedModel


class Expense(TenantScopedModel):
    """A gym expense such as rent, salaries or repairs (FR-36)."""

    category = models.CharField(max_length=80)
    description = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    expense_date = models.DateField(default=timezone.localdate)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="expenses_recorded",
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="expense_amount_positive"
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "expense_date"]),
            models.Index(fields=["tenant", "category"]),
        ]
        ordering = ["-expense_date", "-id"]

    def __str__(self):
        return f"{self.category} {self.amount} on {self.expense_date}"


class ExpenseCategory(TenantScopedModel):
    """A configurable expense category for one gym (FR-51)."""

    name = models.CharField(max_length=80)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="expense_categories_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "name"],
                name="unique_expense_category_name_per_tenant",
            ),
        ]
        indexes = [models.Index(fields=["tenant", "is_active"])]
        ordering = ["name"]

    def __str__(self):
        return self.name
