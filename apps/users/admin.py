# myapp/admin.py

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import CustomUser
from django.utils.translation import gettext_lazy as _

class CustomUserAdmin(BaseUserAdmin):
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        (_('Información Personal'), {'fields': ('first_name', 'last_name', 'telefono', 'direccion')}),
        (_('Permisos'), {'fields': ('is_active', 'is_staff', 'is_superuser', 'role', 'groups', 'user_permissions')}),
        (_('Fechas importantes'), {'fields': ('last_login',)}),
        (_('Información de migración'), {'fields': ('old_id', 'is_old_user', 'password_is_migrated')}),
        (_('Delegación'), {'fields': ('delegation',)}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password1', 'password2', 'role'),
        }),
    )
    list_display = ('email', 'first_name', 'last_name', 'role', 'delegation', 'telefono', 'is_old_user', 'password_is_migrated', 'is_staff', 'is_active')
    search_fields = ('email', 'first_name', 'last_name', 'telefono')
    list_filter = ('role', 'delegation', 'is_old_user', 'password_is_migrated', 'is_staff', 'is_active')
    ordering = ('email',)

admin.site.register(CustomUser, CustomUserAdmin)
