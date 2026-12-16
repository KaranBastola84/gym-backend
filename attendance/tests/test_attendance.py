from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from attendance.models import Attendance
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from plans.models import Plan

PASSWORD = 'Str0ng-Pass-9931'


class AttendanceApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name='Gym A', slug='gym-a')
        self.other_tenant = Tenant.objects.create(name='Gym B', slug='gym-b')
        self.admin = self.make_user('admin-a', self.tenant, User.Role.ADMIN)
        self.staff = self.make_user('staff-a', self.tenant)
        self.other_admin = self.make_user('admin-b', self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.member = self.make_member()
        self.plan = self.make_plan()
        self.membership = self.make_membership(member=self.member)

    def make_user(self, username, tenant, role=User.Role.STAFF):
        return User.objects.create_user(
            username=username,
            email=f'{username}@example.com',
            password=PASSWORD,
            role=role,
            tenant=tenant,
        )

    def client_for(self, user):
        client = APIClient()
        response = client.post(
            '/api/accounts/auth/login/',
            {'username': user.username, 'password': PASSWORD},
            format='json',
        )
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {response.data["token"]}')
        return client

    def make_member(self, name='Sita Sharma', phone='9800000001', tenant=None, **extra):
        tenant = tenant or self.tenant
        creator = self.admin if tenant == self.tenant else self.other_admin
        return Member.all_objects.create(
            tenant=tenant,
            member_code=f'M-{Member.all_objects.filter(tenant=tenant).count() + 1:06d}',
            full_name=name,
            phone=phone,
            created_by=creator,
            **extra,
        )

    def make_plan(self):
        return Plan.all_objects.create(
            tenant=self.tenant,
            name='Monthly',
            duration_days=30,
            price=Decimal('1500.00'),
            admission_fee=Decimal('500.00'),
            created_by=self.admin,
        )

    def make_membership(
        self, *, member, start=None, expiry=None, status=Membership.Status.ACTIVE
    ):
        today = timezone.localdate()
        return Membership.all_objects.create(
            tenant=member.tenant,
            member=member,
            plan=self.plan,
            start_date=start or today - timedelta(days=5),
            expiry_date=expiry or today + timedelta(days=24),
            status=status,
            created_by=self.admin,
        )

    def check_in(self, client=None, **payload):
        return (client or self.staff_client).post(
            '/api/attendance/check-in/', payload, format='json'
        )

    def test_staff_checks_in_member_by_id_without_warnings(self):
        response = self.check_in(member=self.member.id)

        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data['already_checked_in'])
        self.assertEqual(response.data['warnings'], [])
        attendance = Attendance.all_objects.get(pk=response.data['attendance']['id'])
        self.assertEqual(attendance.date, timezone.localdate())
        self.assertEqual(attendance.method, Attendance.Method.MANUAL)
        self.assertEqual(attendance.recorded_by, self.staff)
        self.assertEqual(attendance.member, self.member)

    def test_member_can_be_found_by_code_phone_and_name(self):
        by_code = self.check_in(member_code=self.member.member_code)
        other = self.make_member(name='Ram Thapa', phone='9800000002')
        self.make_membership(member=other)
        by_phone = self.check_in(phone=other.phone)
        by_name = self.check_in(name='ram thapa')

        self.assertEqual(by_code.status_code, 201)
        self.assertEqual(by_phone.status_code, 201)
        self.assertEqual(by_name.status_code, 200)
        self.assertEqual(by_phone.data['attendance']['member'], other.id)

    def test_second_check_in_same_day_returns_same_visit(self):
        first = self.check_in(member=self.member.id)

        second = self.check_in(member=self.member.id)

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.data['already_checked_in'])
        self.assertEqual(
            second.data['attendance']['id'], first.data['attendance']['id']
        )
        self.assertEqual(Attendance.all_objects.count(), 1)

    def test_check_in_needs_exactly_one_lookup(self):
        none = self.check_in()
        two = self.check_in(member=self.member.id, phone=self.member.phone)

        self.assertEqual(none.status_code, 400)
        self.assertEqual(two.status_code, 400)

    def test_member_without_membership_needs_override_reason(self):
        member = self.make_member(name='New Person', phone='9800000005')
        Membership.all_objects.filter(member=self.membership.member).delete()

        blocked = self.check_in(member=member.id)
        allowed = self.check_in(
            member=member.id, override_reason='Paid at the desk'
        )

        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(blocked.data['code'], 'override_reason_required')
        self.assertEqual(allowed.status_code, 201)
        self.assertEqual(
            allowed.data['attendance']['override_reason'], 'Paid at the desk'
        )
        self.assertEqual(
            [warning['code'] for warning in allowed.data['warnings']],
            ['no_membership'],
        )

    def test_expired_membership_warns_and_grace_allows_check_in(self):
        today = timezone.localdate()
        self.client.patch('/api/settings/', {'grace_days': 3}, format='json')
        self.membership.expiry_date = today - timedelta(days=1)
        self.membership.save()

        response = self.check_in(member=self.member.id)

        self.assertEqual(response.status_code, 201)
        codes = [warning['code'] for warning in response.data['warnings']]
        self.assertIn('membership_expired', codes)
        self.assertIn('grace_period', codes)

    def test_expired_after_grace_needs_override(self):
        today = timezone.localdate()
        self.client.patch('/api/settings/', {'grace_days': 2}, format='json')
        self.membership.expiry_date = today - timedelta(days=5)
        self.membership.save()

        blocked = self.check_in(member=self.member.id)
        allowed = self.check_in(member=self.member.id, override_reason='Owner allowed')

        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(blocked.data['code'], 'override_reason_required')
        self.assertEqual(allowed.status_code, 201)
        codes = [warning['code'] for warning in allowed.data['warnings']]
        self.assertEqual(codes, ['membership_expired'])

    def test_dues_warning_is_shown_without_blocking(self):
        member = self.make_member(name='Due Member', phone='9800000003')
        created = self.client.post(
            '/api/memberships/',
            {'member': member.id, 'plan': self.plan.id},
            format='json',
        )
        self.assertEqual(created.status_code, 201)

        response = self.check_in(member=member.id)

        codes = [warning['code'] for warning in response.data['warnings']]
        self.assertIn('dues', codes)

    def test_check_out_sets_time_once(self):
        attendance = self.check_in(member=self.member.id).data['attendance']

        first = self.staff_client.post(f'/api/attendance/{attendance["id"]}/check-out/')
        second = self.staff_client.post(f'/api/attendance/{attendance["id"]}/check-out/')

        self.assertEqual(first.status_code, 200)
        self.assertIsNotNone(first.data['check_out_at'])
        self.assertEqual(second.data['check_out_at'], first.data['check_out_at'])

    def test_list_filters_history_by_member_and_date(self):
        self.check_in(member=self.member.id)
        other = self.make_member(name='Ram Thapa', phone='9800000002')
        self.make_membership(member=other)
        self.check_in(member=other.id)

        all_visits = self.staff_client.get('/api/attendance/')
        by_member = self.staff_client.get('/api/attendance/', {'member': self.member.id})
        today = timezone.localdate().isoformat()
        by_date = self.staff_client.get('/api/attendance/', {'date': today})
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        other_day = self.staff_client.get('/api/attendance/', {'date': tomorrow})

        self.assertEqual(all_visits.data['count'], 2)
        self.assertEqual(by_member.data['count'], 1)
        self.assertEqual(by_date.data['count'], 2)
        self.assertEqual(other_day.data['count'], 0)

    def test_list_filters_by_method_and_search(self):
        self.check_in(member=self.member.id)
        other = self.make_member(name='Ram Thapa', phone='9800000002')
        self.make_membership(member=other)
        self.check_in(member=other.id)

        by_method = self.staff_client.get('/api/attendance/', {'method': 'manual'})
        no_method = self.staff_client.get('/api/attendance/', {'method': 'fingerprint'})
        by_search = self.staff_client.get('/api/attendance/', {'search': 'ram'})
        by_phone = self.staff_client.get('/api/attendance/', {'search': '9800000002'})

        self.assertEqual(by_method.data['count'], 2)
        self.assertEqual(no_method.data['count'], 0)
        self.assertEqual(by_search.data['count'], 1)
        self.assertEqual(by_phone.data['count'], 1)

    def test_ambiguous_name_or_phone_is_rejected(self):
        twin = self.make_member(name=self.member.full_name, phone='9800000007')
        self.make_membership(member=twin)
        shared_phone = self.make_member(name='Phone Twin', phone='9800000008')
        self.make_membership(member=shared_phone)
        shared_second = self.make_member(name='Phone Twin 2', phone='9800000008')
        self.make_membership(member=shared_second)

        by_name = self.check_in(name=self.member.full_name)
        by_phone = self.check_in(phone='9800000008')

        self.assertEqual(by_name.status_code, 400)
        self.assertEqual(by_name.data['code'], 'ambiguous_member')
        self.assertEqual(by_phone.status_code, 400)
        self.assertEqual(by_phone.data['code'], 'ambiguous_member')

    def test_archived_member_cannot_check_in(self):
        self.member.archived_at = timezone.now()
        self.member.save()

        response = self.check_in(member=self.member.id)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data['code'], 'member_not_found')

    def test_other_gym_member_is_not_found(self):
        other = self.make_member(
            name='Other Member', phone='9866666666', tenant=self.other_tenant
        )

        response = self.check_in(member=other.id)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data['code'], 'member_not_found')
        self.assertEqual(Attendance.all_objects.count(), 0)
