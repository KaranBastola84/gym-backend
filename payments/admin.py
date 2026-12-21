from django.contrib import admin

from .models import Invoice, Payment, Refund


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "member", "invoice_type", "total", "amount_paid", "created_at"]
    list_filter = ["tenant", "invoice_type"]
    search_fields = ["number", "member__full_name", "member__member_code"]
    readonly_fields = [field.name for field in Invoice._meta.fields]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ["invoice", "amount", "method", "paid_at", "received_by", "voided_at"]
    list_filter = ["tenant", "method"]
    search_fields = ["invoice__number", "reference"]
    readonly_fields = [field.name for field in Payment._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = ["payment", "amount", "refunded_by", "created_at"]
    list_filter = ["tenant"]
    readonly_fields = [field.name for field in Refund._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
