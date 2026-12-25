from decimal import Decimal

from django.conf import settings
from django.db import models

from core.models import TenantScopedModel


class Product(TenantScopedModel):
    """A shop product with stock and a low-stock threshold (FR-35)."""

    name = models.CharField(max_length=120)
    sku = models.CharField(max_length=60, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    stock_quantity = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=5)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="products_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(price__gte=0), name="product_price_not_negative"
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "is_active"]),
            models.Index(fields=["tenant", "name"]),
        ]
        ordering = ["name", "id"]

    def __str__(self):
        return self.name

    @property
    def is_low_stock(self):
        return self.stock_quantity <= self.low_stock_threshold


class SaleItem(TenantScopedModel):
    """One product line on a shop sale invoice (FR-35)."""

    invoice = models.ForeignKey(
        "payments.Invoice", on_delete=models.CASCADE, related_name="items"
    )
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sale_items")
    product_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    line_total = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=1), name="sale_item_quantity_at_least_one"
            ),
            models.CheckConstraint(
                condition=models.Q(unit_price__gte=0), name="sale_item_price_not_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(line_total__gte=0), name="sale_item_total_not_negative"
            ),
        ]
        indexes = [models.Index(fields=["tenant", "invoice"])]
        ordering = ["id"]

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"
