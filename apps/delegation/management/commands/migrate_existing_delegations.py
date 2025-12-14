import json
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.delegation.models import Delegation

class Command(BaseCommand):
    help = 'Migra delegaciones existentes al nuevo campo old_id basándose en un archivo JSON'

    def add_arguments(self, parser):
        parser.add_argument('json_file_path', type=str, help='La ruta al archivo JSON de delegaciones.')
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta el comando sin hacer cambios en la base de datos'
        )
        parser.add_argument(
            '--field-match',
            type=str,
            default='name',
            help='Campo del modelo para hacer match con el nombre del JSON (default: name)'
        )

    def handle(self, *args, **options):
        json_file_path = options['json_file_path']
        dry_run = options.get('dry_run', False)
        field_match = options.get('field_match', 'name')

        if dry_run:
            self.stdout.write(self.style.WARNING("MODO DRY RUN - No se realizarán cambios en la base de datos"))

        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

        except FileNotFoundError:
            raise CommandError(f'El archivo "{json_file_path}" no fue encontrado.')
        except json.JSONDecodeError as e:
            raise CommandError(f"Error decodificando el archivo JSON: {e}")

        if not isinstance(data, list):
            raise CommandError("El JSON debe ser una lista de delegaciones")

        self.stdout.write(f"📊 Migrando {len(data)} delegaciones del JSON...")
        
        updated_count = 0
        skipped_count = 0
        not_found_count = 0

        with transaction.atomic():
            for delegation_data in data:
                old_id = delegation_data.get('id')
                nombre = delegation_data.get('nombre')

                if not old_id or not nombre:
                    self.stdout.write(self.style.WARNING(f"⚠️  Saltando registro sin ID o nombre"))
                    skipped_count += 1
                    continue

                # Buscar delegación existente por nombre
                filter_dict = {field_match: nombre}
                existing_delegation = Delegation.objects.filter(**filter_dict).first()

                if existing_delegation:
                    if existing_delegation.old_id is None:
                        if not dry_run:
                            existing_delegation.old_id = old_id
                            existing_delegation.save()
                        
                        self.stdout.write(f"✅ {'[DRY RUN] ' if dry_run else ''}Migrada: {nombre} (id: {existing_delegation.id} -> old_id: {old_id})")
                        updated_count += 1
                    else:
                        self.stdout.write(f"⚠️  Ya migrada: {nombre} (ya tiene old_id: {existing_delegation.old_id})")
                        skipped_count += 1
                else:
                    self.stdout.write(f"❌ No encontrada: {nombre}")
                    not_found_count += 1

        action_text = "[DRY RUN] Se procesarían" if dry_run else "Proceso completado:"
        self.stdout.write(self.style.SUCCESS(
            f"\n{action_text}\n"
            f"✅ Migradas: {updated_count}\n"
            f"⚠️  Omitidas (ya migradas): {skipped_count}\n"
            f"❌ No encontradas: {not_found_count}\n"
            f"📊 Total procesadas: {len(data)}"
        ))

        if not_found_count > 0:
            self.stdout.write(self.style.WARNING(
                f"\n💡 Consejo: {not_found_count} delegaciones del JSON no se encontraron en la base de datos.\n"
                "   Esto es normal si son delegaciones nuevas que se importarán después."
            )) 