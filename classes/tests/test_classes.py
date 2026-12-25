from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from classes.models import ClassBooking, GymClass
from core.models import Tenant
from members.models import Member
from plans.models import Plan
from trainers.models import Trainer

PASSWORD = "Str0ng-Pass-9931"


class ClassApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.admin_client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.trainer = Trainer.all_objects.create(
            tenant=self.tenant, full_name="Ram", created_by=self.admin
        )
        self.plan = Plan.all_objects.create(
            tenant=self.tenant,
            name="Monthly",
            duration_days=30,
            price=Decimal("1500.00"),
            created_by=self.admin,
        )
        self.members = [self.make_member(f"Member {i}", f"98000000{i:02d}") for i in range(1, 4)]
        self.starts_at = timezone.now() + timedelta(days=1)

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

    def make_member(self, name, phone):
        return Member.all_objects.create(
            tenant=self.tenant,
            member_code=f"M-{Member.all_objects.filter(tenant=self.tenant).count() + 1:06d}",
            full_name=name,
            phone=phone,
            created_by=self.admin,
        )

    def create_class(self, capacity=2):
        return self.admin_client.post(
            "/api/classes/",
            {
                "name": "Morning Yoga",
                "trainer": self.trainer.id,
                "starts_at": self.starts_at.isoformat(),
                "duration_minutes": 60,
                "capacity": capacity,
                "room": "Hall",
            },
            format="json",
        )

    def book(self, class_id, member, client=None):
        return (client or self.staff_client).post(
            f"/api/classes/{class_id}/book/", {"member": member.id}, format="json"
        )

    def test_admin_schedules_class_and_staff_lists_it(self):
        created = self.create_class()

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["booked_count"], 0)
        self.assertEqual(created.data["seats_left"], 2)
        listed = self.staff_client.get("/api/classes/")
        self.assertEqual(listed.data["count"], 1)

    def test_staff_cannot_schedule_class(self):
        response = self.staff_client.post(
            "/api/classes/",
            {"name": "X", "starts_at": self.starts_at.isoformat(), "capacity": 5},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_booking_keeps_capacity_and_blocks_double_booking(self):
        gym_class = GymClass.all_objects.get(pk=self.create_class(capacity=2).data["id"])

        first = self.book(gym_class.id, self.members[0])
        second = self.book(gym_class.id, self.members[1])
        third = self.book(gym_class.id, self.members[2])
        again = self.book(gym_class.id, self.members[0])

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(third.status_code, 400)
        self.assertEqual(third.data["code"], "class_full")
        self.assertEqual(again.data["code"], "already_booked")

    def test_cancel_frees_a_seat_and_rebooking_works(self):
        created = self.create_class(capacity=1)
        gym_class = GymClass.all_objects.get(pk=created.data["id"])
        first = self.book(gym_class.id, self.members[0])
        blocked = self.book(gym_class.id, self.members[1])

        cancelled = self.staff_client.post(f"/api/class-bookings/{first.data['id']}/cancel/")
        rebooked = self.book(gym_class.id, self.members[1])

        self.assertEqual(blocked.data["code"], "class_full")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.data["status"], "cancelled")
        self.assertEqual(rebooked.status_code, 201)

    def test_capacity_cannot_drop_below_bookings(self):
        created = self.create_class(capacity=3)
        gym_class = GymClass.all_objects.get(pk=created.data["id"])
        self.book(gym_class.id, self.members[0])
        self.book(gym_class.id, self.members[1])

        response = self.admin_client.patch(
            f"/api/classes/{gym_class.id}/", {"capacity": 1}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "class_capacity_below_bookings")

    def test_bookings_are_tenant_scoped(self):
        created = self.create_class()
        self.book(created.data["id"], self.members[0])
        other_equipment = None

        other_client = self.client_for(self.other_admin)
        other_classes = other_client.get("/api/classes/")
        other_bookings = other_client.get("/api/class-bookings/")

        self.assertEqual(other_classes.data["count"], 0)
        self.assertEqual(other_bookings.data["count"], 0)
        self.assertTrue(ClassBooking.all_objects.filter(tenant=self.tenant).exists())
        self.assertIsNone(other_equipment)

    def test_bookings_of_class_list_and_deactivate(self):
        created = self.create_class()
        self.book(created.data["id"], self.members[0])

        listed = self.staff_client.get(f"/api/classes/{created.data['id']}/bookings/")
        deactivated = self.admin_client.post(f"/api/classes/{created.data['id']}/deactivate/")
        blocked = self.book(created.data["id"], self.members[1])

        self.assertEqual(len(listed.data), 1)
        self.assertEqual(listed.data[0]["member_code"], self.members[0].member_code)
        self.assertFalse(deactivated.data["is_active"])
        self.assertEqual(blocked.data["code"], "class_inactive")
