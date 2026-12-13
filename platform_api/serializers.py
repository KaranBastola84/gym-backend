from django.contrib.auth import password_validation
from rest_framework import serializers

from accounts.models import User
from core.models import Tenant


class GymSerializer(serializers.ModelSerializer):
    """A gym as the platform owner sees it."""

    class Meta:
        model = Tenant
        fields = ['id', 'name', 'slug', 'timezone', 'is_active', 'created_at']
        read_only_fields = fields


class GymCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = ['id', 'name', 'slug', 'timezone']
        read_only_fields = ['id']

    def validate_slug(self, value):
        return value.lower()


class PlatformUserSerializer(serializers.ModelSerializer):
    """One account, shown with its gym."""

    gym = serializers.IntegerField(source='tenant_id', read_only=True, allow_null=True)
    gym_name = serializers.CharField(source='tenant.name', read_only=True, default=None)

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'role',
            'is_active',
            'is_superuser',
            'gym',
            'gym_name',
            'last_login',
            'date_joined',
        ]
        read_only_fields = fields


class GymAdminCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, style={'input_type': 'password'})

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'password',
            'role',
            'is_active',
            'last_login',
            'date_joined',
        ]
        read_only_fields = ['id', 'role', 'is_active', 'last_login', 'date_joined']

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value
