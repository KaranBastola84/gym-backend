from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from plans.models import Plan

PASSWORD = 'Str0ng-Pass-9931'


class PlanApiTests(TestCase):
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
        self.assertEqual(response.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {response.data["token"]}')
        return client

    def create_plan(self, **overrides):
        payload = {
            'name': 'Monthly',
            'duration_days': 30,
            'price': '1500.00',
            'admission_fee': '500.00',
            'included_services': 'Gym floor and locker',
        }
        payload.update(overrides)
        return self.client.post('/api/plans/', payload, format='json')

    def test_admin_creates_a_plan(self):
        response = self.create_plan()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['name'], 'Monthly')
        self.assertEqual(Decimal(response.data['price']), Decimal('1500.00'))
        self.assertTrue(response.data['is_active'])

        plan = Plan.all_objects.get(pk=response.data['id'])
        self.assertEqual(plan.tenant, self.tenant)
        self.assertEqual(plan.created_by, self.admin)

    def test_staff_cannot_create_a_plan(self):
        response = self.staff_client.post(
            '/api/plans/',
            {'name': 'Monthly', 'duration_days': 30, 'price': '1500.00'},
            format='json',
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Plan.all_objects.count(), 0)

    def test_plan_needs_a_name_and_a_positive_duration(self):
        no_name = self.create_plan(name='')
        zero_days = self.create_plan(name='Zero', duration_days=0)
        future_price = self.create_plan(name='Negative', price='-1.00')

        self.assertEqual(no_name.status_code, 400)
        self.assertIn('name', no_name.data['errors'])
        self.assertEqual(zero_days.status_code, 400)
        self.assertIn('duration_days', zero_days.data['errors'])
        self.assertEqual(future_price.status_code, 400)
        self.assertIn('price', future_price.data['errors'])

    def test_list_returns_only_needed_fields(self):
        self.create_plan()

        response = self.client.get('/api/plans/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {'count', 'next', 'previous', 'results'})
        self.assertEqual(
            set(response.data['results'][0]),
            {'id', 'name', 'duration_days', 'price', 'admission_fee', 'is_active'},
        )

    def test_staff_can_read_plans(self):
        self.create_plan()

        listing = self.staff_client.get('/api/plans/')
        plan_id = listing.data['results'][0]['id']
        detail = self.staff_client.get(f'/api/plans/{plan_id}/')

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertIn('included_services', detail.data)

    def test_search_by_name_and_filter_by_status(self):
        self.create_plan(name='Monthly')
        yearly = self.create_plan(name='Yearly', duration_days=365)
        self.client.post(f'/api/plans/{yearly.data["id"]}/deactivate/')

        by_name = self.client.get('/api/plans/', {'search': 'month'})
        active = self.client.get('/api/plans/')
        inactive = self.client.get('/api/plans/', {'status': 'inactive'})
        all_plans = self.client.get('/api/plans/', {'status': 'all', 'search': 'year'})

        self.assertEqual(by_name.data['count'], 1)
        self.assertEqual(by_name.data['results'][0]['name'], 'Monthly')
        self.assertEqual(active.data['count'], 1)
        self.assertEqual(active.data['results'][0]['name'], 'Monthly')
        self.assertEqual(inactive.data['count'], 1)
        self.assertEqual(inactive.data['results'][0]['name'], 'Yearly')
        self.assertEqual(all_plans.data['count'], 1)

    def test_admin_edits_a_plan(self):
        created = self.create_plan()

        response = self.client.patch(
            f'/api/plans/{created.data["id"]}/',
            {'price': '1800.00', 'name': 'Monthly Plus'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(response.data['price']), Decimal('1800.00'))
        self.assertEqual(response.data['name'], 'Monthly Plus')

    def test_staff_cannot_edit_or_deactivate_a_plan(self):
        created = self.create_plan()

        edit = self.staff_client.patch(
            f'/api/plans/{created.data["id"]}/', {'price': '1.00'}, format='json'
        )
        deactivate = self.staff_client.post(
            f'/api/plans/{created.data["id"]}/deactivate/'
        )

        self.assertEqual(edit.status_code, 403)
        self.assertEqual(deactivate.status_code, 403)
        plan = Plan.all_objects.get(pk=created.data['id'])
        self.assertEqual(plan.price, Decimal('1500.00'))

    def test_deactivate_hides_the_plan_but_keeps_it(self):
        created = self.create_plan()
        plan_id = created.data['id']

        response = self.client.post(f'/api/plans/{plan_id}/deactivate/')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['is_active'])
        self.assertEqual(Plan.all_objects.filter(pk=plan_id).count(), 1)
        self.assertEqual(self.client.get('/api/plans/').data['count'], 0)
        self.assertEqual(self.client.get(f'/api/plans/{plan_id}/').status_code, 200)

    def test_other_gym_plan_is_not_found(self):
        other_created = self.client_for(self.other_admin)
        other_plan = other_created.post(
            '/api/plans/',
            {'name': 'Other Monthly', 'duration_days': 30, 'price': '900.00'},
            format='json',
        ).data

        detail = self.client.get(f'/api/plans/{other_plan["id"]}/')
        edit = self.client.patch(
            f'/api/plans/{other_plan["id"]}/', {'price': '1.00'}, format='json'
        )
        listing = self.client.get('/api/plans/')

        self.assertEqual(detail.status_code, 404)
        self.assertEqual(detail.data['code'], 'not_found')
        self.assertEqual(edit.status_code, 404)
        self.assertEqual(listing.data['count'], 0)

    def test_delete_is_not_allowed(self):
        created = self.create_plan()

        response = self.client.delete(f'/api/plans/{created.data["id"]}/')

        self.assertEqual(response.status_code, 405)

    def test_user_without_a_gym_cannot_create_plans(self):
        tenantless = User.objects.create_user(
            username='no-gym',
            email='no-gym@example.com',
            password=PASSWORD,
            role=User.Role.ADMIN,
        )
        client = self.client_for(tenantless)

        response = client.post(
            '/api/plans/',
            {'name': 'Monthly', 'duration_days': 30, 'price': '1500.00'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['code'], 'tenant_not_set')
        self.assertEqual(Plan.all_objects.count(), 0)
