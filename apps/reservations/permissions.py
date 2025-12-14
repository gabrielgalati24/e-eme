
from rest_framework import permissions
from apps.users.models import CustomUser

class IsOwnerOrAdmin(permissions.BasePermission):
    """
    Permite el acceso solo al propietario del objeto o a los administradores.
    """

    def has_object_permission(self, request, view, obj):
        # Los administradores tienen acceso completo
        if request.user.is_staff or request.user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]:
            return True
        # Solo el propietario tiene permiso
        return obj.user == request.user
