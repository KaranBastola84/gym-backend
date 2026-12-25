from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import LoginActivity, User
from core.models import Tenant

PASSWORD = "Str0ng-Pass-9931"
NEW_PASSWORD = "An0ther-Str0ng-Pass"


class AccountTestMixin:
    def make_user(self, username, tenant, role=User.Role.STAFF, **extra):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.com",
            password=PASSWORD,
            role=role,
            tenant=tenant,
            **extra,
        )

    def login(self, username, password=PASSWORD):
        client = APIClient()
        response = client.post(
            "/api/accounts/auth/login/",
            {"username": username, "password": password},
            format="json",
        )
        if response.status_code == 200:
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['token']}")
        return client, response


class AuthApiTests(AccountTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)

    def test_user_logs_in_with_username(self):
        _, response = self.login("admin-a")

        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)
        self.assertEqual(response.data["user"]["username"], "admin-a")
        self.assertEqual(response.data["user"]["role"], "admin")
        self.assertNotIn("password", response.data["user"])
        self.assertTrue(
            LoginActivity.objects.filter(
                user=self.admin, action=LoginActivity.Action.LOGIN
            ).exists()
        )

    def test_user_logs_in_with_email(self):
        _, response = self.login("admin-a@example.com")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["user"]["id"], self.admin.id)

    def test_wrong_password_is_recorded_as_failed_login(self):
        _, response = self.login("staff-a", "wrong-password")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "invalid_credentials")
        activity = LoginActivity.objects.get(action=LoginActivity.Action.FAILED)
        self.assertEqual(activity.user, self.staff)
        self.assertEqual(activity.identifier, "staff-a")
        self.assertEqual(activity.tenant, self.tenant)

    def test_deactivated_user_cannot_log_in(self):
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])

        _, response = self.login("staff-a")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "inactive")

    def test_logout_revokes_the_token(self):
        client, _ = self.login("staff-a")

        response = client.post("/api/accounts/auth/logout/")
        me = client.get("/api/accounts/auth/me/")

        self.assertEqual(response.status_code, 204)
        self.assertEqual(me.status_code, 401)
        self.assertFalse(Token.objects.filter(user=self.staff).exists())
        self.assertTrue(
            LoginActivity.objects.filter(
                user=self.staff, action=LoginActivity.Action.LOGOUT
            ).exists()
        )

    def test_me_returns_own_profile(self):
        client, _ = self.login("staff-a")

        response = client.get("/api/accounts/auth/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "staff-a")
        self.assertEqual(response.data["role"], "staff")

    def test_me_patch_cannot_change_role_or_active_state(self):
        client, _ = self.login("staff-a")

        response = client.patch(
            "/api/accounts/auth/me/",
            {"first_name": "Sita", "role": "admin", "is_active": False},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["first_name"], "Sita")
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.role, User.Role.STAFF)
        self.assertTrue(self.staff.is_active)

    def test_me_needs_authentication(self):
        response = APIClient().get("/api/accounts/auth/me/")

        self.assertEqual(response.status_code, 401)

    def test_token_idle_timeout_ends_session(self):
        from datetime import timedelta

        from django.utils import timezone
        from freezegun import freeze_time

        client, _ = self.login("staff-a")
        self.assertEqual(client.get("/api/accounts/auth/me/").status_code, 200)
        later = timezone.now() + timedelta(minutes=31)
        with freeze_time(later):
            response = client.get("/api/accounts/auth/me/")
        self.assertEqual(response.status_code, 401)
        self.assertFalse(Token.objects.filter(user=self.staff).exists())


