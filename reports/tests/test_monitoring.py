from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import LoginActivity, User
from attendance.models import Attendance
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class MonitoringReportsTests(TestCase):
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
            admission_fee=Decimal("500.00"),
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

    def make_member(self, name, phone):
        return Member.all_objects.create(
            tenant=self.tenant,
            member_code=f"M-{Member.all_objects.filter(tenant=self.tenant).count() + 1:06d}",
            full_name=name,
            phone=phone,
            created_by=self.admin,
        )

    def make_membership(self, member, *, start, expiry, paid=Decimal("0.00")):
        membership = Membership.all_objects.create(
            tenant=self.tenant,
            member=member,
            plan=self.plan,
            start_date=start,
            expiry_date=expiry,
            created_by=self.admin,
        )
        Invoice.all_objects.create(
            tenant=self.tenant,
            number=f"INV-{Invoice.all_objects.filter(tenant=self.tenant).count() + 1:06d}",
            member=member,
            membership=membership,
            invoice_type=Invoice.Type.NEW,
            plan_name=self.plan.name,
            plan_price=self.plan.price,
            admission_fee=self.plan.admission_fee,
            total=Decimal("2000.00"),
            amount_paid=paid,
            created_by=self.admin,
        )
        return membership

    def test_action_list_shows_dues_expiring_and_grace(self):
        self.admin_client.patch(
            "/api/settings/",
            {"grace_days": 5, "expiring_days": 7},
            format="json",
        )
        due_member = self.make_member("Due Member", "9800000001")
        self.make_membership(
            due_member,
            start=self.today - timedelta(days=10),
            expiry=self.today + timedelta(days=20),
            paid=Decimal("500.00"),
        )
        expiring_member = self.make_member("Expiring Member", "9800000002")
        self.make_membership(
            expiring_member,
            start=self.today - timedelta(days=27),
            expiry=self.today + timedelta(days=2),
            paid=Decimal("2000.00"),
        )
        grace_member = self.make_member("Grace Member", "9800000003")
        self.make_membership(
            grace_member,
            start=self.today - timedelta(days=32),
            expiry=self.today - timedelta(days=2),
            paid=Decimal("2000.00"),
        )

        response = self.staff_client.get("/api/reports/action-list/")

        self.assertEqual(response.status_code, 200)
        dues_names = [row["member_name"] for row in response.data["dues"]]
        self.assertEqual(dues_names, ["Due Member"])
        self.assertEqual(response.data["dues"][0]["balance"], "1500.00")
        expiring_names = [row["member_name"] for row in response.data["expiring"]]
        self.assertIn("Expiring Member", expiring_names)
        grace_names = [row["member_name"] for row in response.data["in_grace"]]
        self.assertEqual(grace_names, ["Grace Member"])
        self.assertEqual(response.data["in_grace"][0]["grace_days_left"], 3)

    def test_inactive_members_lists_members_without_recent_visits(self):
        stale = self.make_member("Stale Member", "9800000011")
        self.make_membership(
            stale,
            start=self.today - timedelta(days=60),
            expiry=self.today + timedelta(days=10),
            paid=Decimal("2000.00"),
        )
        Attendance.all_objects.create(
            tenant=self.tenant,
            member=stale,
            date=self.today - timedelta(days=45),
            recorded_by=self.staff,
        )
        active = self.make_member("Active Member", "9800000012")
        self.make_membership(
            active,
            start=self.today - timedelta(days=10),
            expiry=self.today + timedelta(days=20),
            paid=Decimal("2000.00"),
        )
        Attendance.all_objects.create(
            tenant=self.tenant,
            member=active,
            date=self.today - timedelta(days=1),
            recorded_by=self.staff,
        )

        response = self.staff_client.get("/api/reports/inactive-members/", {"days": 30})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["days"], 30)
        names = [row["member_name"] for row in response.data["members"]]
        self.assertEqual(names, ["Stale Member"])
        self.assertEqual(response.data["members"][0]["days_since"], 45)

    def test_inactive_members_uses_setting_default(self):
        self.admin_client.patch("/api/settings/", {"inactive_days": 15}, format="json")

        response = self.staff_client.get("/api/reports/inactive-members/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["days"], 15)

    def test_inactive_members_rejects_bad_days(self):
        response = self.staff_client.get("/api/reports/inactive-members/", {"days": "abc"})

        self.assertEqual(response.status_code, 400)

    def test_unusual_activity_flags_repeated_failed_logins(self):
        for _ in range(5):
            LoginActivity.objects.create(
                tenant=self.tenant,
                identifier="staff-a",
                action=LoginActivity.Action.FAILED,
            )

        response = self.admin_client.get("/api/reports/unusual-activity/")

        self.assertEqual(response.status_code, 200)
        types = [alert["type"] for alert in response.data["alerts"]]
        self.assertIn("failed_logins", types)
        alert = response.data["alerts"][0]
        self.assertEqual(alert["identifier"], "staff-a")
        self.assertEqual(alert["count"], 5)

    def test_unusual_activity_is_admin_only(self):
        response = self.staff_client.get("/api/reports/unusual-activity/")

        self.assertEqual(response.status_code, 403)
