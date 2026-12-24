from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from attendance.models import Attendance
from core.models import Tenant
from expenses.models import Expense
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice
from payments.services import create_membership_invoice
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class ReportApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.today = timezone.localdate()
        self.plan = self.make_plan()
        self.member_one = self.make_member(name="Sita Sharma", phone="9800000001")
        self.member_two = self.make_member(name="Ram Thapa", phone="9800000002")
        self.invoice_one = self.make_membership(
            member=self.member_one,
            start=self.today - timedelta(days=5),
            expiry=self.today + timedelta(days=24),
            invoice_type=Invoice.Type.NEW,
        )
        self.invoice_two = self.make_membership(
            member=self.member_two,
            start=self.today - timedelta(days=27),
            expiry=self.today + timedelta(days=2),
            invoice_type=Invoice.Type.RENEWAL,
        )

    def make_user(self, username, tenant, role=User.Role.STAFF):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password=PASSWORD,
            role=role,
            tenant=tenant,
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

    def make_plan(self):
        return Plan.all_objects.create(
            tenant=self.tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1500.00"),
            admission_fee=Decimal("500.00"),
            created_by=self.admin,
        )

    def make_member(self, name, phone):
        return Member.all_objects.create(
            tenant=self.tenant,
            member_code=f"M-{Member.all_objects.filter(tenant=self.tenant).count() + 1:06d}",
            full_name=name,
            phone=phone,
            created_by=self.admin,
        )

    def make_membership(self, *, member, start, expiry, invoice_type):
        membership = Membership.all_objects.create(
            tenant=self.tenant,
            member=member,
            plan=self.plan,
            start_date=start,
            expiry_date=expiry,
            created_by=self.admin,
        )
        return create_membership_invoice(
            member=member,
            membership=membership,
            plan=self.plan,
            invoice_type=invoice_type,
            user=self.admin,
        )

    def pay(self, invoice, amount, client=None, method="cash"):
        response = (client or self.staff_client).post(
            "/api/payments/",
            {"invoice": invoice.id, "amount": amount, "method": method},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def test_admin_dashboard_counters(self):
        self.pay(self.invoice_one, "500.00")
        self.pay(self.invoice_two, "1500.00", method="esewa")
        Attendance.all_objects.create(
            tenant=self.tenant, member=self.member_one, recorded_by=self.staff
        )

        response = self.client.get("/api/dashboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["active_members"], 2)
        self.assertEqual(response.data["today_check_ins"], 1)
        self.assertEqual(response.data["expiring_memberships"], 1)
        self.assertEqual(Decimal(response.data["total_dues"]), Decimal("1500.00"))
        self.assertEqual(Decimal(response.data["today_collection"]), Decimal("2000.00"))
        self.assertEqual(Decimal(response.data["today_revenue"]), Decimal("2000.00"))

    def test_dashboard_revenue_subtracts_refunds_today(self):
        payment = self.pay(self.invoice_one, "500.00")

        self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "100.00", "reason": "Goodwill"},
            format="json",
        )
        response = self.client.get("/api/dashboard/")

        self.assertEqual(Decimal(response.data["today_revenue"]), Decimal("400.00"))
        self.assertEqual(Decimal(response.data["today_collection"]), Decimal("500.00"))

    def test_staff_dashboard_shows_only_own_collection_and_no_revenue(self):
        self.pay(self.invoice_one, "500.00", client=self.staff_client)
        self.pay(self.invoice_two, "300.00", client=self.client)

        admin_view = self.client.get("/api/dashboard/")
        staff_view = self.staff_client.get("/api/dashboard/")

        self.assertEqual(Decimal(admin_view.data["today_collection"]), Decimal("800.00"))
        self.assertEqual(Decimal(staff_view.data["today_collection"]), Decimal("500.00"))
        self.assertIsNone(staff_view.data["today_revenue"])

    def test_admin_report_summary_for_date_range(self):
        payment = self.pay(self.invoice_one, "500.00")
        self.pay(self.invoice_two, "600.00", method="card")
        refund = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "100.00", "reason": "Goodwill"},
            format="json",
        )
        self.assertEqual(refund.status_code, 201)
        Attendance.all_objects.create(
            tenant=self.tenant, member=self.member_one, recorded_by=self.staff
        )
        self.client.post(
            "/api/expenses/",
            {"category": "Rent", "amount": "1000.00", "description": "Rent"},
            format="json",
        )
        self.client.post(
            "/api/expenses/",
            {"category": "Repairs", "amount": "250.00", "description": "Door"},
            format="json",
        )
        day = self.today.isoformat()

        response = self.client.get("/api/reports/summary/", {"date_from": day, "date_to": day})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(response.data["revenue"]), Decimal("1100.00"))
        self.assertEqual(Decimal(response.data["refunds"]), Decimal("100.00"))
        self.assertEqual(Decimal(response.data["net_revenue"]), Decimal("1000.00"))
        self.assertEqual(Decimal(response.data["outstanding_dues"]), Decimal("2400.00"))
        self.assertEqual(response.data["new_members"], 2)
        self.assertEqual(response.data["renewals"], 1)
        self.assertEqual(response.data["attendance"], 1)
        self.assertEqual(Decimal(response.data["expenses"]), Decimal("1250.00"))
        methods = {
            row["method"]: Decimal(row["total"]) for row in response.data["payments_by_method"]
        }
        self.assertEqual(methods["cash"], Decimal("500.00"))
        self.assertEqual(methods["card"], Decimal("600.00"))
        self.assertEqual(len(response.data["expenses_by_category"]), 2)

    def test_report_excludes_other_days_and_other_gyms(self):
        yesterday = (self.today - timedelta(days=1)).isoformat()
        today = self.today.isoformat()
        self.pay(self.invoice_one, "500.00")
        Expense.all_objects.create(
            tenant=self.tenant,
            category="Rent",
            amount=Decimal("100.00"),
            expense_date=self.today - timedelta(days=1),
            recorded_by=self.admin,
        )
        Expense.all_objects.create(
            tenant=self.other_tenant,
            category="Rent",
            amount=Decimal("999.00"),
            expense_date=self.today,
            recorded_by=self.other_admin,
        )

        today_report = self.client.get(
            "/api/reports/summary/", {"date_from": today, "date_to": today}
        )
        yesterday_report = self.client.get(
            "/api/reports/summary/", {"date_from": yesterday, "date_to": yesterday}
        )

        self.assertEqual(Decimal(today_report.data["revenue"]), Decimal("500.00"))
        self.assertEqual(Decimal(today_report.data["expenses"]), Decimal("0.00"))
        self.assertEqual(Decimal(yesterday_report.data["revenue"]), Decimal("0.00"))
        self.assertEqual(Decimal(yesterday_report.data["expenses"]), Decimal("100.00"))

    def test_report_dates_default_to_today_and_validate_range(self):
        self.pay(self.invoice_one, "500.00")

        default = self.client.get("/api/reports/summary/")
        bad = self.client.get("/api/reports/summary/", {"date_from": "not-a-date"})
        reversed_range = self.client.get(
            "/api/reports/summary/",
            {"date_from": "2026-12-10", "date_to": "2026-12-01"},
        )

        self.assertEqual(default.status_code, 200)
        self.assertEqual(Decimal(default.data["revenue"]), Decimal("500.00"))
        self.assertEqual(bad.status_code, 400)
        self.assertIn("date_from", bad.data["errors"])
        self.assertEqual(reversed_range.status_code, 400)
        self.assertIn("date_to", reversed_range.data["errors"])

    def test_staff_cannot_view_reports(self):
        response = self.staff_client.get("/api/reports/summary/")

        self.assertEqual(response.status_code, 403)


