from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest import mock

import pytest
from django.conf import settings

from attendance import services as attendance_services
from audit.models import AuditLog
from audit.selectors import list_audit_logs
from core.tenancy import activate_tenant, clear_current_tenant
from core.tests import factories as f
from memberships.services import assign_membership
from payments.models import Refund
from payments.services import record_payment
from reports.selectors import get_dashboard, get_report_summary


def nepal_time(day, hour, minute):
    # Nepal is UTC+5:45. 23:30 and 00:30 local both fall on the previous UTC date.
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC) - timedelta(
        hours=5, minutes=45
    )


@pytest.fixture(autouse=True)
def clear_tenant_context():
    clear_current_tenant()
    yield
    clear_current_tenant()


def test_default_timezone_is_kathmandu():
    assert settings.TIME_ZONE == "Asia/Kathmandu"
    assert settings.USE_TZ is True


@pytest.mark.django_db
def test_visit_lands_on_gym_local_date_around_midnight():
    tenant = f.TenantFactory()
    activate_tenant(tenant)
    admin = f.AdminFactory(tenant=tenant)
    member = f.MemberFactory(tenant=tenant, created_by=admin)
    plan = f.PlanFactory(tenant=tenant, created_by=admin)
    assign_membership(
        member=member,
        plan=plan,
        user=admin,
        start_date=date(2026, 1, 1),
    )

    late_visit = attendance_services.check_in_member(
        member=member,
        user=admin,
        now=nepal_time(date(2026, 1, 10), 23, 30),
    )[0]
    early_visit = attendance_services.check_in_member(
        member=member,
        user=admin,
        now=nepal_time(date(2026, 1, 11), 0, 30),
    )[0]

    assert late_visit.date == date(2026, 1, 10)
    assert early_visit.date == date(2026, 1, 11)
    assert late_visit.pk != early_visit.pk


@pytest.mark.django_db
def test_membership_start_date_uses_gym_local_date():
    tenant = f.TenantFactory()
    activate_tenant(tenant)
    admin = f.AdminFactory(tenant=tenant)
    member = f.MemberFactory(tenant=tenant, created_by=admin)
    plan = f.PlanFactory(tenant=tenant, created_by=admin, duration_days=30)
    now = nepal_time(date(2026, 1, 11), 0, 30)

    with mock.patch("django.utils.timezone.now", return_value=now):
        membership = assign_membership(member=member, plan=plan, user=admin)

    assert membership.start_date == date(2026, 1, 11)
    assert membership.expiry_date == date(2026, 2, 9)


@pytest.mark.django_db
def test_cash_collection_uses_gym_local_date():
    tenant = f.TenantFactory()
    activate_tenant(tenant)
    admin = f.AdminFactory(tenant=tenant)
    member = f.MemberFactory(tenant=tenant, created_by=admin)
    plan = f.PlanFactory(tenant=tenant, created_by=admin)
    membership = assign_membership(
        member=member,
        plan=plan,
        user=admin,
        start_date=date(2026, 1, 1),
    )
    invoice = membership.invoices.get()

    now = nepal_time(date(2026, 1, 11), 0, 30)
    with mock.patch("django.utils.timezone.now", return_value=now):
        payment = record_payment(
            invoice=invoice,
            amount=Decimal("500.00"),
            method="cash",
            user=admin,
        )

    assert payment.paid_at == date(2026, 1, 11)
    local_day = get_dashboard(tenant=tenant, user=admin, today=date(2026, 1, 11))
    previous_day = get_dashboard(tenant=tenant, user=admin, today=date(2026, 1, 10))
    assert local_day["today_collection"] == Decimal("500.00")
    assert previous_day["today_collection"] == Decimal("0.00")


@pytest.mark.django_db
def test_refund_and_audit_date_filters_use_gym_local_date():
    tenant = f.TenantFactory()
    activate_tenant(tenant)
    admin = f.AdminFactory(tenant=tenant)
    member = f.MemberFactory(tenant=tenant, created_by=admin)
    plan = f.PlanFactory(tenant=tenant, created_by=admin)
    membership = assign_membership(
        member=member,
        plan=plan,
        user=admin,
        start_date=date(2026, 1, 1),
    )
    invoice = membership.invoices.get()
    payment = record_payment(
        invoice=invoice,
        amount=Decimal("500.00"),
        method="cash",
        user=admin,
    )
    refund = Refund.all_objects.create(
        tenant=tenant,
        payment=payment,
        amount=Decimal("100.00"),
        reason="Adjustment",
        refunded_by=admin,
    )
    entry = AuditLog.objects.create(
        tenant=tenant,
        actor=admin,
        action=AuditLog.Action.REFUND,
        entity_type=AuditLog.Entity.PAYMENT,
        entity_id=str(payment.pk),
    )
    boundary = nepal_time(date(2026, 1, 11), 0, 30)
    Refund.all_objects.filter(pk=refund.pk).update(created_at=boundary)
    AuditLog.objects.filter(pk=entry.pk).update(created_at=boundary)

    local_report = get_report_summary(
        tenant=tenant, date_from=date(2026, 1, 11), date_to=date(2026, 1, 11)
    )
    previous_report = get_report_summary(
        tenant=tenant, date_from=date(2026, 1, 10), date_to=date(2026, 1, 10)
    )

    assert local_report["refunds"] == Decimal("100.00")
    assert previous_report["refunds"] == Decimal("0.00")
    assert (
        list_audit_logs(
            tenant=tenant,
            date_from=date(2026, 1, 11),
            date_to=date(2026, 1, 11),
        )
        .filter(pk=entry.pk)
        .exists()
        is True
    )
