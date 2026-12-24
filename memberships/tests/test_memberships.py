from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from audit.models import AuditLog
from core.models import Tenant
from members.models import Member
from memberships.models import Membership
from payments.models import Invoice, Payment
from plans.models import Plan

PASSWORD = "Str0ng-Pass-9931"


class MembershipTestMixin:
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

    def make_member(self, tenant=None, name="Sita Sharma", phone="9800000001"):
        tenant = tenant or self.tenant
        created_by = self.admin if tenant == self.tenant else self.other_admin
        return Member.all_objects.create(
            tenant=tenant,
            member_code=f"M-{Member.all_objects.filter(tenant=tenant).count() + 1:06d}",
            full_name=name,
            phone=phone,
            created_by=created_by,
        )

    def make_plan(self, tenant=None, name="Monthly", days=30, price="1500.00", fee="500.00"):
        tenant = tenant or self.tenant
        created_by = self.admin if tenant == self.tenant else self.other_admin
        return Plan.all_objects.create(
            tenant=tenant,
            name=name,
            duration_days=days,
            price=Decimal(price),
            admission_fee=Decimal(fee),
            created_by=created_by,
        )

    def assign(self, member=None, plan=None, client=None, **extra):
        payload = {
            "member": (member or self.member).id,
            "plan": (plan or self.plan).id,
        }
        payload.update(extra)
        return (client or self.staff_client).post("/api/memberships/", payload, format="json")

    def create_membership(
        self, *, start, expiry, status=Membership.Status.ACTIVE, member=None, plan=None
    ):
        member = member or self.member
        plan = plan or self.plan
        creator = self.admin if member.tenant_id == self.tenant.id else self.other_admin
        return Membership.all_objects.create(
            tenant=member.tenant,
            member=member,
            plan=plan,
            start_date=start,
            expiry_date=expiry,
            status=status,
            created_by=creator,
        )


