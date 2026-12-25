from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from core.models import TenantScopedModel

ZERO = Decimal("0.00")


class Invoice(TenantScopedModel):
    """Bill for a membership (FR-18). Prices are snapshots, never changed later."""

    class Type(models.TextChoices):
        NEW = "new", "New membership"
        RENEWAL = "renewal", "Renewal"
        UPGRADE = "upgrade", "Upgrade"
        SALE = "sale", "Shop sale"

    number = models.CharField(max_length=20, editable=False)
    member = models.ForeignKey("members.Member", on_delete=models.PROTECT, related_name="invoices")
    membership = models.ForeignKey(
        "memberships.Membership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    invoice_type = models.CharField(max_length=10, choices=Type.choices)
    plan_name = models.CharField(max_length=120, blank=True)
    plan_price = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    admission_fee = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    credit_amount = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    discount_reason = models.CharField(max_length=255, blank=True)
    discount_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoices_discounted",
        editable=False,
    )
    offer = models.ForeignKey(
        "plans.Offer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invoices",
        editable=False,
    )
    offer_name = models.CharField(max_length=120, blank=True)
    regular_price = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    final_price = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    waived_amount = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="invoices_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "number"], name="unique_invoice_number_per_tenant"
            ),
            models.CheckConstraint(
                condition=models.Q(total__gte=0), name="invoice_total_not_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(plan_price__gte=0), name="invoice_price_not_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(admission_fee__gte=0),
                name="invoice_admission_fee_not_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(credit_amount__gte=0),
                name="invoice_credit_not_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(discount_percent__gte=0)
                & models.Q(discount_percent__lte=100),
                name="invoice_discount_percent_between_0_and_100",
            ),
            models.CheckConstraint(
                condition=models.Q(discount_amount__gte=0),
                name="invoice_discount_amount_not_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(regular_price__gte=0),
                name="invoice_regular_price_not_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(final_price__gte=0),
                name="invoice_final_price_not_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_paid__gte=0),
                name="invoice_amount_paid_not_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(waived_amount__gte=0),
                name="invoice_waived_not_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "member"]),
            models.Index(fields=["tenant", "created_at"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.number} - {self.member}"

    @property
    def balance(self):
        remaining = self.total - self.amount_paid - self.waived_amount
        return remaining if remaining > 0 else ZERO


class Payment(TenantScopedModel):
    """Money received against an invoice (FR-19). Never deleted; voided instead."""

    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        BANK_TRANSFER = "bank_transfer", "Bank transfer"
        ESEWA = "esewa", "eSewa"
        KHALTI = "khalti", "Khalti"

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=20, choices=Method.choices)
    paid_at = models.DateField(default=timezone.localdate)
    reference = models.CharField(max_length=100, blank=True)
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payments_received",
        editable=False,
    )
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payments_voided",
        editable=False,
    )
    void_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="payment_amount_positive"
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "invoice"]),
            models.Index(fields=["tenant", "paid_at"]),
            models.Index(fields=["tenant", "received_by", "paid_at"]),
        ]
        ordering = ["-paid_at", "-id"]

    def __str__(self):
        return f"{self.amount} {self.method} for {self.invoice.number}"

    @property
    def is_voided(self):
        return self.voided_at is not None


class Refund(TenantScopedModel):
    """Money returned to a member for a payment (FR-23, FR-56)."""

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reason = models.CharField(max_length=255)
    refunded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="refunds_made",
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="refund_amount_positive"),
        ]
        indexes = [
            models.Index(fields=["tenant", "payment"]),
            models.Index(fields=["tenant", "created_at"]),
        ]
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"Refund {self.amount} for payment {self.payment_id}"


class PaymentMethod(TenantScopedModel):
    """A configurable payment method for one gym (FR-51)."""

    name = models.CharField(max_length=20)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_methods_created",
        editable=False,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "name"],
                name="unique_payment_method_name_per_tenant",
            ),
        ]
        indexes = [models.Index(fields=["tenant", "is_active"])]
        ordering = ["name"]

    def __str__(self):
        return self.name
