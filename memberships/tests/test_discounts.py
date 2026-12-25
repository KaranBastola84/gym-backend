from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from audit.models import AuditLog
from core.models import Tenant
from memberships.tests.test_memberships import MembershipTestMixin
from payments.models import Invoice
from plans.models import Plan


class DiscountApiTests(MembershipTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.member = self.make_member()
        self.plan = self.make_plan()

    def set_limit(self, percent):
        response = self.client.patch(
            "/api/settings/", {"discount_max_percent": str(percent)}, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def invoice(self):
        return Invoice.all_objects.filter(tenant=self.tenant, member=self.member).latest("id")

    def test_admin_gives_percent_discount(self):
        response = self.assign(
            client=self.client,
            discount_percent="10",
            discount_reason="Festival offer",
        )

        self.assertEqual(response.status_code, 201)
        invoice = self.invoice()
        self.assertEqual(invoice.total, Decimal("1800.00"))
        self.assertEqual(invoice.discount_amount, Decimal("200.00"))
        self.assertEqual(invoice.discount_percent, Decimal("10.00"))
        self.assertEqual(invoice.discount_approved_by, self.admin)
        self.assertTrue(
            AuditLog.objects.filter(tenant=self.tenant, action=AuditLog.Action.DISCOUNT).exists()
        )

    def test_staff_discount_within_limit(self):
        self.set_limit(20)

        response = self.assign(
            client=self.staff_client,
            discount_percent="10",
            discount_reason="Regular",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.invoice().total, Decimal("1800.00"))

    def test_staff_discount_over_limit_is_blocked(self):
        self.set_limit(5)

        response = self.assign(
            client=self.staff_client,
            discount_amount="300",
            discount_reason="Too much",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "discount_limit")
        self.assertFalse(Invoice.all_objects.filter(tenant=self.tenant).exists())

    def test_admin_discount_has_no_limit(self):
        self.set_limit(0)

        response = self.assign(
            client=self.client,
            discount_percent="100",
            discount_reason="Full waiver",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.invoice().total, Decimal("0.00"))

    def test_discount_needs_a_reason(self):
        response = self.assign(client=self.client, discount_percent="10")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "discount_reason_required")

    def test_percent_and_amount_together_are_rejected(self):
        response = self.assign(
            client=self.client,
            discount_percent="10",
            discount_amount="100",
            discount_reason="Both",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("discount_amount", response.data["errors"])

    def test_discount_above_payable_is_rejected(self):
        response = self.assign(
            client=self.client,
            discount_amount="5000",
            discount_reason="Too large",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "discount_too_large")

    def test_renewal_can_have_discount(self):
        first = self.assign(client=self.client)
        membership_id = first.data["id"]
        other_plan = Plan.all_objects.create(
            tenant=self.tenant,
            name="Quarterly",
            duration_days=90,
            price=Decimal("4000.00"),
            created_by=self.admin,
        )

        response = self.client.post(
            f"/api/memberships/{membership_id}/renew/",
            {"plan": other_plan.id, "discount_percent": "25", "discount_reason": "Loyal"},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        invoice = Invoice.all_objects.filter(
            tenant=self.tenant, invoice_type=Invoice.Type.RENEWAL
        ).latest("id")
        self.assertEqual(invoice.discount_amount, Decimal("1000.00"))
        self.assertEqual(invoice.total, Decimal("3000.00"))
