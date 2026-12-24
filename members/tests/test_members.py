from datetime import timedelta
from decimal import Decimal

from django.core.management.color import no_style
from django.db import connection
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from members.models import Member
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class MemberApiTests(TestCase):
    def setUp(self):
        if connection.vendor == "postgresql":
            for sql in connection.ops.sequence_reset_sql(no_style(), [Member]):
                with connection.cursor() as cursor:
                    cursor.execute(sql)
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)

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
        self.assertEqual(response.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        return client

    def register(self, **overrides):
        payload = {"full_name": "Sita Sharma", "phone": "9800000001"}
        payload.update(overrides)
        return self.staff_client.post("/api/members/", payload, format="json")

    def test_staff_registers_member(self):
        response = self.register(date_of_birth="1998-04-12", gender=Member.Gender.FEMALE)

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["member_code"].startswith("M-"))
        self.assertEqual(response.data["join_date"], timezone.localdate().isoformat())
        self.assertEqual(response.data["status"], "active")

        member = Member.all_objects.get(pk=response.data["id"])
        self.assertEqual(member.tenant, self.tenant)
        self.assertEqual(member.created_by, self.staff)

    def test_duplicate_phone_returns_warning_but_saves_member(self):
        first = self.register(full_name="First Person", phone="9800000001")

        second = self.register(full_name="Second Person", phone="9800000001")

        self.assertEqual(second.status_code, 201)
        self.assertEqual(
            Member.all_objects.filter(tenant=self.tenant, phone="9800000001").count(),
            2,
        )
        warning = second.data["warning"]
        self.assertEqual(warning["code"], "duplicate_phone")
        self.assertIn("9800000001", warning["message"])
        self.assertEqual(len(warning["matches"]), 1)
        self.assertEqual(warning["matches"][0]["id"], first.data["id"])
        self.assertEqual(warning["matches"][0]["member_code"], first.data["member_code"])

    def test_unique_phone_has_no_duplicate_warning(self):
        response = self.register(full_name="Unique Person", phone="9800000099")

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["warning"])

    def test_member_codes_are_unique_and_sequential(self):
        first = self.register(full_name="One", phone="9800000001")
        second = self.register(full_name="Two", phone="9800000002")

        self.assertNotEqual(first.data["member_code"], second.data["member_code"])
        self.assertEqual(second.data["member_code"], "M-000002")

    def test_member_needs_a_phone(self):
        response = self.staff_client.post("/api/members/", {"full_name": "No Phone"}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertIn("phone", response.data["errors"])

    def test_future_birth_date_is_rejected(self):
        tomorrow = timezone.localdate() + timedelta(days=1)
        response = self.register(date_of_birth=tomorrow.isoformat())

        self.assertEqual(response.status_code, 400)
        self.assertIn("date_of_birth", response.data["errors"])

    def test_list_returns_only_needed_fields(self):
        self.register()

        response = self.client.get("/api/members/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"count", "next", "previous", "results"})
        self.assertEqual(
            set(response.data["results"][0]),
            {"id", "member_code", "full_name", "phone", "status"},
        )

    def test_search_by_name_phone_and_code(self):
        created = self.register(full_name="Ram Thapa", phone="9812345678")

        by_name = self.client.get("/api/members/", {"search": "ram thapa"})
        by_phone = self.client.get("/api/members/", {"search": "9812345678"})
        by_code = self.client.get("/api/members/", {"search": created.data["member_code"]})

        self.assertEqual(by_name.data["count"], 1)
        self.assertEqual(by_phone.data["count"], 1)
        self.assertEqual(by_code.data["count"], 1)

    def test_archive_keeps_the_member_but_hides_it_by_default(self):
        created = self.register()
        member_id = created.data["id"]

        response = self.client.post(f"/api/members/{member_id}/archive/")

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.data["archived_at"])
        self.assertEqual(response.data["status"], "archived")
        self.assertEqual(Member.all_objects.filter(pk=member_id).count(), 1)

        default_list = self.client.get("/api/members/")
        archived_list = self.client.get("/api/members/", {"status": "archived"})
        detail = self.client.get(f"/api/members/{member_id}/")

        self.assertEqual(default_list.data["count"], 0)
        self.assertEqual(archived_list.data["count"], 1)
        self.assertEqual(detail.status_code, 200)

    def test_staff_can_edit_a_member(self):
        created = self.register()

        response = self.staff_client.patch(
            f"/api/members/{created.data['id']}/",
            {"phone": "9800011111"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["phone"], "9800011111")

    def test_other_gym_member_is_not_found(self):
        other_client = self.client_for(self.other_admin)
        other_member = other_client.post(
            "/api/members/",
            {"full_name": "Bina Karki", "phone": "9866666666"},
            format="json",
        ).data

        detail = self.client.get(f"/api/members/{other_member['id']}/")
        archive = self.client.post(f"/api/members/{other_member['id']}/archive/")
        listing = self.client.get("/api/members/")

        self.assertEqual(detail.status_code, 404)
        self.assertEqual(detail.data["code"], "not_found")
        self.assertEqual(archive.status_code, 404)
        self.assertEqual(listing.data["count"], 0)

    def test_delete_is_not_allowed(self):
        created = self.register()

        response = self.client.delete(f"/api/members/{created.data['id']}/")

        self.assertEqual(response.status_code, 405)

    def test_user_without_a_gym_cannot_register_members(self):
        tenantless = User.objects.create_user(
            username="no-gym",
            email="no-gym@example.com",
            password=PASSWORD,
        )
        client = self.client_for(tenantless)

        response = client.post(
            "/api/members/", {"full_name": "Lost Person", "phone": "9800000000"}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "tenant_not_set")
        self.assertEqual(Member.all_objects.count(), 0)

    def test_profile_shows_membership_payments_and_attendance(self):
        plan = Plan.all_objects.create(
            tenant=self.tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1500.00"),
            admission_fee=Decimal("500.00"),
            created_by=self.admin,
        )
        created = self.register()
        member_id = created.data["id"]
        membership = self.staff_client.post(
            "/api/memberships/",
            {"member": member_id, "plan": plan.id},
            format="json",
        )
        self.assertEqual(membership.status_code, 201)
        invoice_id = membership.data["invoice"]["id"]
        payment = self.staff_client.post(
            "/api/payments/",
            {"invoice": invoice_id, "amount": "500.00", "method": "cash"},
            format="json",
        )
        self.assertEqual(payment.status_code, 201)
        check_in = self.staff_client.post(
            "/api/attendance/check-in/", {"member": member_id}, format="json"
        )
        self.assertEqual(check_in.status_code, 201)

        response = self.staff_client.get(f"/api/members/{member_id}/profile/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            set(response.data),
            {
                "member",
                "current_membership",
                "memberships",
                "dues",
                "invoices",
                "payments",
                "attendance",
            },
        )
        self.assertEqual(response.data["member"]["member_code"], created.data["member_code"])
        self.assertEqual(response.data["current_membership"]["plan_name"], "Monthly")
        self.assertEqual(response.data["current_membership"]["status"], "active")
        self.assertEqual(response.data["dues"], "1500.00")
        self.assertEqual(len(response.data["memberships"]), 1)
        self.assertEqual(len(response.data["invoices"]), 1)
        self.assertEqual(len(response.data["payments"]), 1)
        self.assertEqual(len(response.data["attendance"]), 1)

    def test_other_gym_member_profile_is_not_found(self):
        other_client = self.client_for(self.other_admin)
        other_member = other_client.post(
            "/api/members/",
            {"full_name": "Bina Karki", "phone": "9866666666"},
            format="json",
        ).data

        response = self.client.get(f"/api/members/{other_member['id']}/profile/")

        self.assertEqual(response.status_code, 404)


class MemberValidationTests(TestCase):
    def test_invalid_phone_name_and_join_date_are_rejected(self):
        from rest_framework.test import APIClient

        from core.models import Tenant

        tenant = Tenant.objects.create(name="Gym V", slug="gym-v")
        User.objects.create_user(
            username="admin-v",
            email="admin-v@example.com",
            password="Str0ng-Pass-9931",
            role=User.Role.ADMIN,
            tenant=tenant,
        )
        client = APIClient()
        login = client.post(
            "/api/accounts/auth/login/",
            {"username": "admin-v", "password": "Str0ng-Pass-9931"},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['token']}")

        bad_phone = client.post(
            "/api/members/", {"full_name": "Valid Name", "phone": "abc"}, format="json"
        )
        blank_name = client.post(
            "/api/members/", {"full_name": " ", "phone": "9800000001"}, format="json"
        )
        future_join = client.post(
            "/api/members/",
            {
                "full_name": "Future Joiner",
                "phone": "9800000002",
                "join_date": "2999-01-01",
            },
            format="json",
        )

        self.assertEqual(bad_phone.status_code, 400)
        self.assertIn("phone", bad_phone.data["errors"])
        self.assertEqual(blank_name.status_code, 400)
        self.assertIn("full_name", blank_name.data["errors"])
        self.assertEqual(future_join.status_code, 400)
        self.assertIn("join_date", future_join.data["errors"])
