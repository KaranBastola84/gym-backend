from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from enquiries.models import Enquiry
from landing.models import LandingPage, LandingPhoto, LandingReview
from plans.models import Plan
from trainers.models import Trainer

PASSWORD = "Str0ng-Pass-9931"
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class LandingTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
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
        self.public = APIClient()
        self.page = LandingPage.objects.create(
            tenant=self.tenant,
            headline="Train strong",
            is_published=True,
            show_stats=True,
            contact_phone="9800000000",
        )
        Plan.all_objects.create(
            tenant=self.tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1500.00"),
            admission_fee=Decimal("500.00"),
            included_services="Locker",
            created_by=self.admin,
        )
        Trainer.all_objects.create(
            tenant=self.tenant,
            full_name="Ram Bahadur",
            specialty="Strength",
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

    def test_public_page_shows_only_published_content(self):
        LandingReview.all_objects.create(
            tenant=self.tenant,
            reviewer_name="Published",
            rating=5,
            review_text="Great gym",
            consent_given=True,
            is_published=True,
        )
        LandingReview.all_objects.create(
            tenant=self.tenant,
            reviewer_name="Hidden",
            rating=4,
            review_text="Not yet",
            consent_given=True,
            is_published=False,
        )

        response = self.public.get("/api/public/landing/gym-a/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gym"]["headline"], "Train strong")
        self.assertEqual(len(response.data["plans"]), 1)
        self.assertEqual(response.data["plans"][0]["name"], "Monthly")
        self.assertEqual(response.data["trainers"][0]["full_name"], "Ram Bahadur")
        self.assertEqual([r["reviewer_name"] for r in response.data["reviews"]], ["Published"])
        self.assertEqual(response.data["stats"]["active_plans"], 1)
        self.assertNotIn("Ram", str(response.data["stats"]))

    def test_unpublished_page_is_not_found(self):
        LandingPage.objects.filter(pk=self.page.pk).update(is_published=False)

        response = self.public.get("/api/public/landing/gym-a/")

        self.assertEqual(response.status_code, 404)

    def test_other_gym_slug_does_not_show_this_content(self):
        response = self.public.get("/api/public/landing/gym-b/")

        self.assertEqual(response.status_code, 404)

    def test_admin_updates_page_and_staff_cannot(self):
        updated = self.admin_client.patch(
            "/api/landing/", {"headline": "New headline", "about": "About us"}, format="json"
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.data["headline"], "New headline")

        denied = self.staff_client.patch(
            "/api/landing/", {"headline": "Hack"}, format="json"
        )
        self.assertEqual(denied.status_code, 403)

    def test_sections_reorder_and_hide(self):
        first = self.admin_client.post(
            "/api/landing/sections/",
            {"title": "Second", "body": "B", "sort_order": 2},
            format="json",
        )
        second = self.admin_client.post(
            "/api/landing/sections/",
            {"title": "First", "body": "A", "sort_order": 1},
            format="json",
        )
        self.assertEqual(first.status_code, 201)
        self.admin_client.patch(
            f"/api/landing/sections/{first.data['id']}/", {"is_visible": False}, format="json"
        )

        public = self.public.get("/api/public/landing/gym-a/")

        self.assertEqual([s["title"] for s in public.data["sections"]], ["First"])
        self.assertTrue(second.data["id"])

    def test_photo_upload_and_public_download(self):
        photo = SimpleUploadedFile("gym.png", PNG_BYTES, content_type="image/png")
        created = self.admin_client.post(
            "/api/landing/photos/", {"image": photo, "caption": "Floor"}, format="multipart"
        )

        self.assertEqual(created.status_code, 201)
        url = created.data["image_url"]
        saved = LandingPhoto.all_objects.get(pk=created.data["id"])
        self.assertEqual(saved.tenant_id, self.tenant.id)
        self.assertTrue(saved.is_visible)
        self.assertTrue(bool(saved.image))
        download = self.public.get(url)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Content-Type"], "image/png")
        self.admin_client.patch(
            f"/api/landing/photos/{created.data['id']}/", {"is_visible": False}, format="json"
        )
        hidden = self.public.get(url)
        self.assertEqual(hidden.status_code, 404)

    def test_fake_photo_is_rejected(self):
        photo = SimpleUploadedFile("gym.png", b"not-an-image", content_type="image/png")

        response = self.admin_client.post(
            "/api/landing/photos/", {"image": photo}, format="multipart"
        )

        self.assertEqual(response.status_code, 400)

    def test_review_needs_consent_to_publish(self):
        response = self.admin_client.post(
            "/api/landing/reviews/",
            {
                "reviewer_name": "Gita",
                "rating": 5,
                "review_text": "Nice place",
                "consent_given": False,
                "is_published": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("is_published", response.data["errors"])

    def test_public_enquiry_is_saved_and_lists_for_staff(self):
        response = self.public.post(
            "/api/public/landing/gym-a/enquiries/",
            {"name": "New Person", "phone": "9800000044", "message": "Want to join"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        enquiry = Enquiry.all_objects.get(tenant=self.tenant)
        self.assertEqual(enquiry.source, "Landing page")
        self.assertIsNone(enquiry.created_by)
        listed = self.staff_client.get("/api/enquiries/")
        self.assertEqual(listed.data["count"], 1)

    def test_public_enquiry_honeypot_blocks_spam(self):
        response = self.public.post(
            "/api/public/landing/gym-a/enquiries/",
            {"name": "Bot", "phone": "9800000044", "website": "spam.com"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "spam_detected")
        self.assertFalse(Enquiry.all_objects.exists())

    def test_public_enquiry_needs_valid_name_and_phone(self):
        response = self.public.post(
            "/api/public/landing/gym-a/enquiries/",
            {"name": "A", "phone": "12"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data["errors"])

    def test_photo_model_visibility_flag(self):
        photo = LandingPhoto.all_objects.create(
            tenant=self.tenant,
            image=SimpleUploadedFile("gym.png", PNG_BYTES),
            caption="Hidden",
            is_visible=False,
        )

        response = self.public.get("/api/public/landing/gym-a/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["photos"], [])
        self.assertEqual(timezone.localdate().year > 2000, True)
        self.assertTrue(photo.pk)
