import json
import re
from django.core.management.base import BaseCommand, CommandError
import os

class Command(BaseCommand):
    help = 'Corrige errores de sintaxis en el archivo JSON de delegaciones'

    def add_arguments(self, parser):
        parser.add_argument('json_file_path', type=str, help='La ruta al archivo JSON de delegaciones.')
        parser.add_argument('--output', type=str, help='Archivo de salida para el JSON corregido (opcional)')

    def handle(self, *args, **options):
        json_file_path = options['json_file_path']
        output_file = options.get('output')

        if not os.path.exists(json_file_path):
            raise CommandError(f'El archivo "{json_file_path}" no fue encontrado.')

        self.stdout.write(f"Leyendo archivo JSON: {json_file_path}")

        try:
            with open(json_file_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Intentar cargar el JSON tal como está
            try:
                data = json.loads(content)
                self.stdout.write(self.style.SUCCESS("El archivo JSON ya tiene sintaxis válida."))
                return
            except json.JSONDecodeError:
                self.stdout.write(self.style.WARNING("El archivo JSON tiene errores de sintaxis. Intentando corregir..."))

            # Correcciones comunes
            fixed_content = content

            # 1. Corregir escape de comillas en cadenas HTML
            # Buscar patrones como title=\"texto\" y convertirlos a title=\"texto\"
            fixed_content = re.sub(r'([^\\])"([^"]*?)"([^"])', r'\1\"\2\"\3', fixed_content)
            
            # 2. Escapar comillas dobles dentro de cadenas de texto
            def fix_quotes_in_strings(match):
                full_match = match.group(0)
                key = match.group(1)
                value = match.group(2)
                
                # Escapar comillas dobles que no están ya escapadas
                fixed_value = value.replace('\\"', '___ESCAPED_QUOTE___')  # Marcar las ya escapadas
                fixed_value = fixed_value.replace('"', '\\"')  # Escapar las no escapadas
                fixed_value = fixed_value.replace('___ESCAPED_QUOTE___', '\\"')  # Restaurar las originales
                
                return f'"{key}": "{fixed_value}"'

            # Aplicar corrección a campos que típicamente contienen HTML
            html_fields = ['texto_pie', 'texto_maps']
            for field in html_fields:
                pattern = f'"{field}":\\s*"(.*?)"(?=\\s*,\\s*"[^"]*":|\\s*}}})'
                fixed_content = re.sub(pattern, fix_quotes_in_strings, fixed_content, flags=re.DOTALL)

            # 3. Intentar parsear el JSON corregido
            try:
                data = json.loads(fixed_content)
                self.stdout.write(self.style.SUCCESS("JSON corregido exitosamente."))
                
                # Formatear el JSON de manera legible
                formatted_json = json.dumps(data, indent=2, ensure_ascii=False)
                
                # Guardar el resultado
                if output_file:
                    output_path = output_file
                else:
                    base, ext = os.path.splitext(json_file_path)
                    output_path = f"{base}_fixed{ext}"
                
                with open(output_path, 'w', encoding='utf-8') as f:
                    f.write(formatted_json)
                
                self.stdout.write(self.style.SUCCESS(f"Archivo JSON corregido guardado en: {output_path}"))
                self.stdout.write(f"Total de delegaciones encontradas: {len(data)}")
                
            except json.JSONDecodeError as e:
                self.stderr.write(self.style.ERROR(f"No se pudo corregir automáticamente el JSON: {e}"))
                self.stderr.write(self.style.ERROR(f"Error en línea {e.lineno}, columna {e.colno}"))
                
                # Mostrar contexto del error
                lines = fixed_content.split('\n')
                start_line = max(0, e.lineno - 3)
                end_line = min(len(lines), e.lineno + 2)
                
                self.stderr.write(self.style.ERROR("Contexto del error:"))
                for i in range(start_line, end_line):
                    if i < len(lines):
                        marker = " >>> " if i == e.lineno - 1 else "     "
                        self.stderr.write(f"{marker}{i+1}: {lines[i]}")

        except Exception as e:
            raise CommandError(f"Error procesando el archivo: {e}") 