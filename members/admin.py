from django.contrib import admin

from .models import Member


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    list_display = ["member_code", "full_name", "phone", "tenant", "join_date", "archived_at"]
    list_filter = ["tenant", "gender", "archived_at"]
    search_fields = ["member_code", "full_name", "phone"]
    readonly_fields = ["member_code", "created_at", "updated_at"]
