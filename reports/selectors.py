from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, F, OuterRef, Q, Subquery, Sum
from django.utils import timezone

from accounts.models import LoginActivity, User
from attendance import selectors as attendance_selectors
from attendance.models import Attendance
from expenses import selectors as expense_selectors
from gym_settings.services import get_settings
from members import selectors as member_selectors
from members.models import Member
from memberships import selectors as membership_selectors
from memberships.models import Membership
from payments import selectors as payment_selectors
from payments.models import Invoice, Payment, Refund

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


def get_action_list(*, tenant, today=None):
    """Daily action list: dues, expiring memberships and members in grace (FR-70)."""
    today = today or timezone.localdate()
    settings = get_settings(tenant=tenant)
    dues_rows = (
        Invoice.all_objects.filter(
            tenant=tenant, total__gt=F("amount_paid") + F("waived_amount")
        )
        .values(
            "member_id",
            "member__member_code",
            "member__full_name",
            "member__phone",
        )
        .annotate(
            balance=Sum(F("total") - F("amount_paid") - F("waived_amount"))
        )
        .order_by("-balance", "member__full_name")
    )
    dues = [
        {
            "member": row["member_id"],
            "member_code": row["member__member_code"],
            "member_name": row["member__full_name"],
            "phone": row["member__phone"],
            "balance": row["balance"],
        }
        for row in dues_rows
    ]
    expiring = [
        {
            "membership": membership.id,
            "member": membership.member_id,
            "member_code": membership.member.member_code,
            "member_name": membership.member.full_name,
            "phone": membership.member.phone,
            "plan_name": membership.plan.name,
            "expiry_date": membership.expiry_date,
            "days_left": (membership.expiry_date - today).days,
        }
        for membership in membership_selectors.list_expiring(
            tenant=tenant, days=settings.expiring_days, today=today
        )
    ]
    grace_start = today - timedelta(days=settings.grace_days)
    grace_query = Membership.all_objects.filter(
        tenant=tenant,
        status=Membership.Status.ACTIVE,
        expiry_date__lt=today,
    ).select_related("member", "plan")
    if settings.grace_days == 0:
        grace_query = grace_query.none()
    else:
        grace_query = grace_query.filter(expiry_date__gte=grace_start)
    in_grace = [
        {
            "membership": membership.id,
            "member": membership.member_id,
            "member_code": membership.member.member_code,
            "member_name": membership.member.full_name,
            "phone": membership.member.phone,
            "plan_name": membership.plan.name,
            "expiry_date": membership.expiry_date,
            "grace_days_left": settings.grace_days
            + (membership.expiry_date - today).days,
        }
        for membership in grace_query.order_by("expiry_date", "id")
    ]
    return {
        "date": today,
        "dues": dues,
        "expiring": expiring,
        "in_grace": in_grace,
    }


def get_inactive_members(*, tenant, days, today=None):
    """Active paying members with no visit in the last days (FR-69)."""
    today = today or timezone.localdate()
    cutoff = today - timedelta(days=days)
    active_ids = (
        Membership.all_objects.filter(
            tenant=tenant,
            status=Membership.Status.ACTIVE,
            expiry_date__gte=today,
        )
        .values("member_id")
    )
    last_visit = (
        Attendance.all_objects.filter(tenant=tenant, member=OuterRef("pk"))
        .order_by("-date")
        .values("date")[:1]
    )
    members = (
        Member.objects.filter(tenant=tenant, archived_at__isnull=True, pk__in=active_ids)
        .annotate(last_visit=Subquery(last_visit))
        .filter(Q(last_visit__lt=cutoff) | Q(last_visit__isnull=True))
        .order_by(F("last_visit").asc(nulls_first=True), "full_name", "id")
    )
    rows = []
    for member in members:
        last = member.last_visit
        rows.append(
            {
                "member": member.id,
                "member_code": member.member_code,
                "member_name": member.full_name,
                "phone": member.phone,
                "last_visit": last,
                "days_since": (today - last).days if last else None,
            }
        )
    return {"days": days, "date": today, "members": rows}


def get_unusual_activity(*, tenant, now=None):
    """Alerts for repeated failed logins and many voided payments/refunds (FR-50)."""
    now = now or timezone.now()
    alerts = []
    since = now - timedelta(hours=24)
    failed = (
        LoginActivity.objects.filter(
            tenant=tenant, action=LoginActivity.Action.FAILED, created_at__gte=since
        )
        .values("identifier")
        .annotate(count=Count("id"))
        .filter(count__gte=5)
        .order_by("-count")
    )
    for row in failed:
        alerts.append(
            {
                "type": "failed_logins",
                "severity": "high",
                "identifier": row["identifier"] or "unknown",
                "count": row["count"],
                "message": f"{row['count']} failed logins in the last 24 hours.",
            }
        )
    since = now - timedelta(days=7)
    voids = (
        Payment.all_objects.filter(
            tenant=tenant, voided_at__gte=since, voided_by__isnull=False
        )
        .values("voided_by__username")
        .annotate(count=Count("id"))
        .filter(count__gte=3)
        .order_by("-count")
    )
    for row in voids:
        alerts.append(
            {
                "type": "voided_payments",
                "severity": "medium",
                "identifier": row["voided_by__username"],
                "count": row["count"],
                "message": f"{row['count']} voided payments in the last 7 days.",
            }
        )
    refunds = (
        Refund.all_objects.filter(tenant=tenant, created_at__gte=since)
        .values("refunded_by__username")
        .annotate(count=Count("id"))
        .filter(count__gte=3)
        .order_by("-count")
    )
    for row in refunds:
        alerts.append(
            {
                "type": "refunds",
                "severity": "medium",
                "identifier": row["refunded_by__username"],
                "count": row["count"],
                "message": f"{row['count']} refunds in the last 7 days.",
            }
        )
    return {"generated_at": now, "alerts": alerts}
