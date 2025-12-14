# apps/users/views.py

from rest_framework import generics, viewsets, status
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework import permissions
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAdminUser
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters

from django.contrib.auth.models import Permission
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.utils.encoding import force_str, force_bytes
from django.conf import settings
import secrets
import string
from utils.resend_email import send_email_with_resend

from .serializers import (
    UserRegistrationSerializer,
    CustomTokenObtainPairSerializer,
    CustomUserSerializer,
    UserPermissionUpdateSerializer,
    PasswordSetupRequestSerializer,
    PasswordSetupConfirmSerializer,
    ExistingUserRegistrationSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    UserMeSerializer,
)
from .decorators import is_admin_user
from .models import PasswordResetToken

from apps.delegation.models import Delegation
from apps.reservations.models import Reservation, ReservationPayment
from apps.reservations.serializers import (
    ReservationSerializer,
    ReservationPaymentSerializer
)

CustomUser = get_user_model()


class StandardResultsSetPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 100


class IsAdminOrSuperAdmin(permissions.BasePermission):
    """
    Permiso personalizado para permitir solo a usuarios con rol ADMIN, SUPER_ADMIN o is_superuser.
    """    
    def has_permission(self, request, view):
        return (
            request.user and
            request.user.is_authenticated and
            (request.user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN] or request.user.is_superuser)
        )


class UserRegistrationView(generics.CreateAPIView):
    """
    Registro de usuarios. Si el usuario ya existe, envía email para restablecer contraseña.
    """
    serializer_class = UserRegistrationSerializer
    permission_classes = [AllowAny]
    
    def create(self, request, *args, **kwargs):
        email = request.data.get('email')
        
        # Verificar si el usuario ya existe
        if email and CustomUser.objects.filter(email=email).exists():
            return Response({
                'errors': {
                    'email': ['Ya existe un usuario con este correo electrónico.']
                },
                'detail': 'Si olvidaste tu contraseña, utiliza el flujo de restablecimiento o /users/register/existing/. '
            }, status=status.HTTP_400_BAD_REQUEST)
        
        # Si no existe, proceder con el registro normal
        return super().create(request, *args, **kwargs)
    
    def _send_password_reset_email(self, user):
        """Envía un email al usuario existente para restablecer su contraseña"""
        try:
            # Invalidar tokens anteriores
            PasswordResetToken.objects.filter(user=user, is_used=False).update(is_used=True)
            
            # Generar token seguro personalizado
            token = self._generate_secure_token()
            
            # Crear registro de token
            PasswordResetToken.objects.create(user=user, token=token)
            
            # Construir URL del frontend
            frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
            reset_url = f"{frontend_url}/auth/reset-password/{token}/"
            
            # Nombre del sitio
            site_name = getattr(settings, 'SITE_NAME', 'E-Vans')
            user_name = user.first_name or user.email
            
            # Contexto para el email
            subject = f'Restablece tu contraseña - {site_name}'
            
            # HTML hardcodeado
            html_message = f"""
            <!DOCTYPE html>
            <html lang="es">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>{subject}</title>
                <style>
                    body {{
                        font-family: Arial, sans-serif;
                        line-height: 1.6;
                        color: #333;
                        max-width: 600px;
                        margin: 0 auto;
                        padding: 20px;
                    }}
                    .header {{
                        background-color: #c95678;
                        color: white;
                        padding: 20px;
                        text-align: center;
                        border-radius: 8px 8px 0 0;
                    }}
                    .content {{
                        background-color: #ffffff;
                        padding: 30px;
                        border: 1px solid #dee2e6;
                    }}
                    .button {{
                        display: inline-block;
                        background-color: #c95678;
                        color: white;
                        padding: 12px 24px;
                        text-decoration: none;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                    .footer {{
                        background-color: #f8f9fa;
                        padding: 20px;
                        text-align: center;
                        font-size: 14px;
                        color: #6c757d;
                        border-radius: 0 0 8px 8px;
                    }}
                    .info {{
                        background-color: #fff3cd;
                        border: 1px solid #ffeeba;
                        color: #856404;
                        padding: 15px;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                </style>
            </head>
            <body>
                <div class="header">
                    <h1>{site_name}</h1>
                    <h2>Restablece tu contraseña</h2>
                </div>
                
                <div class="content">
                    <p>Hola {user_name},</p>
                    
                    <p>Hemos recibido una solicitud para restablecer la contraseña de tu cuenta en {site_name}.</p>
                    
                    <div class="info">
                        <strong>¿No solicitaste este cambio?</strong><br>
                        Si no solicitaste restablecer tu contraseña, puedes ignorar este email. Tu contraseña no será cambiada.
                    </div>
                    
                    <p>Para restablecer tu contraseña, haz clic en el siguiente botón:</p>
                    
                    <div style="text-align: center;">
                        <a href="{reset_url}" class="button">Restablecer Contraseña</a>
                    </div>
                    
                    <p>O copia y pega este enlace en tu navegador:</p>
                    <p style="word-break: break-all; background-color: #f8f9fa; padding: 10px; border-radius: 5px;">
                        {reset_url}
                    </p>
                    
                    <p><strong>Importante:</strong> Este enlace es válido por 24 horas.</p>
                    
                    <p>Si tienes algún problema o necesitas ayuda, no dudes en contactar con nuestro equipo de soporte.</p>
                    
                    <p>Saludos,<br>El equipo de {site_name}</p>
                </div>
                
                <div class="footer">
                    <p>Este es un correo automático, por favor no respondas a este mensaje.</p>
                    <p>&copy; {site_name} - Todos los derechos reservados</p>
                </div>
            </body>
            </html>
            """
            
            # Mensaje de texto plano
            plain_message = f"""
            Hola {user_name},

            Hemos recibido una solicitud para restablecer la contraseña de tu cuenta en {site_name}.

            Para restablecer tu contraseña, haz clic en el siguiente enlace:
            {reset_url}

            Este enlace es válido por 24 horas.

            Si no solicitaste este cambio, puedes ignorar este email.

            Si tienes algún problema, no dudes en contactar con nuestro equipo de soporte.

            Saludos,
            El equipo de {site_name}
            """
            
            # Enviar email
            send_email_with_resend(
                to_email=user.email,
                subject=subject,
                html_content=html_message,
                user_id=user.id
            )
            
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error enviando email de restablecimiento de contraseña para usuario {user.email}: {str(e)}")
    
    def _generate_secure_token(self):
        """Genera un token seguro de 32 caracteres"""
        alphabet = string.ascii_letters + string.digits
        return ''.join(secrets.choice(alphabet) for _ in range(32))


