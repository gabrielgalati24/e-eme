
from rest_framework import permissions

class CanReadDelegation(permissions.BasePermission):
    def has_permission(self, request, view):
        return True

class CanCreateDelegation(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.has_perm('delegation.can_create_delegation')

class CanEditDelegation(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.has_perm('delegation.can_edit_delegation')

class CanDeleteDelegation(permissions.BasePermission):
    def has_permission(self, request, view):
        return request.user.has_perm('delegation.can_delete_delegation')
