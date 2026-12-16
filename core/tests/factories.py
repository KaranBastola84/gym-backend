from decimal import Decimal

import factory
from django.contrib.auth.hashers import make_password
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance
from audit.models import AuditLog
from core.models import Tenant
from expenses.models import Expense
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice, Payment
from plans.models import Plan

PASSWORD = 'Str0ng-Pass-9931'


class TenantFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Tenant

    name = factory.Sequence(lambda n: f'Gym {n}')
    slug = factory.Sequence(lambda n: f'gym-{n}')


class UserFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda n: f'user{n}')
    email = factory.LazyAttribute(lambda o: f'{o.username}@example.com')
    password = factory.LazyFunction(lambda: make_password(PASSWORD))
    role = User.Role.STAFF
    tenant = factory.SubFactory(TenantFactory)
    is_active = True


class StaffFactory(UserFactory):
    pass


class AdminFactory(UserFactory):
    role = User.Role.ADMIN


class OwnerFactory(UserFactory):
    role = User.Role.ADMIN
    is_superuser = True
    is_staff = True
    tenant = None


class PlanFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Plan

    tenant = factory.SubFactory(TenantFactory)
    name = factory.Sequence(lambda n: f'Plan {n}')
    duration_days = 30
    price = Decimal('1500.00')
    admission_fee = Decimal('500.00')
    created_by = factory.SubFactory(AdminFactory)


class MemberFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Member

    tenant = factory.SubFactory(TenantFactory)
    member_code = factory.Sequence(lambda n: f'M-{n:06d}')
    full_name = factory.Sequence(lambda n: f'Member {n}')
    phone = factory.Sequence(lambda n: f'98000{n:05d}')
    join_date = factory.LazyFunction(timezone.localdate)
    created_by = factory.SubFactory(AdminFactory)


class MembershipFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Membership

    tenant = factory.SubFactory(TenantFactory)
    member = factory.SubFactory(MemberFactory)
    plan = factory.SubFactory(PlanFactory)
    start_date = factory.LazyFunction(timezone.localdate)
    expiry_date = factory.LazyFunction(
        lambda: timezone.localdate() + timezone.timedelta(days=29)
    )
    created_by = factory.SubFactory(AdminFactory)


class InvoiceFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Invoice

    tenant = factory.SubFactory(TenantFactory)
    number = factory.Sequence(lambda n: f'INV-{n:06d}')
    member = factory.SubFactory(MemberFactory)
    membership = factory.SubFactory(MembershipFactory)
    invoice_type = Invoice.Type.NEW
    plan_name = 'Monthly'
    plan_price = Decimal('1500.00')
    admission_fee = Decimal('500.00')
    credit_amount = Decimal('0.00')
    total = Decimal('2000.00')
    created_by = factory.SubFactory(AdminFactory)


class PaymentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Payment

    tenant = factory.SubFactory(TenantFactory)
    invoice = factory.SubFactory(InvoiceFactory)
    amount = Decimal('500.00')
    method = Payment.Method.CASH
    paid_at = factory.LazyFunction(timezone.localdate)
    received_by = factory.SubFactory(StaffFactory)


class AttendanceFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Attendance

    tenant = factory.SubFactory(TenantFactory)
    member = factory.SubFactory(MemberFactory)
    date = factory.LazyFunction(timezone.localdate)
    recorded_by = factory.SubFactory(StaffFactory)


class ExpenseFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Expense

    tenant = factory.SubFactory(TenantFactory)
    category = 'Rent'
    description = 'Monthly rent'
    amount = Decimal('700.00')
    expense_date = factory.LazyFunction(timezone.localdate)
    recorded_by = factory.SubFactory(AdminFactory)


class AuditLogFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AuditLog

    tenant = factory.SubFactory(TenantFactory)
    actor = factory.SubFactory(AdminFactory)
    action = AuditLog.Action.CREATE
    entity_type = AuditLog.Entity.PLAN
    entity_id = factory.Sequence(str)
    summary = 'Test entry'
