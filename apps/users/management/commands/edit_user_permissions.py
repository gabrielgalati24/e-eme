# apps/users/management/commands/edit_user_permissions.py

from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from apps.users.models import CustomUser
from apps.delegation.models import Delegation

class Command(BaseCommand):
    help = 'Editar permisos de un usuario'

    def add_arguments(self, parser):
        parser.add_argument('email', type=str, help='Correo electrónico del usuario')
        parser.add_argument('--add', nargs='+', help='Permisos a añadir')
        parser.add_argument('--remove', nargs='+', help='Permisos a quitar')

    def handle(self, *args, **options):
        email = options['email']
        add_perms = options.get('add', [])
        remove_perms = options.get('remove', [])

        try:
            user = CustomUser.objects.get(email=email)
        except CustomUser.DoesNotExist:
            raise CommandError(f'Usuario con email {email} no existe.')

        content_type = ContentType.objects.get_for_model(Delegation)

        # Añadir permisos
        for perm in add_perms:
            try:
                permission = Permission.objects.get(codename=perm, content_type=content_type)
                user.user_permissions.add(permission)
                self.stdout.write(self.style.SUCCESS(f'Permiso "{perm}" añadido a {email}.'))
            except Permission.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'Permiso "{perm}" no existe.'))

        # Quitar permisos
        for perm in remove_perms:
            try:
                permission = Permission.objects.get(codename=perm, content_type=content_type)
                user.user_permissions.remove(permission)
                self.stdout.write(self.style.SUCCESS(f'Permiso "{perm}" removido de {email}.'))
            except Permission.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'Permiso "{perm}" no existe.'))

        user.save()
