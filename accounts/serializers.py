from datetime import timedelta

from django.contrib.auth import password_validation
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import LoginActivity, User

MAX_FAILED_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


class UserSerializer(serializers.ModelSerializer):
    """Profile data. Role and status are controlled by admins only."""

    tenant_slug = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_tenant_slug(self, obj):
        return obj.tenant.slug if obj.tenant_id else None

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "is_superuser",
            "last_login",
            "date_joined",
            "tenant_slug",
        ]
        read_only_fields = [
            "id",
            "username",
            "role",
            "is_active",
            "is_superuser",
            "last_login",
            "date_joined",
            "tenant_slug",
        ]


class StaffSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "last_login",
            "date_joined",
        ]
        read_only_fields = ["id", "last_login", "date_joined"]


class StaffCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta(StaffSerializer.Meta):
        fields = [*StaffSerializer.Meta.fields, "password"]

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value


class StaffUpdateSerializer(StaffSerializer):
    pass


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(
        max_length=150,
        help_text="Username or email address of the account.",
    )
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate(self, attrs):
        username = attrs["username"].strip()
        error = None
        with transaction.atomic():
            user = (
                User.objects.select_for_update().filter(username__iexact=username).first()
                or User.objects.select_for_update().filter(email__iexact=username).first()
            )
            self.user = user
            if user is None:
                error = serializers.ValidationError(
                    "Invalid username/email or password.", code="invalid_credentials"
                )
            else:
                error = self._check_password(user, attrs["password"])
                if error is None:
                    attrs["user"] = user
        if error is not None:
            raise error
        return attrs

    def _check_password(self, user, password):
        """Check the password and lock the account after repeated failures (FR-05)."""
        now = timezone.now()
        if user.locked_until is not None:
            if user.locked_until > now:
                return serializers.ValidationError(
                    "Too many failed attempts. This account is locked for a short time.",
                    code="account_locked",
                )
            # Lock has expired: start with a clean count.
            user.locked_until = None
            user.failed_login_attempts = 0
            user.save(update_fields=["locked_until", "failed_login_attempts"])
        if not user.check_password(password):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= MAX_FAILED_LOGIN_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                user.failed_login_attempts = 0
                user.save(update_fields=["locked_until", "failed_login_attempts"])
                return serializers.ValidationError(
                    "Too many failed attempts. This account is locked for a short time.",
                    code="account_locked",
                )
            user.save(update_fields=["failed_login_attempts"])
            return serializers.ValidationError(
                "Invalid username/email or password.", code="invalid_credentials"
            )
        if not user.is_active:
            return serializers.ValidationError(
                "This account has been deactivated.", code="inactive"
            )
        if user.failed_login_attempts or user.locked_until is not None:
            user.failed_login_attempts = 0
            user.locked_until = None
            user.save(update_fields=["failed_login_attempts", "locked_until"])
        return None


class LoginResponseSerializer(serializers.Serializer):
    token = serializers.CharField()
    user = UserSerializer()


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_old_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value):
        password_validation.validate_password(value, self.context["request"].user)
        return value

    def validate(self, attrs):
        if attrs["old_password"] == attrs["new_password"]:
            raise serializers.ValidationError(
                {"new_password": "The new password must be different from the current one."}
            )
        return attrs


class PasswordResetSerializer(serializers.Serializer):
    """Used by an admin to set a new password for a staff account (FR-03)."""

    new_password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate_new_password(self, value):
        password_validation.validate_password(value)
        return value


class LoginActivitySerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", default=None, read_only=True)

    class Meta:
        model = LoginActivity
        fields = [
            "id",
            "username",
            "identifier",
            "action",
            "ip_address",
            "user_agent",
            "created_at",
        ]
        read_only_fields = fields
