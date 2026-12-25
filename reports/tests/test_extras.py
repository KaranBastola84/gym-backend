from datetime import timedelta
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice
from plans.models import Plan
from reports.models import ReminderLog

PASSWORD = "Str0ng-Pass-9931"


class ReminderSummaryTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.admin = User.objects.create_user(
            username="admin-a",
            email="admin-a@example.com",
            password=PASSWORD,
            role=User.Role.ADMIN,
            tenant=self.tenant,
        )
        self.staff = User.objects.create_user(
            username="staff-a",
            email="staff-a@example.com",
            password=PASSWORD,
            role=User.Role.STAFF,
            tenant=self.tenant,
        )
        self.admin_client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.today = timezone.localdate()
        self.plan = Plan.all_objects.create(
            tenant=self.tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1500.00"),
            created_by=self.admin,
        )
        self.member = Member.all_objects.create(
            tenant=self.tenant,
            member_code="M-000001",
            full_name="Sita Sharma",
            phone="9800000001",
            created_by=self.admin,
        )
        membership = Membership.all_objects.create(
            tenant=self.tenant,
            member=self.member,
            plan=self.plan,
            start_date=self.today - timedelta(days=28),
            expiry_date=self.today + timedelta(days=2),
            created_by=self.admin,
        )
        Invoice.all_objects.create(
            tenant=self.tenant,
            number="INV-000001",
            member=self.member,
            membership=membership,
            invoice_type=Invoice.Type.NEW,
            plan_name=self.plan.name,
            plan_price=Decimal("1500.00"),
            total=Decimal("1500.00"),
            amount_paid=Decimal("500.00"),
            created_by=self.admin,
        )

    def client_for(self, user):
        client = APIClient()
        response = client.post(
            "/api/accounts/auth/login/",
            {"username": user.username, "password": PASSWORD},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        return client

    def test_preview_lists_expiry_and_due_targets(self):
        response = self.admin_client.get("/api/reminders/preview/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_mock"])
        self.assertEqual(response.data["provider"], "mock")
        kinds = sorted(target["kind"] for target in response.data["targets"])
        self.assertEqual(kinds, ["due", "expiry"])

    def test_send_with_mock_provider_never_marks_sent(self):
        response = self.admin_client.post(
            "/api/reminders/send/", {"channel": "sms"}, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(len(response.data) >= 2)
        self.assertTrue(all(log["status"] == "mock_sent" for log in response.data))
        self.assertEqual(
            ReminderLog.all_objects.filter(tenant=self.tenant).count(), len(response.data)
        )
        logs = self.admin_client.get("/api/reminders/")
        self.assertEqual(len(logs.data), len(response.data))

    def test_staff_cannot_preview_or_send_reminders(self):
        preview = self.staff_client.get("/api/reminders/preview/")
        send = self.staff_client.post("/api/reminders/send/", {}, format="json")

        self.assertEqual(preview.status_code, 403)
        self.assertEqual(send.status_code, 403)

    def test_daily_summary_endpoint(self):
        response = self.admin_client.get("/api/reports/daily-summary/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["date"], self.today.isoformat())
        self.assertEqual(response.data["check_ins"], 0)
        self.assertIn("collections", response.data)

    def test_daily_summary_command_prints_without_email_setting(self):
        from io import StringIO

        out = StringIO()
        call_command("send_daily_summary", "--tenant", self.tenant.slug, stdout=out)

        text = out.getvalue()
        self.assertIn("summary not sent", text)
        self.assertIn("Gym A", text)

    def test_staff_cannot_read_daily_summary(self):
        response = self.staff_client.get("/api/reports/daily-summary/")

        self.assertEqual(response.status_code, 403)


class BSDateTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.admin = User.objects.create_user(
            username="admin-a",
            email="admin-a@example.com",
            password=PASSWORD,
            role=User.Role.ADMIN,
            tenant=self.tenant,
        )
        self.client = APIClient()
        response = self.client.post(
            "/api/accounts/auth/login/",
            {"username": "admin-a", "password": PASSWORD},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")

    def test_ad_to_bs_conversion(self):
        response = self.client.get("/api/utils/bs-date/", {"date": "2026-12-25"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["bs"], "2083-09-10")
        self.assertEqual(response.data["bs_year"], 2083)

    def test_bad_date_returns_400(self):
        response = self.client.get("/api/utils/bs-date/", {"date": "not-a-date"})

        self.assertEqual(response.status_code, 400)

    def test_needs_login(self):
        anonymous = APIClient()
        response = anonymous.get("/api/utils/bs-date/")

        self.assertEqual(response.status_code, 401)
