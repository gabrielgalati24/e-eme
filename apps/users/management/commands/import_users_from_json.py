import json
import os
from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.conf import settings
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
import time

CustomUser = get_user_model()

# Contraseña temporal fija para los usuarios importados
TEMPORARY_PASSWORD = "eVansPassword2024!"

class Command(BaseCommand):
    help = 'Importa usuarios desde clientes.json usando old_id de forma segura con reporte Excel y operaciones bulk.'

    def add_arguments(self, parser):
        parser.add_argument('--file', type=str, default='apps/users/management/commands/clientes.json', help='Ruta al archivo JSON de clientes')
        parser.add_argument('--dry-run', action='store_true', help='Ejecuta una simulación sin hacer cambios reales')
        parser.add_argument('--output-excel', type=str, default='reporte_importacion_usuarios.xlsx', help='Nombre del archivo Excel de salida')
        parser.add_argument('--limit', type=int, help='Limitar el número de usuarios a procesar')
        parser.add_argument('--verbose', action='store_true', help='Mostrar logs detallados de debugging')

    def log(self, message, style=None):
        if style:
            self.stdout.write(style(message))
        else:
            self.stdout.write(message)

    def log_debug(self, message):
        if self.verbose:
            self.log(f"🔍 [DEBUG] {message}")

    def safe_get_and_strip(self, data, key, default=''):
        value = data.get(key)
        return str(value).strip() if value is not None else default

    def get_first_present(self, data, keys, default=None):
        """Devuelve el primer valor no vacío encontrado entre varias posibles claves."""
        for k in keys:
            if k in data and data[k] is not None:
                val = str(data[k]).strip()
                if val != '':
                    return data[k]
        return default

    def handle(self, *args, **options):
        start_time = time.time()
        self.verbose = options['verbose']
        dry_run = options['dry_run']
        
        self.log("Iniciando el proceso de importación de usuarios...", self.style.SUCCESS)
        if dry_run:
            self.log("MODO DRY RUN - No se realizarán cambios en la base de datos", self.style.WARNING)

        # Cargar datos
        data = self._load_json_data(options['file'], options['limit'])
        total_users_json = len(data)
        self.log(f"Total de usuarios en JSON a procesar: {total_users_json}")

        # Pre-cargar usuarios existentes para optimizar
        self.log("Pre-cargando usuarios existentes de la base de datos para optimización...")
        existing_users_by_email = {u.email: u for u in CustomUser.objects.all().only('id', 'email', 'old_id')}
        existing_users_by_old_id = {u.old_id: u for u in CustomUser.objects.filter(old_id__isnull=False).only('id', 'email', 'old_id')}
        self.log(f"Encontrados {len(existing_users_by_email)} usuarios por email y {len(existing_users_by_old_id)} por old_id.")

        # Procesar usuarios
        users_to_create = []
        users_to_update = []
        successful_users_report = []
        failed_users_report = []
        emails_to_be_created = set() # Para evitar duplicados de email en bulk_create
        old_ids_to_be_created = set() # Para evitar duplicados de old_id en bulk_create
        emails_to_be_updated = set() # Para evitar duplicados de email en bulk_update

        for user_data in data:
            try:
                self._process_user(user_data, existing_users_by_email, existing_users_by_old_id, users_to_create, users_to_update, successful_users_report, failed_users_report, emails_to_be_created, old_ids_to_be_created, emails_to_be_updated)
            except Exception as e:
                user_id = self.get_first_present(user_data, ['user_id', 'id_cliente', 'id'], 'Desconocido')
                email = self.safe_get_and_strip(user_data, 'email', 'Sin email')
                error_msg = f"Error crítico procesando usuario {user_id} ({email}): {e}"
                self.log(error_msg, self.style.ERROR)
                failed_users_report.append({
                    'user_id': user_id, 'email': email, 'nombre': self.safe_get_and_strip(user_data, 'nombre', ''),
                    'apellidos': self.safe_get_and_strip(user_data, 'apellidos', ''), 'telefono': self.safe_get_and_strip(user_data, 'telefono', ''),
                    'motivo_error': 'ERROR CRITICO', 'detalle_error': str(e)
                })

        # Ejecutar operaciones en base de datos
        if not dry_run:
            self._perform_bulk_operations(users_to_create, users_to_update)

        # Generar reporte y resumen
        self._generate_report_and_summary(successful_users_report, failed_users_report, options['output_excel'], dry_run, start_time)

    def _load_json_data(self, json_file, limit):
        if not os.path.exists(json_file):
            raise CommandError(f'El archivo "{json_file}" no fue encontrado.')
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            raise CommandError(f'Error decodificando el archivo JSON: {e}')
        
        if not isinstance(data, list):
            raise CommandError('El archivo JSON debe contener una lista de usuarios.')

        if limit:
            self.log(f"Limitando procesamiento a {limit} usuarios", self.style.WARNING)
            return data[:limit]
        return data

    def _process_user(self, user_data, existing_users_by_email, existing_users_by_old_id, users_to_create, users_to_update, successful_users_report, failed_users_report, emails_to_be_created, old_ids_to_be_created, emails_to_be_updated):
        # Acepta 'user_id' (clientes.json) o 'id_cliente'/'id' (pedidos_datos_cliente_final.json)
        user_id = self.get_first_present(user_data, ['user_id', 'id_cliente', 'id'])
        email = self.safe_get_and_strip(user_data, 'email').lower()

        if not user_id or not email:
            raise ValueError(f"Usuario con datos incompletos. ID: {user_id}, Email: {email}")

        mapped_data = self._map_user_data(user_data)
        
        user_by_email = existing_users_by_email.get(email)
        user_by_old_id = existing_users_by_old_id.get(user_id)

        action = None
        user_instance = None

        # Nueva lógica: nunca actualizamos usuarios existentes, solo creamos si no existen
        # Si ya existe por email o por old_id, lo saltamos
        if user_by_email and user_by_old_id:
            if user_by_email.id != user_by_old_id.id:
                raise ValueError(f"Conflicto: email {email} y old_id {user_id} apuntan a usuarios diferentes.")
            action = 'skip'
        elif user_by_email or user_by_old_id:
            action = 'skip'
        else:
            action = 'create'

        report_info = {
            'user_id': user_id, 'email': email, 'nombre': mapped_data['first_name'], 
            'apellidos': mapped_data['last_name'], 'telefono': mapped_data['telefono'],
            'username': mapped_data['username'], 'direccion': mapped_data['direccion']
        }

