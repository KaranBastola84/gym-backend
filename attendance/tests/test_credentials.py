from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from attendance.models import Attendance, MemberCredential
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class CredentialTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.admin = User.objects.create_user(
            username="admin-a",
            email="admin-a@example.com",
            password=PASSWORD,
            role=User.Role.ADMIN,
            tenant=self.tenant,
        )
        self.client = self.client_for(self.admin)
        self.today = timezone.localdate()
        self.member = Member.all_objects.create(
            tenant=self.tenant,
            member_code="M-000001",
            full_name="Sita Sharma",
            phone="9800000001",
            created_by=self.admin,
        )
        plan = Plan.all_objects.create(
            tenant=self.tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1500.00"),
            created_by=self.admin,
        )
        self.membership = Membership.all_objects.create(
            tenant=self.tenant,
            member=self.member,
            plan=plan,
            start_date=self.today - timedelta(days=2),
            expiry_date=self.today + timedelta(days=27),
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

    def enrol(self, kind="fingerprint", code="FP-TEMPLATE-001", consent=True, **extra):
        payload = {
            "member": self.member.id,
            "kind": kind,
            "code": code,
            "consent_given": consent,
        }
        payload.update(extra)
        return self.client.post("/api/member-credentials/", payload, format="json")

    def test_enrol_stores_template_encrypted(self):
        response = self.enrol(template="RAW-FP-DATA")

        self.assertEqual(response.status_code, 201)
        self.assertNotIn("template", response.data)
        credential = MemberCredential.all_objects.get(pk=response.data["id"])
        self.assertEqual(credential.code_hash.__len__(), 64)
        self.assertNotIn("RAW-FP-DATA", credential.template_encrypted)
        self.assertTrue(credential.consent_given)

    def test_enrol_needs_consent(self):
        response = self.enrol(consent=False)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "consent_required")
        self.assertFalse(MemberCredential.all_objects.exists())

    def test_replacing_same_kind_deactivates_old_credential(self):
        first = self.enrol(code="CARD-OLD")
        second = self.enrol(code="CARD-NEW")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        active = MemberCredential.all_objects.filter(
            tenant=self.tenant, member=self.member, kind="fingerprint", is_active=True
        )
        self.assertEqual(active.count(), 1)
        self.assertEqual(active.get().pk, second.data["id"])

    def test_credential_cannot_be_used_by_two_members(self):
        other = Member.all_objects.create(
            tenant=self.tenant,
            member_code="M-000002",
            full_name="Ram Thapa",
            phone="9800000002",
            created_by=self.admin,
        )
        self.enrol(code="SHARED-CARD")
        response = self.client.post(
            "/api/member-credentials/",
            {
                "member": other.id,
                "kind": "fingerprint",
                "code": "SHARED-CARD",
                "consent_given": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "credential_in_use")

    def test_remove_credential_blocks_device_scan(self):
        created = self.enrol(code="CARD-123")
        removed = self.client.post(f"/api/member-credentials/{created.data['id']}/remove/")

        self.assertEqual(removed.status_code, 200)
        scan = self.client.post(
            "/api/attendance/device-scan/",
            {"kind": "fingerprint", "code": "CARD-123"},
            format="json",
        )
        self.assertEqual(scan.status_code, 404)

    def test_device_scan_checks_in_with_method(self):
        self.enrol(code="CARD-123")

        scan = self.client.post(
            "/api/attendance/device-scan/",
            {"kind": "fingerprint", "code": "CARD-123"},
            format="json",
        )

        self.assertEqual(scan.status_code, 201)
        self.assertEqual(scan.data["attendance"]["method"], "fingerprint")
        attendance = Attendance.all_objects.get(pk=scan.data["attendance"]["id"])
        self.assertEqual(attendance.member_id, self.member.id)
        second = self.client.post(
            "/api/attendance/device-scan/",
            {"kind": "fingerprint", "code": "CARD-123"},
            format="json",
        )
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.data["already_checked_in"])

    def test_unknown_or_other_tenant_credential_is_not_found(self):
        response = self.client.post(
            "/api/attendance/device-scan/",
            {"kind": "card", "code": "NO-SUCH"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["code"], "credential_not_found")
