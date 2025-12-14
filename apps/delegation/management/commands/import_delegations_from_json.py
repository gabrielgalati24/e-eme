import json
import re
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.delegation.models import Delegation
from django.utils.text import slugify
import os
import decimal
from django.utils.dateparse import parse_date

class Command(BaseCommand):
    help = 'Importa delegaciones desde un archivo JSON especificado (espera un JSON ya limpio).'

    def add_arguments(self, parser):
        parser.add_argument('json_file_path', type=str, help='La ruta al archivo JSON de delegaciones.')
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta el comando sin hacer cambios en la base de datos'
        )

    def handle(self, *args, **options):
        json_file_path = options['json_file_path']
        dry_run = options.get('dry_run', False)

        if not os.path.exists(json_file_path):
            raise CommandError(f'El archivo "{json_file_path}" no fue encontrado.')

        self.stdout.write(f"Leyendo archivo JSON: {json_file_path}")
        
        if dry_run:
            self.stdout.write(self.style.WARNING("MODO DRY RUN - No se realizarán cambios en la base de datos"))
        
        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

        except FileNotFoundError:
            raise CommandError(f'El archivo "{json_file_path}" no fue encontrado.')
        except json.JSONDecodeError as e:
            self.stderr.write(self.style.ERROR(f"Error decodificando el archivo JSON '{json_file_path}': {e}"))
            raise CommandError(f"Error decodificando el archivo JSON '{json_file_path}': {e.msg}. Por favor, revisa el archivo.") from e
        
        if not isinstance(data, list):
            raise CommandError("El JSON decodificado no es una lista. Se esperaba una lista de delegaciones.")

        created_count = 0
        updated_count = 0
        skipped_count = 0

        def safe_decimal(value, default=0):
            """Convierte un valor a decimal de forma segura."""
            if value is None or value == '':
                return decimal.Decimal(str(default))
            try:
                return decimal.Decimal(str(value))
            except (ValueError, decimal.InvalidOperation):
                return decimal.Decimal(str(default))

        def parse_boolean_from_string(value, default=False):
            """Convierte 's'/'n' o 1/0 a boolean."""
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)):
                return bool(value)
            if isinstance(value, str):
                return value.lower() in ['s', 'si', 'yes', 'true', '1']
            return default

        with transaction.atomic():
            for delegation_data in data:
                old_delegation_id = delegation_data.get('id')
                nombre = delegation_data.get('nombre')

                if not old_delegation_id or not nombre:
                    self.stdout.write(self.style.WARNING(f"Saltando registro por falta de 'id' o 'nombre': {delegation_data}"))
                    skipped_count += 1
                    continue
                
                # Mapear el JSON al modelo actual
                slug = slugify(nombre) if nombre else f"delegation-{old_delegation_id}"

                # Convertir emails a formato del modelo
                emails_list = []
                for email_field in ['email1', 'email2', 'email3']:
                    email_val = delegation_data.get(email_field)
                    if email_val and email_val.strip():
                        emails_list.append(email_val.strip())
                
                emails_formularios = ', '.join(emails_list) if emails_list else ''
                
                # Mapear campos del JSON al modelo
                defaults = {
                    'old_id': old_delegation_id,  # Guardar el ID original aquí
                    'name': nombre,
                    'location': delegation_data.get('localidad', ''),
                    'url_amigable': slug,
                    'url_resenas_google': delegation_data.get('urlResenaGoogle', ''),
                    'razon_social': delegation_data.get('razon_social', ''),
                    'cif': delegation_data.get('cif', ''),
                    'direccion': delegation_data.get('direccion', ''),
                    'localidad': delegation_data.get('localidad', ''),
                    'provincia': str(delegation_data.get('provincia', '')),  # Convertir a string
                    'cp': delegation_data.get('cp', ''),
                    'comision': safe_decimal(delegation_data.get('comision', 0)),
                    'visible': parse_boolean_from_string(delegation_data.get('visible', 'n')),
                    'mostrar_por_defecto': parse_boolean_from_string(delegation_data.get('defecto', 0)),
                    'nombre_contacto': delegation_data.get('ctc_nombre', ''),
                    'telefono': delegation_data.get('ctc_telefono', ''),
                    'email': delegation_data.get('ctc_email', ''),
                    'emails_formularios': emails_formularios,
                }

                # Limpiar campos vacíos
                for key, value in defaults.items():
                    if value is None:
                        defaults[key] = ''

                try:
                    if not dry_run:
                        # Buscar por old_id en lugar del ID principal
                    delegation, created = Delegation.objects.update_or_create(
                            old_id=old_delegation_id,
                        defaults=defaults
                    )
                    if created:
                            self.stdout.write(self.style.SUCCESS(f"Delegación '{nombre}' creada (old_id: {old_delegation_id}, nuevo_id: {delegation.id})."))
                            created_count += 1
                        else:
                            self.stdout.write(self.style.SUCCESS(f"Delegación '{nombre}' actualizada (old_id: {old_delegation_id}, id: {delegation.id})."))
                            updated_count += 1
                    else:
                        # En modo dry-run, solo mostrar lo que se haría
                        existing = Delegation.objects.filter(old_id=old_delegation_id).first()
                        if existing:
                            self.stdout.write(self.style.WARNING(f"[DRY RUN] Se actualizaría delegación '{nombre}' (old_id: {old_delegation_id}, id: {existing.id})"))
                            updated_count += 1
                        else:
                            self.stdout.write(self.style.WARNING(f"[DRY RUN] Se crearía delegación '{nombre}' (old_id: {old_delegation_id})"))
                            created_count += 1
                            
                except Exception as e:
                    self.stderr.write(self.style.ERROR(f"Error procesando delegación old_id {old_delegation_id} ('{nombre}'): {e}"))
                    skipped_count += 1

        action_text = "[DRY RUN] Se procesarían" if dry_run else "Proceso completado."
        self.stdout.write(self.style.SUCCESS(f"{action_text} {created_count} delegaciones creadas, {updated_count} actualizadas, {skipped_count} omitidas.")) 