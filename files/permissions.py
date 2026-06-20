from rest_framework import permissions


class IsOwnerOrAdmin(permissions.BasePermission):
    """Object-level access: only the owner (or staff) may act on a file."""

    def has_object_permission(self, request, view, obj):
        return request.user.is_staff or obj.owner_id == request.user.id
