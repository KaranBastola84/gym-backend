from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from equipment.models import Equipment, EquipmentFault

PASSWORD = "Str0ng-Pass-9931"


class EquipmentApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.admin_client = self.client_for(self.admin)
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
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        return client

    def make_equipment(self, name="Treadmill 1"):
        return Equipment.all_objects.create(
            tenant=self.tenant,
            name=name,
            category="Cardio",
            created_by=self.admin,
        )

    def test_admin_adds_equipment_and_staff_lists_it(self):
        created = self.admin_client.post(
            "/api/equipment/",
            {
                "name": "Treadmill 1",
                "category": "Cardio",
                "purchase_date": "2025-01-10",
                "service_due_date": "2026-01-10",
            },
            format="json",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["condition"], "good")
        listed = self.staff_client.get("/api/equipment/")
        self.assertEqual(listed.data["count"], 1)

    def test_staff_cannot_add_equipment(self):
        response = self.staff_client.post(
            "/api/equipment/", {"name": "Bike"}, format="json"
        )

        self.assertEqual(response.status_code, 403)

    def test_staff_reports_fault_and_admin_resolves(self):
        equipment = self.make_equipment()

        reported = self.staff_client.post(
            f"/api/equipment/{equipment.id}/faults/",
            {"description": "Belt slipped during use."},
            format="json",
        )

        self.assertEqual(reported.status_code, 201)
        fault_id = reported.data["id"]
        equipment.refresh_from_db()
        self.assertEqual(equipment.condition, Equipment.Condition.NEEDS_REPAIR)
        detail = self.staff_client.get(f"/api/equipment/{equipment.id}/")
        self.assertEqual(detail.data["open_faults"], 1)

        staff_resolve = self.staff_client.post(
            f"/api/equipment-faults/{fault_id}/status/", {"status": "resolved"}, format="json"
        )
        self.assertEqual(staff_resolve.status_code, 403)

        resolved = self.admin_client.post(
            f"/api/equipment-faults/{fault_id}/status/",
            {"status": "resolved", "resolution_notes": "Replaced belt."},
            format="json",
        )
        self.assertEqual(resolved.status_code, 200)
        self.assertEqual(resolved.data["status"], "resolved")
        self.assertIsNotNone(resolved.data["resolved_at"])
        equipment.refresh_from_db()
        self.assertEqual(equipment.condition, Equipment.Condition.GOOD)

    def test_fault_description_is_required(self):
        equipment = self.make_equipment()

        response = self.staff_client.post(
            f"/api/equipment/{equipment.id}/faults/", {"description": " "}, format="json"
        )

        self.assertEqual(response.status_code, 400)

    def test_faults_are_tenant_scoped(self):
        other_equipment = Equipment.all_objects.create(
            tenant=self.other_tenant, name="Other", created_by=self.other_admin
        )
        EquipmentFault.all_objects.create(
            tenant=self.other_tenant,
            equipment=other_equipment,
            description="Broken",
            reported_by=self.other_admin,
        )

        listed = self.staff_client.get("/api/equipment-faults/")

        self.assertEqual(listed.data["count"], 0)

    def test_deactivate_equipment(self):
        equipment = self.make_equipment()

        response = self.admin_client.post(f"/api/equipment/{equipment.id}/deactivate/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])
