from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from attendance.models import Attendance
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice, Payment
from plans.models import Plan


class Command(BaseCommand):
    help = 'Create a demo gym with many members for local performance testing.'

    def add_arguments(self, parser):
        parser.add_argument('--members', type=int, default=5000)

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('seed_demo is for development only. Set DJANGO_DEBUG=1 to run it.')
        member_count = options['members']
        if member_count < 1:
            raise CommandError('--members must be 1 or more.')

        tenant, _ = Tenant.objects.get_or_create(
            slug='demo-gym', defaults={'name': 'Demo Gym'}
        )
        if Member.all_objects.filter(tenant=tenant).exists():
            raise CommandError(
                'The demo gym already has members. Delete them before seeding again.'
            )

        password = make_password('Demo-Pass-12345')
        admin, _ = User.objects.get_or_create(
            username='demo-admin',
            defaults={
                'email': 'demo-admin@example.com',
                'role': User.Role.ADMIN,
                'tenant': tenant,
                'password': password,
            },
        )
        staff, _ = User.objects.get_or_create(
            username='demo-staff',
            defaults={
                'email': 'demo-staff@example.com',
                'role': User.Role.STAFF,
                'tenant': tenant,
                'password': password,
            },
        )
        plan = Plan.all_objects.create(
            tenant=tenant,
            name='Demo Monthly',
            duration_days=30,
            price='1500.00',
            admission_fee='500.00',
            created_by=admin,
        )
        today = timezone.localdate()

        Member.all_objects.bulk_create(
            [
                Member(
                    tenant=tenant,
                    member_code=f'M-{i:06d}',
                    full_name=f'Demo Member {i}',
                    phone=f'98{i:08d}',
                    join_date=today - timedelta(days=180),
                    created_by=admin,
                )
                for i in range(1, member_count + 1)
            ],
            batch_size=1000,
        )
        member_ids = list(
            Member.all_objects.filter(tenant=tenant)
            .order_by('id')
            .values_list('id', flat=True)
        )

        Membership.all_objects.bulk_create(
            [
                Membership(
                    tenant=tenant,
                    member_id=member_id,
                    plan=plan,
                    start_date=today - timedelta(days=10),
                    expiry_date=today + timedelta(days=19),
                    created_by=admin,
                )
                for member_id in member_ids
            ],
            batch_size=1000,
        )
        membership_by_member = dict(
            Membership.all_objects.filter(tenant=tenant).values_list('member_id', 'id')
        )

        Invoice.all_objects.bulk_create(
            [
                Invoice(
                    tenant=tenant,
                    number=f'INV-{i:06d}',
                    member_id=member_id,
                    membership_id=membership_by_member[member_id],
                    invoice_type=Invoice.Type.NEW,
                    plan_name=plan.name,
                    plan_price=plan.price,
                    admission_fee=plan.admission_fee,
                    total='2000.00',
                    amount_paid='2000.00',
                    created_by=admin,
                )
                for i, member_id in enumerate(member_ids, start=1)
            ],
            batch_size=1000,
        )
        invoice_by_number = dict(
            Invoice.all_objects.filter(tenant=tenant).values_list('number', 'id')
        )
        methods = list(Payment.Method.values)
        Payment.all_objects.bulk_create(
            [
                Payment(
                    tenant=tenant,
                    invoice_id=invoice_by_number[f'INV-{i:06d}'],
                    amount='2000.00',
                    method=methods[i % len(methods)],
                    paid_at=today - timedelta(days=i % 180),
                    received_by=staff,
                )
                for i in range(1, member_count + 1)
            ],
            batch_size=1000,
        )

        local_tz = timezone.get_current_timezone()
        day_offsets = list(range(0, 180, 3))
        for offset in day_offsets:
            day = today - timedelta(days=offset)
            check_in_at = timezone.make_aware(
                datetime.combine(day, time(hour=9)), local_tz
            )
            Attendance.all_objects.bulk_create(
                [
                    Attendance(
                        tenant=tenant,
                        member_id=member_id,
                        date=day,
                        check_in_at=check_in_at,
                        recorded_by=staff,
                    )
                    for member_id in member_ids
                ],
                batch_size=1000,
            )

        self.stdout.write(
            f'Seeded {member_count} members, memberships, invoices, payments, '
            f'and {len(day_offsets)} attendance days each for demo-gym.'
        )
