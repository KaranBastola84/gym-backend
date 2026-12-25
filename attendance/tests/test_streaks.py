from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from attendance import services as attendance_services
from attendance.models import Attendance, Badge, Holiday
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class StreakAndFunTests(TestCase):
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
        self.member = self.make_member("Sita Sharma", "9800000001")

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

    def make_member(self, name, phone, **extra):
        return Member.all_objects.create(
            tenant=self.tenant,
            member_code=f"M-{Member.all_objects.filter(tenant=self.tenant).count() + 1:06d}",
            full_name=name,
            phone=phone,
            created_by=self.admin,
            **extra,
        )

    def visit(self, member, day):
        return Attendance.all_objects.create(
            tenant=self.tenant, member=member, date=day, recorded_by=self.staff
        )

    def set_rest_days(self, days):
        response = self.admin_client.patch(
            "/api/settings/", {"rest_days": days}, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_consecutive_visits_make_a_streak(self):
        for offset in (0, 1, 2):
            self.visit(self.member, self.today - timedelta(days=offset))

        result = attendance_services.compute_streaks(
            member=self.member, today=self.today, rest_days=0
        )

        self.assertEqual(result["current_streak"], 3)
        self.assertEqual(result["longest_streak"], 3)
        self.assertEqual(result["total_visits"], 3)

    def test_rest_day_does_not_break_streak(self):
        self.visit(self.member, self.today)
        self.visit(self.member, self.today - timedelta(days=2))

        allowed = attendance_services.compute_streaks(
            member=self.member, today=self.today, rest_days=1
        )
        strict = attendance_services.compute_streaks(
            member=self.member, today=self.today, rest_days=0
        )

        self.assertEqual(allowed["current_streak"], 2)
        self.assertEqual(allowed["longest_streak"], 2)
        self.assertEqual(strict["current_streak"], 1)
        self.assertEqual(strict["longest_streak"], 1)

    def test_holiday_does_not_break_streak(self):
        Holiday.all_objects.create(
            tenant=self.tenant, date=self.today - timedelta(days=1), name="Holiday"
        )
        self.visit(self.member, self.today)
        self.visit(self.member, self.today - timedelta(days=2))

        result = attendance_services.compute_streaks(
            member=self.member, today=self.today, rest_days=0
        )

        self.assertEqual(result["current_streak"], 2)
        self.assertEqual(result["longest_streak"], 2)

    def test_frozen_days_do_not_break_streak(self):
        membership = Membership.all_objects.create(
            tenant=self.tenant,
            member=self.member,
            plan=self.plan,
            start_date=self.today - timedelta(days=10),
            expiry_date=self.today + timedelta(days=20),
            frozen_from=self.today - timedelta(days=1),
            frozen_until=self.today - timedelta(days=1),
            created_by=self.admin,
        )
        self.visit(self.member, self.today)
        self.visit(self.member, self.today - timedelta(days=2))

        result = attendance_services.compute_streaks(
            member=self.member, today=self.today, rest_days=0
        )

        self.assertEqual(result["current_streak"], 2)
        self.assertTrue(membership.frozen_from)

    def test_long_gap_breaks_current_streak(self):
        self.visit(self.member, self.today - timedelta(days=5))

        result = attendance_services.compute_streaks(
            member=self.member, today=self.today, rest_days=1
        )

        self.assertEqual(result["current_streak"], 0)
        self.assertEqual(result["longest_streak"], 1)

    def test_milestone_badge_awarded_on_check_in(self):
        for offset in range(1, 10):
            self.visit(self.member, self.today - timedelta(days=offset))
        Membership.all_objects.create(
            tenant=self.tenant,
            member=self.member,
            plan=self.plan,
            start_date=self.today - timedelta(days=10),
            expiry_date=self.today + timedelta(days=20),
            created_by=self.admin,
        )

        response = self.staff_client.post(
            "/api/attendance/check-in/", {"member": self.member.id}, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn("visits_10", [badge["code"] for badge in response.data["badges_earned"]])
        self.assertTrue(Badge.all_objects.filter(tenant=self.tenant, member=self.member).exists())
        streak = self.staff_client.get(f"/api/members/{self.member.id}/streak/")
        self.assertEqual(streak.status_code, 200)
        self.assertEqual(streak.data["current_streak"], 10)
        self.assertEqual(streak.data["badges"][0]["code"], "visits_10")

    def test_check_in_shows_birthday_and_anniversary_greetings(self):
        member = self.make_member(
            "Birthday Person", "9800000009", date_of_birth=self.today.replace(year=1995)
        )
        Membership.all_objects.create(
            tenant=self.tenant,
            member=member,
            plan=self.plan,
            start_date=self.today.replace(year=self.today.year - 2),
            expiry_date=self.today + timedelta(days=20),
            created_by=self.admin,
        )

        response = self.staff_client.post(
            "/api/attendance/check-in/", {"member": member.id}, format="json"
        )

        codes = [greeting["code"] for greeting in response.data["greetings"]]
        self.assertIn("birthday", codes)
        self.assertIn("anniversary", codes)
        self.assertEqual(response.data["attendance"]["date_bs"][:2], "20")

    def test_leaderboard_leaves_out_opted_out_members(self):
        other = self.make_member("Opted Out", "9800000002", leaderboard_opt_out=True)
        for offset in (0, 1):
            self.visit(self.member, self.today - timedelta(days=offset))
        self.visit(other, self.today)
        self.visit(other, self.today - timedelta(days=1))

        response = self.staff_client.get("/api/leaderboard/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["member_name"] for row in response.data["rows"]], ["Sita Sharma"])
        self.assertEqual(response.data["rows"][0]["visits"], 2)

    def test_leaderboard_rejects_bad_month(self):
        response = self.staff_client.get("/api/leaderboard/", {"month": "2026-13"})

        self.assertEqual(response.status_code, 400)

    def test_holidays_admin_only_and_unique(self):
        created = self.admin_client.post(
            "/api/holidays/", {"date": self.today.isoformat(), "name": "Dashain"}, format="json"
        )
        duplicate = self.admin_client.post(
            "/api/holidays/", {"date": self.today.isoformat(), "name": "Dashain"}, format="json"
        )
        denied = self.staff_client.post(
            "/api/holidays/", {"date": self.today.isoformat(), "name": "Tihar"}, format="json"
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(denied.status_code, 403)
