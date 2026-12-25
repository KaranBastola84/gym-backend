from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from enquiries.models import Enquiry

PASSWORD = "Str0ng-Pass-9931"


class EnquiryApiTests(TestCase):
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
        self.staff_client = self.client_for(self.staff)

    def client_for(self, user):
        client = APIClient()
        response = client.post(
            "/api/accounts/auth/login/",
            {"username": user.username, "password": PASSWORD},
            format="json",
        )
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        return client

    def test_staff_records_enquiry_and_adds_follow_up(self):
        created = self.staff_client.post(
            "/api/enquiries/",
            {"name": "Gita Karki", "phone": "9800000021", "source": "Walk-in"},
            format="json",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["status"], "new")

        followed = self.staff_client.post(
            f"/api/enquiries/{created.data['id']}/follow-ups/",
            {
                "note": "Called, wants monthly plan.",
                "next_follow_up_date": timezone.localdate().isoformat(),
                "status": "contacted",
            },
            format="json",
        )

        self.assertEqual(followed.status_code, 201)
        self.assertEqual(followed.data["status"], "contacted")
        self.assertEqual(followed.data["follow_up_count"], 1)
        self.assertEqual(followed.data["followups"][0]["note"], "Called, wants monthly plan.")

    def test_search_and_status_filter(self):
        self.staff_client.post(
            "/api/enquiries/", {"name": "Gita Karki", "phone": "9800000021"}, format="json"
        )
        self.staff_client.post(
            "/api/enquiries/", {"name": "Hari Shrestha", "phone": "9800000022"}, format="json"
        )

        by_name = self.staff_client.get("/api/enquiries/", {"search": "gita"})
        by_status = self.staff_client.get("/api/enquiries/", {"status": "new"})

        self.assertEqual(by_name.data["count"], 1)
        self.assertEqual(by_name.data["results"][0]["name"], "Gita Karki")
        self.assertEqual(by_status.data["count"], 2)

    def test_due_follow_ups_filter(self):
        Enquiry.all_objects.create(
            tenant=self.tenant,
            name="Due Person",
            phone="9800000031",
            follow_up_date=timezone.localdate(),
            created_by=self.admin,
        )
        Enquiry.all_objects.create(
            tenant=self.tenant,
            name="Later Person",
            phone="9800000032",
            follow_up_date=timezone.localdate() + timezone.timedelta(days=3),
            created_by=self.admin,
        )

        response = self.staff_client.get("/api/enquiries/", {"due": "1"})

        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["name"], "Due Person")

    def test_enquiry_needs_name_and_phone(self):
        response = self.staff_client.post(
            "/api/enquiries/", {"name": "A", "phone": "12"}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data["errors"])
        self.assertIn("phone", response.data["errors"])
