from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from members.models import Member

PASSWORD = "Str0ng-Pass-9931"
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class MemberProfileFieldsTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.staff = User.objects.create_user(
            username="staff-a",
            email="staff-a@example.com",
            password=PASSWORD,
            role=User.Role.STAFF,
            tenant=self.tenant,
        )
        self.client = APIClient()
        response = self.client.post(
            "/api/accounts/auth/login/",
            {"username": "staff-a", "password": PASSWORD},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")

    def register(self, **overrides):
        payload = {"full_name": "Sita Sharma", "phone": "9800000001"}
        payload.update(overrides)
        has_file = any(hasattr(value, "read") for value in payload.values())
        return self.client.post(
            "/api/members/", payload, format="multipart" if has_file else "json"
        )

    def test_health_notes_and_waiver_are_saved(self):
        response = self.register(health_notes="Knee injury", waiver_signed=True)

        self.assertEqual(response.status_code, 201)
        member = Member.all_objects.get(pk=response.data["id"])
        self.assertEqual(member.health_notes, "Knee injury")
        self.assertTrue(member.waiver_signed)
        self.assertIsNotNone(member.waiver_signed_at)
        self.assertEqual(response.data["health_notes"], "Knee injury")

    def test_photo_upload_and_download(self):
        photo = SimpleUploadedFile("face.png", PNG_BYTES, content_type="image/png")
        response = self.register(photo=photo, photo_consent=True)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["photo_url"], f"/api/members/{response.data['id']}/photo/")
        self.assertTrue(response.data["photo_consent"])

        download = self.client.get(response.data["photo_url"])
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["X-Content-Type-Options"], "nosniff")
        self.assertEqual(download["Content-Type"], "image/png")
        body = b"".join(download.streaming_content)
        self.assertEqual(body, PNG_BYTES)

    def test_fake_image_is_rejected(self):
        photo = SimpleUploadedFile("face.png", b"not an image", content_type="image/png")

        response = self.register(photo=photo)

        self.assertEqual(response.status_code, 400)
        self.assertIn("photo", response.data["errors"])

    def test_photo_over_two_mb_is_rejected(self):
        big = PNG_BYTES + b"0" * (2 * 1024 * 1024)
        photo = SimpleUploadedFile("big.png", big, content_type="image/png")

        response = self.register(photo=photo)

        self.assertEqual(response.status_code, 400)
        self.assertIn("photo", response.data["errors"])

    def test_clearing_waiver_clears_the_date(self):
        created = self.register(waiver_signed=True)
        member_id = created.data["id"]

        response = self.client.patch(
            f"/api/members/{member_id}/", {"waiver_signed": False}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        member = Member.all_objects.get(pk=member_id)
        self.assertFalse(member.waiver_signed)
        self.assertIsNone(member.waiver_signed_at)

    def test_photo_needs_login(self):
        created = self.register()
        member = Member.all_objects.get(pk=created.data["id"])
        member.photo.save("face.png", SimpleUploadedFile("face.png", PNG_BYTES))
        member.save()

        anonymous = APIClient()
        response = anonymous.get(f"/api/members/{member.id}/photo/")

        self.assertEqual(response.status_code, 401)

    def test_member_detail_has_no_photo_url_without_photo(self):
        response = self.register()

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["photo_url"])
        today = timezone.localdate()
        self.assertEqual(Member.all_objects.get(pk=response.data["id"]).join_date, today)
