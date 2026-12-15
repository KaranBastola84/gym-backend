from decimal import Decimal

from django.db.models import F, Q
from django.utils import timezone

from .models import Invoice, Payment, Refund

ZERO = Decimal('0.00')

INVOICE_STATUS_CHOICES = ('all', 'paid', 'unpaid')


def list_invoices(*, tenant, member_id=None, status='all', search=None):
    queryset = Invoice.objects.filter(tenant=tenant).select_related(
        'member', 'membership'
    )
    if member_id:
        queryset = queryset.filter(member_id=member_id)
    if status == 'paid':
        queryset = queryset.filter(
            total__lte=F('amount_paid') + F('waived_amount')
        )
    elif status == 'unpaid':
        queryset = queryset.filter(total__gt=F('amount_paid') + F('waived_amount'))
    if search:
        text = search.strip()
        queryset = queryset.filter(
            Q(number__icontains=text)
            | Q(member__full_name__icontains=text)
            | Q(member__phone__icontains=text)
            | Q(member__member_code__icontains=text)
        )
    return queryset.order_by('-created_at', '-id')


def list_payments(
    *,
    tenant,
    invoice_id=None,
    member_id=None,
    method=None,
    date_from=None,
    date_to=None,
):
    queryset = Payment.objects.filter(tenant=tenant).select_related(
        'invoice', 'invoice__member', 'received_by'
    )
    if invoice_id:
        queryset = queryset.filter(invoice_id=invoice_id)
    if member_id:
        queryset = queryset.filter(invoice__member_id=member_id)
    if method in Payment.Method.values:
        queryset = queryset.filter(method=method)
    if date_from:
        queryset = queryset.filter(paid_at__gte=date_from)
    if date_to:
        queryset = queryset.filter(paid_at__lte=date_to)
    return queryset.order_by('-paid_at', '-id')


def list_refunds(*, tenant, payment_id=None):
    queryset = Refund.objects.filter(tenant=tenant).select_related(
        'payment', 'refunded_by'
    )
    if payment_id:
        queryset = queryset.filter(payment_id=payment_id)
    return queryset.order_by('-created_at', '-id')


def get_membership_invoice(*, membership):
    return (
        Invoice.all_objects.filter(
            tenant=membership.tenant, membership=membership
        )
        .select_related('member')
        .order_by('-id')
        .first()
    )


def get_member_balance(*, member):
    """Total outstanding due of one member (FR-20)."""
    invoices = Invoice.objects.filter(member=member)
    total_due = ZERO
    for invoice in invoices:
        total_due += invoice.balance
    return total_due


def get_member_dues_total(*, tenant):
    total_due = ZERO
    for invoice in Invoice.objects.filter(tenant=tenant):
        total_due += invoice.balance
    return total_due


def get_payments_total(*, tenant, date_from=None, date_to=None, received_by=None):
    """Sum of non-voided payments in a date range (FR-40)."""
    queryset = Payment.all_objects.filter(
        tenant=tenant, voided_at__isnull=True
    )
    if date_from:
        queryset = queryset.filter(paid_at__gte=date_from)
    if date_to:
        queryset = queryset.filter(paid_at__lte=date_to)
    if received_by is not None:
        queryset = queryset.filter(received_by=received_by)
    total = ZERO
    for amount in queryset.values_list('amount', flat=True):
        total += amount
    return total


def get_refunds_total(*, tenant, date_from=None, date_to=None):
    queryset = Refund.all_objects.filter(tenant=tenant)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    total = ZERO
    for amount in queryset.values_list('amount', flat=True):
        total += amount
    return total


def get_payments_by_method(*, tenant, date_from=None, date_to=None):
    queryset = Payment.all_objects.filter(tenant=tenant, voided_at__isnull=True)
    if date_from:
        queryset = queryset.filter(paid_at__gte=date_from)
    if date_to:
        queryset = queryset.filter(paid_at__lte=date_to)
    totals = dict.fromkeys(Payment.Method.values, ZERO)
    for method, amount in queryset.values_list('method', 'amount'):
        totals[method] += amount
    return [
        {'method': method, 'total': total}
        for method, total in totals.items()
        if total > ZERO
    ]


def count_invoices_by_type(*, tenant, invoice_type, date_from=None, date_to=None):
    queryset = Invoice.all_objects.filter(tenant=tenant, invoice_type=invoice_type)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    return queryset.count()


def get_receipt_data(*, invoice):
    """Everything a receipt needs, as of now (FR-21)."""
    from gym_settings.services import get_settings

    settings = get_settings(tenant=invoice.tenant)
    payments = list_payments(tenant=invoice.tenant, invoice_id=invoice.id)
    return {
        'gym': {
            'gym_name': settings.gym_name,
            'gym_address': settings.gym_address,
            'gym_phone': settings.gym_phone,
            'gym_email': settings.gym_email,
            'receipt_header': settings.receipt_header,
            'receipt_footer': settings.receipt_footer,
        },
        'invoice': invoice,
        'payments': list(payments),
        'balance': invoice.balance,
        'generated_at': timezone.now(),
    }
