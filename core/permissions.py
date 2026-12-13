from rest_framework.permissions import BasePermission


class IsAdminRole(BasePermission):
    """Allow only admins (role admin or superusers)."""

    message = 'Only admins can perform this action.'

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_admin)


class IsSuperUser(BasePermission):
    """Allow only the platform owner (a Django superuser)."""

    message = 'Only the platform owner can perform this action.'

    def has_permission(self, request, view):
        return bool(
            request.user and request.user.is_authenticated and request.user.is_superuser
        )
