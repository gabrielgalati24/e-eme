import json
from django.core.management.base import BaseCommand
from apps.users.models import CustomUser
from django.conf import settings
import os

class Command(BaseCommand):
    help = 'Actualiza el campo old_id de los usuarios existentes a partir de un archivo JSON.'

    def handle(self, *args, **options):
        json_file_path = os.path.join(settings.BASE_DIR, 'apps', 'users', 'management', 'commands', 'pedidos_datos_cliente_final.json')
        
        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except FileNotFoundError:
            self.stdout.write(self.style.ERROR(f'No se encontró el archivo JSON en: {json_file_path}'))
            return
        except json.JSONDecodeError:
            self.stdout.write(self.style.ERROR('Error al decodificar el archivo JSON. Asegúrate de que tiene un formato válido.'))
            return

        updated_count = 0
        not_found_count = 0
        already_has_id_count = 0
        multiple_users_found_count = 0
        total_records = len(data)

        for record in data:
            email = record.get('email')
            id_cliente = record.get('id_cliente')

            if not email or id_cliente is None:
                continue

            users = CustomUser.objects.filter(email__iexact=email)

            if users.count() > 1:
                multiple_users_found_count += 1
                self.stdout.write(self.style.WARNING(f'Se encontraron {users.count()} usuarios con el email: {email}. Se actualizará el primero.'))

            user = users.first()

            if user:
                if user.old_id is None:
                    # Verificar si el old_id ya está en uso por otro usuario
                    if CustomUser.objects.filter(old_id=id_cliente).exists():
                        self.stdout.write(self.style.ERROR(f'El old_id {id_cliente} ya está asignado a otro usuario. Saltando actualización para {email}.'))
                        continue
                    
                    user.old_id = id_cliente
                    user.is_old_user = True  # Marcar como usuario del sistema anterior
                    user.save()
                    updated_count += 1
                    self.stdout.write(self.style.SUCCESS(f'Usuario {email} actualizado con old_id={id_cliente} y marcado como usuario antiguo'))
                else:
                    already_has_id_count += 1
                    self.stdout.write(self.style.NOTICE(f'El usuario {email} ya tiene un old_id ({user.old_id}) y no será actualizado.'))
            else:
                not_found_count += 1
                self.stdout.write(self.style.WARNING(f'No se encontró ningún usuario con el email: {email}'))

        self.stdout.write(self.style.SUCCESS(f'\nProceso completado.'))
        self.stdout.write(f'Total de registros en el JSON: {total_records}')
        self.stdout.write(self.style.SUCCESS(f'Usuarios actualizados: {updated_count}'))
        self.stdout.write(self.style.WARNING(f'Usuarios no encontrados en la BD: {not_found_count}'))
        self.stdout.write(self.style.WARNING(f'Emails con usuarios duplicados procesados: {multiple_users_found_count}'))
        self.stdout.write(self.style.NOTICE(f'Usuarios que ya tenían un old_id: {already_has_id_count}')) 