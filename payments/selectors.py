from decimal import Decimal

from django.db.models import F, Q, Sum
from django.utils import timezone

from core.db import sum_money

from .models import Invoice, Payment, PaymentMethod, Refund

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
    if method:
        queryset = queryset.filter(method=method)
    if date_from:
        queryset = queryset.filter(paid_at__gte=date_from)
    if date_to:
        queryset = queryset.filter(paid_at__lte=date_to)
    return queryset.order_by('-paid_at', '-id')


def list_payment_methods(*, tenant):
    return PaymentMethod.all_objects.filter(tenant=tenant).order_by('name', 'id')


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


def _outstanding_total(queryset):
    unpaid = queryset.filter(total__gt=F('amount_paid') + F('waived_amount'))
    return sum_money(unpaid, F('total') - F('amount_paid') - F('waived_amount'))


def get_member_balance(*, member):
    """Total outstanding due of one member (FR-20)."""
    return _outstanding_total(
        Invoice.all_objects.filter(tenant=member.tenant, member=member)
    )


def get_member_dues_total(*, tenant):
    return _outstanding_total(Invoice.all_objects.filter(tenant=tenant))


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
    return sum_money(queryset)


def get_refunds_total(*, tenant, date_from=None, date_to=None):
    queryset = Refund.all_objects.filter(tenant=tenant)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    return sum_money(queryset)


def get_payments_by_method(*, tenant, date_from=None, date_to=None):
    queryset = Payment.all_objects.filter(tenant=tenant, voided_at__isnull=True)
    if date_from:
        queryset = queryset.filter(paid_at__gte=date_from)
    if date_to:
        queryset = queryset.filter(paid_at__lte=date_to)
    rows = queryset.values('method').annotate(total=Sum('amount')).order_by('method')
    return [
        {'method': row['method'], 'total': row['total']}
        for row in rows
        if row['total'] > ZERO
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
