from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from core.models import Tenant
from memberships.tests.test_memberships import MembershipTestMixin
from payments.models import Invoice
from plans.models import Offer, Plan


class OfferApiTests(MembershipTestMixin, TestCase):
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
        self.today = timezone.localdate()

    def create_offer(self, **overrides):
        payload = {
            "plan": self.plan.id,
            "occasion_name": "Dashain",
            "start_date": (self.today - timedelta(days=1)).isoformat(),
            "end_date": (self.today + timedelta(days=5)).isoformat(),
            "discount_type": "percent",
            "value": "20",
            "free_admission": True,
            "bonus_days": 3,
        }
        payload.update(overrides)
        return self.client.post("/api/offers/", payload, format="json")

    def invoice(self):
        return Invoice.all_objects.filter(tenant=self.tenant).latest("id")

    def test_admin_creates_offer_and_staff_reads_it(self):
        created = self.create_offer()

        self.assertEqual(created.status_code, 201)
        self.assertTrue(created.data["is_current"])
        self.assertEqual(created.data["regular_price"], "2000.00")
        self.assertEqual(created.data["offer_price"], "1200.00")
        listed = self.staff_client.get("/api/offers/", {"current": 1})
        self.assertEqual(listed.data["count"], 1)

    def test_staff_cannot_create_offer(self):
        response = self.staff_client.post(
            "/api/offers/",
            {
                "plan": self.plan.id,
                "occasion_name": "Dashain",
                "start_date": self.today.isoformat(),
                "end_date": self.today.isoformat(),
                "discount_type": "percent",
                "value": "10",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_membership_uses_offer_price_and_bonus_days(self):
        self.create_offer()

        response = self.assign(client=self.staff_client)

        self.assertEqual(response.status_code, 201)
        invoice = self.invoice()
        self.assertEqual(invoice.plan_price, Decimal("1200.00"))
        self.assertEqual(invoice.admission_fee, Decimal("0.00"))
        self.assertEqual(invoice.total, Decimal("1200.00"))
        self.assertEqual(invoice.regular_price, Decimal("2000.00"))
        self.assertEqual(invoice.final_price, Decimal("1200.00"))
        self.assertEqual(invoice.offer_name, "Dashain")
        self.assertEqual(
            response.data["expiry_date"],
            (self.today + timedelta(days=29 + 3)).isoformat(),
        )

    def test_regular_price_returns_after_offer_ends(self):
        self.create_offer(
            start_date=(self.today - timedelta(days=10)).isoformat(),
            end_date=(self.today - timedelta(days=1)).isoformat(),
        )

        response = self.assign(client=self.staff_client)

        self.assertEqual(response.status_code, 201)
        invoice = self.invoice()
        self.assertEqual(invoice.total, Decimal("2000.00"))
        self.assertEqual(invoice.offer_name, "")
        self.assertIsNone(invoice.offer_id)

    def test_fixed_price_and_amount_off(self):
        self.create_offer(
            discount_type="fixed_price", value="1500", free_admission=False, bonus_days=0
        )
        self.assign(client=self.staff_client)
        self.assertEqual(self.invoice().total, Decimal("2000.00"))

        second_member = self.make_member(name="Second", phone="9800000009")
        self.create_offer(
            plan=self.plan.id,
            occasion_name="New Year",
            start_date=(self.today + timedelta(days=10)).isoformat(),
            end_date=(self.today + timedelta(days=12)).isoformat(),
            discount_type="amount",
            value="300",
            free_admission=False,
            bonus_days=0,
        )
        self.assertEqual(
            Offer.all_objects.filter(tenant=self.tenant, occasion_name="New Year").count(), 1
        )
        self.assertTrue(second_member)

    def test_overlapping_offer_on_same_plan_is_blocked(self):
        self.assertEqual(self.create_offer().status_code, 201)

        response = self.create_offer(occasion_name="Tihar")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "offer_overlap")

    def test_extra_discount_on_offer_is_blocked(self):
        self.create_offer()

        response = self.assign(
            client=self.client,
            discount_percent="10",
            discount_reason="Extra",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "offer_no_discount")

    def test_invoice_snapshot_keeps_price_after_offer_edit(self):
        created = self.create_offer()
        self.assign(client=self.staff_client)
        offer = Offer.all_objects.get(pk=created.data["id"])

        edited = self.client.patch(
            f"/api/offers/{offer.id}/", {"value": "50"}, format="json"
        )

        self.assertEqual(edited.status_code, 200)
        invoice = self.invoice()
        self.assertEqual(invoice.total, Decimal("1200.00"))
        self.assertEqual(invoice.offer_name, "Dashain")
        self.assertEqual(invoice.regular_price, Decimal("2000.00"))

    def test_deactivate_offer(self):
        created = self.create_offer()

        response = self.client.post(f"/api/offers/{created.data['id']}/deactivate/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])
        self.assertFalse(response.data["is_current"])

    def test_offer_dates_and_percent_limits(self):
        bad_dates = self.create_offer(
            start_date=self.today.isoformat(),
            end_date=(self.today - timedelta(days=1)).isoformat(),
        )
        bad_percent = self.create_offer(
            plan=Plan.all_objects.filter(pk=self.plan.pk).get().id, value="120"
        )

        self.assertEqual(bad_dates.status_code, 400)
        self.assertEqual(bad_percent.status_code, 400)
