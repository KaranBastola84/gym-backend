from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from audit.models import AuditLog
from audit.services import record_audit
from core.db import sum_money
from core.exceptions import DomainError
from core.tenancy import require_tenant

from .models import Invoice, Payment, PaymentMethod, Refund

ZERO = Decimal("0.00")


def create_membership_invoice(*, member, membership, plan, invoice_type, user, credit_amount=ZERO):
    """Create the invoice for a new, renewed or upgraded membership (FR-18)."""
    admission_fee = plan.admission_fee if invoice_type == Invoice.Type.NEW else ZERO
    gross = plan.price + admission_fee
    credit = min(credit_amount, gross)
    total = gross - credit
    with transaction.atomic():
        invoice = Invoice.objects.create(
            tenant=member.tenant,
            member=member,
            membership=membership,
            invoice_type=invoice_type,
            plan_name=plan.name,
            plan_price=plan.price,
            admission_fee=admission_fee,
            credit_amount=credit,
            total=total,
            created_by=user,
        )
        invoice.number = f"INV-{invoice.pk:06d}"
        invoice.save(update_fields=["number", "updated_at"])
    return invoice


@transaction.atomic
def record_payment(*, invoice, amount, method, user, paid_at=None, reference=""):
    """Record a full or partial payment against an invoice (FR-19, business rule 9)."""
    locked_invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    balance = locked_invoice.balance
    if balance <= 0:
        raise DomainError("This invoice has no balance due.", code="invoice_paid")
    if amount > balance:
        raise DomainError("Payment is more than the balance due.", code="overpayment")
    payment = Payment.objects.create(
        tenant=locked_invoice.tenant,
        invoice=locked_invoice,
        amount=amount,
        method=method,
        paid_at=paid_at or timezone.localdate(),
        reference=reference,
        received_by=user,
    )
    locked_invoice.amount_paid = locked_invoice.amount_paid + amount
    locked_invoice.save(update_fields=["amount_paid", "updated_at"])
    record_audit(
        actor=user,
        action=AuditLog.Action.PAYMENT,
        entity_type=AuditLog.Entity.PAYMENT,
        entity_id=payment.id,
        summary=f"Recorded {amount} on {locked_invoice.number}",
        new_values={
            "invoice": locked_invoice.number,
            "amount": str(amount),
            "method": method,
            "paid_at": str(payment.paid_at),
        },
    )
    return payment


@transaction.atomic
def void_payment(*, payment, reason, user):
    """Void a mistaken payment; the invoice becomes due again (FR-23)."""
    locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if locked_payment.is_voided:
        raise DomainError("This payment is already voided.", code="payment_voided")
    if Refund.all_objects.filter(tenant=locked_payment.tenant, payment=locked_payment).exists():
        raise DomainError(
            "A payment with a refund cannot be voided.", code="payment_has_refunds"
        )
    invoice = Invoice.objects.select_for_update().get(pk=locked_payment.invoice_id)
    locked_payment.voided_at = timezone.now()
    locked_payment.voided_by = user
    locked_payment.void_reason = reason
    locked_payment.save(update_fields=["voided_at", "voided_by", "void_reason", "updated_at"])
    invoice.amount_paid = max(invoice.amount_paid - locked_payment.amount, ZERO)
    invoice.save(update_fields=["amount_paid", "updated_at"])
    record_audit(
        actor=user,
        action=AuditLog.Action.VOID,
        entity_type=AuditLog.Entity.PAYMENT,
        entity_id=locked_payment.id,
        summary=f"Voided {locked_payment.amount} on {invoice.number}",
        old_values={
            "amount": str(locked_payment.amount),
            "method": locked_payment.method,
        },
        new_values={"void_reason": reason},
    )
    return locked_payment


@transaction.atomic
def refund_payment(*, payment, amount, reason, user, cancel_membership=False):
    """Refund part or all of a payment (FR-23, FR-56)."""
    locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if locked_payment.is_voided:
        raise DomainError("A voided payment cannot be refunded.", code="payment_voided")
    already_refunded = sum_money(
        Refund.all_objects.filter(tenant=locked_payment.tenant, payment=locked_payment)
    )
    refundable = locked_payment.amount - already_refunded
    if amount > refundable:
        raise DomainError(
            "Refund is more than the refundable amount.",
            code="refund_exceeds_payment",
        )
    full_refund = already_refunded + amount == locked_payment.amount
    invoice = Invoice.objects.select_for_update().get(pk=locked_payment.invoice_id)

    refund = Refund.objects.create(
        tenant=locked_payment.tenant,
        payment=locked_payment,
        amount=amount,
        reason=reason,
        refunded_by=user,
    )

    membership_cancelled = False
    if (full_refund or cancel_membership) and invoice.membership_id:
        from memberships.services import cancel_membership as cancel_membership_service

        membership = invoice.membership
        if membership.status != membership.Status.CANCELLED:
            cancel_membership_service(
                membership=membership,
                reason=f"Refund: {reason}",
                user=user,
            )
            membership_cancelled = True
    if full_refund:
        # A full refund removes the remaining due, so no new due appears (FR-56).
        invoice.waived_amount = invoice.waived_amount + invoice.balance
        invoice.save(update_fields=["waived_amount", "updated_at"])

    record_audit(
        actor=user,
        action=AuditLog.Action.REFUND,
        entity_type=AuditLog.Entity.PAYMENT,
        entity_id=locked_payment.id,
        summary=f"Refunded {amount} on {invoice.number}",
        new_values={
            "amount": str(amount),
            "reason": reason,
            "full_refund": full_refund,
            "membership_cancelled": membership_cancelled,
        },
    )
    return refund


def _ensure_unique_method_name(*, tenant, name, exclude_id=None):
    queryset = PaymentMethod.all_objects.filter(tenant=tenant, name__iexact=name)
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    if queryset.exists():
        raise DomainError(
            "A payment method with this name already exists.",
            code="payment_method_exists",
        )


def create_payment_method(*, data, user):
    tenant = require_tenant(user)
    name = data["name"].strip()
    _ensure_unique_method_name(tenant=tenant, name=name)
    method = PaymentMethod.all_objects.create(tenant=tenant, name=name, created_by=user)
    record_audit(
        actor=user,
        action=AuditLog.Action.CREATE,
        entity_type=AuditLog.Entity.PAYMENT_METHOD,
        entity_id=method.id,
        summary=f"Created payment method {method.name}",
        new_values={"name": method.name, "is_active": method.is_active},
    )
    return method


def update_payment_method(*, method, data, user):
    old_values = {"name": method.name, "is_active": method.is_active}
    if "name" in data:
        name = data["name"].strip()
        _ensure_unique_method_name(tenant=method.tenant, name=name, exclude_id=method.pk)
        method.name = name
    method.save()
    record_audit(
        actor=user,
        action=AuditLog.Action.UPDATE,
        entity_type=AuditLog.Entity.PAYMENT_METHOD,
        entity_id=method.id,
        summary=f"Updated payment method {method.name}",
        old_values=old_values,
        new_values={"name": method.name, "is_active": method.is_active},
    )
    return method


def deactivate_payment_method(*, method, user):
    if method.is_active:
        method.is_active = False
        method.save(update_fields=["is_active", "updated_at"])
        record_audit(
            actor=user,
            action=AuditLog.Action.DEACTIVATE,
            entity_type=AuditLog.Entity.PAYMENT_METHOD,
            entity_id=method.id,
            summary=f"Deactivated payment method {method.name}",
            old_values={"is_active": True},
            new_values={"is_active": False},
        )
    return method
