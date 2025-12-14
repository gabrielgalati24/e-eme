# apps/users/models.py
from django.db import models
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager, Permission
from django.contrib.contenttypes.models import ContentType
from django.utils import timezone
from datetime import timedelta

from apps.delegation.models import Delegation

class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, role='customer', delegation=None, **extra_fields):
        if not email:
            raise ValueError('El correo electrónico es obligatorio')
        email = self.normalize_email(email)

        user = self.model(
            email=email,
            role=role,
            delegation=delegation,
            **extra_fields
        )
        user.set_password(password)
        user.save(using=self._db)

        # --------------------------
        # ASIGNAR PERMISOS POR ROL
        # --------------------------
        if role == 'delegation':
            # Por ejemplo, permisos básicos de delegación:
            # - ver vehículos
            # - ver reservas
            # - quizás cambiar reservas, depende de la lógica
            # - NO eliminar reservas
            # - etc.
            perms_to_assign = [
                'view_vehicle',
                'view_reservation',
                'change_reservation',    # si quieres que puedan editar
                'cancel_reservation',    # si pueden anular
                # 'manage_reservation_docs' si quieres
            ]
            for codename in perms_to_assign:
                self._assign_permission_to_user(user, codename)

        elif role in ['admin', 'super_admin']:
            # Admin y Super Admin pueden tener permisos más amplios:
            # - ver, añadir, editar, eliminar vehículos
            # - ver, añadir, editar, eliminar reservas
            # - anular reservas, gestionar docs
            # - duplicar vehículo, etc.
            perms_to_assign = [
                # Vehículos
                'view_vehicle',
                'add_vehicle',
                'change_vehicle',
                'delete_vehicle',
                'duplicate_vehicle',
                # Reservas
                'view_reservation',
                'add_reservation',
                'change_reservation',
                'delete_reservation',
                'cancel_reservation',
                'manage_reservation_docs',
            ]
            for codename in perms_to_assign:
                self._assign_permission_to_user(user, codename)

        elif role == 'customer':
            # Normalmente no asignas permisos especiales,
            # salvo que quieras que vean sus propias reservas
            # (en Django, "ver reservas" sería global, no sólo las suyas,
            #  por tanto a veces no se asigna nada y se controla en la vista).
            pass

        # Los super_admin se crean en create_superuser()
        # y tendrán is_superuser=True => todos los permisos

        return user

    def create_superuser(self, email, password, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'super_admin')

        if extra_fields.get('is_staff') is not True:
            raise ValueError('El superusuario debe tener is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('El superusuario debe tener is_superuser=True.')

        return self.create_user(email, password, **extra_fields)

    def _assign_permission_to_user(self, user, codename):
        """
        Función auxiliar para buscar el Permission y asignarlo al usuario.
        Este método busca en todos los modelos, así que si hay varios permisos
        con el mismo 'codename' en distintas apps, puede requerir un filtrado adicional.
        """
        try:
            permission = Permission.objects.get(codename=codename)
            user.user_permissions.add(permission)
        except Permission.DoesNotExist:
            pass
        user.save()


class CustomUser(AbstractBaseUser, PermissionsMixin):
    SUPER_ADMIN = 'super_admin'
    ADMIN = 'admin'
    CUSTOMER = 'customer'
    DELEGATION = 'delegation'

    ROLE_CHOICES = [
        (SUPER_ADMIN, 'Super Admin'),
        (ADMIN, 'Admin'),
        (CUSTOMER, 'Customer'),
        (DELEGATION, 'Delegation'),
    ]

    old_id = models.IntegerField(
        blank=True,
        help_text="ID original del cliente en el sistema anterior",
        null=True,
        unique=True,
    )
    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    username = models.CharField(max_length=150, blank=True, null=True)
    telefono = models.CharField(max_length=20, blank=True, null=True)
    direccion = models.TextField(blank=True, null=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=CUSTOMER)
    delegation = models.ForeignKey(
        Delegation,
        on_delete=models.SET_NULL,
        related_name='users',
        null=True,
        blank=True
    )
    password_is_migrated = models.BooleanField(default=True)
    is_old_user = models.BooleanField(
        default=False, 
        help_text="Indica si el usuario proviene del sistema anterior (migrado)"
    )
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    objects = CustomUserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    def __str__(self):
        return self.email


class PasswordResetToken(models.Model):
    """
    Modelo para gestionar tokens de restablecimiento de contraseña
    para usuarios existentes que intentan registrarse nuevamente.
    """
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name='password_reset_tokens')
    token = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False)
    
    class Meta:
        ordering = ['-created_at']
    
    def save(self, *args, **kwargs):
        if not self.expires_at:
            # Token válido por 24 horas
            self.expires_at = timezone.now() + timedelta(hours=24)
        super().save(*args, **kwargs)
    
    def is_expired(self):
        return timezone.now() > self.expires_at
    
    def is_valid(self):
        return not self.is_used and not self.is_expired()
    
    def __str__(self):
        return f"Token para {self.user.email} - {'Válido' if self.is_valid() else 'Inválido'}"