class MembershipApiTests(MembershipTestMixin, TestCase):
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

    def set_settings(self, **data):
        response = self.client.patch("/api/settings/", data, format="json")
        self.assertEqual(response.status_code, 200)

    def test_staff_assigns_plan_and_invoice_is_created(self):
        response = self.assign()

        self.assertEqual(response.status_code, 201)
        today = timezone.localdate()
        self.assertEqual(response.data["start_date"], today.isoformat())
        self.assertEqual(
            response.data["expiry_date"],
            (today + timedelta(days=29)).isoformat(),
        )
        self.assertEqual(response.data["status"], "active")
        self.assertEqual(response.data["invoice"]["total"], "2000.00")
        self.assertEqual(response.data["invoice"]["balance"], "2000.00")
        self.assertTrue(response.data["invoice"]["number"].startswith("INV-"))
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.ASSIGN).exists())

    def test_cannot_assign_a_second_active_membership(self):
        self.assign()

        again = self.assign(plan=self.make_plan(name="Yearly", days=365))

        self.assertEqual(again.status_code, 400)
        self.assertEqual(again.data["code"], "active_membership_exists")
        self.assertEqual(Membership.all_objects.count(), 1)

    def test_archived_member_and_inactive_plan_are_rejected(self):
        archived = self.make_member(name="Old Member", phone="9800000009")
        archived.archived_at = timezone.now()
        archived.save()
        inactive_plan = self.make_plan(name="Old Plan")
        inactive_plan.is_active = False
        inactive_plan.save()

        archived_response = self.assign(member=archived)
        inactive_response = self.assign(plan=inactive_plan)

        self.assertEqual(archived_response.status_code, 400)
        self.assertEqual(archived_response.data["code"], "member_archived")
        self.assertEqual(inactive_response.status_code, 400)
        self.assertEqual(inactive_response.data["code"], "plan_inactive")

    def test_other_gym_member_or_plan_cannot_be_used(self):
        other_member = self.make_member(
            tenant=self.other_tenant, name="Other Member", phone="9866666666"
        )
        other_plan = self.make_plan(tenant=self.other_tenant, name="Other Plan")

        bad_member = self.assign(member=other_member)
        bad_plan = self.assign(plan=other_plan)

        self.assertEqual(bad_member.status_code, 400)
        self.assertIn("member", bad_member.data["errors"])
        self.assertEqual(bad_plan.status_code, 400)
        self.assertIn("plan", bad_plan.data["errors"])

    def test_list_and_detail_show_current_status(self):
        self.set_settings(expiring_days=7)
        today = timezone.localdate()
        expiring = self.create_membership(
            start=today - timedelta(days=25), expiry=today + timedelta(days=3)
        )
        other = self.make_member(name="Other Active", phone="9800000003")
        self.create_membership(
            start=today - timedelta(days=5),
            expiry=today + timedelta(days=24),
            member=other,
        )

        listing = self.staff_client.get("/api/memberships/")
        only_expiring = self.staff_client.get("/api/memberships/", {"status": "expiring"})
        detail = self.staff_client.get(f"/api/memberships/{expiring.id}/")

        self.assertEqual(listing.data["count"], 2)
        self.assertEqual(only_expiring.data["count"], 1)
        self.assertEqual(only_expiring.data["results"][0]["status"], "expiring")
        self.assertEqual(
            set(listing.data["results"][0]),
            {
                "id",
                "member",
                "member_name",
                "member_code",
                "plan",
                "plan_name",
                "start_date",
                "expiry_date",
                "status",
            },
        )
        self.assertEqual(detail.data["status"], "expiring")
        self.assertFalse(detail.data["in_grace"])

    def test_list_filters_by_member_and_search(self):
        today = timezone.localdate()
        self.create_membership(start=today, expiry=today + timedelta(days=29), member=self.member)
        other = self.make_member(name="Ram Thapa", phone="9800000002")
        self.create_membership(start=today, expiry=today + timedelta(days=29), member=other)

        by_member = self.staff_client.get("/api/memberships/", {"member": self.member.id})
        by_name = self.staff_client.get("/api/memberships/", {"search": "ram"})
        by_phone = self.staff_client.get("/api/memberships/", {"search": "9800000002"})

        self.assertEqual(by_member.data["count"], 1)
        self.assertEqual(by_member.data["results"][0]["member"], self.member.id)
        self.assertEqual(by_name.data["count"], 1)
        self.assertEqual(by_name.data["results"][0]["member_name"], "Ram Thapa")
        self.assertEqual(by_phone.data["count"], 1)

    def test_expired_membership_shows_grace_days(self):
        self.set_settings(grace_days=3)
        today = timezone.localdate()
        in_grace = self.create_membership(
            start=today - timedelta(days=32), expiry=today - timedelta(days=2)
        )
        other = self.make_member(name="Other Expired", phone="9800000004")
        outside = self.create_membership(
            start=today - timedelta(days=40),
            expiry=today - timedelta(days=4),
            member=other,
        )

        in_grace_detail = self.staff_client.get(f"/api/memberships/{in_grace.id}/")
        outside_detail = self.staff_client.get(f"/api/memberships/{outside.id}/")
        grace_list = self.staff_client.get("/api/memberships/", {"status": "in_grace"})
        expired_list = self.staff_client.get("/api/memberships/", {"status": "expired"})

        self.assertEqual(in_grace_detail.data["status"], "expired")
        self.assertTrue(in_grace_detail.data["in_grace"])
        self.assertEqual(in_grace_detail.data["grace_days_left"], 1)
        self.assertEqual(outside_detail.data["status"], "expired")
        self.assertFalse(outside_detail.data["in_grace"])
        self.assertEqual(grace_list.data["count"], 1)
        self.assertEqual(expired_list.data["count"], 2)

    def test_expiring_endpoint_uses_setting_and_days_parameter(self):
        today = timezone.localdate()
        self.create_membership(start=today - timedelta(days=25), expiry=today + timedelta(days=2))
        other = self.make_member(name="Other Expiring", phone="9800000005")
        self.create_membership(
            start=today - timedelta(days=10),
            expiry=today + timedelta(days=20),
            member=other,
        )

        default = self.staff_client.get("/api/memberships/expiring/")
        thirty = self.staff_client.get("/api/memberships/expiring/", {"days": 30})
        bad = self.staff_client.get("/api/memberships/expiring/", {"days": "abc"})

        self.assertEqual(default.data["count"], 1)
        self.assertEqual(thirty.data["count"], 2)
        self.assertEqual(bad.status_code, 400)

    def test_other_gym_memberships_are_not_found(self):
        other_member = self.make_member(
            tenant=self.other_tenant, name="Other Member", phone="9866666666"
        )
        other = self.create_membership(
            start=timezone.localdate(),
            expiry=timezone.localdate() + timedelta(days=29),
            member=other_member,
            plan=self.make_plan(tenant=self.other_tenant, name="Other Plan"),
        )

        detail = self.client.get(f"/api/memberships/{other.id}/")
        listing = self.client.get("/api/memberships/", {"member": other_member.id})

        self.assertEqual(detail.status_code, 404)
        self.assertEqual(listing.data["count"], 0)

    def test_renew_early_starts_day_after_old_expiry(self):
        today = timezone.localdate()
        old = self.create_membership(
            start=today - timedelta(days=10), expiry=today + timedelta(days=5)
        )
        renewal_plan = self.make_plan(name="Monthly Plus", days=30, price="1800.00")

        response = self.staff_client.post(
            f"/api/memberships/{old.id}/renew/",
            {"plan": renewal_plan.id},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        expected_start = today + timedelta(days=6)
        self.assertEqual(response.data["start_date"], expected_start.isoformat())
        self.assertEqual(
            response.data["expiry_date"],
            (expected_start + timedelta(days=29)).isoformat(),
        )
        self.assertEqual(response.data["invoice"]["invoice_type"], "renewal")
        self.assertEqual(response.data["invoice"]["total"], "1800.00")
        self.assertEqual(Membership.all_objects.filter(member=self.member).count(), 2)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.RENEW).exists())

    def test_database_rejects_overlapping_active_memberships(self):
        today = timezone.localdate()
        self.create_membership(start=today, expiry=today + timedelta(days=29), member=self.member)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_membership(
                    start=today + timedelta(days=10),
                    expiry=today + timedelta(days=40),
                    member=self.member,
                )

        self.assertFalse(
            Membership.all_objects.filter(
                member=self.member,
                start_date=today + timedelta(days=10),
            ).exists()
        )

    def test_cancelled_overlap_and_other_member_overlap_are_allowed(self):
        today = timezone.localdate()
        self.create_membership(start=today, expiry=today + timedelta(days=29), member=self.member)
        cancelled = self.create_membership(
            start=today - timedelta(days=2),
            expiry=today + timedelta(days=10),
            status=Membership.Status.CANCELLED,
            member=self.member,
        )
        other = self.make_member(name="Other Member", phone="9800000002")
        other_membership = self.create_membership(
            start=today, expiry=today + timedelta(days=29), member=other
        )

        self.assertEqual(cancelled.status, Membership.Status.CANCELLED)
        self.assertEqual(other_membership.member, other)

    def test_renew_rejects_duplicate_renewal(self):
        today = timezone.localdate()
        old = self.create_membership(
            start=today - timedelta(days=5), expiry=today + timedelta(days=10)
        )

        first = self.staff_client.post(
            f"/api/memberships/{old.id}/renew/", {"plan": self.plan.id}, format="json"
        )
        second = self.staff_client.post(
            f"/api/memberships/{old.id}/renew/", {"plan": self.plan.id}, format="json"
        )

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 400)
        self.assertEqual(second.data["code"], "membership_overlap")
        self.assertEqual(Membership.all_objects.count(), 2)

    def test_renew_during_grace_starts_day_after_old_expiry(self):
        self.set_settings(grace_days=5)
        today = timezone.localdate()
        old = self.create_membership(
            start=today - timedelta(days=35), expiry=today - timedelta(days=2)
        )

        response = self.staff_client.post(
            f"/api/memberships/{old.id}/renew/", {"plan": self.plan.id}, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data["start_date"],
            (today - timedelta(days=1)).isoformat(),
        )

    def test_renew_late_starts_today(self):
        self.set_settings(grace_days=3)
        today = timezone.localdate()
        old = self.create_membership(
            start=today - timedelta(days=50), expiry=today - timedelta(days=10)
        )

        response = self.staff_client.post(
            f"/api/memberships/{old.id}/renew/", {"plan": self.plan.id}, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["start_date"], today.isoformat())

    def test_cancelled_membership_cannot_be_renewed_or_upgraded(self):
        today = timezone.localdate()
        cancelled = self.create_membership(
            start=today - timedelta(days=5),
            expiry=today + timedelta(days=25),
            status=Membership.Status.CANCELLED,
        )
        other_plan = self.make_plan(name="Premium", price="3000.00")

        renew = self.staff_client.post(
            f"/api/memberships/{cancelled.id}/renew/", {"plan": other_plan.id}, format="json"
        )
        upgrade = self.staff_client.post(
            f"/api/memberships/{cancelled.id}/upgrade/",
            {"plan": other_plan.id},
            format="json",
        )

        self.assertEqual(renew.status_code, 400)
        self.assertEqual(renew.data["code"], "membership_cancelled")
        self.assertEqual(upgrade.status_code, 400)
        self.assertEqual(upgrade.data["code"], "membership_cancelled")

    def test_upgrade_credits_unused_value_and_keeps_old_due(self):
        assigned = self.assign()
        membership_id = assigned.data["id"]
        invoice_id = assigned.data["invoice"]["id"]
        self.staff_client.post(
            "/api/payments/",
            {"invoice": invoice_id, "amount": "1000.00", "method": "cash"},
            format="json",
        )
        premium = self.make_plan(name="Premium", days=60, price="3000.00", fee="500.00")

        response = self.staff_client.post(
            f"/api/memberships/{membership_id}/upgrade/",
            {"plan": premium.id},
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["invoice"]["invoice_type"], "upgrade")
        self.assertEqual(response.data["plan"], premium.id)
        self.assertEqual(response.data["invoice"]["credit_amount"], "1000.00")
        self.assertEqual(response.data["invoice"]["total"], "2000.00")
        self.assertEqual(response.data["invoice"]["admission_fee"], "0.00")
        old = Membership.all_objects.get(pk=membership_id)
        self.assertEqual(old.status, Membership.Status.CANCELLED)
        self.assertEqual(old.cancel_reason, "Upgraded to Premium")
        old_invoice = Invoice.all_objects.get(pk=invoice_id)
        self.assertEqual(old_invoice.balance, Decimal("1000.00"))
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.UPGRADE).exists())

    def test_upgrade_to_same_plan_is_rejected(self):
        assigned = self.assign()

        response = self.staff_client.post(
            f"/api/memberships/{assigned.data['id']}/upgrade/",
            {"plan": self.plan.id},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "same_plan")

    def test_cancel_membership_requires_reason(self):
        assigned = self.assign()
        membership_id = assigned.data["id"]

        blank = self.staff_client.post(
            f"/api/memberships/{membership_id}/cancel/", {"reason": " "}, format="json"
        )
        response = self.staff_client.post(
            f"/api/memberships/{membership_id}/cancel/",
            {"reason": "Moved away"},
            format="json",
        )
        again = self.staff_client.post(
            f"/api/memberships/{membership_id}/cancel/",
            {"reason": "Moved away"},
            format="json",
        )

        self.assertEqual(blank.status_code, 400)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "cancelled")
        self.assertEqual(response.data["cancel_reason"], "Moved away")
        self.assertIsNotNone(response.data["cancelled_at"])
        self.assertEqual(again.status_code, 400)
        self.assertEqual(again.data["code"], "membership_cancelled")
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.CANCEL).exists())

    def test_full_refund_cancels_membership_and_leaves_no_due(self):
        assigned = self.assign()
        membership_id = assigned.data["id"]
        invoice_id = assigned.data["invoice"]["id"]
        payment = self.staff_client.post(
            "/api/payments/",
            {"invoice": invoice_id, "amount": "1000.00", "method": "cash"},
            format="json",
        ).data

        response = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "1000.00", "reason": "Leaving"},
            format="json",
        )
        membership = Membership.all_objects.get(pk=membership_id)
        invoice = Invoice.all_objects.get(pk=invoice_id)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(membership.status, Membership.Status.CANCELLED)
        self.assertTrue(membership.cancel_reason.startswith("Refund:"))
        self.assertEqual(invoice.balance, Decimal("0.00"))

    def test_partial_refund_can_keep_or_cancel_membership(self):
        assigned = self.assign()
        membership_id = assigned.data["id"]
        invoice_id = assigned.data["invoice"]["id"]
        payment = self.staff_client.post(
            "/api/payments/",
            {"invoice": invoice_id, "amount": "1000.00", "method": "cash"},
            format="json",
        ).data

        keep = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "200.00", "reason": "Goodwill", "cancel_membership": False},
            format="json",
        )
        cancel = self.client.post(
            f"/api/payments/{payment['id']}/refund/",
            {"amount": "200.00", "reason": "Leaving", "cancel_membership": True},
            format="json",
        )

        self.assertEqual(keep.status_code, 201)
        self.assertEqual(cancel.status_code, 201)
        membership = Membership.all_objects.get(pk=membership_id)
        self.assertEqual(membership.status, Membership.Status.CANCELLED)
        invoice = Invoice.all_objects.get(pk=invoice_id)
        self.assertEqual(invoice.balance, Decimal("1000.00"))
        self.assertEqual(Payment.all_objects.get(pk=payment["id"]).amount, Decimal("1000.00"))


