from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from members.models import Member
from trainers.models import Trainer

PASSWORD = "Str0ng-Pass-9931"


class TrainerApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.admin_client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.member = Member.all_objects.create(
            tenant=self.tenant,
            member_code="M-000001",
            full_name="Sita Sharma",
            phone="9800000001",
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

    def test_admin_adds_and_staff_reads_trainer(self):
        created = self.admin_client.post(
            "/api/trainers/",
            {
                "full_name": "Ram Bahadur",
                "phone": "9800000010",
                "specialty": "Strength",
                "working_hours": "6am-10am, 4pm-8pm",
            },
            format="json",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["member_count"], 0)
        listed = self.staff_client.get("/api/trainers/")
        self.assertEqual(listed.data["count"], 1)

    def test_staff_cannot_add_or_edit_trainer(self):
        trainer = Trainer.all_objects.create(
            tenant=self.tenant, full_name="Ram Bahadur", created_by=self.admin
        )

        created = self.staff_client.post(
            "/api/trainers/", {"full_name": "Other"}, format="json"
        )
        edited = self.staff_client.patch(
            f"/api/trainers/{trainer.id}/", {"specialty": "Cardio"}, format="json"
        )

        self.assertEqual(created.status_code, 403)
        self.assertEqual(edited.status_code, 403)

    def test_assign_and_clear_trainer(self):
        trainer = Trainer.all_objects.create(
            tenant=self.tenant, full_name="Ram Bahadur", created_by=self.admin
        )

        assigned = self.staff_client.post(
            f"/api/members/{self.member.id}/trainer/", {"trainer": trainer.id}, format="json"
        )

        self.assertEqual(assigned.status_code, 200)
        self.assertEqual(assigned.data["trainer"], trainer.id)
        self.assertEqual(assigned.data["trainer_name"], "Ram Bahadur")
        detail = self.admin_client.get("/api/trainers/")
        self.assertEqual(detail.data["results"][0]["member_count"], 1)

        cleared = self.staff_client.post(
            f"/api/members/{self.member.id}/trainer/", {"trainer": None}, format="json"
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.data["trainer"])

    def test_cannot_assign_inactive_or_other_tenant_trainer(self):
        inactive = Trainer.all_objects.create(
            tenant=self.tenant, full_name="Old Trainer", is_active=False, created_by=self.admin
        )
        other = Trainer.all_objects.create(
            tenant=self.other_tenant, full_name="Other Gym", created_by=self.other_admin
        )

        first = self.staff_client.post(
            f"/api/members/{self.member.id}/trainer/", {"trainer": inactive.id}, format="json"
        )
        second = self.staff_client.post(
            f"/api/members/{self.member.id}/trainer/", {"trainer": other.id}, format="json"
        )

        self.assertEqual(first.status_code, 400)
        self.assertEqual(first.data["code"], "trainer_inactive")
        self.assertEqual(second.status_code, 400)
        self.assertEqual(second.data["code"], "trainer_not_found")

    def test_deactivate_trainer(self):
        trainer = Trainer.all_objects.create(
            tenant=self.tenant, full_name="Ram Bahadur", created_by=self.admin
        )

        response = self.admin_client.post(f"/api/trainers/{trainer.id}/deactivate/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])
