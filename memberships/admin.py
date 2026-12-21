from django.contrib import admin

from .models import Membership


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["member", "plan", "start_date", "expiry_date", "status"]
    list_filter = ["tenant", "status", "plan"]
    search_fields = ["member__member_code", "member__full_name"]
    readonly_fields = [field.name for field in Membership._meta.fields]
