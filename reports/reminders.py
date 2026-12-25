"""Reminder provider interface (FR-39).

The default provider is a clearly marked mock: it logs the reminder and stores a
ReminderLog with status 'mock_sent'. It never presents a reminder as delivered.
Set REMINDER_PROVIDER to a real provider name and supply its keys in .env to go live.
"""

import os
from decimal import Decimal

from django.utils import timezone

from core.exceptions import DomainError
from gym_settings.services import get_settings
from memberships import selectors as membership_selectors
from payments import selectors as payment_selectors
from payments.models import Invoice

from .models import ReminderLog

ZERO = Decimal("0.00")


def reminder_provider_name():
    return os.environ.get("REMINDER_PROVIDER", "mock").strip() or "mock"


def _expiry_targets(*, tenant, today, reminder_days):
    targets = []
    for membership in membership_selectors.list_expiring(
        tenant=tenant, days=reminder_days, today=today
    ):
        member = membership.member
        message = (
            f"Hi {member.full_name}, your {membership.plan.name} membership expires on "
            f"{membership.expiry_date}. Please renew at the front desk."
        )
        targets.append(
            {
                "member": member,
                "kind": ReminderLog.Kind.EXPIRY,
                "message": message,
            }
        )
    return targets


def _due_targets(*, tenant):
    rows = (
        Invoice.all_objects.filter(
            tenant=tenant,
            total__gt=models_balance(),
        )
        .select_related("member")
        .order_by("member__full_name")
    )
    targets = []
    for invoice in rows:
        balance = invoice.balance
        if balance <= ZERO:
            continue
        member = invoice.member
        targets.append(
            {
                "member": member,
                "kind": ReminderLog.Kind.DUE,
                "message": (
                    f"Hi {member.full_name}, you have an outstanding due of {balance} "
                    f"on invoice {invoice.number}. Please pay at the front desk."
                ),
            }
        )
    return targets


def models_balance():
    from django.db.models import F

    return F("amount_paid") + F("waived_amount")


def build_targets(*, tenant, today=None, kind=None):
    today = today or timezone.localdate()
    settings = get_settings(tenant=tenant)
    targets = []
    if kind in (None, ReminderLog.Kind.EXPIRY):
        targets.extend(
            _expiry_targets(tenant=tenant, today=today, reminder_days=settings.reminder_days)
        )
    if kind in (None, ReminderLog.Kind.DUE):
        targets.extend(_due_targets(tenant=tenant))
    return targets


def _recipient(member, channel):
    if channel == ReminderLog.Channel.EMAIL:
        return member.email if hasattr(member, "email") else ""
    return member.phone


def send_reminders(*, tenant, user, channel=ReminderLog.Channel.SMS, kind=None):
    """Create reminder logs. With the mock provider nothing is delivered."""
    provider = reminder_provider_name()
    if provider != "mock":
        raise DomainError(
            "This reminder provider is not connected yet. Set REMINDER_PROVIDER=mock "
            "or give the provider keys to the owner.",
            code="reminder_provider_not_configured",
        )
    targets = build_targets(tenant=tenant, kind=kind)
    logs = []
    for target in targets:
        member = target["member"]
        recipient = _recipient(member, channel)
        if not recipient:
            continue
        logs.append(
            ReminderLog.all_objects.create(
                tenant=tenant,
                member=member,
                kind=target["kind"],
                channel=channel,
                recipient=str(recipient),
                message=target["message"],
                status=ReminderLog.Status.MOCK_SENT,
                provider=provider,
                created_by=user,
            )
        )
    return logs


def daily_summary(*, tenant, date=None):
    """Collections, check-ins, refunds and expenses for one day (FR-73)."""
    from attendance import selectors as attendance_selectors
    from expenses import selectors as expense_selectors
    from members import selectors as member_selectors

    today = date or timezone.localdate()
    collections = payment_selectors.get_payments_total(
        tenant=tenant, date_from=today, date_to=today
    )
    refunds = payment_selectors.get_refunds_total(tenant=tenant, date_from=today, date_to=today)
    expenses = expense_selectors.get_expenses_total(
        tenant=tenant, date_from=today, date_to=today
    )
    return {
        "date": today,
        "collections": collections,
        "refunds": refunds,
        "expenses": expenses,
        "net": collections - refunds - expenses,
        "check_ins": attendance_selectors.count_check_ins(
            tenant=tenant, date_from=today, date_to=today
        ),
        "new_members": member_selectors.count_new_members(
            tenant=tenant, date_from=today, date_to=today
        ),
    }