class CustomTokenObtainPairView(TokenObtainPairView):
    """
    Obtención de tokens JWT con campos personalizados.
    """
    serializer_class = CustomTokenObtainPairSerializer


class UserViewSet(viewsets.ModelViewSet):
    """
    Vista CRUD de usuarios, con endpoint adicional para editar permisos.
    """
    queryset = CustomUser.objects.all()
    serializer_class = CustomUserSerializer
    pagination_class = StandardResultsSetPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['role']
    search_fields = ['first_name', 'last_name', 'email', 'username', 'telefono']

    def get_permissions(self):
        """Asigna permisos basados en la acción."""
        if self.action in ["create", "destroy", "edit_permissions"]:
            return [IsAdminOrSuperAdmin()]
        
        # Para update, un usuario puede editarse a sí mismo, o un admin puede editar a otros
        if self.action in ["update", "partial_update"]:
            return [IsAuthenticated()]

        return [IsAuthenticated()]

    def get_queryset(self):
        queryset = CustomUser.objects.all()
        
        # Filtro por tipo de usuario específico
        user_type = self.request.query_params.get("user_type")
        if user_type:
            queryset = queryset.filter(role=user_type)
        
        # Filtro para excluir roles específicos
        exclude_roles = self.request.query_params.get("exclude_roles")
        if exclude_roles:
            roles_to_exclude = [role.strip() for role in exclude_roles.split(',')]
            queryset = queryset.exclude(role__in=roles_to_exclude)
        
        return queryset
    
    def check_admin_permissions(self, user):
        """Verifica si el usuario autenticado tiene permisos de administrador."""
        return is_admin_user(user)

    def create(self, request, *args, **kwargs):
        """Crea un usuario. Solo permitido para administradores."""
        return super().create(request, *args, **kwargs)
    
    def update(self, request, *args, **kwargs):
        """Solo usuarios con permisos de administrador pueden actualizar otros usuarios."""
        target_user = self.get_object()
        
        if request.user == target_user:
            return super().update(request, *args, **kwargs)
        
        if not self.check_admin_permissions(request.user):
            return Response(
                {"error": "Acceso denegado. Solo puedes actualizar tu propio perfil o necesitas permisos de administrador."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)
    
    def destroy(self, request, *args, **kwargs):
        """Elimina un usuario. Solo permitido para administradores."""
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"], url_path="edit-permissions")
    def edit_permissions(self, request, pk=None):
        """Asigna/quita permisos al usuario especificado. Solo para administradores."""
        
        user = self.get_object()
        serializer = UserPermissionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        add_perms = serializer.validated_data.get("add_permissions", [])
        remove_perms = serializer.validated_data.get("remove_permissions", [])

        for codename in add_perms:
            try:
                perm = Permission.objects.get(codename=codename)
                user.user_permissions.add(perm)
            except Permission.DoesNotExist:
                return Response(
                    {"error": f'El permiso "{codename}" no existe en el sistema.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        for codename in remove_perms:
            try:
                perm = Permission.objects.get(codename=codename)
                user.user_permissions.remove(perm)
            except Permission.DoesNotExist:
                return Response(
                    {"error": f'El permiso "{codename}" no existe en el sistema.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        user.save()
        return Response(
            {"detail": "Permisos actualizados correctamente."},
            status=status.HTTP_200_OK,
        )


class UserMeView(APIView):
    """
    Vista optimizada para obtener datos del usuario autenticado.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserMeSerializer(request.user)
        return Response(serializer.data, status=status.HTTP_200_OK)


class CurrentUserView(APIView):
    """Vista para obtener datos del usuario actual, sus reservas y sus pagos."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user_serializer = CustomUserSerializer(request.user)
        reservations = Reservation.objects.filter(user=request.user).order_by("-created_at")
        reservations_serializer = ReservationSerializer(reservations, many=True)
        
        payments = ReservationPayment.objects.filter(
            reservation__user=request.user
        ).order_by("-payment_date")
        payments_serializer = ReservationPaymentSerializer(payments, many=True)
        
        return Response({
            "user": user_serializer.data, 
            "reservations": reservations_serializer.data,
            "payments": payments_serializer.data
        })


class PasswordSetupRequestView(APIView):
    """Vista para solicitar configuración de contraseña para usuarios migrados."""
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordSetupRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        email = serializer.validated_data['email']
        user = CustomUser.objects.get(email=email)
        
        self._send_password_setup_email(user)
        
        return Response({
            'message': 'Se ha enviado un correo electrónico con instrucciones para configurar tu contraseña.',
            'detail': 'Revisa tu bandeja de entrada y sigue las instrucciones.'
        }, status=status.HTTP_200_OK)
    
    def _send_password_setup_email(self, user):
        """Envía un email al usuario migrado para configurar su nueva contraseña"""
        try:
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            
            frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
            reset_url = f"{frontend_url}/auth/setup-password/{uid}/{token}/"
            
            # Nombre del sitio
            site_name = getattr(settings, 'SITE_NAME', 'E-Vans')
            user_name = user.first_name or user.email
            
            # Contexto para el email
            subject = f'Configura tu nueva contraseña - {site_name}'
            
            # HTML hardcodeado
            html_message = f"""
            <!DOCTYPE html>
            <html lang="es">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>{subject}</title>
                <style>
                    body {{
                        font-family: Arial, sans-serif;
                        line-height: 1.6;
                        color: #333;
                        max-width: 600px;
                        margin: 0 auto;
                        padding: 20px;
                    }}
                    .header {{
                        background-color: #28a745;
                        color: white;
                        padding: 20px;
                        text-align: center;
                        border-radius: 8px 8px 0 0;
                    }}
                    .content {{
                        background-color: #ffffff;
                        padding: 30px;
                        border: 1px solid #dee2e6;
                    }}
                    .button {{
                        display: inline-block;
                        background-color: #28a745;
                        color: white;
                        padding: 12px 24px;
                        text-decoration: none;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                    .footer {{
                        background-color: #f8f9fa;
                        padding: 20px;
                        text-align: center;
                        font-size: 14px;
                        color: #6c757d;
                        border-radius: 0 0 8px 8px;
                    }}
                    .info {{
                        background-color: #d1ecf1;
                        border: 1px solid #bee5eb;
                        color: #0c5460;
                        padding: 15px;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                </style>
            </head>
            <body>
                <div class="header">
                    <h1>{site_name}</h1>
                    <h2>¡Bienvenido!</h2>
                </div>
                
                <div class="content">
                    <p>Hola {user_name},</p>
                    
                    <p>Bienvenido a {site_name}. Como usuario migrado de nuestro sistema anterior, necesitas configurar una nueva contraseña para mayor seguridad.</p>
                    
                    <div class="info">
                        <strong>¿Por qué necesito una nueva contraseña?</strong><br>
                        Para proteger tu cuenta y garantizar la máxima seguridad, todos los usuarios migrados deben establecer una nueva contraseña.
                    </div>
                    
                    <p>Para configurar tu nueva contraseña, haz clic en el siguiente botón:</p>
                    
                    <div style="text-align: center;">
                        <a href="{reset_url}" class="button">Configurar Nueva Contraseña</a>
                    </div>
                    
                    <p>O copia y pega este enlace en tu navegador:</p>
                    <p style="word-break: break-all; background-color: #f8f9fa; padding: 10px; border-radius: 5px;">
                        {reset_url}
                    </p>
                    
                    <p><strong>Importante:</strong> Este enlace es válido por 24 horas.</p>
                    
                    <p>Una vez que configures tu nueva contraseña, podrás acceder a tu cuenta con normalidad y disfrutar de todas las funcionalidades.</p>
                    
                    <p>Si tienes algún problema o necesitas ayuda, no dudes en contactar con nuestro equipo de soporte.</p>
                    
                    <p>Saludos,<br>El equipo de {site_name}</p>
                </div>
                
                <div class="footer">
                    <p>Este es un correo automático, por favor no respondas a este mensaje.</p>
                    <p>&copy; {site_name} - Todos los derechos reservados</p>
                </div>
            </body>
            </html>
            """
            
            # Mensaje de texto plano
            plain_message = f"""
            Hola {user_name},

            Bienvenido a {site_name}. Como usuario migrado de nuestro sistema anterior, necesitas configurar una nueva contraseña para mayor seguridad.

            Para configurar tu nueva contraseña, haz clic en el siguiente enlace:
            {reset_url}

            Este enlace es válido por 24 horas.

            Una vez que configures tu nueva contraseña, podrás acceder a tu cuenta con normalidad.

            Si tienes algún problema, no dudes en contactar con nuestro equipo de soporte.

            Saludos,
            El equipo de {site_name}
            """
            
            # Enviar email
            success, error = send_email_with_resend(
                to_email=user.email,
                subject=subject,
                html_content=html_message,
                user_id=user.id
            )
            
            if not success:
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Error enviando email de configuración de contraseña para usuario {user.email}: {error}")
                
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error enviando email de configuración de contraseña para usuario {user.email}: {str(e)}")


class PasswordSetupConfirmView(APIView):
    """Vista para confirmar la configuración de nueva contraseña usando token."""
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordSetupConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        uid = serializer.validated_data['uid']
        token = serializer.validated_data['token']
        new_password = serializer.validated_data['new_password']
        
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = CustomUser.objects.get(pk=user_id)
        except (TypeError, ValueError, OverflowError, CustomUser.DoesNotExist):
            return Response({
                'error': 'Token inválido o expirado.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        if not user.is_old_user:
            return Response({
                'error': 'Este usuario no es un usuario migrado.'
            }, status=status.HTTP_400_BAD_REQUEST)
            
        if user.password_is_migrated:
            return Response({
                'error': 'Este usuario ya ha configurado su contraseña.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        if not default_token_generator.check_token(user, token):
            return Response({
                'error': 'Token inválido o expirado.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        user.set_password(new_password)
        user.password_is_migrated = True
        user.save()
        
        return Response({
            'message': 'Contraseña configurada exitosamente.',
            'detail': 'Ya puedes iniciar sesión con tu nueva contraseña.'
        }, status=status.HTTP_200_OK)


class PasswordSetupStatusView(APIView):
    """Vista para verificar el estado de configuración de contraseña usando token."""
    permission_classes = [AllowAny]

    def get(self, request, uid, token):
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = CustomUser.objects.get(pk=user_id)
        except (TypeError, ValueError, OverflowError, CustomUser.DoesNotExist):
            return Response({
                'valid': False,
                'error': 'Token inválido o expirado.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        if not user.is_old_user or user.password_is_migrated:
            return Response({
                'valid': False,
                'error': 'Este enlace ya no es válido.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        if not default_token_generator.check_token(user, token):
            return Response({
                'valid': False,
                'error': 'Token inválido o expirado.'
            }, status=status.HTTP_400_BAD_REQUEST)
        
        return Response({
            'valid': True,
            'user_email': user.email,
            'user_name': f"{user.first_name} {user.last_name}".strip() or user.email
        }, status=status.HTTP_200_OK)


class ExistingUserRegistrationView(APIView):
    """Vista para manejar cuando un usuario existente intenta registrarse nuevamente."""
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ExistingUserRegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        email = serializer.validated_data['email']
        user = CustomUser.objects.get(email=email)
        
        self._send_password_reset_email(user)
        
        return Response({
            'user_exists': True,
            'message': 'Ya existe una cuenta con este email.',
            'detail': 'Se ha enviado un correo electrónico con instrucciones para restablecer tu contraseña.',
            'action': 'password_reset_sent'
        }, status=status.HTTP_200_OK)
    
    def _send_password_reset_email(self, user):
        """Envía un email al usuario existente para restablecer su contraseña"""
        try:
            # Invalidar tokens anteriores
            PasswordResetToken.objects.filter(user=user, is_used=False).update(is_used=True)
            
            # Generar token seguro personalizado
            token = self._generate_secure_token()
            
            # Crear registro de token
            PasswordResetToken.objects.create(user=user, token=token)
            
            # Construir URL del frontend
            frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
            reset_url = f"{frontend_url}/auth/reset-password/{token}/"
            
            # Nombre del sitio
            site_name = getattr(settings, 'SITE_NAME', 'E-Vans')
            user_name = user.first_name or user.email
            
            # Contexto para el email
            subject = f'Restablece tu contraseña - {site_name}'
            
            # HTML hardcodeado
            html_message = f"""
            <!DOCTYPE html>
            <html lang="es">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>{subject}</title>
                <style>
                    body {{
                        font-family: Arial, sans-serif;
                        line-height: 1.6;
                        color: #333;
                        max-width: 600px;
                        margin: 0 auto;
                        padding: 20px;
                    }}
                    .header {{
                        background-color: #dc3545;
                        color: white;
                        padding: 20px;
                        text-align: center;
                        border-radius: 8px 8px 0 0;
                    }}
                    .content {{
                        background-color: #ffffff;
                        padding: 30px;
                        border: 1px solid #dee2e6;
                    }}
                    .button {{
                        display: inline-block;
                        background-color: #dc3545;
                        color: white;
                        padding: 12px 24px;
                        text-decoration: none;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                    .footer {{
                        background-color: #f8f9fa;
                        padding: 20px;
                        text-align: center;
                        font-size: 14px;
                        color: #6c757d;
                        border-radius: 0 0 8px 8px;
                    }}
                    .info {{
                        background-color: #fff3cd;
                        border: 1px solid #ffeeba;
                        color: #856404;
                        padding: 15px;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                </style>
            </head>
            <body>
                <div class="header">
                    <h1>{site_name}</h1>
                    <h2>Restablece tu contraseña</h2>
                </div>
                
                <div class="content">
                    <p>Hola {user_name},</p>
                    
                    <p>Hemos recibido una solicitud para restablecer la contraseña de tu cuenta en {site_name}.</p>
                    
                    <div class="info">
                        <strong>¿No solicitaste este cambio?</strong><br>
                        Si no solicitaste restablecer tu contraseña, puedes ignorar este email. Tu contraseña no será cambiada.
                    </div>
                    
                    <p>Para restablecer tu contraseña, haz clic en el siguiente botón:</p>
                    
                    <div style="text-align: center;">
                        <a href="{reset_url}" class="button">Restablecer Contraseña</a>
                    </div>
                    
                    <p>O copia y pega este enlace en tu navegador:</p>
                    <p style="word-break: break-all; background-color: #f8f9fa; padding: 10px; border-radius: 5px;">
                        {reset_url}
                    </p>
                    
                    <p><strong>Importante:</strong> Este enlace es válido por 24 horas.</p>
                    
                    <p>Si tienes algún problema o necesitas ayuda, no dudes en contactar con nuestro equipo de soporte.</p>
                    
                    <p>Saludos,<br>El equipo de {site_name}</p>
                </div>
                
                <div class="footer">
                    <p>Este es un correo automático, por favor no respondas a este mensaje.</p>
                    <p>&copy; {site_name} - Todos los derechos reservados</p>
                </div>
            </body>
            </html>
            """
            
            # Mensaje de texto plano
            plain_message = f"""
            Hola {user_name},

            Hemos recibido una solicitud para restablecer la contraseña de tu cuenta en {site_name}.

            Para restablecer tu contraseña, haz clic en el siguiente enlace:
            {reset_url}

            Este enlace es válido por 24 horas.

            Si no solicitaste este cambio, puedes ignorar este email.

            Si tienes algún problema, no dudes en contactar con nuestro equipo de soporte.

            Saludos,
            El equipo de {site_name}
            """
            
            # Enviar email
            send_email_with_resend(
                to_email=user.email,
                subject=subject,
                html_content=html_message
            )
            
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error enviando email de restablecimiento de contraseña para usuario {user.email}: {str(e)}")
    
    def _generate_secure_token(self):
        """Genera un token seguro de 32 caracteres"""
        alphabet = string.ascii_letters + string.digits
        return ''.join(secrets.choice(alphabet) for _ in range(32))


class PasswordResetRequestView(APIView):
    """Vista para solicitar restablecimiento de contraseña para usuarios existentes."""
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        email = serializer.validated_data['email']
        user = CustomUser.objects.get(email=email)
        
        self._send_password_reset_email(user)
        
        return Response({
            'message': 'Se ha enviado un correo electrónico con instrucciones para restablecer tu contraseña.',
            'detail': 'Revisa tu bandeja de entrada y sigue las instrucciones.'
        }, status=status.HTTP_200_OK)
    
    def _send_password_reset_email(self, user):
        """Envía un email para restablecer contraseña"""
        try:
            # Invalidar tokens anteriores
            PasswordResetToken.objects.filter(user=user, is_used=False).update(is_used=True)
            
            # Generar token seguro personalizado
            token = self._generate_secure_token()
            
            # Crear registro de token
            PasswordResetToken.objects.create(user=user, token=token)
            
            # Construir URL del frontend
            frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
            reset_url = f"{frontend_url}/auth/reset-password/{token}/"
            
            # Nombre del sitio
            site_name = getattr(settings, 'SITE_NAME', 'E-Vans')
            user_name = user.first_name or user.email
            
            # Contexto para el email
            subject = f'Restablece tu contraseña - {site_name}'
            
            # HTML hardcodeado
            html_message = f"""
            <!DOCTYPE html>
            <html lang="es">
            <head>
                <meta charset="UTF-8">
                <meta name="viewport" content="width=device-width, initial-scale=1.0">
                <title>{subject}</title>
                <style>
                    body {{
                        font-family: Arial, sans-serif;
                        line-height: 1.6;
                        color: #333;
                        max-width: 600px;
                        margin: 0 auto;
                        padding: 20px;
                    }}
                    .header {{
                        background-color: #dc3545;
                        color: white;
                        padding: 20px;
                        text-align: center;
                        border-radius: 8px 8px 0 0;
                    }}
                    .content {{
                        background-color: #ffffff;
                        padding: 30px;
                        border: 1px solid #dee2e6;
                    }}
                    .button {{
                        display: inline-block;
                        background-color: #dc3545;
                        color: white;
                        padding: 12px 24px;
                        text-decoration: none;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                    .footer {{
                        background-color: #f8f9fa;
                        padding: 20px;
                        text-align: center;
                        font-size: 14px;
                        color: #6c757d;
                        border-radius: 0 0 8px 8px;
                    }}
                    .info {{
                        background-color: #fff3cd;
                        border: 1px solid #ffeeba;
                        color: #856404;
                        padding: 15px;
                        border-radius: 5px;
                        margin: 20px 0;
                    }}
                </style>
            </head>
            <body>
                <div class="header">
                    <h1>{site_name}</h1>
                    <h2>Restablece tu contraseña</h2>
                </div>
                
                <div class="content">
                    <p>Hola {user_name},</p>
                    
                    <p>Hemos recibido una solicitud para restablecer la contraseña de tu cuenta en {site_name}.</p>
                    
                    <div class="info">
                        <strong>¿No solicitaste este cambio?</strong><br>
                        Si no solicitaste restablecer tu contraseña, puedes ignorar este email. Tu contraseña no será cambiada.
                    </div>
                    
                    <p>Para restablecer tu contraseña, haz clic en el siguiente botón:</p>
                    
                    <div style="text-align: center;">
                        <a href="{reset_url}" class="button">Restablecer Contraseña</a>
                    </div>
                    
                    <p>O copia y pega este enlace en tu navegador:</p>
                    <p style="word-break: break-all; background-color: #f8f9fa; padding: 10px; border-radius: 5px;">
                        {reset_url}
                    </p>
                    
                    <p><strong>Importante:</strong> Este enlace es válido por 24 horas.</p>
                    
                    <p>Si tienes algún problema o necesitas ayuda, no dudes en contactar con nuestro equipo de soporte.</p>
                    
                    <p>Saludos,<br>El equipo de {site_name}</p>
                </div>
                
                <div class="footer">
                    <p>Este es un correo automático, por favor no respondas a este mensaje.</p>
                    <p>&copy; {site_name} - Todos los derechos reservados</p>
                </div>
            </body>
            </html>
            """
            
            # Mensaje de texto plano
            plain_message = f"""
            Hola {user_name},

            Hemos recibido una solicitud para restablecer la contraseña de tu cuenta en {site_name}.

            Para restablecer tu contraseña, haz clic en el siguiente enlace:
            {reset_url}

            Este enlace es válido por 24 horas.

            Si no solicitaste este cambio, puedes ignorar este email.

            Si tienes algún problema, no dudes en contactar con nuestro equipo de soporte.

            Saludos,
            El equipo de {site_name}
            """
            
            # Enviar email
            send_email_with_resend(
                to_email=user.email,
                subject=subject,
                html_content=html_message
            )
            
        except Exception as e:
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error enviando email de restablecimiento de contraseña para usuario {user.email}: {str(e)}")
    
    def _generate_secure_token(self):
        """Genera un token seguro de 32 caracteres"""
        alphabet = string.ascii_letters + string.digits
        return ''.join(secrets.choice(alphabet) for _ in range(32))


class PasswordResetConfirmView(APIView):
    """Vista para confirmar el restablecimiento de contraseña usando token personalizado."""
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        token = serializer.validated_data['token']
        new_password = serializer.validated_data['new_password']
        
        try:
            reset_token = PasswordResetToken.objects.get(
                token=token,
                is_used=False
            )
            
            if reset_token.is_expired():
                return Response({
                    'error': 'El token ha expirado. Solicita un nuevo enlace de restablecimiento.'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            # Marcar token como usado
            reset_token.is_used = True
            reset_token.save()
            
            # Actualizar contraseña del usuario
            user = reset_token.user
            user.set_password(new_password)
            user.password_is_migrated = True
            user.save()
            
            return Response({
                'message': 'Contraseña restablecida exitosamente.',
                'detail': 'Ya puedes iniciar sesión con tu nueva contraseña.'
            }, status=status.HTTP_200_OK)
            
        except PasswordResetToken.DoesNotExist:
            return Response({
                'error': 'Token inválido o ya utilizado.'
            }, status=status.HTTP_400_BAD_REQUEST)


class PasswordResetStatusView(APIView):
    """Vista para verificar el estado del token de restablecimiento de contraseña."""
    permission_classes = [AllowAny]

    def get(self, request, token):
        try:
            reset_token = PasswordResetToken.objects.get(
                token=token,
                is_used=False
            )
            
            if reset_token.is_expired():
                return Response({
                    'valid': False,
                    'error': 'El token ha expirado.'
                }, status=status.HTTP_400_BAD_REQUEST)
            
            user = reset_token.user
            return Response({
                'valid': True,
                'user_email': user.email,
                'user_name': f"{user.first_name} {user.last_name}".strip() or user.email
            }, status=status.HTTP_200_OK)
            
        except PasswordResetToken.DoesNotExist:
            return Response({
                'valid': False,
                'error': 'Token inválido o ya utilizado.'
            }, status=status.HTTP_400_BAD_REQUEST)