<<<<<<< HEAD
        if action == 'update':
            # Comprobar si el nuevo email entra en conflicto con otros usuarios a crear o actualizar
            if email != user_instance.email: # Solo comprobar si el email cambia
                if email in emails_to_be_created or email in emails_to_be_updated:
                    raise ValueError(f"Conflicto de email al actualizar: el email {email} ya está asignado a otro usuario en esta importación.")

            for key, value in mapped_data.items():
                setattr(user_instance, key, value)
            user_instance.email = email # Asegurar email actualizado
            
            users_to_update.append(user_instance)
            emails_to_be_updated.add(email)
            successful_users_report.append({**report_info, 'accion': 'ACTUALIZADO', 'django_id': user_instance.id})
            self.log_debug(f"Usuario para actualizar: {email} (ID: {user_id})")
        
        elif action == 'create':
            if email in emails_to_be_created:
                raise ValueError(f"Email duplicado en el archivo JSON: {email}. Ya está en cola para ser creado.")
            if user_id in old_ids_to_be_created:
                raise ValueError(f"Old ID duplicado en el archivo JSON: {user_id}. Ya está en cola para ser creado.")

=======
        if action == 'create':
>>>>>>> a688e2d (fix import)
            user_instance = CustomUser(email=email, **mapped_data)
            users_to_create.append(user_instance)
            emails_to_be_created.add(email)
            old_ids_to_be_created.add(user_id)
            successful_users_report.append({**report_info, 'accion': 'CREADO', 'django_id': 'NUEVO'})
            self.log_debug(f"Usuario para crear: {email} (ID: {user_id})")
        elif action == 'skip':
            successful_users_report.append({**report_info, 'accion': 'EXISTENTE', 'django_id': (user_by_email or user_by_old_id).id if (user_by_email or user_by_old_id) else 'DESCONOCIDO'})
            self.log_debug(f"Usuario existente, no modificado: {email} (ID: {user_id})")

    def _map_user_data(self, data):
        first_name = self.safe_get_and_strip(data, 'nombre')
        if len(first_name) > 150:
            self.log(f"Truncando first_name para usuario {self.get_first_present(data, ['user_id', 'id_cliente', 'id'])}", self.style.WARNING)
            first_name = first_name[:150]

        # Apellidos: soporta 'apellido1'/'apellido2' o 'apellidos'
        last_name1 = self.safe_get_and_strip(data, 'apellido1')
        last_name2 = self.safe_get_and_strip(data, 'apellido2')
        if not last_name1 and not last_name2:
            apellidos_full = self.safe_get_and_strip(data, 'apellidos')
            if apellidos_full:
                parts = apellidos_full.split()
                if len(parts) == 1:
                    last_name1 = parts[0]
                    last_name2 = ''
                else:
                    # Asume que el último token es el segundo apellido
                    last_name2 = parts[-1]
                    last_name1 = ' '.join(parts[:-1])

        last_name = f"{last_name1} {last_name2}".strip()
        if len(last_name) > 150:
            self.log(f"Truncando last_name para usuario {self.get_first_present(data, ['user_id', 'id_cliente', 'id'])}", self.style.WARNING)
            last_name = last_name[:150]
        
        telefono = self.safe_get_and_strip(data, 'telefono')
        if len(telefono) > 20:
            self.log(f"Truncando teléfono para usuario {self.get_first_present(data, ['user_id', 'id_cliente', 'id'])}", self.style.WARNING)
            telefono = telefono[:20]

        # Username: usa el proporcionado o deriva del email si no existe
        email = self.safe_get_and_strip(data, 'email').lower()
        username = self.safe_get_and_strip(data, 'username')[:150]
        if not username and email:
            username = email.split('@')[0][:150]

        return {
            # Usa 'user_id' o 'id_cliente' o 'id' como old_id
            'old_id': self.get_first_present(data, ['user_id', 'id_cliente', 'id']),
            'first_name': first_name,
            'last_name': last_name,
            'username': username,
            'telefono': telefono or None,
            'direccion': self.safe_get_and_strip(data, 'direccion') or None,
            'role': CustomUser.CUSTOMER,
            'password_is_migrated': False,
            'is_old_user': True,
            'is_active': True,
        }

    def _perform_bulk_operations(self, users_to_create, users_to_update):
        self.log(f"Iniciando operaciones ROBUSTAS: {len(users_to_create)} para crear, {len(users_to_update)} para actualizar.")
        
        # Bulk Create con ignore_conflicts
        created_count = 0
        if users_to_create:
            for user in users_to_create:
                user.set_password(TEMPORARY_PASSWORD)
            # Usar ignore_conflicts=True para ignorar conflictos automáticamente
            created_users = CustomUser.objects.bulk_create(users_to_create, batch_size=500, ignore_conflicts=True)
            created_count = len(created_users)
            self.log(f"Se crearon {created_count} usuarios (de {len(users_to_create)} intentos).", self.style.SUCCESS)

        # Update individual con manejo de errores
        updated_count = 0
        error_count = 0
        if users_to_update:
            self.log(f"Actualizando usuarios individualmente para evitar conflictos...")
            for user_instance in users_to_update:
                try:
                    user_instance.save(update_fields=['old_id', 'first_name', 'last_name', 'username', 'telefono', 'direccion', 'role', 'password_is_migrated', 'is_old_user', 'is_active', 'email'])
                    updated_count += 1
                except Exception as e:
                    error_count += 1
                    self.log(f"Error actualizando usuario {user_instance.email} (ID: {user_instance.old_id}): {e}", self.style.ERROR)
            self.log(f"Se actualizaron {updated_count} usuarios. Errores: {error_count}.", self.style.SUCCESS)

    def _generate_report_and_summary(self, successful, failed, excel_output, dry_run, start_time):
        final_excel_path = self._generate_excel_report(successful, failed, excel_output, dry_run)
        
        created_count = len([u for u in successful if u['accion'] == 'CREADO'])
        updated_count = len([u for u in successful if u['accion'] == 'ACTUALIZADO'])
        error_count = len(failed)

        # Resumen
        self.log("\nResumen de la importación:", self.style.SUCCESS)
        self.log(f"- Usuarios a crear: {created_count}")
        self.log(f"- Usuarios a actualizar: {updated_count}")
        self.log(f"- Errores: {error_count}", self.style.ERROR if error_count > 0 else self.style.SUCCESS)
        self.log(f"- Reporte Excel generado en: {final_excel_path}")
        
        end_time = time.time()
        self.log(f"Tiempo total de ejecución: {end_time - start_time:.2f} segundos.", self.style.SUCCESS)
        
        if dry_run:
            self.log("Simulación completada. Ejecuta sin --dry-run para aplicar los cambios.", self.style.WARNING)
        else:
            self.log("Importación completada exitosamente.", self.style.SUCCESS)

    def _generate_excel_report(self, successful_users, failed_users, output_file, dry_run):
        try:
            if os.path.exists(output_file):
                os.remove(output_file)
        except PermissionError:
            timestamp = int(time.time())
            base_name, ext = os.path.splitext(output_file)
            output_file = f"{base_name}_{timestamp}{ext}"
            self.log(f"Archivo en uso, creando nuevo: {output_file}", self.style.WARNING)

        wb = Workbook()
        if wb.active: wb.remove(wb.active)

        self._create_excel_sheet(wb, "Usuarios Procesados", 
            ['Acción', 'Old ID', 'Django ID', 'Email', 'Nombre', 'Apellidos', 'Teléfono', 'Username', 'Dirección'], 
            successful_users, "366092")
        
        self._create_excel_sheet(wb, "Errores",
            ['User ID', 'Email', 'Nombre', 'Apellidos', 'Teléfono', 'Motivo Error', 'Detalle Error'],
            failed_users, "C5504B")

        try:
            wb.save(output_file)
        except PermissionError:
            timestamp = int(time.time())
            base_name, ext = os.path.splitext(output_file)
            output_file = f"{base_name}_backup_{timestamp}{ext}"
            wb.save(output_file)
            self.log(f"No se pudo guardar {output_file}, guardado como: {backup_file}", self.style.WARNING)
        
        return output_file
        
    def _create_excel_sheet(self, wb, title, headers, data_list, color):
        ws = wb.create_sheet(title=title)
        
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color=color, end_color=color, fill_type="solid")
            ws.column_dimensions[get_column_letter(col)].width = 20

        for row_idx, record in enumerate(data_list, 2):
            for col_idx, header in enumerate(headers, 1):
                key = header.lower().replace(' ', '_').replace('ó', 'o')
                # Mapeo especial para claves de error
                if title == "Errores":
                    key_map = {'user_id': 'user_id', 'email': 'email', 'nombre': 'nombre', 'apellidos': 'apellidos', 'teléfono': 'telefono', 'motivo_error': 'motivo_error', 'detalle_error': 'detalle_error'}
                    key = key_map.get(key, key)
                ws.cell(row=row_idx, column=col_idx, value=record.get(key, '')) 