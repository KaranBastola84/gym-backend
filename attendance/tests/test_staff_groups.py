from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from attendance.models import Attendance, Group
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class StaffGroupsTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.today = timezone.localdate()
        self.plan = Plan.all_objects.create(
            tenant=self.tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1500.00"),
            created_by=self.admin,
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

    def make_member(self, name="Sita Sharma", phone="9800000001", tenant=None):
        tenant = tenant or self.tenant
        creator = self.admin if tenant == self.tenant else self.other_admin
        return Member.all_objects.create(
            tenant=tenant,
            member_code=f"M-{Member.all_objects.filter(tenant=tenant).count() + 1:06d}",
            full_name=name,
            phone=phone,
            created_by=creator,
        )

    def give_membership(self, member):
        return Membership.all_objects.create(
            tenant=self.tenant,
            member=member,
            plan=self.plan,
            start_date=self.today - timedelta(days=5),
            expiry_date=self.today + timedelta(days=25),
            created_by=self.admin,
        )

    def test_staff_checks_in_once_per_day(self):
        first = self.staff_client.post("/api/staff-attendance/", {}, format="json")
        second = self.staff_client.post("/api/staff-attendance/", {}, format="json")

        self.assertEqual(first.status_code, 201)
        self.assertFalse(first.data["already_checked_in"])
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.data["already_checked_in"])
        self.assertEqual(first.data["attendance"]["id"], second.data["attendance"]["id"])

    def test_staff_cannot_check_in_another_staff(self):
        response = self.staff_client.post(
            "/api/staff-attendance/", {"user": self.admin.id}, format="json"
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_checks_in_another_staff(self):
        response = self.client.post(
            "/api/staff-attendance/", {"user": self.staff.id}, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["attendance"]["username"], "staff-a")

    def test_staff_check_out_is_set_once(self):
        created = self.staff_client.post("/api/staff-attendance/", {}, format="json")
        record_id = created.data["attendance"]["id"]

        response = self.staff_client.post(f"/api/staff-attendance/{record_id}/check-out/")

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.data["check_out_at"])

    def test_staff_attendance_list_is_tenant_scoped(self):
        self.staff_client.post("/api/staff-attendance/", {}, format="json")
        self.client_for(self.other_admin)

        own = self.staff_client.get("/api/staff-attendance/")
        other = self.client_for(self.other_admin).get("/api/staff-attendance/")

        self.assertEqual(own.data["count"], 1)
        self.assertEqual(other.data["count"], 0)

    def test_bad_date_filter_returns_400(self):
        response = self.staff_client.get("/api/staff-attendance/", {"date": "not-a-date"})

        self.assertEqual(response.status_code, 400)

    def test_group_crud_and_members(self):
        created = self.staff_client.post(
            "/api/groups/", {"name": "Morning Batch"}, format="json"
        )
        self.assertEqual(created.status_code, 201)
        group_id = created.data["id"]
        duplicate = self.staff_client.post(
            "/api/groups/", {"name": "morning batch"}, format="json"
        )
        self.assertEqual(duplicate.status_code, 400)

        member = self.make_member()
        added = self.staff_client.post(
            f"/api/groups/{group_id}/members/", {"member": member.id}, format="json"
        )
        self.assertEqual(added.status_code, 201)
        self.assertEqual(added.data["member_count"], 1)

        removed = self.staff_client.delete(f"/api/groups/{group_id}/members/{member.id}/")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.data["member_count"], 0)

    def test_cannot_add_member_from_another_tenant(self):
        group = Group.all_objects.create(
            tenant=self.tenant, name="Evening", created_by=self.admin
        )
        other_member = self.make_member(tenant=self.other_tenant)

        response = self.staff_client.post(
            f"/api/groups/{group.id}/members/", {"member": other_member.id}, format="json"
        )

        self.assertEqual(response.status_code, 400)

    def test_group_check_in_checks_members_and_skips_blocked(self):
        group = Group.all_objects.create(
            tenant=self.tenant, name="Evening", created_by=self.admin
        )
        paid_member = self.make_member(name="Paid", phone="9800000011")
        self.give_membership(paid_member)
        no_plan_member = self.make_member(name="No Plan", phone="9800000012")
        for member in (paid_member, no_plan_member):
            self.staff_client.post(
                f"/api/groups/{group.id}/members/", {"member": member.id}, format="json"
            )

        response = self.staff_client.post(f"/api/groups/{group.id}/check-in/", {}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["checked_in"], 1)
        self.assertEqual(response.data["skipped"], 1)
        statuses = {row["member"]: row["status"] for row in response.data["results"]}
        self.assertEqual(statuses[paid_member.id], "checked_in")
        self.assertEqual(statuses[no_plan_member.id], "skipped")
        self.assertEqual(
            Attendance.all_objects.filter(tenant=self.tenant, member=paid_member).count(), 1
        )

        again = self.staff_client.post(
            f"/api/groups/{group.id}/check-in/",
            {"override_reason": "Paid at desk"},
            format="json",
        )
        statuses = {row["member"]: row["status"] for row in again.data["results"]}
        self.assertEqual(statuses[paid_member.id], "already_checked_in")
        self.assertEqual(statuses[no_plan_member.id], "checked_in")

    def test_group_check_in_warns_for_frozen_member(self):
        group = Group.all_objects.create(
            tenant=self.tenant, name="Evening", created_by=self.admin
        )
        member = self.make_member()
        membership = self.give_membership(member)
        membership.frozen_from = self.today
        membership.frozen_until = self.today + timedelta(days=2)
        membership.save()
        self.staff_client.post(
            f"/api/groups/{group.id}/members/", {"member": member.id}, format="json"
        )

        response = self.staff_client.post(f"/api/groups/{group.id}/check-in/", {}, format="json")

        self.assertEqual(response.data["checked_in"], 1)
        codes = [w["code"] for w in response.data["results"][0]["warnings"]]
        self.assertIn("membership_frozen", codes)
