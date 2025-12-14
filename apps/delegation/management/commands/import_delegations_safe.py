import json
import ast
import re
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.delegation.models import Delegation
from django.utils.text import slugify
import os
import decimal

class Command(BaseCommand):
    help = 'Importa delegaciones desde un archivo JSON problemático de forma segura'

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

        self.stdout.write(f"Procesando archivo JSON de forma segura: {json_file_path}")
        
        if dry_run:
            self.stdout.write(self.style.WARNING("MODO DRY RUN - No se realizarán cambios en la base de datos"))

        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Estrategia 1: Intentar con json normal
            try:
                data = json.loads(content)
                self.stdout.write(self.style.SUCCESS("JSON cargado exitosamente con método estándar"))
            except json.JSONDecodeError:
                # Estrategia 2: Limpiar y procesar
                data = self.parse_problematic_json(content)
                
            if not isinstance(data, list):
                raise CommandError("Los datos no son una lista de delegaciones")

            self.stdout.write(f"Total de delegaciones encontradas: {len(data)}")
            
            created_count = 0
            updated_count = 0
            skipped_count = 0

            def safe_decimal(value, default=0):
                if value is None or value == '':
                    return decimal.Decimal(str(default))
                try:
                    return decimal.Decimal(str(value))
                except (ValueError, decimal.InvalidOperation):
                    return decimal.Decimal(str(default))

            def parse_boolean(value, default=False):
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
                        self.stdout.write(self.style.WARNING(f"Saltando registro sin ID o nombre"))
                        skipped_count += 1
                        continue

                    # Mapear datos
                    slug = slugify(nombre) if nombre else f"delegation-{old_delegation_id}"
                    
                    emails_list = []
                    for email_field in ['email1', 'email2', 'email3']:
                        email_val = delegation_data.get(email_field)
                        if email_val and email_val.strip():
                            emails_list.append(email_val.strip())
                    
                    emails_formularios = ', '.join(emails_list) if emails_list else ''
                    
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
                        'provincia': str(delegation_data.get('provincia', '')),
                        'cp': delegation_data.get('cp', ''),
                        'comision': safe_decimal(delegation_data.get('comision', 0)),
                        'visible': parse_boolean(delegation_data.get('visible', 'n')),
                        'mostrar_por_defecto': parse_boolean(delegation_data.get('defecto', 0)),
                        'nombre_contacto': delegation_data.get('ctc_nombre', ''),
                        'telefono': delegation_data.get('ctc_telefono', ''),
                        'email': delegation_data.get('ctc_email', ''),
                        'emails_formularios': emails_formularios,
                    }

                    # Limpiar valores None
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
                                self.stdout.write(f"✅ Creada: {nombre} (old_id: {old_delegation_id}, nuevo_id: {delegation.id})")
                                created_count += 1
                            else:
                                self.stdout.write(f"🔄 Actualizada: {nombre} (old_id: {old_delegation_id}, id: {delegation.id})")
                                updated_count += 1
                        else:
                            existing = Delegation.objects.filter(old_id=old_delegation_id).first()
                            if existing:
                                self.stdout.write(f"🔄 [DRY RUN] Se actualizaría: {nombre} (old_id: {old_delegation_id}, id: {existing.id})")
                                updated_count += 1
                            else:
                                self.stdout.write(f"✅ [DRY RUN] Se crearía: {nombre} (old_id: {old_delegation_id})")
                                created_count += 1
                                
                    except Exception as e:
                        self.stderr.write(self.style.ERROR(f"❌ Error con {nombre} (old_id: {old_delegation_id}): {e}"))
                        skipped_count += 1

            action_text = "[DRY RUN] Se procesarían" if dry_run else "Proceso completado."
            self.stdout.write(self.style.SUCCESS(
                f"\n{action_text}\n"
                f"✅ Creadas: {created_count}\n"
                f"🔄 Actualizadas: {updated_count}\n"
                f"❌ Omitidas: {skipped_count}\n"
                f"📊 Total: {created_count + updated_count + skipped_count}"
            ))

        except Exception as e:
            raise CommandError(f"Error procesando el archivo: {e}")

    def parse_problematic_json(self, content):
        """Parsea JSON problemático con múltiples estrategias"""
        self.stdout.write(self.style.WARNING("JSON problemático detectado. Aplicando correcciones..."))
        
        # Estrategia: extraer objetos uno por uno usando regex
        delegations = []
        
        # Buscar el patrón de inicio de array
        if not content.strip().startswith('['):
            content = '[' + content + ']'
            
        # Limpiar content común
        content = content.replace('\n', ' ')
        content = content.replace('\r', ' ')
        content = re.sub(r'\s+', ' ', content)
        
        # Buscar objetos individuales
        pattern = r'\{\s*"id":\s*\d+.*?\}'
        matches = re.finditer(pattern, content, re.DOTALL)
        
        for match in matches:
            obj_str = match.group(0)
            
            # Intentar múltiples métodos de parsing
            obj = None
            
            # Método 1: JSON directo
            try:
                obj = json.loads(obj_str)
            except json.JSONDecodeError:
                pass
                
            # Método 2: Limpiar comillas y retry
            if obj is None:
                try:
                    clean_obj = self.clean_quotes(obj_str)
                    obj = json.loads(clean_obj)
                except json.JSONDecodeError:
                    pass
            
            # Método 3: Parsing manual de campos básicos
            if obj is None:
                obj = self.manual_parse_object(obj_str)
                
            if obj and obj.get('id') and obj.get('nombre'):
                delegations.append(obj)
            else:
                self.stdout.write(self.style.WARNING(f"No se pudo parsear objeto: {obj_str[:100]}..."))
                
        self.stdout.write(f"Extraídas {len(delegations)} delegaciones del JSON problemático")
        return delegations
    
    def clean_quotes(self, obj_str):
        """Limpia comillas problemáticas en el JSON"""
        # Escapar comillas dentro de strings
        fixed = obj_str
        
        # Encontrar strings que contienen HTML
        def fix_string_content(match):
            key = match.group(1)
            value = match.group(2)
            
            # Escapar comillas no escapadas
            fixed_value = value.replace('\\"', '___TEMP___')
            fixed_value = fixed_value.replace('"', '\\"')
            fixed_value = fixed_value.replace('___TEMP___', '\\"')
            
            return f'"{key}": "{fixed_value}"'
        
        # Aplicar a campos problemáticos
        pattern = r'"(texto_pie|texto_maps)":\s*"(.*?)"(?=\s*[,}])'
        fixed = re.sub(pattern, fix_string_content, fixed, flags=re.DOTALL)
        
        return fixed
    
    def manual_parse_object(self, obj_str):
        """Parse manual de campos básicos cuando JSON falla"""
        obj = {}
        
        # Extraer campos básicos usando regex
        basic_fields = {
            'id': r'"id":\s*(\d+)',
            'nombre': r'"nombre":\s*"([^"]*)"',
            'razon_social': r'"razon_social":\s*"([^"]*)"',
            'cif': r'"cif":\s*"([^"]*)"',
            'direccion': r'"direccion":\s*"([^"]*)"',
            'localidad': r'"localidad":\s*"([^"]*)"',
            'provincia': r'"provincia":\s*(\d+)',
            'cp': r'"cp":\s*"([^"]*)"',
            'ctc_nombre': r'"ctc_nombre":\s*"([^"]*)"',
            'ctc_telefono': r'"ctc_telefono":\s*"([^"]*)"',
            'ctc_email': r'"ctc_email":\s*"([^"]*)"',
            'comision': r'"comision":\s*"([^"]*)"',
            'email1': r'"email1":\s*"([^"]*)"',
            'email2': r'"email2":\s*"([^"]*)"',
            'email3': r'"email3":\s*"([^"]*)"',
            'visible': r'"visible":\s*"([^"]*)"',
            'defecto': r'"defecto":\s*(\d+)',
            'urlResenaGoogle': r'"urlResenaGoogle":\s*"([^"]*)"',
        }
        
        for field, pattern in basic_fields.items():
            match = re.search(pattern, obj_str)
            if match:
                value = match.group(1)
                # Convertir tipos
                if field in ['id', 'provincia', 'defecto']:
                    try:
                        obj[field] = int(value)
                    except ValueError:
                        obj[field] = 0
                else:
                    obj[field] = value
        
        return obj 