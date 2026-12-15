from datetime import timedelta

from django.utils import timezone

from attendance import selectors as attendance_selectors
from expenses import selectors as expense_selectors
from gym_settings.services import get_settings
from members import selectors as member_selectors
from memberships import selectors as membership_selectors
from payments import selectors as payment_selectors


def get_dashboard(*, tenant, user, today=None):
    """Counters for the dashboard (FR-37). Staff see only their own collection."""
    today = today or timezone.localdate()
    settings = get_settings(tenant=tenant)
    collection = payment_selectors.get_payments_total(
        tenant=tenant,
        date_from=today,
        date_to=today,
        received_by=None if user.is_admin else user,
    )
    revenue = None
    if user.is_admin:
        revenue = payment_selectors.get_payments_total(
            tenant=tenant, date_from=today, date_to=today
        ) - payment_selectors.get_refunds_total(
            tenant=tenant, date_from=today, date_to=today
        )
    return {
        'active_members': membership_selectors.count_active_members(
            tenant=tenant, today=today
        ),
        'today_check_ins': attendance_selectors.count_check_ins(
            tenant=tenant, date_from=today, date_to=today
        ),
        'expiring_memberships': membership_selectors.list_expiring(
            tenant=tenant, days=settings.expiring_days, today=today
        ).count(),
        'total_dues': payment_selectors.get_member_dues_total(tenant=tenant),
        'today_collection': collection,
        'today_revenue': revenue,
    }


def get_report_summary(*, tenant, date_from=None, date_to=None):
    """Financial and activity summary for a date range (FR-40)."""
    today = timezone.localdate()
    date_from = date_from or today
    date_to = date_to or date_from + timedelta(days=0)
    revenue = payment_selectors.get_payments_total(
        tenant=tenant, date_from=date_from, date_to=date_to
    )
    refunds = payment_selectors.get_refunds_total(
        tenant=tenant, date_from=date_from, date_to=date_to
    )
    return {
        'date_from': date_from,
        'date_to': date_to,
        'revenue': revenue,
        'refunds': refunds,
        'net_revenue': revenue - refunds,
        'outstanding_dues': payment_selectors.get_member_dues_total(tenant=tenant),
        'new_members': member_selectors.count_new_members(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        'renewals': payment_selectors.count_invoices_by_type(
            tenant=tenant,
            invoice_type='renewal',
            date_from=date_from,
            date_to=date_to,
        ),
        'attendance': attendance_selectors.count_check_ins(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        'expenses': expense_selectors.get_expenses_total(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        'payments_by_method': payment_selectors.get_payments_by_method(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        'expenses_by_category': expense_selectors.get_expenses_by_category(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
    }
