# apps/users/serializers.py

from rest_framework import serializers
from apps.users.models import CustomUser
from apps.delegation.models import Delegation
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework import serializers
from django.contrib.auth.models import Permission
from apps.reservations.models import Reservation  # Importar el modelo Reservation
from django.db.models import Sum # Importar Sum
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.conf import settings
from utils.resend_email import send_email_with_resend

class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=True, min_length=8)
    role = serializers.ChoiceField(choices=CustomUser.ROLE_CHOICES, default=CustomUser.CUSTOMER)
    delegation_id = serializers.IntegerField(write_only=True, required=False, allow_null=True)


    class Meta:
        model = CustomUser
        fields = ('email', 'password', 'first_name', 'last_name', 'telefono', 'direccion', 'role', 'delegation_id')

    def validate(self, attrs):
        role = attrs.get('role')
        
        delegation_id = attrs.get('delegation_id')

        if role == CustomUser.DELEGATION:
            if not delegation_id:
                raise serializers.ValidationError({
                    'delegation_id': 'Este campo es obligatorio para usuarios con rol Delegation.'
                })
            try:
                Delegation.objects.get(id=delegation_id)
            except Delegation.DoesNotExist:
                raise serializers.ValidationError({
                    'delegation_id': 'La Delegación con el ID proporcionado no existe.'
                })
        else:
            if delegation_id:
                raise serializers.ValidationError({
                    'delegation_id': 'Este campo solo es válido para usuarios con rol Delegation.'
                })

        return attrs

    def create(self, validated_data):
        password = validated_data.pop('password')
        delegation_id = validated_data.pop('delegation_id', None)
        
        user = CustomUser(**validated_data)
        user.set_password(password)
        
        if delegation_id:
            delegation = Delegation.objects.get(id=delegation_id)
            user.delegation = delegation
        
        user.save()
        return user

class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    username_field = 'email'  # Agrega esta línea
    origin = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    # Personalizar mensajes de error en español
    default_error_messages = {
        'no_active_account': 'No se encontró una cuenta activa con las credenciales proporcionadas'
    }

    def validate(self, attrs):
        # Obtener email y password
        email = attrs.get('email')
        password = attrs.get('password')
        
        # Buscar usuario por email
        try:
            user = CustomUser.objects.get(email=email)
        except CustomUser.DoesNotExist:
            from rest_framework import exceptions
            raise exceptions.AuthenticationFailed(
                'No se encontró una cuenta activa con las credenciales proporcionadas'
            )
        
        # Verificar si es usuario migrado que necesita crear nueva contraseña
        if user.is_old_user and not user.password_is_migrated:
            # Enviar email para crear nueva contraseña (independientemente de si la contraseña es correcta)
            self._send_password_setup_email(user)
            
            # Lanzar excepción específica para usuarios migrados
            from rest_framework import exceptions
            raise exceptions.ValidationError({
                'password_setup_required': True,
                'message': 'Se ha enviado un correo electrónico con instrucciones para configurar tu nueva contraseña.',
                'detail': 'Como usuario migrado, necesitas crear una nueva contraseña para mayor seguridad.'
            })
        
        # Validar primero las credenciales usando el método padre
        data = super().validate(attrs)
        
        # Obtener el campo origin
        origin = attrs.get('origin')
        
        # Si el origin es "admin", validar que el usuario no sea customer
        if origin == "admin" and self.user.role == CustomUser.CUSTOMER:
            from rest_framework import exceptions
            raise exceptions.PermissionDenied(
                "Los usuarios con rol 'customer' no pueden acceder al panel de administración."
            )
        
        data['role'] = self.user.role
        return data
    
    def _send_password_setup_email(self, user):
        """Envía un email al usuario migrado para configurar su nueva contraseña"""
        try:
            # Generar token seguro
            token = default_token_generator.make_token(user)
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            
            # Construir URL del frontend (ajustar según tu configuración)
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
            # Log del error pero no fallar el proceso
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Error enviando email de configuración de contraseña para usuario {user.email}: {str(e)}")

class UserMeSerializer(serializers.ModelSerializer):
    delegation = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = ['id', 'email', 'first_name', 'last_name', 'role', 'delegation']
        read_only_fields = fields

    def get_delegation(self, obj):
        return obj.delegation.name if obj.delegation else None


class CustomUserSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()
    delegation = serializers.SerializerMethodField()
    delegation_id = serializers.PrimaryKeyRelatedField(
        queryset=Delegation.objects.all(),
        source='delegation',
        required=False,
        allow_null=True
    )
    total_reservations_price = serializers.SerializerMethodField()

    class Meta:
        model = CustomUser
        fields = [
            'id', 
            'email', 
            'first_name', 
            'last_name', 
            'telefono', 
            'role', 
            'delegation', 
            'delegation_id',
            'permissions',
            'total_reservations_price',  # Añadir el nuevo campo
            'is_old_user',  # Añadir campo para identificar usuarios migrados
            'password_is_migrated'  # Añadir campo para saber si ya configuró contraseña
        ]
    
    def validate_role(self, value):
        """
        Solo usuarios con permisos de administrador pueden cambiar roles.
        """
        request = self.context.get('request')
        if not request:
            return value
            
        # Si es una creación o el usuario actual es administrador, permitir cambio de rol
        if self.instance is None:  # Creación
            return value
            
        # Si se está intentando cambiar el rol
        if self.instance.role != value:
            user = request.user
            # Verificar si el usuario tiene permisos de administrador
            if not (user.is_superuser or user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]):
                raise serializers.ValidationError(
                    "Solo los administradores pueden cambiar roles de usuario."
                )
        
        return value
    
    def validate(self, attrs):
        """
        Validaciones adicionales para cambios que requieren permisos especiales.
        """
        request = self.context.get('request')
        if not request or self.instance is None:
            return attrs
            
        user = request.user
        is_admin = user.is_superuser or user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]
        
        # Si se está intentando cambiar la delegación y no es admin
        if 'delegation' in attrs and not is_admin:
            if self.instance.delegation != attrs.get('delegation'):
                raise serializers.ValidationError({
                    'delegation': 'Solo los administradores pueden cambiar la delegación de un usuario.'
                })
        
        return attrs

    def get_permissions(self, obj):
        return obj.user_permissions.values_list('codename', flat=True)
    
    def get_delegation(self, obj):
        return obj.delegation.name if obj.delegation else None
    
    def get_total_reservations_price(self, obj):
        """
        Calcula la suma del total_price de todas las reservas del usuario.
        Solo considera reservas que no estén anuladas.
        """
        total_price = Reservation.objects.filter(
            user=obj
        ).exclude(
            status=Reservation.ANULADA  # Excluir reservas anuladas
        ).aggregate(
            total=Sum('total_price')
        )['total']
        
        return total_price if total_price is not None else 0.00

class PermissionSerializer(serializers.Serializer):
    permissions = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True
    )

class UserPermissionUpdateSerializer(serializers.Serializer):
    add_permissions = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True
    )
    remove_permissions = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True
    )

    def validate_add_permissions(self, value):
        # Opcional: Validar que los permisos existan
        return value

    def validate_remove_permissions(self, value):
        # Opcional: Validar que los permisos existan
        return value

class PasswordSetupRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()
    
    def validate_email(self, value):
        try:
            user = CustomUser.objects.get(email=value)
            if not user.is_old_user:
                raise serializers.ValidationError(
                    "Este usuario no es un usuario migrado."
                )
            if user.password_is_migrated:
                raise serializers.ValidationError(
                    "Este usuario ya ha configurado su contraseña."
                )
        except CustomUser.DoesNotExist:
            raise serializers.ValidationError(
                "No se encontró un usuario con este email."
            )
        return value

class PasswordSetupConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(min_length=8, write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    
    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_password']:
            raise serializers.ValidationError({
                'confirm_password': 'Las contraseñas no coinciden.'
            })
        return attrs
    
    def validate_new_password(self, value):
        # Aquí podrías agregar validaciones adicionales de contraseña
        if len(value) < 8:
            raise serializers.ValidationError(
                "La contraseña debe tener al menos 8 caracteres."
            )
        return value


class ExistingUserRegistrationSerializer(serializers.Serializer):
    """
    Serializer para cuando un usuario existente intenta registrarse nuevamente.
    Envía un email para restablecer su contraseña.
    """
    email = serializers.EmailField()
    
    def validate_email(self, value):
        try:
            user = CustomUser.objects.get(email=value)
            # Verificar que el usuario esté activo
            if not user.is_active:
                raise serializers.ValidationError(
                    "Esta cuenta está desactivada. Contacta al administrador."
                )
        except CustomUser.DoesNotExist:
            raise serializers.ValidationError(
                "No se encontró un usuario registrado con este email."
            )
        return value


class PasswordResetRequestSerializer(serializers.Serializer):
    """
    Serializer para solicitar restablecimiento de contraseña
    para usuarios existentes.
    """
    email = serializers.EmailField()
    
    def validate_email(self, value):
        try:
            user = CustomUser.objects.get(email=value)
            if not user.is_active:
                raise serializers.ValidationError(
                    "Esta cuenta está desactivada. Contacta al administrador."
                )
        except CustomUser.DoesNotExist:
            raise serializers.ValidationError(
                "No se encontró un usuario registrado con este email."
            )
        return value


class PasswordResetConfirmSerializer(serializers.Serializer):
    """
    Serializer para confirmar el restablecimiento de contraseña
    usando el token enviado por email.
    """
    token = serializers.CharField()
    new_password = serializers.CharField(min_length=8, write_only=True)
    confirm_password = serializers.CharField(write_only=True)
    
    def validate(self, attrs):
        if attrs['new_password'] != attrs['confirm_password']:
            raise serializers.ValidationError({
                'confirm_password': 'Las contraseñas no coinciden.'
            })
        return attrs
    
    def validate_new_password(self, value):
        if len(value) < 8:
            raise serializers.ValidationError(
                "La contraseña debe tener al menos 8 caracteres."
            )
        return value