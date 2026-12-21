from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from audit.models import AuditLog
from core.models import Tenant
from gym_settings.models import GymSettings

PASSWORD = "Str0ng-Pass-9931"


class GymSettingsApiTests(TestCase):
    def setUp(self):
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
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        return client

    def test_admin_gets_default_settings(self):
        response = self.client.get("/api/settings/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gym_name"], "Gym A")
        self.assertEqual(response.data["grace_days"], 0)
        self.assertEqual(response.data["expiring_days"], 7)

    def test_admin_updates_settings_and_change_is_audited(self):
        response = self.client.patch(
            "/api/settings/",
            {
                "gym_name": "Gym A Fitness",
                "receipt_header": "Thank you",
                "grace_days": 3,
                "expiring_days": 10,
                "reminder_days": 5,
                "discount_max_percent": "10.00",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gym_name"], "Gym A Fitness")
        self.assertEqual(response.data["grace_days"], 3)
        settings = GymSettings.objects.get(tenant=self.tenant)
        self.assertEqual(settings.receipt_header, "Thank you")
        audit = AuditLog.objects.get(action=AuditLog.Action.UPDATE_SETTINGS)
        self.assertEqual(audit.entity_type, AuditLog.Entity.SETTINGS)
        self.assertEqual(audit.actor, self.admin)

    def test_settings_validation(self):
        negative_days = self.client.patch("/api/settings/", {"grace_days": -1}, format="json")
        big_discount = self.client.patch(
            "/api/settings/", {"discount_max_percent": "150.00"}, format="json"
        )

        self.assertEqual(negative_days.status_code, 400)
        self.assertIn("grace_days", negative_days.data["errors"])
        self.assertEqual(big_discount.status_code, 400)
        self.assertIn("discount_max_percent", big_discount.data["errors"])

    def test_staff_cannot_read_or_change_settings(self):
        get = self.staff_client.get("/api/settings/")
        patch = self.staff_client.patch("/api/settings/", {"grace_days": 1}, format="json")

        self.assertEqual(get.status_code, 403)
        self.assertEqual(patch.status_code, 403)

    def test_settings_are_separate_for_each_gym(self):
        self.client.patch("/api/settings/", {"gym_name": "Gym A New"}, format="json")
        other_client = self.client_for(self.other_admin)

        other = other_client.get("/api/settings/")

        self.assertEqual(other.data["gym_name"], "Gym B")
        self.assertEqual(GymSettings.objects.count(), 2)
