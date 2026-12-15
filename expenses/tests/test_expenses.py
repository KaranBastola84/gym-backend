from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from audit.models import AuditLog
from core.models import Tenant
from expenses.models import Expense

PASSWORD = 'Str0ng-Pass-9931'


class ExpenseApiTests(TestCase):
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

    def create_expense(self, **overrides):
        payload = {
            'category': 'Rent',
            'description': 'Shop rent for the month',
            'amount': '25000.00',
            'expense_date': timezone.localdate().isoformat(),
        }
        payload.update(overrides)
        return self.client.post('/api/expenses/', payload, format='json')

    def test_admin_records_expense_and_it_is_audited(self):
        response = self.create_expense()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['category'], 'Rent')
        self.assertEqual(response.data['recorded_by'], self.admin.id)
        self.assertTrue(
            AuditLog.objects.filter(action=AuditLog.Action.EXPENSE).exists()
        )

    def test_staff_cannot_record_or_view_expenses(self):
        created = self.create_expense()

        listing = self.staff_client.get('/api/expenses/')
        creating = self.staff_client.post(
            '/api/expenses/',
            {'category': 'Repairs', 'amount': '500.00'},
            format='json',
        )
        detail = self.staff_client.get(f'/api/expenses/{created.data["id"]}/')

        self.assertEqual(listing.status_code, 403)
        self.assertEqual(creating.status_code, 403)
        self.assertEqual(detail.status_code, 403)

    def test_expense_validation(self):
        no_category = self.create_expense(category=' ')
        zero = self.create_expense(amount='0.00')
        future = self.create_expense(
            expense_date=(timezone.localdate().replace(year=2099)).isoformat()
        )

        self.assertEqual(no_category.status_code, 400)
        self.assertIn('category', no_category.data['errors'])
        self.assertEqual(zero.status_code, 400)
        self.assertIn('amount', zero.data['errors'])
        self.assertEqual(future.status_code, 400)
        self.assertIn('expense_date', future.data['errors'])

    def test_list_filters_by_date_category_and_search(self):
        self.create_expense(category='Rent', expense_date='2026-12-01')
        self.create_expense(
            category='Repairs', description='Treadmill belt', amount='4000.00',
            expense_date='2026-12-10',
        )

        by_date = self.client.get(
            '/api/expenses/', {'date_from': '2026-12-05', 'date_to': '2026-12-31'}
        )
        by_category = self.client.get('/api/expenses/', {'category': 'rent'})
        by_search = self.client.get('/api/expenses/', {'search': 'treadmill'})
        all_expenses = self.client.get('/api/expenses/')

        self.assertEqual(all_expenses.data['count'], 2)
        self.assertEqual(by_date.data['count'], 1)
        self.assertEqual(by_category.data['count'], 1)
        self.assertEqual(by_search.data['count'], 1)
        self.assertEqual(
            set(all_expenses.data['results'][0]),
            {
                'id',
                'category',
                'description',
                'amount',
                'expense_date',
                'recorded_by',
                'recorded_by_username',
                'created_at',
            },
        )

    def test_expense_is_not_editable_or_deletable(self):
        created = self.create_expense()

        patch = self.client.patch(
            f'/api/expenses/{created.data["id"]}/', {'amount': '1.00'}, format='json'
        )
        delete = self.client.delete(f'/api/expenses/{created.data["id"]}/')

        self.assertEqual(patch.status_code, 405)
        self.assertEqual(delete.status_code, 405)

    def test_other_gym_expenses_are_not_visible(self):
        Expense.all_objects.create(
            tenant=self.other_tenant,
            category='Other',
            amount='100.00',
            recorded_by=self.other_admin,
        )

        response = self.client.get('/api/expenses/')

        self.assertEqual(response.data['count'], 0)


class ExpenseCategoryApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name='Gym A', slug='gym-a')
        self.admin = User.objects.create_user(
            username='admin-a',
            email='admin-a@example.com',
            password=PASSWORD,
            role=User.Role.ADMIN,
            tenant=self.tenant,
        )
        self.staff = User.objects.create_user(
            username='staff-a',
            email='staff-a@example.com',
            password=PASSWORD,
            tenant=self.tenant,
        )
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)

    def client_for(self, user):
        client = APIClient()
        response = client.post(
            '/api/accounts/auth/login/',
            {'username': user.username, 'password': PASSWORD},
            format='json',
        )
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {response.data["token"]}')
        return client

    def test_admin_adds_edits_and_deactivates_expense_category(self):
        created = self.client.post(
            '/api/expense-categories/', {'name': 'Utilities'}, format='json'
        )
        category_id = created.data['id']
        edited = self.client.patch(
            f'/api/expense-categories/{category_id}/', {'name': 'Bills'}, format='json'
        )
        deactivated = self.client.post(
            f'/api/expense-categories/{category_id}/deactivate/', format='json'
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(edited.data['name'], 'Bills')
        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(deactivated.data['is_active'])
        self.assertTrue(
            AuditLog.objects.filter(entity_type=AuditLog.Entity.EXPENSE_CATEGORY).exists()
        )

    def test_staff_cannot_manage_expense_categories(self):
        response = self.staff_client.post(
            '/api/expense-categories/', {'name': 'Utilities'}, format='json'
        )
        listing = self.staff_client.get('/api/expense-categories/')

        self.assertEqual(response.status_code, 403)
        self.assertEqual(listing.status_code, 403)

    def test_duplicate_expense_category_name_is_rejected(self):
        self.client.post('/api/expense-categories/', {'name': 'Utilities'}, format='json')
        second = self.client.post(
            '/api/expense-categories/', {'name': 'utilities'}, format='json'
        )

        self.assertEqual(second.status_code, 400)
