from django.contrib import admin

from .models import Attendance


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ['member', 'date', 'check_in_at', 'check_out_at', 'method']
    list_filter = ['tenant', 'method', 'date']
    search_fields = ['member__member_code', 'member__full_name', 'member__phone']
    readonly_fields = [field.name for field in Attendance._meta.fields]

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