class ChangePasswordTests(AccountTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.staff = self.make_user("staff-a", self.tenant)

    def test_user_changes_own_password_and_gets_a_new_token(self):
        client, login = self.login("staff-a")
        old_token = login.data["token"]

        response = client.post(
            "/api/accounts/auth/change-password/",
            {"old_password": PASSWORD, "new_password": NEW_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.data["token"], old_token)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password(NEW_PASSWORD))
        self.assertFalse(Token.objects.filter(key=old_token).exists())
        self.assertEqual(self.login("staff-a", NEW_PASSWORD)[1].status_code, 200)

    def test_wrong_old_password_is_rejected(self):
        client, _ = self.login("staff-a")

        response = client.post(
            "/api/accounts/auth/change-password/",
            {"old_password": "not-my-password", "new_password": NEW_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("old_password", response.data["errors"])

    def test_same_password_is_rejected(self):
        client, _ = self.login("staff-a")

        response = client.post(
            "/api/accounts/auth/change-password/",
            {"old_password": PASSWORD, "new_password": PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data["errors"])

    def test_weak_password_is_rejected(self):
        client, _ = self.login("staff-a")

        response = client.post(
            "/api/accounts/auth/change-password/",
            {"old_password": PASSWORD, "new_password": "123"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data["errors"])


class StaffManagementTests(AccountTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.admin_client, _ = self.login("admin-a")
        self.staff_client, _ = self.login("staff-a")
        self.other_admin_client, _ = self.login("admin-b")

    def create_staff(self, **overrides):
        payload = {
            "username": "new-staff",
            "email": "new-staff@example.com",
            "password": NEW_PASSWORD,
            "role": User.Role.STAFF,
        }
        payload.update(overrides)
        return self.admin_client.post("/api/accounts/staff/", payload, format="json")

    def test_admin_creates_staff_account_in_own_gym(self):
        response = self.create_staff()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["username"], "new-staff")
        self.assertNotIn("password", response.data)
        user = User.objects.get(username="new-staff")
        self.assertEqual(user.tenant, self.tenant)
        self.assertTrue(user.check_password(NEW_PASSWORD))

    def test_admin_create_needs_unique_username_and_email(self):
        self.create_staff()

        same_username = self.create_staff(email="another@example.com")
        same_email = self.create_staff(username="another-staff")

        self.assertEqual(same_username.status_code, 400)
        self.assertIn("username", same_username.data["errors"])
        self.assertEqual(same_email.status_code, 400)
        self.assertIn("email", same_email.data["errors"])

    def test_admin_create_validates_password(self):
        response = self.create_staff(password="123")

        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data["errors"])

    def test_staff_cannot_manage_accounts(self):
        created = self.create_staff().data
        listing = self.staff_client.get("/api/accounts/staff/")
        creating = self.staff_client.post(
            "/api/accounts/staff/",
            {
                "username": "sneaky",
                "email": "sneaky@example.com",
                "password": NEW_PASSWORD,
            },
            format="json",
        )
        patching = self.staff_client.patch(
            f"/api/accounts/staff/{created['id']}/", {"role": "admin"}, format="json"
        )

        self.assertEqual(listing.status_code, 403)
        self.assertEqual(creating.status_code, 403)
        self.assertEqual(patching.status_code, 403)
        self.assertFalse(User.objects.filter(username="sneaky").exists())

    def test_admin_lists_only_own_gym_staff_with_filters(self):
        response = self.admin_client.get("/api/accounts/staff/")
        admins = self.admin_client.get("/api/accounts/staff/", {"role": "admin"})
        search = self.admin_client.get("/api/accounts/staff/", {"search": "staff-a"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {row["username"] for row in response.data["results"]}, {"admin-a", "staff-a"}
        )
        self.assertEqual([row["username"] for row in admins.data["results"]], ["admin-a"])
        self.assertEqual([row["username"] for row in search.data["results"]], ["staff-a"])

    def test_admin_filters_staff_by_active_state(self):
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])

        active = self.admin_client.get("/api/accounts/staff/", {"is_active": "true"})
        inactive = self.admin_client.get("/api/accounts/staff/", {"is_active": "false"})

        self.assertEqual([row["username"] for row in active.data["results"]], ["admin-a"])
        self.assertEqual([row["username"] for row in inactive.data["results"]], ["staff-a"])

    def test_other_gym_accounts_are_not_found(self):
        response = self.admin_client.get(f"/api/accounts/staff/{self.other_admin.id}/")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["code"], "not_found")

    def test_admin_edits_staff_role_and_details(self):
        response = self.admin_client.patch(
            f"/api/accounts/staff/{self.staff.id}/",
            {"role": "admin", "first_name": "Ram"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["role"], "admin")
        self.assertEqual(response.data["first_name"], "Ram")

    def test_admin_cannot_deactivate_or_downgrade_self(self):
        deactivate = self.admin_client.post(f"/api/accounts/staff/{self.admin.id}/deactivate/")
        self_patch = self.admin_client.patch(
            f"/api/accounts/staff/{self.admin.id}/", {"is_active": False}, format="json"
        )

        self.assertEqual(deactivate.status_code, 400)
        self.assertEqual(deactivate.data["code"], "self_deactivation_not_allowed")
        self.assertEqual(self_patch.status_code, 400)
        self.assertIn("is_active", self_patch.data["errors"])
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_admin_cannot_deactivate_or_downgrade_last_active_admin(self):
        deactivate = self.admin_client.post(f"/api/accounts/staff/{self.admin.id}/deactivate/")
        downgrade = self.admin_client.patch(
            f"/api/accounts/staff/{self.admin.id}/", {"role": "staff"}, format="json"
        )

        self.assertEqual(deactivate.status_code, 400)
        self.assertEqual(deactivate.data["code"], "self_deactivation_not_allowed")
        self.assertEqual(downgrade.status_code, 400)
        self.assertEqual(downgrade.data["code"], "last_admin_protected")
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, User.Role.ADMIN)
        self.assertTrue(self.admin.is_active)

    def test_admin_can_deactivate_another_admin(self):
        second_admin = self.make_user("admin-second", self.tenant, User.Role.ADMIN)

        response = self.admin_client.post(f"/api/accounts/staff/{second_admin.id}/deactivate/")

        self.assertEqual(response.status_code, 200)
        second_admin.refresh_from_db()
        self.assertFalse(second_admin.is_active)

    def test_admin_can_downgrade_another_admin(self):
        second_admin = self.make_user("admin-second", self.tenant, User.Role.ADMIN)

        response = self.admin_client.patch(
            f"/api/accounts/staff/{second_admin.id}/", {"role": "staff"}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        second_admin.refresh_from_db()
        self.assertEqual(second_admin.role, User.Role.STAFF)

    def test_deactivate_blocks_login_and_ends_sessions(self):
        staff_client, _ = self.login("staff-a")

        response = self.admin_client.post(f"/api/accounts/staff/{self.staff.id}/deactivate/")
        old_session = staff_client.get("/api/accounts/auth/me/")
        relogin = self.login("staff-a")[1]

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])
        self.assertFalse(Token.objects.filter(user=self.staff).exists())
        self.assertEqual(old_session.status_code, 401)
        self.assertEqual(relogin.status_code, 400)
        self.assertEqual(relogin.data["code"], "inactive")

    def test_patch_deactivate_also_ends_sessions(self):
        staff_client, _ = self.login("staff-a")

        response = self.admin_client.patch(
            f"/api/accounts/staff/{self.staff.id}/", {"is_active": False}, format="json"
        )
        old_session = staff_client.get("/api/accounts/auth/me/")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.staff).exists())
        self.assertEqual(old_session.status_code, 401)

    def test_admin_activates_a_deactivated_account(self):
        self.staff.is_active = False
        self.staff.save(update_fields=["is_active"])

        response = self.admin_client.post(f"/api/accounts/staff/{self.staff.id}/activate/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_active"])
        self.assertEqual(self.login("staff-a")[1].status_code, 200)

    def test_admin_resets_password_and_revokes_tokens(self):
        staff_client, _ = self.login("staff-a")

        response = self.admin_client.post(
            f"/api/accounts/staff/{self.staff.id}/reset-password/",
            {"new_password": NEW_PASSWORD},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Token.objects.filter(user=self.staff).exists())
        self.assertEqual(staff_client.get("/api/accounts/auth/me/").status_code, 401)
        self.assertEqual(self.login("staff-a")[1].status_code, 400)
        self.assertEqual(self.login("staff-a", NEW_PASSWORD)[1].status_code, 200)

    def test_password_reset_validates_password(self):
        response = self.admin_client.post(
            f"/api/accounts/staff/{self.staff.id}/reset-password/",
            {"new_password": "123"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("new_password", response.data["errors"])

    def test_delete_is_not_allowed(self):
        response = self.admin_client.delete(f"/api/accounts/staff/{self.staff.id}/")

        self.assertEqual(response.status_code, 405)
        self.assertTrue(User.objects.filter(pk=self.staff.id).exists())

    def test_put_is_not_allowed(self):
        response = self.admin_client.put(
            f"/api/accounts/staff/{self.staff.id}/",
            {"is_active": False},
            format="json",
        )

        self.assertEqual(response.status_code, 405)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)


class LoginHistoryTests(AccountTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.admin_client, _ = self.login("admin-a")
        self.staff_client, _ = self.login("staff-a")

    def test_admin_sees_login_activity_of_own_gym_only(self):
        self.login("admin-b")

        response = self.admin_client.get("/api/accounts/auth/login-history/")

        self.assertEqual(response.status_code, 200)
        identifiers = {row["identifier"] for row in response.data["results"]}
        self.assertEqual(identifiers, {"admin-a", "staff-a"})

    def test_history_filters_by_username_and_action(self):
        self.login("staff-a", "wrong")

        by_user = self.admin_client.get(
            "/api/accounts/auth/login-history/", {"username": "staff-a"}
        )
        by_action = self.admin_client.get("/api/accounts/auth/login-history/", {"action": "failed"})

        self.assertEqual(by_user.data["results"][0]["identifier"], "staff-a")
        self.assertTrue(all(row["identifier"] == "staff-a" for row in by_user.data["results"]))
        self.assertEqual([row["action"] for row in by_action.data["results"]], ["failed"])

    def test_history_filters_by_date(self):
        from django.utils import timezone

        today = timezone.localdate().isoformat()
        today_history = self.admin_client.get(
            "/api/accounts/auth/login-history/", {"date_from": today, "date_to": today}
        )
        old_history = self.admin_client.get(
            "/api/accounts/auth/login-history/",
            {"date_from": "2000-01-01", "date_to": "2000-01-02"},
        )

        self.assertGreaterEqual(len(today_history.data["results"]), 1)
        self.assertEqual(old_history.data["results"], [])

    def test_staff_cannot_read_login_history(self):
        response = self.staff_client.get("/api/accounts/auth/login-history/")

        self.assertEqual(response.status_code, 403)


class AccountLockoutTests(AccountTestMixin, TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.staff = self.make_user("staff-a", self.tenant)

    def test_account_locks_after_five_failed_attempts(self):
        for _ in range(4):
            _, response = self.login("staff-a", "wrong-password")
            self.assertEqual(response.data["code"], "invalid_credentials")
        _, fifth = self.login("staff-a", "wrong-password")
        _, correct = self.login("staff-a", PASSWORD)

        self.assertEqual(fifth.status_code, 400)
        self.assertEqual(fifth.data["code"], "account_locked")
        self.assertEqual(correct.status_code, 400)
        self.assertEqual(correct.data["code"], "account_locked")
        self.staff.refresh_from_db()
        self.assertIsNotNone(self.staff.locked_until)

    def test_lock_expires_and_success_resets_counter(self):
        from datetime import timedelta

        from django.utils import timezone

        for _ in range(5):
            self.login("staff-a", "wrong-password")
        self.staff.refresh_from_db()
        self.staff.locked_until = timezone.now() - timedelta(minutes=1)
        self.staff.save(update_fields=["locked_until"])

        _, response = self.login("staff-a", PASSWORD)

        self.assertEqual(response.status_code, 200)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.failed_login_attempts, 0)
        self.assertIsNone(self.staff.locked_until)

    def test_successful_login_resets_failed_count(self):
        self.login("staff-a", "wrong-password")
        self.login("staff-a", "wrong-password")
        _, ok = self.login("staff-a", PASSWORD)

        self.assertEqual(ok.status_code, 200)
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.failed_login_attempts, 0)
