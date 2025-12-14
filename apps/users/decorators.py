# apps/users/decorators.py

from functools import wraps
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.conf import settings
from rest_framework.response import Response
from rest_framework import status


def migrated_user_required(view_func):
    """
    Decorador que verifica si el usuario está marcado como migrado.
    Útil para funcionalidades específicas de usuarios migrados.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Autenticación requerida'}, status=401)
        
        if not request.user.is_old_user:
            return JsonResponse(
                {'error': 'Esta funcionalidad solo está disponible para usuarios migrados'}, 
                status=403
            )
        
        return view_func(request, *args, **kwargs)
    
    return _wrapped_view


def password_setup_required(view_func):
    """
    Decorador que verifica si el usuario migrado necesita configurar su contraseña.
    Redirige al flujo de configuración de contraseña si es necesario.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Autenticación requerida'}, status=401)
        
        if request.user.is_old_user and not request.user.password_is_migrated:
            return JsonResponse({
                'password_setup_required': True,
                'message': 'Necesitas configurar tu nueva contraseña antes de continuar.',
                'redirect_url': getattr(settings, 'FRONTEND_URL', '/') + '/auth/password-setup/'
            }, status=403)
        
        return view_func(request, *args, **kwargs)
    
    return _wrapped_view


def role_required(required_role):
    """
    Decorador que verifica si el usuario tiene el rol requerido.
    
    Args:
        required_role (str): El rol requerido ('admin', 'customer', 'delegation', 'super_admin')
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return JsonResponse({'error': 'Autenticación requerida'}, status=401)
            
            if request.user.role != required_role:
                return JsonResponse({
                    'error': f'Se requiere rol {required_role} para acceder a esta funcionalidad'
                }, status=403)
            
            return view_func(request, *args, **kwargs)
        
        return _wrapped_view
    
    return decorator


def any_role_required(*required_roles):
    """
    Decorador que verifica si el usuario tiene alguno de los roles requeridos.
    
    Args:
        *required_roles: Lista de roles válidos
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return JsonResponse({'error': 'Autenticación requerida'}, status=401)
            
            if request.user.role not in required_roles:
                return JsonResponse({
                    'error': f'Se requiere uno de los siguientes roles: {", ".join(required_roles)}'
                }, status=403)
            
            return view_func(request, *args, **kwargs)
        
        return _wrapped_view
    
    return decorator


def delegation_access_required(view_func):
    """
    Decorador que verifica si el usuario tiene acceso de delegación.
    Permite acceso a usuarios con rol 'delegation' o 'admin' o 'super_admin'.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Autenticación requerida'}, status=401)
        
        allowed_roles = ['delegation', 'admin', 'super_admin']
        if request.user.role not in allowed_roles:
            return JsonResponse({
                'error': 'Acceso denegado. Se requiere rol de delegación o superior.'
            }, status=403)
        
        return view_func(request, *args, **kwargs)
    
    return _wrapped_view


def admin_access_required(view_func):
    """
    Decorador que verifica si el usuario tiene acceso administrativo.
    Permite acceso a usuarios con rol 'admin' o 'super_admin'.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Autenticación requerida'}, status=401)
        
        allowed_roles = ['admin', 'super_admin']
        if request.user.role not in allowed_roles:
            return JsonResponse({
                'error': 'Acceso denegado. Se requiere rol de administrador.'
            }, status=403)
        
        return view_func(request, *args, **kwargs)
    
    return _wrapped_view


def super_admin_access_required(view_func):
    """
    Decorador que verifica si el usuario tiene acceso de super administrador.
    Permite acceso solo a usuarios con rol 'super_admin'.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Autenticación requerida'}, status=401)
        
        if request.user.role != 'super_admin':
            return JsonResponse({
                'error': 'Acceso denegado. Se requiere rol de super administrador.'
            }, status=403)
        
        return view_func(request, *args, **kwargs)
    
    return _wrapped_view


# Funciones auxiliares para verificar permisos
def is_admin_user(user):
    """
    Función auxiliar para verificar si un usuario tiene permisos de administrador.
    Incluye tanto admin como super_admin, además de is_superuser.
    
    Args:
        user: Instancia de CustomUser
    
    Returns:
        bool: True si tiene permisos de administrador
    """
    from apps.users.models import CustomUser
    
    if not user or not user.is_authenticated:
        return False
        
    return (user.is_superuser or 
            user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN])


def is_super_admin_user(user):
    """
    Función auxiliar para verificar si un usuario es super administrador.
    
    Args:
        user: Instancia de CustomUser
    
    Returns:
        bool: True si es super administrador
    """
    from apps.users.models import CustomUser
    
    if not user or not user.is_authenticated:
        return False
        
    return user.role == CustomUser.SUPER_ADMIN or user.is_superuser


def is_delegation_or_higher(user):
    """
    Función auxiliar para verificar si un usuario tiene permisos de delegación o superior.
    
    Args:
        user: Instancia de CustomUser
    
    Returns:
        bool: True si tiene permisos de delegación o superior
    """
    from apps.users.models import CustomUser
    
    if not user or not user.is_authenticated:
        return False
        
    return (user.is_superuser or 
            user.role in [CustomUser.DELEGATION, CustomUser.ADMIN, CustomUser.SUPER_ADMIN])


# Ejemplo de uso en management commands o funciones auxiliares
def check_migrated_user_status(user):
    """
    Función auxiliar para verificar el estado de un usuario migrado.
    
    Args:
        user: Instancia de CustomUser
    
    Returns:
        dict: Información del estado del usuario
    """
    return {
        'is_migrated': user.is_old_user,
        'password_configured': user.password_is_migrated,
        'needs_password_setup': user.is_old_user and not user.password_is_migrated,
        'can_login': not (user.is_old_user and not user.password_is_migrated)
    }


def get_user_migration_stats():
    """
    Función auxiliar para obtener estadísticas de migración de usuarios.
    
    Returns:
        dict: Estadísticas de usuarios migrados
    """
    from apps.users.models import CustomUser
    
    total_users = CustomUser.objects.count()
    migrated_users = CustomUser.objects.filter(is_old_user=True).count()
    configured_users = CustomUser.objects.filter(
        is_old_user=True, 
        password_is_migrated=True
    ).count()
    pending_users = CustomUser.objects.filter(
        is_old_user=True, 
        password_is_migrated=False
    ).count()
    
    return {
        'total_users': total_users,
        'migrated_users': migrated_users,
        'configured_users': configured_users,
        'pending_users': pending_users,
        'configuration_rate': (configured_users / migrated_users * 100) if migrated_users > 0 else 0
    }
