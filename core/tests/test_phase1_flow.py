from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from attendance.models import Attendance
from audit.models import AuditLog
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice, Payment

PASSWORD = 'Str0ng-Pass-9931'
STAFF_PASSWORD = 'An0ther-Str0ng-Pass'


class Phase1EndToEndFlowTests(TestCase):
    """One member's full journey across every Phase 1 API, in order."""

    def setUp(self):
        self.today = timezone.localdate()
        self.owner = User.objects.create_superuser(
            username='owner', email='owner@example.com', password=PASSWORD
        )
        self.owner_client = self.login('owner')

    def login(self, username, password=PASSWORD):
        client = APIClient()
        response = client.post(
            '/api/accounts/auth/login/',
            {'username': username, 'password': password},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        client.credentials(HTTP_AUTHORIZATION=f'Bearer {response.data["token"]}')
        return client

    def test_full_member_journey_and_relations(self):
        # Platform owner creates the gym and its first admin.
        gym = self.owner_client.post(
            '/api/platform/gyms/',
            {'name': 'Gym A', 'slug': 'gym-a'},
            format='json',
        )
        self.assertEqual(gym.status_code, 201, gym.data)
        admin_created = self.owner_client.post(
            f'/api/platform/gyms/{gym.data["id"]}/admins/',
            {
                'username': 'admin-a',
                'email': 'admin-a@example.com',
                'password': PASSWORD,
            },
            format='json',
        )
        self.assertEqual(admin_created.status_code, 201, admin_created.data)
        admin = self.login('admin-a')

        # Admin sets gym settings, creates a plan and a staff account.
        settings = admin.patch(
            '/api/settings/',
            {
                'gym_name': 'Gym A Fitness',
                'receipt_header': 'Thank you for training with us',
                'grace_days': 3,
                'expiring_days': 7,
            },
            format='json',
        )
        self.assertEqual(settings.status_code, 200, settings.data)

        plan_response = admin.post(
            '/api/plans/',
            {
                'name': 'Monthly',
                'duration_days': 30,
                'price': '1500.00',
                'admission_fee': '500.00',
                'included_services': 'Gym floor and locker',
            },
            format='json',
        )
        self.assertEqual(plan_response.status_code, 201, plan_response.data)
        plan = plan_response.data

        staff_response = admin.post(
            '/api/accounts/staff/',
            {
                'username': 'staff-a',
                'email': 'staff-a@example.com',
                'password': STAFF_PASSWORD,
            },
            format='json',
        )
        self.assertEqual(staff_response.status_code, 201, staff_response.data)
        staff = self.login('staff-a', STAFF_PASSWORD)

        # Staff registers a member.
        member_response = staff.post(
            '/api/members/',
            {
                'full_name': 'Sita Sharma',
                'phone': '9800000001',
                'address': 'Kathmandu',
                'gender': 'female',
            },
            format='json',
        )
        self.assertEqual(member_response.status_code, 201, member_response.data)
        member = member_response.data

        # Staff assigns the plan; the membership creates the invoice.
        membership_response = staff.post(
            '/api/memberships/',
            {'member': member['id'], 'plan': plan['id']},
            format='json',
        )
        self.assertEqual(membership_response.status_code, 201, membership_response.data)
        membership = membership_response.data
        self.assertEqual(membership['expiry_date'], (self.today + timedelta(days=29)).isoformat())
        invoice_id = membership['invoice']['id']
        self.assertEqual(membership['invoice']['total'], '2000.00')
        self.assertEqual(membership['invoice']['balance'], '2000.00')

        # Staff records a partial payment; the invoice balance goes down.
        payment_response = staff.post(
            '/api/payments/',
            {'invoice': invoice_id, 'amount': '500.00', 'method': 'cash'},
            format='json',
        )
        self.assertEqual(payment_response.status_code, 201, payment_response.data)
        first_payment = payment_response.data
        invoice_detail = staff.get(f'/api/invoices/{invoice_id}/')
        self.assertEqual(invoice_detail.data['balance'], '1500.00')

        # Staff checks the member in by code; dues warning appears; then checks out.
        check_in = staff.post(
            '/api/attendance/check-in/',
            {'member_code': member['member_code']},
            format='json',
        )
        self.assertEqual(check_in.status_code, 201, check_in.data)
        warning_codes = {row['code'] for row in check_in.data['warnings']}
        self.assertIn('dues', warning_codes)
        attendance_id = check_in.data['attendance']['id']

        repeat = staff.post(
            '/api/attendance/check-in/',
            {'phone': member['phone']},
            format='json',
        )
        self.assertEqual(repeat.status_code, 200)
        self.assertTrue(repeat.data['already_checked_in'])
        self.assertEqual(Attendance.all_objects.count(), 1)

        check_out = staff.post(f'/api/attendance/{attendance_id}/check-out/')
        self.assertEqual(check_out.status_code, 200)
        self.assertIsNotNone(check_out.data['check_out_at'])

        # Member profile joins member, membership, invoice, payment and visit data.
        profile = staff.get(f'/api/members/{member["id"]}/profile/')
        self.assertEqual(profile.status_code, 200, profile.data)
        self.assertEqual(profile.data['dues'], '1500.00')
        self.assertEqual(profile.data['current_membership']['status'], 'active')
        self.assertEqual(len(profile.data['memberships']), 1)
        self.assertEqual(len(profile.data['invoices']), 1)
        self.assertEqual(len(profile.data['payments']), 1)
        self.assertEqual(len(profile.data['attendance']), 1)

        # Receipt shows gym settings, invoice, payment and remaining balance.
        receipt = staff.get(f'/api/invoices/{invoice_id}/receipt/')
        self.assertEqual(receipt.status_code, 200, receipt.data)
        self.assertEqual(receipt.data['gym']['gym_name'], 'Gym A Fitness')
        self.assertEqual(receipt.data['gym']['receipt_header'], 'Thank you for training with us')
        self.assertEqual(len(receipt.data['payments']), 1)
        self.assertEqual(receipt.data['balance'], '1500.00')

        # Early renewal starts the day after the old expiry and makes a renewal invoice.
        renewal = staff.post(
            f'/api/memberships/{membership["id"]}/renew/',
            {'plan': plan['id']},
            format='json',
        )
        self.assertEqual(renewal.status_code, 201, renewal.data)
        self.assertEqual(
            renewal.data['start_date'],
            (self.today + timedelta(days=30)).isoformat(),
        )
        renewal_invoice_id = renewal.data['invoice']['id']
        self.assertEqual(renewal.data['invoice']['invoice_type'], 'renewal')
        self.assertEqual(renewal.data['invoice']['total'], '1500.00')

        # Admin records the full renewal payment.
        renewal_payment = admin.post(
            '/api/payments/',
            {'invoice': renewal_invoice_id, 'amount': '1500.00', 'method': 'card'},
            format='json',
        )
        self.assertEqual(renewal_payment.status_code, 201, renewal_payment.data)

        # Dashboard reflects all of the above; staff sees only own collection and no revenue.
        staff_dashboard = staff.get('/api/dashboard/')
        admin_dashboard = admin.get('/api/dashboard/')
        self.assertEqual(staff_dashboard.status_code, 200)
        self.assertEqual(staff_dashboard.data['active_members'], 1)
        self.assertEqual(staff_dashboard.data['today_check_ins'], 1)
        self.assertEqual(staff_dashboard.data['expiring_memberships'], 0)
        self.assertEqual(staff_dashboard.data['today_collection'], '500.00')
        self.assertIsNone(staff_dashboard.data['today_revenue'])
        self.assertEqual(admin_dashboard.data['today_collection'], '2000.00')
        self.assertEqual(admin_dashboard.data['today_revenue'], '2000.00')
        self.assertEqual(admin_dashboard.data['total_dues'], '1500.00')

        # Admin fully refunds the first payment: old membership cancels, old due is waived.
        refund = admin.post(
            f'/api/payments/{first_payment["id"]}/refund/',
            {'amount': '500.00', 'reason': 'Member switched plans'},
            format='json',
        )
        self.assertEqual(refund.status_code, 201, refund.data)
        old_membership = Membership.all_objects.get(pk=membership['id'])
        old_invoice = Invoice.all_objects.get(pk=invoice_id)
        self.assertEqual(old_membership.status, Membership.Status.CANCELLED)
        self.assertEqual(old_invoice.balance, Decimal('0.00'))
        self.assertEqual(staff.get(f'/api/invoices/{invoice_id}/').data['balance'], '0.00')

        # Profile and dashboard show the updated dues after the refund.
        profile_after = staff.get(f'/api/members/{member["id"]}/profile/')
        self.assertEqual(profile_after.data['dues'], '0.00')
        self.assertEqual(admin.get('/api/dashboard/').data['total_dues'], '0.00')
        self.assertEqual(admin.get('/api/dashboard/').data['today_revenue'], '1500.00')

        # Reports match recorded payments, refunds, renewals and visits.
        report = admin.get('/api/reports/summary/')
        self.assertEqual(report.status_code, 200, report.data)
        self.assertEqual(report.data['revenue'], '2000.00')
        self.assertEqual(report.data['refunds'], '500.00')
        self.assertEqual(report.data['net_revenue'], '1500.00')
        self.assertEqual(report.data['outstanding_dues'], '0.00')
        self.assertEqual(report.data['new_members'], 1)
        self.assertEqual(report.data['renewals'], 1)
        self.assertEqual(report.data['attendance'], 1)
        methods = {
            row['method']: row['total'] for row in report.data['payments_by_method']
        }
        self.assertEqual(methods, {'cash': '500.00', 'card': '1500.00'})

        # Audit log has entries for settings, accounts, plans, memberships and payments.
        audit = admin.get('/api/audit-logs/', {'page_size': 100})
        self.assertEqual(audit.status_code, 200, audit.data)
        actions = {row['action'] for row in audit.data['results']}
        entities = {row['entity_type'] for row in audit.data['results']}
        self.assertTrue(
            {'create', 'update_settings', 'assign', 'renew', 'payment', 'refund'}
            <= actions
        )
        self.assertTrue({'staff', 'settings', 'plan', 'membership', 'payment'} <= entities)

        # Access rules across modules.
        self.assertEqual(staff.get('/api/reports/summary/').status_code, 403)
        self.assertEqual(staff.get('/api/audit-logs/').status_code, 403)
        self.assertEqual(staff.get('/api/settings/').status_code, 403)
        expense_denied = staff.post(
            '/api/expenses/', {'category': 'Rent', 'amount': '1.00'}, format='json'
        )
        self.assertEqual(expense_denied.status_code, 403)

        # Admin records an expense; it lowers nothing in revenue but shows in reports.
        expense = admin.post(
            '/api/expenses/',
            {'category': 'Rent', 'amount': '700.00', 'description': 'December rent'},
            format='json',
        )
        self.assertEqual(expense.status_code, 201, expense.data)
        report_with_expense = admin.get('/api/reports/summary/')
        self.assertEqual(report_with_expense.data['expenses'], '700.00')
        self.assertEqual(
            report_with_expense.data['expenses_by_category'],
            [{'category': 'Rent', 'total': '700.00'}],
        )

        # Deactivating the staff account blocks its token at once.
        deactivate = admin.post(
            f'/api/accounts/staff/{staff_response.data["id"]}/deactivate/'
        )
        self.assertEqual(deactivate.status_code, 200)
        self.assertEqual(staff.get('/api/accounts/auth/me/').status_code, 401)

        # The database ends in the expected state.
        self.assertEqual(Member.all_objects.count(), 1)
        self.assertEqual(Payment.all_objects.count(), 2)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.EXPENSE).exists())
