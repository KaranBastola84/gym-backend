from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant

PASSWORD = "Str0ng-Pass-9931"


class PlatformApiTests(TestCase):
    def setUp(self):
        self.gym_a = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.gym_b = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin_a = self.make_user("admin-a", self.gym_a, User.Role.ADMIN)
        self.admin_b = self.make_user("admin-b", self.gym_b, User.Role.ADMIN)
        self.owner = User.objects.create_superuser(
            username="owner", email="owner@example.com", password=PASSWORD
        )
        self.client = self.client_for(self.owner)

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
        self.assertEqual(response.status_code, 200)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        return client

    def test_owner_sees_every_gym(self):
        response = self.client.get("/api/platform/gyms/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual({gym["slug"] for gym in response.data["results"]}, {"gym-a", "gym-b"})

    def test_owner_creates_a_gym_and_its_first_admin(self):
        gym = self.client.post(
            "/api/platform/gyms/",
            {"name": "Gym C", "slug": "GYM-C", "timezone": "Asia/Kathmandu"},
            format="json",
        )

        self.assertEqual(gym.status_code, 201)
        self.assertEqual(gym.data["slug"], "gym-c")
        self.assertEqual(Tenant.objects.filter(slug="gym-c").count(), 1)

        admin = self.client.post(
            f"/api/platform/gyms/{gym.data['id']}/admins/",
            {
                "username": "admin-c",
                "email": "admin-c@example.com",
                "password": PASSWORD,
            },
            format="json",
        )

        self.assertEqual(admin.status_code, 201)
        self.assertEqual(admin.data["role"], "admin")
        self.assertEqual(admin.data["gym"], gym.data["id"])

        new_admin = User.objects.get(username="admin-c")
        self.assertEqual(new_admin.tenant.slug, "gym-c")

        admin_client = self.client_for(new_admin)
        staff = admin_client.post(
            "/api/accounts/staff/",
            {
                "username": "staff-c",
                "email": "staff-c@example.com",
                "password": PASSWORD,
            },
            format="json",
        )

        self.assertEqual(staff.status_code, 201)
        self.assertEqual(User.objects.get(username="staff-c").tenant.slug, "gym-c")

    def test_owner_sees_every_account(self):
        response = self.client.get("/api/platform/users/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(
            {user["username"] for user in response.data["results"]},
            {"owner", "admin-a", "admin-b"},
        )

        filtered = self.client.get("/api/platform/users/", {"gym": self.gym_a.id})

        self.assertEqual(filtered.data["count"], 1)
        self.assertEqual(filtered.data["results"][0]["gym_name"], "Gym A")

    def test_gym_admin_list_shows_only_that_gym(self):
        self.make_user("staff-b", self.gym_b)

        response = self.client.get(f"/api/platform/gyms/{self.gym_b.id}/admins/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual([user["username"] for user in response.data["results"]], ["admin-b"])

    def test_owner_deactivates_and_activates_a_gym_admin(self):
        admin_client = self.client_for(self.admin_a)

        deactivated = self.client.post(f"/api/platform/users/{self.admin_a.id}/deactivate/")
        old_session = admin_client.get("/api/accounts/auth/me/")
        relogin = APIClient().post(
            "/api/accounts/auth/login/",
            {"username": "admin-a", "password": PASSWORD},
            format="json",
        )

        self.assertEqual(deactivated.status_code, 200)
        self.assertFalse(deactivated.data["is_active"])
        self.admin_a.refresh_from_db()
        self.assertFalse(self.admin_a.is_active)
        self.assertEqual(old_session.status_code, 401)
        self.assertEqual(relogin.status_code, 400)
        self.assertEqual(relogin.data["code"], "inactive")

        activated = self.client.post(f"/api/platform/users/{self.admin_a.id}/activate/")
        self.assertEqual(activated.status_code, 200)
        self.assertTrue(activated.data["is_active"])
        self.admin_a.refresh_from_db()
        self.assertTrue(self.admin_a.is_active)
        self.assertEqual(
            APIClient()
            .post(
                "/api/accounts/auth/login/",
                {"username": "admin-a", "password": PASSWORD},
                format="json",
            )
            .status_code,
            200,
        )

    def test_owner_cannot_deactivate_self_or_another_owner(self):
        other_owner = User.objects.create_superuser(
            username="owner-2", email="owner-2@example.com", password=PASSWORD
        )

        self_deactivate = self.client.post(f"/api/platform/users/{self.owner.id}/deactivate/")
        other_deactivate = self.client.post(
            f"/api/platform/users/{other_owner.id}/deactivate/"
        )

        self.assertEqual(self_deactivate.status_code, 400)
        self.assertEqual(self_deactivate.data["code"], "platform_account_protected")
        self.assertEqual(other_deactivate.status_code, 400)
        self.assertEqual(other_deactivate.data["code"], "platform_account_protected")
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)

    def test_gym_admin_cannot_deactivate_accounts_via_platform_api(self):
        admin_client = self.client_for(self.admin_a)

        response = admin_client.post(f"/api/platform/users/{self.admin_b.id}/deactivate/")

        self.assertEqual(response.status_code, 403)
        self.admin_b.refresh_from_db()
        self.assertTrue(self.admin_b.is_active)

    def test_owner_filters_and_reads_one_gym_and_account(self):
        self.make_user("staff-a", self.gym_a)
        self.make_user("inactive-a", self.gym_a).is_active = False
        User.objects.filter(username="inactive-a").update(is_active=False)

        gym_detail = self.client.get(f"/api/platform/gyms/{self.gym_a.id}/")
        gym_search = self.client.get("/api/platform/gyms/", {"search": "gym-b"})
        user_detail = self.client.get(f"/api/platform/users/{self.admin_a.id}/")
        by_role = self.client.get("/api/platform/users/", {"role": "admin"})
        active_only = self.client.get("/api/platform/users/", {"is_active": "true"})
        inactive_only = self.client.get("/api/platform/users/", {"is_active": "false"})
        by_search = self.client.get("/api/platform/users/", {"search": "staff-a"})

        self.assertEqual(gym_detail.status_code, 200)
        self.assertEqual(gym_detail.data["slug"], "gym-a")
        self.assertEqual(gym_search.data["count"], 1)
        self.assertEqual(gym_search.data["results"][0]["slug"], "gym-b")
        self.assertEqual(user_detail.status_code, 200)
        self.assertEqual(user_detail.data["username"], "admin-a")
        self.assertEqual(by_role.data["count"], 3)
        self.assertEqual(active_only.data["count"], 4)
        self.assertEqual(inactive_only.data["count"], 1)
        self.assertEqual(by_search.data["count"], 1)
        self.assertEqual(by_search.data["results"][0]["username"], "staff-a")

    def test_gym_admin_cannot_use_platform_endpoints(self):
        admin_client = self.client_for(self.admin_a)

        listing = admin_client.get("/api/platform/gyms/")
        creating = admin_client.post(
            "/api/platform/gyms/", {"name": "Gym X", "slug": "gym-x"}, format="json"
        )
        users = admin_client.get("/api/platform/users/")

        self.assertEqual(listing.status_code, 403)
        self.assertEqual(creating.status_code, 403)
        self.assertEqual(users.status_code, 403)
        self.assertEqual(Tenant.objects.filter(slug="gym-x").count(), 0)

    def test_anonymous_is_rejected(self):
        response = APIClient().get("/api/platform/gyms/")

        self.assertEqual(response.status_code, 401)

    def test_platform_owner_has_no_django_admin_access(self):
        self.assertTrue(self.owner.is_superuser)
        self.assertFalse(self.owner.is_staff)

        client = APIClient()
        client.force_login(self.owner)
        response = client.get("/admin/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_gym_admin_is_not_a_platform_owner(self):
        self.assertFalse(self.admin_a.is_superuser)
        self.assertFalse(self.admin_a.is_staff)

    def test_duplicate_slug_is_rejected(self):
        response = self.client.post(
            "/api/platform/gyms/", {"name": "Copy", "slug": "gym-a"}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("slug", response.data["errors"])

    def test_weak_password_is_rejected(self):
        response = self.client.post(
            f"/api/platform/gyms/{self.gym_a.id}/admins/",
            {"username": "weak", "email": "weak@example.com", "password": "123"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data["errors"])
        self.assertEqual(User.objects.filter(username="weak").count(), 0)
