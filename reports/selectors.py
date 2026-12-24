from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Sum
from django.utils import timezone

from accounts.models import User
from attendance import selectors as attendance_selectors
from attendance.models import Attendance
from expenses import selectors as expense_selectors
from gym_settings.services import get_settings
from members import selectors as member_selectors
from memberships import selectors as membership_selectors
from payments import selectors as payment_selectors
from payments.models import Payment, Refund

ZERO = Decimal("0.00")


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
        ) - payment_selectors.get_refunds_total(tenant=tenant, date_from=today, date_to=today)
    return {
        "active_members": membership_selectors.count_active_members(tenant=tenant, today=today),
        "today_check_ins": attendance_selectors.count_check_ins(
            tenant=tenant, date_from=today, date_to=today
        ),
        "expiring_memberships": membership_selectors.list_expiring(
            tenant=tenant, days=settings.expiring_days, today=today
        ).count(),
        "total_dues": payment_selectors.get_member_dues_total(tenant=tenant),
        "today_collection": collection,
        "today_revenue": revenue,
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
        "date_from": date_from,
        "date_to": date_to,
        "revenue": revenue,
        "refunds": refunds,
        "net_revenue": revenue - refunds,
        "outstanding_dues": payment_selectors.get_member_dues_total(tenant=tenant),
        "new_members": member_selectors.count_new_members(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        "renewals": payment_selectors.count_invoices_by_type(
            tenant=tenant,
            invoice_type="renewal",
            date_from=date_from,
            date_to=date_to,
        ),
        "attendance": attendance_selectors.count_check_ins(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        "expenses": expense_selectors.get_expenses_total(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        "payments_by_method": payment_selectors.get_payments_by_method(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
        "expenses_by_category": expense_selectors.get_expenses_by_category(
            tenant=tenant, date_from=date_from, date_to=date_to
        ),
    }


def get_staff_activity(*, tenant, date_from, date_to):
    """Collections, voids, refunds and check-in overrides per staff member (FR-49)."""
    staff = list(
        User.objects.filter(tenant=tenant)
        .order_by("username")
        .values("id", "username", "first_name", "last_name")
    )
    payments = {
        row["received_by"]: row
        for row in Payment.all_objects.filter(
            tenant=tenant,
            voided_at__isnull=True,
            paid_at__range=(date_from, date_to),
        )
        .values("received_by")
        .annotate(total=Sum("amount"), count=Count("id"))
    }
    voids = {
        row["voided_by"]: row
        for row in Payment.all_objects.filter(
            tenant=tenant,
            voided_at__date__range=(date_from, date_to),
        )
        .values("voided_by")
        .annotate(count=Count("id"))
    }
    refunds = {
        row["refunded_by"]: row
        for row in Refund.all_objects.filter(
            tenant=tenant,
            created_at__date__range=(date_from, date_to),
        )
        .values("refunded_by")
        .annotate(total=Sum("amount"), count=Count("id"))
    }
    visits = {
        row["recorded_by"]: row
        for row in Attendance.all_objects.filter(
            tenant=tenant,
            date__range=(date_from, date_to),
        )
        .values("recorded_by")
        .annotate(count=Count("id"))
    }
    overrides = {
        row["recorded_by"]: row
        for row in Attendance.all_objects.filter(
            tenant=tenant,
            date__range=(date_from, date_to),
        )
        .exclude(override_reason="")
        .values("recorded_by")
        .annotate(count=Count("id"))
    }
    rows = []
    for member in staff:
        user_id = member["id"]
        name = f"{member['first_name']} {member['last_name']}".strip() or member["username"]
        rows.append(
            {
                "user_id": user_id,
                "username": member["username"],
                "name": name,
                "collections": (payments.get(user_id) or {}).get("total") or ZERO,
                "payments_count": (payments.get(user_id) or {}).get("count") or 0,
                "voids_count": (voids.get(user_id) or {}).get("count") or 0,
                "refunds": (refunds.get(user_id) or {}).get("total") or ZERO,
                "refunds_count": (refunds.get(user_id) or {}).get("count") or 0,
                "check_ins": (visits.get(user_id) or {}).get("count") or 0,
                "check_in_overrides": (overrides.get(user_id) or {}).get("count") or 0,
            }
        )
    return {"date_from": date_from, "date_to": date_to, "staff": rows}


def get_daily_closing(*, tenant, date, counted_cash=None):
    """Per-staff collections by method for one day, with optional cash check (FR-24, FR-71)."""
    rows = (
        Payment.all_objects.filter(tenant=tenant, voided_at__isnull=True, paid_at=date)
        .values("received_by", "received_by__username", "method")
        .annotate(total=Sum("amount"))
        .order_by("received_by__username", "method")
    )
    staff_rows = {}
    method_totals = {}
    for row in rows:
        totals = staff_rows.setdefault(
            row["received_by"],
            {
                "user_id": row["received_by"],
                "username": row["received_by__username"],
                "total": ZERO,
                "by_method": [],
            },
        )
        totals["total"] += row["total"]
        totals["by_method"].append({"method": row["method"], "total": row["total"]})
        method_totals[row["method"]] = method_totals.get(row["method"], ZERO) + row["total"]
    recorded_cash = method_totals.get(Payment.Method.CASH, ZERO)
    difference = None
    if counted_cash is not None:
        difference = counted_cash - recorded_cash
    return {
        "date": date,
        "staff": list(staff_rows.values()),
        "by_method": [
            {"method": method, "total": total}
            for method, total in sorted(method_totals.items())
        ],
        "recorded_cash": recorded_cash,
        "counted_cash": counted_cash,
        "difference": difference,
    }
