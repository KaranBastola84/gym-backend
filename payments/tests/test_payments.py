from datetime import timedelta
from decimal import Decimal

from django.core.management.color import no_style
from django.db import connection
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from audit.models import AuditLog
from core.models import Tenant
from members.models import Member
from payments.models import Invoice, Payment, Refund
from payments.services import create_membership_invoice
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class PaymentTestMixin:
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

    def make_member(self, name="Sita Sharma", phone="9800000001"):
        return Member.all_objects.create(
            tenant=self.tenant,
            member_code=f"M-{Member.all_objects.count() + 1:06d}",
            full_name=name,
            phone=phone,
            created_by=self.admin,
        )

    def make_plan(self, name="Monthly", price="1500.00", admission_fee="500.00"):
        return Plan.all_objects.create(
            tenant=self.tenant,
            name=name,
            duration_days=30,
            price=Decimal(price),
            admission_fee=Decimal(admission_fee),
            created_by=self.admin,
        )

    def make_invoice(self, member=None, plan=None, membership=None, **kwargs):
        member = member or self.member
        plan = plan or self.plan
        invoice_type = kwargs.pop("invoice_type", Invoice.Type.NEW)
        credit = kwargs.pop("credit_amount", Decimal("0.00"))
        invoice = create_membership_invoice(
            member=member,
            membership=membership,
            plan=plan,
            invoice_type=invoice_type,
            user=self.admin,
            credit_amount=credit,
        )
        return invoice