class ReportExtrasTests(ReportApiTests):
    def test_csv_export_contains_summary_and_blocks_staff(self):
        self.pay(self.invoice_one, "500.00")
        response = self.client.get(
            "/api/reports/summary/export/",
            {"date_from": self.today.isoformat(), "date_to": self.today.isoformat()},
        )
        denied = self.staff_client.get("/api/reports/summary/export/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        body = response.content.decode()
        self.assertIn("Revenue", body)
        self.assertIn("500.00", body)
        self.assertIn("cash", body)
        self.assertEqual(denied.status_code, 403)

    def test_staff_activity_shows_collections_voids_and_overrides(self):
        self.pay(self.invoice_one, "500.00")
        self.pay(self.invoice_two, "300.00", method="card")
        void_payment = self.pay(self.invoice_one, "100.00")
        self.client.post(
            f"/api/payments/{void_payment['id']}/void/", {"reason": "Mistake"}, format="json"
        )
        Attendance.all_objects.create(
            tenant=self.tenant,
            member=self.member_one,
            date=self.today,
            recorded_by=self.staff,
            override_reason="Expired plan",
        )

        response = self.client.get(
            "/api/reports/staff-activity/",
            {"date_from": self.today.isoformat(), "date_to": self.today.isoformat()},
        )
        denied = self.staff_client.get("/api/reports/staff-activity/")

        self.assertEqual(response.status_code, 200)
        row = next(r for r in response.data["staff"] if r["username"] == "staff-a")
        admin_row = next(r for r in response.data["staff"] if r["username"] == "admin-a")
        self.assertEqual(Decimal(row["collections"]), Decimal("800.00"))
        self.assertEqual(row["payments_count"], 2)
        self.assertEqual(row["voids_count"], 0)
        self.assertEqual(admin_row["voids_count"], 1)
        self.assertEqual(row["check_ins"], 1)
        self.assertEqual(row["check_in_overrides"], 1)
        self.assertEqual(denied.status_code, 403)

    def test_daily_closing_per_staff_and_cash_difference(self):
        self.pay(self.invoice_one, "500.00", method="cash")
        self.pay(self.invoice_two, "300.00", method="card")

        response = self.client.get(
            "/api/reports/daily-closing/",
            {"date": self.today.isoformat(), "counted_cash": "480.00"},
        )
        no_count = self.client.get(
            "/api/reports/daily-closing/", {"date": self.today.isoformat()}
        )
        bad = self.client.get("/api/reports/daily-closing/", {"counted_cash": "-5"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(response.data["recorded_cash"]), Decimal("500.00"))
        self.assertEqual(Decimal(response.data["counted_cash"]), Decimal("480.00"))
        self.assertEqual(Decimal(response.data["difference"]), Decimal("-20.00"))
        self.assertEqual(len(response.data["staff"]), 1)
        self.assertEqual(response.data["staff"][0]["username"], "staff-a")
        self.assertEqual(Decimal(response.data["staff"][0]["total"]), Decimal("800.00"))
        self.assertIsNone(no_count.data["difference"])
        self.assertEqual(bad.status_code, 400)
