from django.contrib.admin.sites import AdminSite
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from audit.admin import AuditLogAdmin
from audit.models import AuditLog
from audit.serializers import AuditLogSerializer
from audit.services import record_audit
from core.models import Tenant

PASSWORD = 'Str0ng-Pass-9931'


class AuditApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name='Gym A', slug='gym-a')
        self.other_tenant = Tenant.objects.create(name='Gym B', slug='gym-b')
        self.admin = self.make_user('admin-a', self.tenant, User.Role.ADMIN)
        self.staff = self.make_user('staff-a', self.tenant)
        self.other_admin = self.make_user('admin-b', self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)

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

    def test_audit_entries_are_scoped_to_tenant(self):
        record_audit(
            actor=self.admin,
            action=AuditLog.Action.PAYMENT,
            entity_type=AuditLog.Entity.PAYMENT,
            entity_id='1',
            summary='Recorded payment',
        )
        record_audit(
            actor=self.other_admin,
            action=AuditLog.Action.PAYMENT,
            entity_type=AuditLog.Entity.PAYMENT,
            entity_id='2',
            summary='Other gym payment',
        )

        response = self.client.get('/api/audit-logs/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['entity_id'], '1')

    def test_admin_filters_by_actor_action_and_entity(self):
        record_audit(
            actor=self.admin,
            action=AuditLog.Action.CREATE,
            entity_type=AuditLog.Entity.PLAN,
            entity_id='1',
        )
        record_audit(
            actor=self.staff,
            action=AuditLog.Action.PAYMENT,
            entity_type=AuditLog.Entity.PAYMENT,
            entity_id='2',
        )

        by_actor = self.client.get('/api/audit-logs/', {'actor': 'staff-a'})
        by_action = self.client.get('/api/audit-logs/', {'action': 'payment'})
        by_entity = self.client.get('/api/audit-logs/', {'entity_type': 'plan'})

        self.assertEqual(by_actor.data['count'], 1)
        self.assertEqual(by_actor.data['results'][0]['entity_id'], '2')
        self.assertEqual(by_action.data['count'], 1)
        self.assertEqual(by_entity.data['count'], 1)

    def test_admin_reads_one_entry_and_filters_by_date(self):
        from django.utils import timezone

        entry = record_audit(
            actor=self.admin,
            action=AuditLog.Action.PAYMENT,
            entity_type=AuditLog.Entity.PAYMENT,
            entity_id='5',
            summary='Recorded payment',
        )
        today = timezone.localdate().isoformat()

        detail = self.client.get(f'/api/audit-logs/{entry.id}/')
        in_range = self.client.get(
            '/api/audit-logs/', {'date_from': today, 'date_to': today}
        )
        out_of_range = self.client.get(
            '/api/audit-logs/', {'date_from': '2000-01-01', 'date_to': '2000-01-02'}
        )

        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data['entity_id'], '5')
        self.assertEqual(in_range.data['count'], 1)
        self.assertEqual(out_of_range.data['count'], 0)

    def test_staff_cannot_read_audit_log(self):
        response = self.staff_client.get('/api/audit-logs/')

        self.assertEqual(response.status_code, 403)

    def test_audit_admin_is_insert_only(self):
        admin = AuditLogAdmin(AuditLog, AdminSite())

        self.assertFalse(admin.has_add_permission(None))
        self.assertFalse(admin.has_change_permission(None))
        self.assertFalse(admin.has_delete_permission(None))

    def test_audit_serializer_is_read_only(self):
        serializer = AuditLogSerializer()

        for name, field in serializer.fields.items():
            self.assertTrue(field.read_only, name)

    def test_admin_filters_by_actor_action_and_date_range(self):
        from django.utils import timezone

        record_audit(
            actor=self.admin,
            action=AuditLog.Action.PAYMENT,
            entity_type=AuditLog.Entity.PAYMENT,
            entity_id='1',
        )
        record_audit(
            actor=self.staff,
            action=AuditLog.Action.CREATE,
            entity_type=AuditLog.Entity.PLAN,
            entity_id='2',
        )
        today = timezone.localdate().isoformat()

        response = self.client.get(
            '/api/audit-logs/',
            {
                'actor': 'admin-a',
                'action': 'payment',
                'date_from': today,
                'date_to': today,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['entity_id'], '1')

    def test_audit_entries_cannot_be_edited_or_deleted(self):
        entry = record_audit(
            actor=self.admin,
            action=AuditLog.Action.PAYMENT,
            entity_type=AuditLog.Entity.PAYMENT,
            entity_id='1',
        )

        patch = self.client.patch(f'/api/audit-logs/{entry.id}/', {}, format='json')
        put = self.client.put(f'/api/audit-logs/{entry.id}/', {}, format='json')
        delete = self.client.delete(f'/api/audit-logs/{entry.id}/')
        create = self.client.post('/api/audit-logs/', {}, format='json')

        self.assertEqual(patch.status_code, 405)
        self.assertEqual(put.status_code, 405)
        self.assertEqual(delete.status_code, 405)
        self.assertEqual(create.status_code, 405)
        self.assertTrue(AuditLog.objects.filter(pk=entry.id).exists())

    def test_other_gym_entry_is_not_found(self):
        entry = record_audit(
            actor=self.other_admin,
            action=AuditLog.Action.PAYMENT,
            entity_type=AuditLog.Entity.PAYMENT,
            entity_id='9',
        )

        response = self.client.get(f'/api/audit-logs/{entry.id}/')

        self.assertEqual(response.status_code, 404)

    def test_staff_and_plan_changes_are_audited(self):
        created = self.client.post(
            '/api/accounts/staff/',
            {
                'username': 'new-staff',
                'email': 'new-staff@example.com',
                'password': 'An0ther-Str0ng-Pass',
            },
            format='json',
        )
        plan = self.client.post(
            '/api/plans/',
            {'name': 'Monthly', 'duration_days': 30, 'price': '1500.00'},
            format='json',
        )
        self.client.post(f'/api/accounts/staff/{created.data["id"]}/deactivate/')

        actions = list(
            AuditLog.objects.filter(tenant=self.tenant)
            .order_by('id')
            .values_list('action', 'entity_type')
        )
        self.assertIn(('create', 'staff'), actions)
        self.assertIn(('create', 'plan'), actions)
        self.assertIn(('deactivate', 'staff'), actions)
        self.assertEqual(plan.status_code, 201)

    def test_audit_requires_actor_tenant(self):
        from core.exceptions import DomainError

        with self.assertRaises(DomainError):
            record_audit(
                actor=None,
                action=AuditLog.Action.CREATE,
                entity_type=AuditLog.Entity.PLAN,
            )