class InvoiceApiTests(PaymentTestMixin, TestCase):
    def setUp(self):
        if connection.vendor == "postgresql":
            for sql in connection.ops.sequence_reset_sql(no_style(), [Invoice]):
                with connection.cursor() as cursor:
                    cursor.execute(sql)
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.member = self.make_member()
        self.plan = self.make_plan()

    def test_invoice_snapshots_plan_price_and_admission_fee(self):
        invoice = self.make_invoice()

        self.assertEqual(invoice.number, "INV-000001")
        self.assertEqual(invoice.plan_price, Decimal("1500.00"))
        self.assertEqual(invoice.admission_fee, Decimal("500.00"))
        self.assertEqual(invoice.total, Decimal("2000.00"))
        self.assertEqual(invoice.balance, Decimal("2000.00"))

        self.plan.price = Decimal("9999.00")
        self.plan.save()
        invoice.refresh_from_db()
        self.assertEqual(invoice.total, Decimal("2000.00"))

    def test_renewal_invoice_has_no_admission_fee_and_upgrade_applies_credit(self):
        plan = self.make_plan(name="Renewal Plan", price="1000.00", admission_fee="300.00")
        renewal = self.make_invoice(plan=plan, invoice_type=Invoice.Type.RENEWAL)
        upgrade = self.make_invoice(
            plan=plan,
            invoice_type=Invoice.Type.UPGRADE,
            credit_amount=Decimal("400.00"),
        )

        self.assertEqual(renewal.total, Decimal("1000.00"))
        self.assertEqual(upgrade.credit_amount, Decimal("400.00"))
        self.assertEqual(upgrade.total, Decimal("600.00"))

    def test_list_and_filter_invoices(self):
        self.make_invoice()
        other_member = self.make_member(name="Ram Thapa", phone="9800000002")
        second = self.make_invoice(member=other_member)
        second.amount_paid = second.total
        second.save()

        all_invoices = self.staff_client.get("/api/invoices/")
        unpaid = self.staff_client.get("/api/invoices/", {"status": "unpaid"})
        paid = self.staff_client.get("/api/invoices/", {"status": "paid"})
        by_member = self.staff_client.get("/api/invoices/", {"member": self.member.id})
        search = self.staff_client.get("/api/invoices/", {"search": "ram"})

        self.assertEqual(all_invoices.data["count"], 2)
        self.assertEqual(unpaid.data["count"], 1)
        self.assertEqual(paid.data["count"], 1)
        self.assertEqual(by_member.data["count"], 1)
        self.assertEqual(search.data["count"], 1)
        self.assertEqual(search.data["results"][0]["member_name"], "Ram Thapa")
        self.assertEqual(
            set(all_invoices.data["results"][0]),
            {
                "id",
                "number",
                "invoice_type",
                "member",
                "member_name",
                "plan_name",
                "discount_amount",
                "total",
                "amount_paid",
                "waived_amount",
                "balance",
                "created_at",
            },
        )

    def test_receipt_has_gym_invoice_payments_and_balance(self):
        invoice = self.make_invoice()
        self.staff_client.post(
            "/api/payments/",
            {
                "invoice": invoice.id,
                "amount": "500.00",
                "method": "cash",
            },
            format="json",
        )

        response = self.staff_client.get(f"/api/invoices/{invoice.id}/receipt/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["gym"]["gym_name"], "Gym A")
        self.assertEqual(response.data["invoice"]["number"], invoice.number)
        self.assertEqual(len(response.data["payments"]), 1)
        self.assertEqual(Decimal(response.data["balance"]), Decimal("1500.00"))

    def test_other_gym_invoice_is_not_found(self):
        other_member = Member.all_objects.create(
            tenant=self.other_tenant,
            member_code="M-000001",
            full_name="Other",
            phone="9866666666",
            created_by=self.other_admin,
        )
        other_plan = Plan.all_objects.create(
            tenant=self.other_tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1000.00"),
            created_by=self.other_admin,
        )
        invoice = create_membership_invoice(
            member=other_member,
            membership=None,
            plan=other_plan,
            invoice_type=Invoice.Type.NEW,
            user=self.other_admin,
        )

        detail = self.client.get(f"/api/invoices/{invoice.id}/")
        with_other = self.client.get("/api/invoices/", {"member": other_member.id})

        self.assertEqual(detail.status_code, 404)
        self.assertEqual(with_other.data["count"], 0)


class PaymentApiTests(PaymentTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.member = self.make_member()
        self.plan = self.make_plan()
        self.invoice = self.make_invoice()

    def pay(self, amount="500.00", client=None, **overrides):
        payload = {
            "invoice": self.invoice.id,
            "amount": amount,
            "method": "cash",
        }
        payload.update(overrides)
        return (client or self.staff_client).post("/api/payments/", payload, format="json")

    def test_staff_records_partial_and_full_payments(self):
        partial = self.pay("500.00")
        full = self.pay("1500.00", method="esewa")

        self.assertEqual(partial.status_code, 201)
        self.assertEqual(full.status_code, 201)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("2000.00"))
        self.assertEqual(self.invoice.balance, Decimal("0.00"))
        self.assertEqual(Payment.all_objects.count(), 2)
        self.assertEqual(AuditLog.objects.filter(action=AuditLog.Action.PAYMENT).count(), 2)
        self.assertEqual(partial.data["received_by"], self.staff.id)

    def test_payment_cannot_exceed_balance_or_pay_paid_invoice(self):
        over = self.pay("2500.00")
        self.pay("2000.00")
        again = self.pay("10.00")

        self.assertEqual(over.status_code, 400)
        self.assertEqual(over.data["code"], "overpayment")
        self.assertEqual(again.status_code, 400)
        self.assertEqual(again.data["code"], "invoice_paid")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.balance, Decimal("0.00"))

    def test_payment_validation(self):
        zero = self.pay("0.00")
        bad_method = self.pay("100.00", method="bitcoin")
        future = self.pay("100.00", paid_at=(timezone.localdate() + timedelta(days=1)).isoformat())

        self.assertEqual(zero.status_code, 400)
        self.assertIn("amount", zero.data["errors"])
        self.assertEqual(bad_method.status_code, 400)
        self.assertIn("method", bad_method.data["errors"])
        self.assertEqual(future.status_code, 400)
        self.assertIn("paid_at", future.data["errors"])

    def test_staff_cannot_void_or_refund_payment(self):
        payment = self.pay("500.00").data

        void = self.staff_client.post(
            f"/api/payments/{payment['id']}/void/", {"reason": "Mistake"}, format="json"
        )
        refund = self.staff_client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "100.00", "reason": "Goodwill"},
            format="json",
        )

        self.assertEqual(void.status_code, 403)
        self.assertEqual(refund.status_code, 403)

    def test_admin_voids_payment_and_balance_returns(self):
        payment = self.pay("500.00").data

        response = self.client.post(
            f"/api/payments/{payment['id']}/void/",
            {"reason": "Entered twice"},
            format="json",
        )
        self.invoice.refresh_from_db()
        listed = self.staff_client.get("/api/payments/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["voided"])
        self.assertEqual(response.data["void_reason"], "Entered twice")
        self.assertEqual(self.invoice.amount_paid, Decimal("0.00"))
        self.assertEqual(self.invoice.balance, Decimal("2000.00"))
        self.assertEqual(listed.data["count"], 1)
        self.assertTrue(listed.data["results"][0]["voided"])
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.VOID).exists())

    def test_void_needs_a_reason_and_cannot_repeat(self):
        payment = self.pay("500.00").data

        no_reason = self.client.post(
            f"/api/payments/{payment['id']}/void/", {"reason": "  "}, format="json"
        )
        self.client.post(
            f"/api/payments/{payment['id']}/void/", {"reason": "Mistake"}, format="json"
        )
        twice = self.client.post(
            f"/api/payments/{payment['id']}/void/", {"reason": "Again"}, format="json"
        )

        self.assertEqual(no_reason.status_code, 400)
        self.assertEqual(twice.status_code, 400)
        self.assertEqual(twice.data["code"], "payment_voided")

    def test_voided_payment_cannot_be_refunded(self):
        payment = self.pay("500.00").data
        self.client.post(
            f"/api/payments/{payment['id']}/void/", {"reason": "Mistake"}, format="json"
        )

        response = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "500.00", "reason": "Goodwill"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "payment_voided")

    def test_partial_refund_keeps_due_unchanged(self):
        payment = self.pay("800.00").data

        response = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "300.00", "reason": "Price adjustment"},
            format="json",
        )
        self.invoice.refresh_from_db()
        detail = self.staff_client.get(f"/api/payments/{payment['id']}/")

        self.assertEqual(response.status_code, 201)
        self.assertEqual(Decimal(response.data["amount"]), Decimal("300.00"))
        self.assertEqual(self.invoice.amount_paid, Decimal("800.00"))
        self.assertEqual(self.invoice.balance, Decimal("1200.00"))
        self.assertEqual(len(detail.data["refunds"]), 1)
        self.assertFalse(Payment.all_objects.get(pk=payment["id"]).is_voided)

    def test_refund_cannot_exceed_payment(self):
        payment = self.pay("500.00").data

        response = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "600.00", "reason": "Too much"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "refund_exceeds_payment")

    def test_refunds_cannot_exceed_paid_minus_earlier_refunds(self):
        payment = self.pay("500.00").data

        first = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "300.00", "reason": "First"},
            format="json",
        )
        over = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "300.00", "reason": "Too much"},
            format="json",
        )
        rest = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "200.00", "reason": "Rest"},
            format="json",
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(over.status_code, 400)
        self.assertEqual(over.data["code"], "refund_exceeds_payment")
        self.assertEqual(rest.status_code, 201)
        self.assertEqual(
            sum(
                Refund.all_objects.filter(payment_id=payment["id"]).values_list(
                    "amount", flat=True
                ),
                Decimal("0.00"),
            ),
            Decimal("500.00"),
        )

    def test_full_refund_waives_remaining_due(self):
        payment = self.pay("800.00").data

        response = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "800.00", "reason": "Left the gym"},
            format="json",
        )
        self.invoice.refresh_from_db()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.invoice.balance, Decimal("0.00"))
        self.assertEqual(self.invoice.waived_amount, Decimal("1200.00"))
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.REFUND).exists())

    def test_payments_filter_by_member_method_and_date(self):
        self.pay("100.00", paid_at="2026-12-01")
        self.pay("200.00", method="card", paid_at="2026-12-05")

        by_method = self.client.get("/api/payments/", {"method": "card"})
        by_date = self.client.get(
            "/api/payments/", {"date_from": "2026-12-02", "date_to": "2026-12-31"}
        )
        by_member = self.client.get("/api/payments/", {"member": self.member.id})

        self.assertEqual(by_method.data["count"], 1)
        self.assertEqual(by_date.data["count"], 1)
        self.assertEqual(Decimal(by_date.data["results"][0]["amount"]), Decimal("200.00"))
        self.assertEqual(by_member.data["count"], 2)

    def test_staff_sees_only_own_payments_in_list_and_retrieve(self):
        own = self.pay("100.00").data
        second_staff = self.make_user("staff-b", self.tenant)
        other_client = self.client_for(second_staff)
        other = self.pay("200.00", client=other_client).data

        staff_list = self.staff_client.get("/api/payments/")
        admin_list = self.client.get("/api/payments/")
        hidden_detail = self.staff_client.get(f"/api/payments/{other['id']}/")
        own_detail = self.staff_client.get(f"/api/payments/{own['id']}/")

        self.assertEqual(staff_list.data["count"], 1)
        self.assertEqual(staff_list.data["results"][0]["id"], own["id"])
        self.assertEqual(admin_list.data["count"], 2)
        self.assertEqual(hidden_detail.status_code, 404)
        self.assertEqual(own_detail.status_code, 200)

    def test_void_after_refund_is_rejected(self):
        payment = self.pay("500.00").data
        self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "100.00", "reason": "Goodwill"},
            format="json",
        )

        response = self.client.post(
            f"/api/payments/{payment['id']}/void/",
            {"reason": "Mistake"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "payment_has_refunds")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.amount_paid, Decimal("500.00"))

    def test_invalid_filter_values_return_validation_error(self):
        bad_date = self.client.get("/api/payments/", {"date_from": "not-a-date"})
        bad_range = self.client.get(
            "/api/payments/", {"date_from": "2026-12-10", "date_to": "2026-12-01"}
        )
        bad_member = self.client.get("/api/payments/", {"member": "abc"})
        bad_attendance = self.client.get("/api/attendance/", {"date": "2026-13-40"})
        bad_expenses = self.client.get("/api/expenses/", {"date_to": "oops"})

        self.assertEqual(bad_date.status_code, 400)
        self.assertIn("date_from", bad_date.data["errors"])
        self.assertEqual(bad_range.status_code, 400)
        self.assertEqual(bad_member.status_code, 400)
        self.assertIn("member", bad_member.data["errors"])
        self.assertEqual(bad_attendance.status_code, 400)
        self.assertEqual(bad_expenses.status_code, 400)

    def test_payment_methods_are_not_editable_or_deletable(self):
        payment = self.pay("100.00").data

        patch = self.client.patch(
            f"/api/payments/{payment['id']}/", {"amount": "1.00"}, format="json"
        )
        delete = self.client.delete(f"/api/payments/{payment['id']}/")

        self.assertEqual(patch.status_code, 405)
        self.assertEqual(delete.status_code, 405)
        self.assertEqual(Payment.all_objects.count(), 1)


