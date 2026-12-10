from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import LoginActivity, User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ['username', 'email', 'first_name', 'last_name', 'role', 'is_active']
    list_filter = ['role', 'is_active', 'is_staff', 'is_superuser']
    fieldsets = DjangoUserAdmin.fieldsets + (('Gym CMS', {'fields': ('role',)}),)
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ('Gym CMS', {'fields': ('email', 'role')}),
    )


@admin.register(LoginActivity)
class LoginActivityAdmin(admin.ModelAdmin):
    list_display = ['identifier', 'user', 'action', 'ip_address', 'created_at']
    list_filter = ['action', 'created_at']
    search_fields = ['identifier', 'user__username']
    readonly_fields = [field.name for field in LoginActivity._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
