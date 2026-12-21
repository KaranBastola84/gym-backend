from django.db import connection, models
from django.test import RequestFactory, TestCase, TransactionTestCase
from rest_framework.test import APIClient

from accounts.authentication import ActiveTokenAuthentication
from accounts.models import LoginActivity, User
from core.models import Tenant, TenantScopedModel
from core.tenancy import (
    TenantNotSet,
    activate_tenant,
    clear_current_tenant,
    get_current_tenant,
)


class ScopedThing(TenantScopedModel):
    name = models.CharField(max_length=20)

    class Meta:
        app_label = "core"
        db_table = "core_test_scoped_thing"


class TenantIsolationTests(TestCase):
    def setUp(self):
        self.tenant_a = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.tenant_b = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin_a = User.objects.create_user(
            username="admin-a",
            email="admin-a@example.com",
            password="Str0ng-Pass-9931",
            role=User.Role.ADMIN,
            tenant=self.tenant_a,
        )
        self.admin_b = User.objects.create_user(
            username="admin-b",
            email="admin-b@example.com",
            password="Str0ng-Pass-9931",
            role=User.Role.ADMIN,
            tenant=self.tenant_b,
        )
        self.staff_a = User.objects.create_user(
            username="staff-a",
            email="staff-a@example.com",
            password="Str0ng-Pass-9931",
            tenant=self.tenant_a,
        )
        self.staff_b = User.objects.create_user(
            username="staff-b",
            email="staff-b@example.com",
            password="Str0ng-Pass-9931",
            tenant=self.tenant_b,
        )
        self.client_a = APIClient()
        self.client_a.force_authenticate(self.admin_a)

    def test_staff_list_only_shows_own_tenant(self):
        response = self.client_a.get("/api/accounts/staff/")

        self.assertEqual(response.status_code, 200)
        usernames = {row["username"] for row in response.data["results"]}
        self.assertNotIn("staff-b", usernames)
        self.assertNotIn("admin-b", usernames)
        self.assertIn("staff-a", usernames)

    def test_other_tenant_staff_is_not_found(self):
        response = self.client_a.get(f"/api/accounts/staff/{self.staff_b.pk}/")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["code"], "not_found")

    def test_created_staff_inherits_admin_tenant(self):
        response = self.client_a.post(
            "/api/accounts/staff/",
            {
                "username": "new-staff",
                "email": "new-staff@example.com",
                "password": "Str0ng-Pass-9931",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(User.objects.get(username="new-staff").tenant, self.tenant_a)

    def test_admin_without_tenant_cannot_create_staff(self):
        tenantless = User.objects.create_user(
            username="tenantless",
            email="tenantless@example.com",
            password="Str0ng-Pass-9931",
            role=User.Role.ADMIN,
        )
        client = APIClient()
        client.force_authenticate(tenantless)

        response = client.post(
            "/api/accounts/staff/",
            {
                "username": "orphan",
                "email": "orphan@example.com",
                "password": "Str0ng-Pass-9931",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "tenant_not_set")
        self.assertFalse(User.objects.filter(username="orphan").exists())

    def test_token_request_activates_the_users_tenant(self):
        token_response = self.client_a.post(
            "/api/accounts/auth/login/",
            {"username": "staff-a", "password": "Str0ng-Pass-9931"},
            format="json",
        )
        request = RequestFactory().get("/")
        request.META["HTTP_AUTHORIZATION"] = f"Bearer {token_response.data['token']}"
        try:
            ActiveTokenAuthentication().authenticate(request)
            self.assertEqual(get_current_tenant(), self.tenant_a)
        finally:
            clear_current_tenant()

    def test_login_history_is_scoped_to_tenant(self):
        LoginActivity.objects.create(
            tenant=self.tenant_a, identifier="staff-a", action=LoginActivity.Action.LOGIN
        )
        LoginActivity.objects.create(
            tenant=self.tenant_b, identifier="staff-b", action=LoginActivity.Action.LOGIN
        )

        response = self.client_a.get("/api/accounts/auth/login-history/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual({row["identifier"] for row in response.data["results"]}, {"staff-a"})


class TenantScopedModelTests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with connection.schema_editor() as editor:
            editor.create_model(ScopedThing)

    @classmethod
    def tearDownClass(cls):
        with connection.schema_editor() as editor:
            editor.delete_model(ScopedThing)
        super().tearDownClass()

    def setUp(self):
        self.tenant_a = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.tenant_b = Tenant.objects.create(name="Gym B", slug="gym-b")

    def tearDown(self):
        clear_current_tenant()

    def test_saved_row_is_stamped_with_the_current_tenant(self):
        activate_tenant(self.tenant_a)

        thing = ScopedThing.objects.create(name="treadmill")

        self.assertEqual(thing.tenant, self.tenant_a)

    def test_rows_of_another_tenant_are_invisible(self):
        activate_tenant(self.tenant_a)
        ScopedThing.objects.create(name="treadmill")

        activate_tenant(self.tenant_b)
        self.assertEqual(ScopedThing.objects.count(), 0)

        clear_current_tenant()
        self.assertEqual(ScopedThing.objects.count(), 0)
        self.assertEqual(ScopedThing.all_objects.count(), 1)

    def test_saving_without_a_tenant_fails_loudly(self):
        clear_current_tenant()

        with self.assertRaises(TenantNotSet):
            ScopedThing.objects.create(name="treadmill")


class ApiConventionTests(TestCase):
    def test_error_envelope_on_failed_login(self):
        response = self.client.post(
            "/api/accounts/auth/login/",
            {"username": "nobody", "password": "wrong"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "invalid_credentials")
        self.assertEqual(response.data["message"], "Invalid username/email or password.")
        self.assertIn("non_field_errors", response.data["errors"])

    def test_lists_are_paginated(self):
        tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        admin = User.objects.create_user(
            username="admin-a",
            email="admin-a@example.com",
            password="Str0ng-Pass-9931",
            role=User.Role.ADMIN,
            tenant=tenant,
        )
        client = APIClient()
        client.force_authenticate(admin)

        response = client.get("/api/accounts/staff/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"count", "next", "previous", "results"})