class PaymentMethodApiTests(PaymentTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)

    def test_admin_adds_edits_and_deactivates_payment_method(self):
        created = self.client.post("/api/payment-methods/", {"name": "FonePay"}, format="json")
        method_id = created.data["id"]
        edited = self.client.patch(
            f"/api/payment-methods/{method_id}/", {"name": "Fonepay"}, format="json"
        )
        deactivated = self.client.post(
            f"/api/payment-methods/{method_id}/deactivate/", format="json"
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["name"], "FonePay")
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited.data["name"], "Fonepay")
        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(deactivated.data["is_active"])
        self.assertTrue(
            AuditLog.objects.filter(entity_type=AuditLog.Entity.PAYMENT_METHOD).exists()
        )

    def test_staff_cannot_change_payment_methods(self):
        created = self.client.post("/api/payment-methods/", {"name": "FonePay"}, format="json")
        method_id = created.data["id"]

        create = self.staff_client.post("/api/payment-methods/", {"name": "Card"}, format="json")
        edit = self.staff_client.patch(
            f"/api/payment-methods/{method_id}/", {"name": "Card"}, format="json"
        )
        deactivate = self.staff_client.post(
            f"/api/payment-methods/{method_id}/deactivate/", format="json"
        )
        listing = self.staff_client.get("/api/payment-methods/")

        self.assertEqual(create.status_code, 403)
        self.assertEqual(edit.status_code, 403)
        self.assertEqual(deactivate.status_code, 403)
        self.assertEqual(listing.status_code, 200)

    def test_duplicate_payment_method_name_is_rejected(self):
        self.client.post("/api/payment-methods/", {"name": "FonePay"}, format="json")
        second = self.client.post("/api/payment-methods/", {"name": "fonepay"}, format="json")

        self.assertEqual(second.status_code, 400)

    def test_other_gym_payment_methods_are_not_visible(self):
        self.client.post("/api/payment-methods/", {"name": "FonePay"}, format="json")
        other_client = self.client_for(self.other_admin)

        listing = other_client.get("/api/payment-methods/")
        detail = self.client.get("/api/payment-methods/999999/")

        self.assertEqual(listing.data["count"], 0)
        self.assertEqual(detail.status_code, 404)
