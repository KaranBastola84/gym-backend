from django.contrib import admin

from .models import Expense


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ["category", "amount", "expense_date", "recorded_by"]
    list_filter = ["tenant", "category"]
    search_fields = ["category", "description"]
    readonly_fields = [field.name for field in Expense._meta.fields]
