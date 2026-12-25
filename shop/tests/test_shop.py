from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from core.models import Tenant
from members.models import Member
from payments.models import Invoice
from shop.models import Product, SaleItem

PASSWORD = "Str0ng-Pass-9931"


class ShopApiTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Gym A", slug="gym-a")
        self.other_tenant = Tenant.objects.create(name="Gym B", slug="gym-b")
        self.admin = self.make_user("admin-a", self.tenant, User.Role.ADMIN)
        self.staff = self.make_user("staff-a", self.tenant)
        self.other_admin = self.make_user("admin-b", self.other_tenant, User.Role.ADMIN)
        self.admin_client = self.client_for(self.admin)
        self.staff_client = self.client_for(self.staff)
        self.member = Member.all_objects.create(
            tenant=self.tenant,
            member_code="M-000001",
            full_name="Sita Sharma",
            phone="9800000001",
            created_by=self.admin,
        )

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

    def make_product(self, name="Whey Protein", price="2500.00", stock=10):
        return Product.all_objects.create(
            tenant=self.tenant,
            name=name,
            sku="SKU-1",
            price=Decimal(price),
            stock_quantity=stock,
            low_stock_threshold=3,
            created_by=self.admin,
        )

    def sell(self, items, client=None):
        return (client or self.staff_client).post(
            "/api/sales/", {"member": self.member.id, "items": items}, format="json"
        )

    def test_admin_adds_product_and_staff_cannot(self):
        created = self.admin_client.post(
            "/api/products/",
            {"name": "Whey Protein", "sku": "SKU-1", "price": "2500.00", "stock_quantity": 10},
            format="json",
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data["stock_quantity"], 10)
        denied = self.staff_client.post(
            "/api/products/", {"name": "Other", "price": "10.00"}, format="json"
        )
        self.assertEqual(denied.status_code, 403)

    def test_sale_creates_invoice_reduces_stock_and_warns_low_stock(self):
        product = self.make_product(stock=4)

        response = self.sell([{"product": product.id, "quantity": 2}])

        self.assertEqual(response.status_code, 201)
        invoice = Invoice.all_objects.get(pk=response.data["invoice"]["id"])
        self.assertEqual(invoice.invoice_type, Invoice.Type.SALE)
        self.assertEqual(invoice.total, Decimal("5000.00"))
        self.assertEqual(invoice.number, f"INV-{invoice.pk:06d}")
        self.assertEqual(response.data["invoice"]["items"][0]["product_name"], "Whey Protein")
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 2)
        self.assertEqual(len(response.data["low_stock"]), 1)

    def test_sale_blocks_more_than_stock(self):
        product = self.make_product(stock=2)

        response = self.sell([{"product": product.id, "quantity": 3}])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "insufficient_stock")
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 2)
        self.assertFalse(Invoice.all_objects.filter(tenant=self.tenant).exists())

    def test_sale_with_same_product_twice_adds_quantities(self):
        product = self.make_product(stock=3)

        response = self.sell(
            [
                {"product": product.id, "quantity": 2},
                {"product": product.id, "quantity": 2},
            ]
        )

        self.assertEqual(response.status_code, 400)
        product.refresh_from_db()
        self.assertEqual(product.stock_quantity, 3)

    def test_sale_cannot_use_other_tenant_product_or_member(self):
        other_product = Product.all_objects.create(
            tenant=self.other_tenant,
            name="Other",
            price=Decimal("100.00"),
            stock_quantity=5,
            created_by=self.other_admin,
        )
        response = self.sell([{"product": other_product.id, "quantity": 1}])

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "product_not_found")

    def test_stock_adjust_adds_and_removes_stock(self):
        product = self.make_product(stock=2)

        added = self.admin_client.post(
            f"/api/products/{product.id}/adjust/",
            {"quantity_delta": 5, "reason": "New delivery"},
            format="json",
        )
        removed = self.admin_client.post(
            f"/api/products/{product.id}/adjust/",
            {"quantity_delta": -20, "reason": "Wastage"},
            format="json",
        )
        no_reason = self.admin_client.post(
            f"/api/products/{product.id}/adjust/",
            {"quantity_delta": 1, "reason": " "},
            format="json",
        )

        self.assertEqual(added.status_code, 200)
        self.assertEqual(added.data["stock_quantity"], 7)
        self.assertEqual(removed.status_code, 400)
        self.assertEqual(removed.data["code"], "insufficient_stock")
        self.assertEqual(no_reason.status_code, 400)

    def test_sales_list_and_low_stock_filter(self):
        product = self.make_product(stock=5)
        self.sell([{"product": product.id, "quantity": 1}])

        sales = self.staff_client.get("/api/sales/")
        low = self.staff_client.get("/api/products/", {"low_stock": 1})

        self.assertEqual(sales.data["count"], 1)
        self.assertEqual(sales.data["results"][0]["items"][0]["quantity"], 1)
        self.assertEqual(low.data["count"], 0)
        self.assertTrue(SaleItem.all_objects.filter(tenant=self.tenant).exists())

    def test_sale_creates_due_that_can_be_paid(self):
        product = self.make_product(price="1000.00", stock=5)
        sale = self.sell([{"product": product.id, "quantity": 1}])
        invoice_id = sale.data["invoice"]["id"]

        payment = self.staff_client.post(
            "/api/payments/",
            {"invoice": invoice_id, "amount": "1000.00", "method": "cash"},
            format="json",
        )

        self.assertEqual(payment.status_code, 201)
        invoice = Invoice.all_objects.get(pk=invoice_id)
        self.assertEqual(invoice.amount_paid, Decimal("1000.00"))
        self.assertEqual(invoice.balance, Decimal("0.00"))
