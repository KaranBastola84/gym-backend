from django.contrib.auth import password_validation
from rest_framework import serializers

from .models import LoginActivity, User


class UserSerializer(serializers.ModelSerializer):
    """Profile data. Role and status are controlled by admins only."""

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
            'last_login',
            'date_joined',
        ]
        read_only_fields = ['id', 'username', 'role', 'is_active', 'last_login', 'date_joined']


class StaffSerializer(serializers.ModelSerializer):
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
            'last_login',
            'date_joined',
        ]
        read_only_fields = ['id', 'last_login', 'date_joined']


class StaffCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True)

    class Meta(StaffSerializer.Meta):
        fields = StaffSerializer.Meta.fields + ['password']

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value

    def validate(self, attrs):
        if self.context['request'].user.tenant is None:
            raise serializers.ValidationError(
                'This account is not attached to a tenant.', code='tenant_not_set'
            )
        return attrs

    def create(self, validated_data):
        password = validated_data.pop('password')
        tenant = self.context['request'].user.tenant
        return User.objects.create_user(password=password, tenant=tenant, **validated_data)


class StaffUpdateSerializer(StaffSerializer):
    pass


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(
        max_length=150,
        help_text='Username or email address of the account.',
    )
    password = serializers.CharField(write_only=True, style={'input_type': 'password'})

    def validate(self, attrs):
        username = attrs['username'].strip()
        user = (
            User.objects.filter(username__iexact=username).first()
            or User.objects.filter(email__iexact=username).first()
        )
        self.user = user

        if user is None or not user.check_password(attrs['password']):
            raise serializers.ValidationError(
                'Invalid username/email or password.', code='invalid_credentials'
            )
        if not user.is_active:
            raise serializers.ValidationError(
                'This account has been deactivated.', code='inactive'
            )

        attrs['user'] = user
        return attrs


class LoginResponseSerializer(serializers.Serializer):
    token = serializers.CharField()
    user = UserSerializer()


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, style={'input_type': 'password'})

    def validate_old_password(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('Current password is incorrect.')
        return value

    def validate_new_password(self, value):
        password_validation.validate_password(value, self.context['request'].user)
        return value

    def validate(self, attrs):
        if attrs['old_password'] == attrs['new_password']:
            raise serializers.ValidationError(
                {'new_password': 'The new password must be different from the current one.'}
            )
        return attrs


class PasswordResetSerializer(serializers.Serializer):
    """Used by an admin to set a new password for a staff account (FR-03)."""

    new_password = serializers.CharField(write_only=True, style={'input_type': 'password'})

    def validate_new_password(self, value):
        password_validation.validate_password(value)
        return value


class LoginActivitySerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', default=None, read_only=True)

    class Meta:
        model = LoginActivity
        fields = [
            'id',
            'username',
            'identifier',
            'action',
            'ip_address',
            'user_agent',
            'created_at',
        ]
        read_only_fields = fields