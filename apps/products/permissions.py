from rest_framework import permissions

class CanReadVehicle(permissions.BasePermission):
    """
    Verifica si el usuario tiene el permiso 'products.view_vehicle'.
    """
    def has_permission(self, request, view):
        return request.user.has_perm('products.view_vehicle')

class CanCreateVehicle(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.has_perm('products.add_vehicle')

class CanEditVehicle(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.has_perm('products.change_vehicle')

class CanDeleteVehicle(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.has_perm('products.delete_vehicle')