class MembershipFreezeTests(MembershipTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.staff_client = self.client_for(self.staff)
        self.member = self.make_member()
        self.plan = self.make_plan()

    def test_freeze_extends_expiry_and_shows_frozen_status(self):
        today = timezone.localdate()
        membership = self.create_membership(start=today, expiry=today + timedelta(days=29))

        response = self.staff_client.post(
            f"/api/memberships/{membership.id}/freeze/",
            {"until": (today + timedelta(days=6)).isoformat()},
            format="json",
        )
        detail = self.staff_client.get(f"/api/memberships/{membership.id}/")
        frozen_list = self.staff_client.get("/api/memberships/", {"status": "frozen"})
        active_list = self.staff_client.get("/api/memberships/", {"status": "active"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["expiry_date"],
            (today + timedelta(days=29 + 7)).isoformat(),
        )
        self.assertEqual(response.data["frozen_until"], (today + timedelta(days=6)).isoformat())
        self.assertEqual(detail.data["status"], "frozen")
        self.assertEqual(frozen_list.data["count"], 1)
        self.assertEqual(active_list.data["count"], 0)
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.FREEZE).exists())

    def test_unfreeze_same_day_restores_expiry(self):
        today = timezone.localdate()
        membership = self.create_membership(start=today, expiry=today + timedelta(days=29))
        self.staff_client.post(
            f"/api/memberships/{membership.id}/freeze/",
            {"until": (today + timedelta(days=4)).isoformat()},
            format="json",
        )

        response = self.staff_client.post(
            f"/api/memberships/{membership.id}/unfreeze/", format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["expiry_date"], (today + timedelta(days=29)).isoformat())
        self.assertEqual(response.data["status"], "active")
        self.assertIsNone(response.data["frozen_until"])
        self.assertTrue(AuditLog.objects.filter(action=AuditLog.Action.UNFREEZE).exists())

    def test_unfreeze_later_keeps_only_elapsed_frozen_days(self):
        from freezegun import freeze_time

        today = timezone.localdate()
        membership = self.create_membership(start=today, expiry=today + timedelta(days=29))
        self.staff_client.post(
            f"/api/memberships/{membership.id}/freeze/",
            {"until": (today + timedelta(days=6)).isoformat()},
            format="json",
        )

        with freeze_time(today + timedelta(days=2)):
            self.staff.token_last_used_at = timezone.now()
            self.staff.save(update_fields=["token_last_used_at"])
            response = self.staff_client.post(
                f"/api/memberships/{membership.id}/unfreeze/", format="json"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["expiry_date"], (today + timedelta(days=31)).isoformat())

    def test_freeze_validation_and_errors(self):
        today = timezone.localdate()
        expired = self.create_membership(
            start=today - timedelta(days=40), expiry=today - timedelta(days=1)
        )
        cancelled_member = self.make_member(name="Cancelled", phone="9800000008")
        cancelled = self.create_membership(
            start=today,
            expiry=today + timedelta(days=20),
            status=Membership.Status.CANCELLED,
            member=cancelled_member,
        )
        active_member = self.make_member(name="Active", phone="9800000009")
        active = self.create_membership(
            start=today,
            expiry=today + timedelta(days=29),
            member=active_member,
        )

        past = self.staff_client.post(
            f"/api/memberships/{active.id}/freeze/",
            {"until": (today - timedelta(days=1)).isoformat()},
            format="json",
        )
        on_expired = self.staff_client.post(
            f"/api/memberships/{expired.id}/freeze/",
            {"until": (today + timedelta(days=2)).isoformat()},
            format="json",
        )
        on_cancelled = self.staff_client.post(
            f"/api/memberships/{cancelled.id}/freeze/",
            {"until": (today + timedelta(days=2)).isoformat()},
            format="json",
        )
        not_frozen = self.staff_client.post(
            f"/api/memberships/{active.id}/unfreeze/", format="json"
        )

        self.assertEqual(past.status_code, 400)
        self.assertEqual(past.data["code"], "freeze_date_in_past")
        self.assertEqual(on_expired.status_code, 400)
        self.assertEqual(on_expired.data["code"], "membership_expired")
        self.assertEqual(on_cancelled.status_code, 400)
        self.assertEqual(on_cancelled.data["code"], "membership_cancelled")
        self.assertEqual(not_frozen.status_code, 400)
        self.assertEqual(not_frozen.data["code"], "membership_not_frozen")

    def test_check_in_warns_when_membership_is_frozen(self):
        today = timezone.localdate()
        membership = self.create_membership(start=today, expiry=today + timedelta(days=29))
        self.staff_client.post(
            f"/api/memberships/{membership.id}/freeze/",
            {"until": (today + timedelta(days=3)).isoformat()},
            format="json",
        )

        response = self.staff_client.post(
            "/api/attendance/check-in/", {"member": self.member.id}, format="json"
        )

        self.assertEqual(response.status_code, 201)
        self.assertIn("membership_frozen", [w["code"] for w in response.data["warnings"]])
