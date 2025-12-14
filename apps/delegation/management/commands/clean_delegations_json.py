import json
import re
from django.core.management.base import BaseCommand, CommandError
import os

class Command(BaseCommand):
    help = 'Limpia y corrige el archivo JSON de delegaciones específicamente'

    def add_arguments(self, parser):
        parser.add_argument('json_file_path', type=str, help='La ruta al archivo JSON de delegaciones.')
        parser.add_argument('--output', type=str, help='Archivo de salida para el JSON limpio (opcional)')

    def handle(self, *args, **options):
        json_file_path = options['json_file_path']
        output_file = options.get('output')

        if not os.path.exists(json_file_path):
            raise CommandError(f'El archivo "{json_file_path}" no fue encontrado.')

        self.stdout.write(f"Procesando archivo JSON: {json_file_path}")

        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Método más directo: usar regex para extraer cada objeto JSON
            delegations = []
            
            # Buscar cada objeto de delegación
            pattern = r'\{\s*"id":\s*(\d+),.*?\}'
            matches = re.finditer(pattern, content, re.DOTALL)
            
            for match in matches:
                obj_str = match.group(0)
                
                # Limpiar el objeto JSON
                clean_obj = self.clean_json_object(obj_str)
                
                try:
                    # Intentar parsear el objeto limpio
                    obj = json.loads(clean_obj)
                    delegations.append(obj)
                    
                except json.JSONDecodeError as e:
                    self.stderr.write(self.style.ERROR(f"Error procesando delegación ID {match.group(1)}: {e}"))
                    continue

            self.stdout.write(f"Procesadas {len(delegations)} delegaciones exitosamente")

            # Guardar el resultado
            if output_file:
                output_path = output_file
            else:
                base, ext = os.path.splitext(json_file_path)
                output_path = f"{base}_clean{ext}"

            with open(output_path, 'w', encoding='utf-8') as f:
                json.dump(delegations, f, indent=2, ensure_ascii=False)

            self.stdout.write(self.style.SUCCESS(f"Archivo JSON limpio guardado en: {output_path}"))

        except Exception as e:
            raise CommandError(f"Error procesando el archivo: {e}")

    def clean_json_object(self, obj_str):
        """Limpia un objeto JSON individual"""
        
        # 1. Corregir comillas en campos de texto HTML
        def fix_html_field(match):
            field_name = match.group(1)
            field_value = match.group(2)
            
            # Escapar comillas que no están escapadas
            fixed_value = field_value.replace('\\"', '___TEMP_ESCAPED___')
            fixed_value = fixed_value.replace('"', '\\"')
            fixed_value = fixed_value.replace('___TEMP_ESCAPED___', '\\"')
            
            return f'"{field_name}": "{fixed_value}"'
        
        # Aplicar a campos que suelen contener HTML
        html_fields = ['texto_pie', 'texto_maps']
        for field in html_fields:
            pattern = f'"{field}":\\s*"(.*?)"(?=\\s*,|\\s*}})'
            obj_str = re.sub(pattern, fix_html_field, obj_str, flags=re.DOTALL)
        
        # 2. Limpiar caracteres problemáticos
        obj_str = obj_str.replace('\n', '\\n')
        obj_str = obj_str.replace('\r', '\\r')
        obj_str = obj_str.replace('\t', '\\t')
        
        # 3. Asegurar que los campos null sean correctos
        obj_str = re.sub(r'"[^"]*":\s*null,?\s*', lambda m: m.group(0).replace('null', 'null'), obj_str)
        
        return obj_str 