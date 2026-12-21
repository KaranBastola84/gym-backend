import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from attendance.models import Attendance
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice, Payment


@pytest.mark.django_db
def test_seed_demo_refuses_when_debug_is_off():
    with override_settings(DEBUG=False):
        with pytest.raises(CommandError, match="DEBUG"):
            call_command("seed_demo", "--members", "5")

    assert Tenant.objects.count() == 0
    assert Member.all_objects.count() == 0


@pytest.mark.django_db
@override_settings(DEBUG=True)
def test_seed_demo_creates_members_billing_and_attendance():
    call_command("seed_demo", "--members", "10", verbosity=0)

    tenant = Tenant.objects.get(slug="demo-gym")
    assert Member.all_objects.filter(tenant=tenant).count() == 10
    assert Membership.all_objects.filter(tenant=tenant, status="active").count() == 10
    assert Invoice.all_objects.filter(tenant=tenant).count() == 10
    assert Payment.all_objects.filter(tenant=tenant).count() == 10
    assert Attendance.all_objects.filter(tenant=tenant).count() == 10 * 60
