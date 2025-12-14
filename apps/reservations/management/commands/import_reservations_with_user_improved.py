import json
import os
import math
import time
from decimal import Decimal, InvalidOperation
from datetime import datetime, date
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_date, parse_datetime
from django.utils import timezone
from django.db import transaction, connection
from django.db.utils import InterfaceError, OperationalError
from django.db.models.signals import post_save, pre_save
from django.db.models import Q, Prefetch
from apps.reservations.models import Reservation, ReservationPayment, ReservationExtra
from apps.users.models import CustomUser
from apps.products.models import Vehicle
from apps.delegation.models import Delegation
from apps.reservations import signals as reservation_signals
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from collections import defaultdict
import gc


class Command(BaseCommand):
    help = 'Importa reservas desde ficheros JSON con búsqueda mejorada de usuarios.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Ejecuta una simulación sin guardar cambios')
        parser.add_argument('--pedidos-file', type=str, default='apps/reservations/management/commands/pedidos.json', help='Ruta al archivo JSON con las reservas')
        parser.add_argument('--lineapedido-file', type=str, default='apps/reservations/management/commands/lineapedido.json', help='Ruta al archivo JSON con las líneas de pedido')
        parser.add_argument('--pagos-tpv-file', type=str, default='apps/reservations/management/commands/pagos_tpv.json', help='Ruta al archivo JSON con los pagos TPV')
        parser.add_argument('--datos-conductor-file', type=str, default='apps/reservations/management/commands/pedidos_contratos.json', help='Ruta al archivo JSON con los datos del conductor')
        parser.add_argument('--desplazamiento-file', type=str, default='apps/reservations/management/commands/desplazamiento.json', help='Ruta al archivo JSON con los datos de desplazamiento')
        parser.add_argument('--cliente-final-file', type=str, default='apps/reservations/management/commands/pedidos_datos_cliente_final.json', help='Ruta al archivo JSON con los datos detallados de clientes')
        parser.add_argument('--excel-output', type=str, default='reporte_importacion_reservas.xlsx', help='Nombre del archivo Excel de salida')
        parser.add_argument('--clear-all', action='store_true', help='PELIGRO: Borra TODAS las reservas y pagos existentes antes de importar')
        parser.add_argument('--batch-size', type=int, default=150, help='Número de reservas a procesar por lote (default: 150, optimizado)')
        parser.add_argument('--max-batch-size', type=int, default=200, help='Tamaño máximo de lote para optimización automática (default: 200)')
        parser.add_argument('--disable-gc', action='store_true', help='Desactiva garbage collection automático para máximo rendimiento')
        parser.add_argument('--only-payments', action='store_true', help='Procesa solo los pagos para reservas ya existentes (no crea/actualiza reservas)')

    def handle(self, *args, **options):
        start_time = time.time()
        self.dry_run = options['dry_run']
        self.only_payments = options['only_payments']
        
        self.stdout.write(f"{'[DRY RUN] ' if self.dry_run else ''}🔍 VERSIÓN MEJORADA - Iniciando importación con búsqueda inteligente de usuarios...")

        if options['clear_all']:
            if self.only_payments:
                self.stdout.write(self.style.WARNING("⚠️  Ignorando --clear-all porque el comando está en modo --only-payments."))
            else:
                self._clear_all_reservations()

        # 1. Cargar todos los datos y mapeos en memoria
        self._load_all_data_into_memory(options)
        
        # 2. Desconectar signals para rendimiento
        self._disconnect_email_signals()
        
        # 3. Procesar reservas con optimizaciones de memoria
        try:
            # Usar streaming para archivos grandes
            self.stdout.write("Cargando datos de reservas...")
            with open(options['pedidos_file'], 'r', encoding='utf-8') as f:
                reservations_data = json.load(f)
            
            if not isinstance(reservations_data, list):
                raise CommandError('El JSON de pedidos debe ser una lista.')

            # Almacenar los datos originales para acceso posterior
            self.original_reservations_data = {res['id']: res for res in reservations_data}

            self.stats = self._get_initial_stats()
            total_reservations = len(reservations_data)
            
            # Optimizar tamaño de lote basado en parámetros de configuración
            batch_size = options['batch_size']
            max_batch_size = options['max_batch_size']
            disable_gc = options['disable_gc']
            optimal_batch_size = min(batch_size, max_batch_size)
            total_batches = math.ceil(total_reservations / optimal_batch_size)
            
            if self.only_payments:
                self.stdout.write("⚙️  Ejecutando en modo SOLO PAGOS. No se crearán ni actualizarán reservas.")
                self._process_payments_only_mode(reservations_data, optimal_batch_size)
            else:
                self.stdout.write(f"Procesando {total_reservations} reservas en {total_batches} lotes de {optimal_batch_size} (optimizado)...")
                if disable_gc:
                    self.stdout.write("⚡ Garbage collection automático DESACTIVADO para máximo rendimiento")

                # Procesar en lotes con gestión de memoria optimizada
                for i in range(total_batches):
                    start_idx = i * optimal_batch_size
                    end_idx = start_idx + optimal_batch_size
                    batch_data = reservations_data[start_idx:end_idx]
                    
                    self.stdout.write(f"\n--- Procesando Lote {i+1}/{total_batches} ({len(batch_data)} reservas) ---")
                    self._process_batch_with_immediate_commit(batch_data, i+1, total_batches)
                    
                    # Forzar garbage collection cada 3 lotes para liberar memoria (si no está desactivado)
                    if not disable_gc and (i + 1) % 3 == 0:
                        gc.collect()
                        self.stdout.write("  🧹 Limpieza de memoria realizada")

                # Limpiar datos originales de memoria después del procesamiento
                del self.original_reservations_data
                if not disable_gc:
                    gc.collect()
                
                self._print_summary()
                self._generate_excel_report(options['excel_output'])

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"\nError catastrófico: {e}"))
            import traceback
            self.stdout.write(self.style.ERROR(traceback.format_exc()))
        finally:
            self._reconnect_email_signals()
            # Limpieza final de memoria
            gc.collect()
        
        elapsed_time = time.time() - start_time
        self.stdout.write(f"⚡ Tiempo total de ejecución: {elapsed_time:.2f} segundos.", self.style.SUCCESS)
        
        # Mostrar estadísticas de rendimiento
        if hasattr(self, 'stats'):
            total_processed = self.stats.get('created_count', 0) + self.stats.get('updated_count', 0)
            if total_processed > 0:
                rate = total_processed / elapsed_time
                self.stdout.write(f"📊 Rendimiento: {rate:.1f} reservas/segundo", self.style.SUCCESS)
                self.stdout.write(f"⚙️ Configuración: batch_size={optimal_batch_size}, gc_disabled={disable_gc}", self.style.SUCCESS)

    def _load_all_data_into_memory(self, options):
        """Carga todos los datos necesarios en memoria para procesamiento optimizado"""
        
        # Cargar líneas de pedido con ID de reserva para verificación
        self.stdout.write("Cargando líneas de pedido...")
        with open(options['lineapedido_file'], 'r', encoding='utf-8') as f:
            lineapedido_data = json.load(f)
        
        if not isinstance(lineapedido_data, list):
            raise CommandError('El JSON de líneas de pedido debe ser una lista.')

        self.lineapedido_mapping = {lp.get('id_pedido'): lp for lp in lineapedido_data}
        
        # Cargar datos de conductor
        self.stdout.write("Cargando datos de conductor...")
        with open(options['datos_conductor_file'], 'r', encoding='utf-8') as f:
            conductor_data = json.load(f)
        
        if not isinstance(conductor_data, list):
            raise CommandError('El JSON de datos del conductor debe ser una lista.')

        self.conductor_mapping = {cd.get('id_pedido'): cd for cd in conductor_data}
        
        # 🆕 NUEVO: Cargar datos detallados de clientes
        self.stdout.write("🔍 Cargando datos detallados de clientes...")
        try:
            with open(options['clientes_file'], 'r', encoding='utf-8') as f:
                clientes_data = json.load(f)
            
            if not isinstance(clientes_data, list):
                self.stdout.write(self.style.WARNING('El JSON de datos de clientes no es una lista, continuando sin datos detallados.'))
                clientes_data = []
        except FileNotFoundError:
            self.stdout.write(self.style.WARNING(f'No se encontró {options["clientes_file"]}, continuando sin datos detallados de clientes.'))
            clientes_data = []

        # Mapear datos de clientes por id_cliente para búsqueda rápida
        self.clientes_detallados_mapping = {}
        for cliente in clientes_data:
            id_cliente = cliente.get('id_cliente')
            if id_cliente:
                self.clientes_detallados_mapping[int(id_cliente)] = cliente
        
        self.stdout.write(f"✅ Datos de clientes detallados cargados: {len(self.clientes_detallados_mapping)} registros")
        
        # Cargar pagos TPV
        self.stdout.write("Cargando pagos TPV...")
        with open(options['pagos_file'], 'r', encoding='utf-8') as f:
            pagos_data = json.load(f)
        
        if not isinstance(pagos_data, list):
            raise CommandError('El JSON de pagos debe ser una lista.')

        # Agrupar pagos por ID de pedido para optimizar búsquedas
        self.pagos_mapping = {}
        for pago in pagos_data:
            id_pedido = pago.get('id_pedido')
            if id_pedido not in self.pagos_mapping:
                self.pagos_mapping[id_pedido] = []
            self.pagos_mapping[id_pedido].append(pago)
        
        # Cargar datos de desplazamiento
        self.stdout.write("Cargando datos de desplazamiento...")
        with open(options['desplazamiento_file'], 'r', encoding='utf-8') as f:
            desplazamiento_raw = json.load(f)
        
        # Manejar estructura del JSON de desplazamiento
        if isinstance(desplazamiento_raw, dict) and 'Hoja1' in desplazamiento_raw:
            desplazamiento_data = desplazamiento_raw['Hoja1']
        elif isinstance(desplazamiento_raw, list):
            desplazamiento_data = desplazamiento_raw
        else:
            raise CommandError('El JSON de desplazamiento debe ser una lista o un objeto con clave "Hoja1".')

        # Crear un mapeo directo para búsqueda rápida por código de reserva
        self.desplazamiento_mapping = {}
        for desplazamiento in desplazamiento_data:
            # Intentar múltiples campos para el código
            codigo = (desplazamiento.get('Código') or 
                     desplazamiento.get('Codigo_Reserva') or 
                     desplazamiento.get('codigo_reserva'))
            if codigo:
                self.desplazamiento_mapping[codigo] = desplazamiento

        # 🆕 MEJORADO: Cargar usuarios con múltiples índices para búsqueda
        self.stdout.write("🔍 Cargando usuarios con índices múltiples...")
        
        all_users = CustomUser.objects.all().only(
            'id', 'old_id', 'email', 'first_name', 'last_name', 'telefono', 'username'
        ).iterator(chunk_size=1000)
        
        self.existing_users = {}  # Por old_id (búsqueda principal)
        self.users_by_email = {}  # Por email
        self.users_by_phone = {}  # Por teléfono
        self.users_by_full_name = {}  # Por nombre completo
        
        for user in all_users:
            # Mapeo por old_id (búsqueda principal)
            if user.old_id is not None:
                self.existing_users[user.old_id] = user
            
            # Mapeo por email
            if user.email:
                email_clean = user.email.lower().strip()
                self.users_by_email[email_clean] = user
            
            # Mapeo por teléfono
            if user.telefono:
                # Normalizar teléfono: quitar espacios y caracteres especiales
                phone_clean = self._normalize_phone(user.telefono)
                if phone_clean:
                    self.users_by_phone[phone_clean] = user
            
            # Mapeo por nombre completo
            if user.first_name and user.last_name:
                full_name = self._normalize_name(user.first_name, user.last_name)
                self.users_by_full_name[full_name] = user

    def _normalize_phone(self, phone):
        """Normaliza un número de teléfono eliminando todo lo que no sea un dígito.
           También maneja prefijos comunes como +34.
        """
        if not phone: return ""
        phone_str = str(phone).strip()
        # Si empieza con +34 y tiene más de 9 dígitos, lo quitamos
        if phone_str.startswith('+34') and len(phone_str) > 10:
            phone_str = phone_str[3:]
        # Devolvemos solo los dígitos
        return "".join(filter(str.isdigit, phone_str))

    def _normalize_name(self, first_name, last_name):
        """Normaliza un nombre completo para búsqueda flexible (fuzzy matching).
           Convierte a minúsculas, elimina espacios extra y tildes.
        """
        full_name = f"{first_name or ''} {last_name or ''}".strip().lower()
        # Eliminar espacios duplicados
        full_name = ' '.join(full_name.split())
        # Normalizar para quitar tildes (compatible con Python 3)
        import unicodedata
        return "".join(c for c in unicodedata.normalize('NFD', full_name) if unicodedata.category(c) != 'Mn')

    def _load_users_from_db(self):
        """🆕 MEJORADO: Carga usuarios con múltiples índices para búsqueda inteligente"""
        self.stdout.write("🔍 Cargando usuarios con índices múltiples...")
        
        # Inicializar diccionarios para búsqueda multi-criterio
        self.existing_users = {}        # Por old_id
        self.users_by_email = {}        # Por email normalizado
        self.users_by_phone = {}        # Por teléfono normalizado  
        self.users_by_full_name = {}    # Por nombre completo normalizado
        
        # Cargar usuarios de la base de datos
        all_users = CustomUser.objects.all().only(
            'id', 'old_id', 'email', 'first_name', 'last_name', 'telefono', 'username'
        ).iterator(chunk_size=1000)
        
        user_count = 0
        for user in all_users:
            user_count += 1
            
            # Mapeo por old_id (método original)
            if user.old_id:
                self.existing_users[user.old_id] = user
            
            # Mapeo por email
            if user.email:
                email_clean = user.email.lower().strip()
                self.users_by_email[email_clean] = user
            
            # Mapeo por teléfono normalizado
            if user.telefono:
                phone_clean = self._normalize_phone(user.telefono)
                if phone_clean:
                    self.users_by_phone[phone_clean] = user
            
            # Mapeo por nombre completo normalizado
            if user.first_name and user.last_name:
                full_name = self._normalize_name(user.first_name, user.last_name)
                if full_name:
                    self.users_by_full_name[full_name] = user

        self.stdout.write(f"📊 Datos cargados:")
        self.stdout.write(f"  - {len(self.existing_users):,} usuarios (by old_id)")
        self.stdout.write(f"  - {len(self.users_by_email):,} usuarios (by email)")  
        self.stdout.write(f"  - {len(self.users_by_phone):,} usuarios (by teléfono)")
        self.stdout.write(f"  - {len(self.users_by_full_name):,} usuarios (by nombre)")
        self.stdout.write(f"  - {len(self.clientes_detallados_mapping):,} clientes detallados")

    def _load_all_data_into_memory(self, options):
        """Carga todos los datos necesarios de JSON y BBDD en memoria"""

        # Cargar datos de los archivos JSON
        self.stdout.write("Cargando líneas de pedido...")
        with open(options['lineapedido_file'], 'r', encoding='utf-8') as f:
            lineapedido_data = json.load(f)
        if not isinstance(lineapedido_data, list):
            raise CommandError('El JSON de líneas de pedido debe ser una lista.')
        self.lineapedido_mapping = {lp.get('id_pedido'): lp for lp in lineapedido_data}

        self.stdout.write("Cargando datos de conductor...")
        with open(options['datos_conductor_file'], 'r', encoding='utf-8') as f:
            conductor_data = json.load(f)
        if not isinstance(conductor_data, list):
            raise CommandError('El JSON de datos del conductor debe ser una lista.')
        self.conductor_mapping = {cd.get('id_pedido'): cd for cd in conductor_data}
        
        self.stdout.write("🔍 Cargando datos detallados de clientes...")
        try:
            with open(options['cliente_final_file'], 'r', encoding='utf-8') as f:
                clientes_data = json.load(f)
            if not isinstance(clientes_data, list):
                self.stdout.write(self.style.WARNING('El JSON de datos de clientes no es una lista.'))
                clientes_data = []
            self.stdout.write(f"✅ Datos de clientes detallados cargados: {len(clientes_data)} registros")
        except FileNotFoundError:
            self.stdout.write(self.style.WARNING(f'No se encontró {options["cliente_final_file"]}.'))
            clientes_data = []
        self.clientes_detallados_mapping = {c.get('id_cliente'): c for c in clientes_data}

        self.stdout.write("Cargando pagos TPV...")
        with open(options['pagos_tpv_file'], 'r', encoding='utf-8') as f:
            pagos_data = json.load(f)
        if not isinstance(pagos_data, list):
            raise CommandError('El JSON de pagos TPV debe ser una lista.')
        self.pagos_mapping = {}
        for pago in pagos_data:
            id_pedido = pago.get('id_pedido')
            if id_pedido not in self.pagos_mapping:
                self.pagos_mapping[id_pedido] = []
            self.pagos_mapping[id_pedido].append(pago)
        
        self.stdout.write("Cargando datos de desplazamiento...")
        with open(options['desplazamiento_file'], 'r', encoding='utf-8') as f:
            desplazamiento_raw = json.load(f)
        
        if isinstance(desplazamiento_raw, dict) and 'Hoja1' in desplazamiento_raw:
            desplazamiento_data = desplazamiento_raw['Hoja1']
        elif isinstance(desplazamiento_raw, list):
            desplazamiento_data = desplazamiento_raw
        else:
            raise CommandError('El JSON de desplazamiento debe ser una lista o un objeto con clave "Hoja1".')

        self.desplazamiento_mapping = {}
        for desplazamiento in desplazamiento_data:
            codigo = (desplazamiento.get('Código') or 
                     desplazamiento.get('Codigo_Reserva') or 
                     desplazamiento.get('codigo_reserva'))
            if codigo:
                self.desplazamiento_mapping[codigo] = desplazamiento

        # Cargar datos de la base de datos (después de cargar los datos de clientes)
        self._load_users_from_db()

        self.stdout.write("Cargando vehículos...")
        self.existing_vehicles = {
            v.old_id: v for v in Vehicle.objects.filter(old_id__isnull=False)
            .select_related('delegation').only('id', 'old_id', 'license_plate', 'delegation__id').iterator(chunk_size=500)
        }

        # Cargar delegaciones existentes
        self.stdout.write("Cargando delegaciones...")
        self.existing_delegations = {
            d.old_id: d for d in Delegation.objects.filter(old_id__isnull=False)
            .only('id', 'old_id', 'name').iterator(chunk_size=100)
        }

        # Cargar reservas existentes para detectar duplicados
        self.stdout.write("Cargando reservas existentes...")
        self.existing_reservations = {
            r.old_id: r for r in Reservation.objects.filter(old_id__isnull=False)
            .select_related('user', 'vehicle').only('id', 'old_id', 'start_date', 'end_date', 'user_id', 'vehicle_id').iterator(chunk_size=1000)
        }

        # Crear tuplas de reservas activas para detectar conflictos
        self.active_reservation_tuples = set()
        for reservation in self.existing_reservations.values():
            unique_tuple = (reservation.vehicle.id, reservation.start_date, reservation.end_date)
            self.active_reservation_tuples.add(unique_tuple)
        
        self.stdout.write(f"Encontradas {len(self.active_reservation_tuples)} tuplas de reservas activas existentes.")

        # Cargar objetos por defecto una sola vez
        self.target_user = CustomUser.objects.only('id', 'email').get(email='zgabrielgalati@gmail.com')
        self.default_vehicle = Vehicle.objects.select_related('delegation').only('id', 'license_plate', 'delegation__id').first()
        self.default_delegation = Delegation.objects.only('id', 'name').first()
        
        # Forzar garbage collection después de cargar datos
        gc.collect()
        
        self.stdout.write(f"📊 Datos cargados:")
        self.stdout.write(f"  - {len(self.existing_users)} usuarios (by old_id)")
        self.stdout.write(f"  - {len(self.users_by_email)} usuarios (by email)")
        self.stdout.write(f"  - {len(self.users_by_phone)} usuarios (by teléfono)")
        self.stdout.write(f"  - {len(self.users_by_full_name)} usuarios (by nombre)")
        self.stdout.write(f"  - {len(self.clientes_detallados_mapping)} clientes detallados")
        self.stdout.write(f"  - {len(self.existing_vehicles)} vehículos")
        self.stdout.write(f"  - {len(self.existing_delegations)} delegaciones")
        self.stdout.write(f"  - {len(self.existing_reservations)} reservas")

        self.stdout.write("✅ Datos cargados exitosamente.")

    def _get_user(self, res_data):
        """Búsqueda inteligente de usuarios por prioridad, excluyendo emails genéricos."""
        id_cliente = res_data.get('id_cliente')

        # --- Prioridad 1: Búsqueda por old_id (id_cliente) ---
        try:
            id_cliente_int = int(id_cliente) if id_cliente else None
            if id_cliente_int and id_cliente_int in self.existing_users:
                self.stats['user_stats']['found_by_old_id'] += 1
                return self.existing_users[id_cliente_int]
        except (ValueError, TypeError):
            pass

        # --- Obtener datos detallados del cliente para las siguientes búsquedas ---
        cliente_detallado = self.clientes_detallados_mapping.get(id_cliente_int)
        
        # Si no hay datos detallados, crear estructura mínima con email temporal
        if not cliente_detallado:
            if not self.dry_run:
                # Crear usuario con datos mínimos y email temporal
                cliente_detallado = {
                    'id_cliente': id_cliente_int,
                    'email': f'cliente_{id_cliente_int}@e-vans-temp.local',
                    'nombre': f'Cliente {id_cliente_int}',
                    'apellidos': '',
                    'telefono': '',
                    'direccion': '',
                    'localidad': '',
                    'provincia': '',
                    'cp': ''
                }
                self.stdout.write(self.style.WARNING(
                    f"    ⚠️  Sin datos detallados para id_cliente {id_cliente_int}. "
                    f"Creando usuario temporal."
                ))
            else:
                # En dry-run, registrar y usar usuario por defecto
                self.stats['user_stats']['used_default_user'] += 1
                self.stats['users_not_found'].append({
                    'id_cliente': id_cliente, 'email': '', 'telefono': '', 'nombre': '', 
                    'reason': 'NoDetailedInfo'
                })
                return self.target_user

        email = cliente_detallado.get('email', '').lower().strip()
        phone = self._normalize_phone(cliente_detallado.get('telefono'))
        nombre = cliente_detallado.get('nombre', '')
        apellidos = cliente_detallado.get('apellidos', '')
        full_name = self._normalize_name(nombre, apellidos)
        
        # Lista de emails genéricos a ignorar
        generic_emails = ['info@e-vans.es', 'reservas@e-vans.es', 'contabilidad@e-vans.es', 'admin@e-vans.es']
        generic_emails.extend([f"{delegation.lower()}@e-vans.es" for delegation in self.stats['delegation_stats'].keys()])

        # --- Prioridad 2: Búsqueda por Email (si no es genérico) ---
        if email and email not in generic_emails and email in self.users_by_email:
            self.stats['user_stats']['found_by_email'] += 1
            self.stdout.write(f"    ✅ Usuario encontrado por EMAIL: {email} (id_cliente: {id_cliente})")
            return self.users_by_email[email]

        # --- Prioridad 3: Búsqueda por Teléfono ---
        if phone and phone in self.users_by_phone:
            self.stats['user_stats']['found_by_phone'] += 1
            self.stdout.write(f"    ✅ Usuario encontrado por TELÉFONO: {phone} (id_cliente: {id_cliente})")
            return self.users_by_phone[phone]

        # --- Prioridad 4: Búsqueda por Nombre Completo ---
        if full_name and full_name in self.users_by_full_name:
            self.stats['user_stats']['found_by_name'] += 1
            self.stdout.write(f"    ✅ Usuario encontrado por NOMBRE: {full_name} (id_cliente: {id_cliente})")
            return self.users_by_full_name[full_name]

        # --- Fallback: Si todos los métodos fallan, crear un nuevo usuario ---
        if not self.dry_run:
            new_user = self._create_new_user(cliente_detallado, id_cliente_int)
            return new_user
        else:
            # En modo dry-run, no creamos el usuario, solo lo registramos
            self.stats['user_stats']['would_be_created'] += 1
            self.stats['users_not_found'].append({
                'id_cliente': id_cliente, 'email': email, 'telefono': phone, 'nombre': full_name, 
                'reason': 'Would be created'
            })
            return self.target_user # En dry-run, seguimos usando el usuario por defecto

    def _create_new_user(self, cliente_data, old_id):
        """Crea un nuevo usuario si no se encuentra y lo añade a los mapeos en memoria."""
        email = cliente_data.get('email', '').lower().strip()
        nombre = cliente_data.get('nombre', '') or f'Cliente {old_id}'
        apellidos = cliente_data.get('apellidos', '')
        telefono = self._normalize_phone(cliente_data.get('telefono'))

        # Si no hay email, generar uno temporal basado en id_cliente
        if not email:
            email = f'cliente_{old_id}@e-vans-temp.local'
            self.stdout.write(self.style.WARNING(
                f"    ⚠️  Sin email para cliente ID {old_id}. "
                f"Generando email temporal: {email}"
            ))

        self.stdout.write(f"    ✨ Creando nuevo usuario para: {email} (Cliente ID: {old_id})")

        try:
            # Construir la dirección completa
            direccion_parts = [
                cliente_data.get('direccion', ''),
                cliente_data.get('localidad', ''),
                cliente_data.get('provincia', ''),
                cliente_data.get('cp', '')
            ]
            direccion_completa = ", ".join(filter(None, direccion_parts))

            # Crear el usuario
            new_user = CustomUser.objects.create_user(
                email=email,
                password=CustomUser.objects.make_random_password(), # Contraseña aleatoria
                first_name=nombre,
                last_name=apellidos,
                telefono=telefono,
                direccion=direccion_completa,
                old_id=old_id,
                is_old_user=True,
                role=CustomUser.CUSTOMER
            )

            # Actualizar estadísticas y mapeos en memoria
            self.stats['user_stats']['created_by_script'] += 1
            self.existing_users[old_id] = new_user
            self.users_by_email[email] = new_user
            if telefono:
                self.users_by_phone[telefono] = new_user
            full_name_normalized = self._normalize_name(nombre, apellidos)
            if full_name_normalized:
                self.users_by_full_name[full_name_normalized] = new_user
            
            self.stdout.write(self.style.SUCCESS(f"    👍 Usuario {email} creado con éxito."))
            return new_user

        except Exception as e:
            self.stdout.write(self.style.ERROR(
                f"    ❌ Error al crear usuario {email} (old_id: {old_id}): {e}"
            ))
            # En caso de error (ej. email duplicado), intentar con email único
            try:
                import time
                email_unique = f'cliente_{old_id}_{int(time.time())}@e-vans-temp.local'
                self.stdout.write(f"    🔄 Reintentando con email único: {email_unique}")
                
                new_user = CustomUser.objects.create_user(
                    email=email_unique,
                    password=CustomUser.objects.make_random_password(),
                    first_name=nombre,
                    last_name=apellidos,
                    telefono=telefono,
                    direccion="",
                    old_id=old_id,
                    is_old_user=True,
                    role=CustomUser.CUSTOMER
                )
                
                # Actualizar mapeos
                self.stats['user_stats']['created_by_script'] += 1
                self.existing_users[old_id] = new_user
                self.users_by_email[email_unique] = new_user
                if telefono:
                    self.users_by_phone[telefono] = new_user
                
                self.stdout.write(self.style.SUCCESS(f"    👍 Usuario creado con email alternativo."))
                return new_user
            except Exception as e2:
                self.stdout.write(self.style.ERROR(f"    ❌ Error crítico: {e2}"))
                self.stats['user_stats']['used_default_user'] += 1
                return self.target_user

    def _get_initial_stats(self):
        return {
            'created_count': 0,
            'updated_count': 0,
            'skipped_count': 0,
            'error_count': 0,
            'user_stats': {
                'found_by_old_id': 0,
                'found_by_email': 0,
                'found_by_phone': 0,
                'found_by_name': 0,
                'used_default_user': 0,
                'created_by_script': 0,
                'would_be_created': 0, # Para dry-run
            },
            'delegation_stats': {},
            'skip_stats': defaultdict(int),
            'successful_report': [],
            'failed_report': [],
            'users_not_found': [],
        }

    def _print_summary(self):
        """Imprime un resumen detallado de la importación"""
        total = self.stats['created_count'] + self.stats['updated_count'] + self.stats['skipped_count'] + self.stats['error_count']
        
        self.stdout.write("\n" + "="*80)
        self.stdout.write("📊 RESUMEN DE IMPORTACIÓN")
        self.stdout.write("="*80)
        
        # Estadísticas generales
        self.stdout.write(f"✅ Reservas creadas: {self.stats['created_count']}")
        self.stdout.write(f"🔄 Reservas actualizadas: {self.stats['updated_count']}")
        self.stdout.write(f"⏭️  Reservas omitidas: {self.stats['skipped_count']}")
        self.stdout.write(f"❌ Errores: {self.stats['error_count']}")
        self.stdout.write(f"📈 Total procesadas: {total}")
        
        # 🆕 Estadísticas de usuarios mejoradas
        self.stdout.write("\n" + "🔍 ESTADÍSTICAS DE BÚSQUEDA DE USUARIOS:")
        self.stdout.write(f"  📋 Encontrados por old_id: {self.stats['user_stats']['found_by_old_id']}")
        self.stdout.write(f"  📧 Encontrados por email: {self.stats['user_stats']['found_by_email']}")
        self.stdout.write(f"  📞 Encontrados por teléfono: {self.stats['user_stats']['found_by_phone']}")
        self.stdout.write(f"  👤 Encontrados por nombre: {self.stats['user_stats']['found_by_name']}")
        self.stdout.write(f"  ✅ Usuarios creados por el script: {self.stats['user_stats']['created_by_script']}")
        if self.dry_run:
            self.stdout.write(f"  ⏳ Usuarios que se crearían (dry-run): {self.stats['user_stats']['would_be_created']}")
        self.stdout.write(f"  ⚠️  Usaron usuario por defecto (fallback): {self.stats['user_stats']['used_default_user']}")
        
        # Mostrar usuarios no encontrados
        users_not_found = self.stats.get('users_not_found', [])
        if users_not_found:
            self.stdout.write(f"\n⚠️  USUARIOS NO ENCONTRADOS ({len(users_not_found)}):")
            for user_info in users_not_found[:10]:  # Mostrar solo los primeros 10
                self.stdout.write(f"  ID: {user_info['id_cliente']}, Email: {user_info['email']}, Teléfono: {user_info['telefono']}, Nombre: {user_info['nombre']}")
            
            if len(users_not_found) > 10:
                self.stdout.write(f"  ... y {len(users_not_found) - 10} más.")

        # Estadísticas por delegación
        if self.stats['delegation_stats']:
            self.stdout.write("\n🏢 ESTADÍSTICAS POR DELEGACIÓN:")
            for delegation_name, count in sorted(self.stats['delegation_stats'].items()):
                self.stdout.write(f"  {delegation_name}: {count} reservas")

        # Motivos de omisión
        if any(self.stats['skip_stats'].values()):
            self.stdout.write("\n⏭️  MOTIVOS DE OMISIÓN:")
            for reason, count in sorted(self.stats['skip_stats'].items()):
                self.stdout.write(f"  {reason}: {count}")

        self.stdout.write("="*80)

    # Mantener todos los métodos existentes del comando original...
    # (Aquí iría el resto de métodos como _process_batch_with_immediate_commit, _validate_reservation_data, etc.)
    # Por brevedad, no los incluyo todos, pero en la implementación real deberían estar todos

    def _validate_reservation_data(self, data):
        if data.get('eliminado') and str(data.get('eliminado')).strip(): 
            return False, 'deleted'
        start_date = self._parse_date(data.get('fechaInicioReserva'))
        end_date = self._parse_date(data.get('fechaFinReserva'))
        if not start_date or not end_date: 
            return False, 'invalid_dates'
        if start_date >= end_date: 
            return False, 'incorrect_dates'
        if start_date < date(2019, 1, 1): 
            return False, 'old_dates'
        return True, ""

    def _parse_date(self, date_str):
        if not date_str:
            return None
        try:
            return parse_date(date_str)
        except:
            return None

    def _parse_datetime(self, datetime_str):
        if not datetime_str:
            return None
        try:
            return parse_datetime(datetime_str)
        except:
            return None

    def _parse_decimal(self, value, default='0.00'):
        if value is None or value == '':
            return Decimal(default)
        try:
            return Decimal(str(value))
        except (ValueError, InvalidOperation):
            return Decimal(default)

    def _disconnect_email_signals(self):
        """Desconectar signals que envían emails durante la importación"""
        from apps.reservations.signals import (
            update_reservation_status_on_payment,
            send_reservation_update_email,
            send_reservation_final_status_email,
            send_notification_email_on_reservation_change
        )
        
        self.stdout.write("Desconectando señales de email...")
        post_save.disconnect(update_reservation_status_on_payment, sender=ReservationPayment)
        post_save.disconnect(send_reservation_update_email, sender=Reservation)
        post_save.disconnect(send_reservation_final_status_email, sender=Reservation)
        post_save.disconnect(send_notification_email_on_reservation_change, sender=Reservation)

    def _reconnect_email_signals(self):
        """Reconectar signals después de la importación"""
        from apps.reservations.signals import (
            update_reservation_status_on_payment,
            send_reservation_update_email,
            send_reservation_final_status_email,
            send_notification_email_on_reservation_change
        )

        self.stdout.write("Reconectando señales de email...")
        post_save.connect(update_reservation_status_on_payment, sender=ReservationPayment)
        post_save.connect(send_reservation_update_email, sender=Reservation)
        post_save.connect(send_reservation_final_status_email, sender=Reservation)
        post_save.connect(send_notification_email_on_reservation_change, sender=Reservation)

    def _clear_all_reservations(self):
        """Borra todas las reservas y pagos (PELIGROSO)"""
        if self.dry_run:
            self.stdout.write("[DRY RUN] Se borrarían todas las reservas y pagos")
            return
        
        # Importar modelos de facturación
        from apps.billing.models import DelegationInvoice, DelegationInvoiceItem, Invoice
        
        # 1. Borrar items de facturas de delegación primero
        delegation_invoice_items_count = DelegationInvoiceItem.objects.count()
        DelegationInvoiceItem.objects.all().delete()
        self.stdout.write(f"🗑️  {delegation_invoice_items_count} items de facturas de delegación borrados")
        
        # 2. Borrar facturas de delegación (tienen FK protegida a Reservation)
        delegation_invoices_count = DelegationInvoice.objects.count()
        DelegationInvoice.objects.all().delete()
        self.stdout.write(f"🗑️  {delegation_invoices_count} facturas de delegación borradas")
        
        # 3. Limpiar relación ManyToMany de Invoice con Reservation
        invoices_with_reservations = Invoice.objects.filter(reservations__isnull=False).distinct()
        for invoice in invoices_with_reservations:
            invoice.reservations.clear()
        self.stdout.write(f"🗑️  Relaciones de facturas con reservas limpiadas")
        
        # 4. Borrar pagos de reservas
        payments_count = ReservationPayment.objects.count()
        ReservationPayment.objects.all().delete()
        self.stdout.write(f"🗑️  {payments_count} pagos de reservas borrados")
        
        # 5. Finalmente borrar todas las reservas
        reservations_count = Reservation.objects.count()
        Reservation.objects.all().delete()
        self.stdout.write(f"🗑️  {reservations_count} reservas borradas")
        
        self.stdout.write("❌ TODAS las reservas, pagos y facturas relacionadas han sido borrados")

    def _get_vehicle_and_delegation(self, res_data):
        """Obtiene el vehículo y delegación para una reserva"""
        # Obtener información de la línea de pedido por id_pedido
        pedido_info = self.lineapedido_mapping.get(res_data.get('id'))
        
        if not pedido_info:
            return self.default_vehicle, self.default_delegation
        
        # Buscar vehículo por old_id (id_producto en lineapedido)
        id_vehiculo = pedido_info.get('id_producto')
        try:
            vehicle = self.existing_vehicles.get(int(id_vehiculo))
        except (ValueError, TypeError):
            vehicle = None
        
        # Buscar delegación por old_id (delegacion en lineapedido)
        id_delegacion = pedido_info.get('delegacion')  
        try:
            delegation = self.existing_delegations.get(int(id_delegacion))
        except (ValueError, TypeError):
            delegation = None
            
        return vehicle or self.default_vehicle, delegation or self.default_delegation

    def _map_reservation_data(self, data, user, vehicle):
        """Mapea los datos del JSON a campos del modelo Reservation"""
        start_date = self._parse_date(data.get('fechaInicioReserva'))
        end_date = self._parse_date(data.get('fechaFinReserva'))
        # Precios y descuentos
        original_total_price = self._parse_decimal(
            data.get('total_subtotal', data.get('total_alquiler', data.get('totalMasFianzaDesplazamiento', '0')))
        )
        total_price = self._parse_decimal(data.get('total_alquiler', data.get('totalMasFianzaDesplazamiento', '0')))
        discount_amount = self._parse_decimal(
            data.get('total_descuentos', data.get('descuento', '0'))
        )

        if discount_amount <= Decimal('0.00') and original_total_price > total_price:
            discount_amount = original_total_price - total_price

        # Fecha de creación original
        created_at_dt = self._parse_datetime(data.get('fecha')) or timezone.now()
        
        conductor_info = self.conductor_mapping.get(data.get('id'), {})
        driver_name = f"{conductor_info.get('nombre', '')} {conductor_info.get('apellidos', '')}".strip()
        
        # Truncar campos que pueden ser muy largos según el modelo Reservation
        code = str(data.get('pedido', '')).strip()
        if len(code) > 50:  # Campo code tiene max_length=50
            code = code[:50]
        
        comments = str(data.get('observaciones', '')).strip()
        if len(comments) > 1000:  # Truncar comentarios muy largos
            comments = comments[:1000]
        
        # Truncar nombre del conductor - IMPORTANTE: driver_name no puede ser null
        if len(driver_name) > 100:  # Campo driver_name tiene max_length=100
            driver_name = driver_name[:100]
        
        # Asegurar que driver_name nunca sea None o vacío
        if not driver_name or driver_name.strip() == '':
            if user and user.first_name and user.last_name:
                driver_name = f"{user.first_name} {user.last_name}".strip()
            elif user and user.first_name:
                driver_name = user.first_name
            elif user and user.last_name:
                driver_name = user.last_name
            else:
                driver_name = "Conductor no especificado"
        
        # Determinar el status correcto basándose en las fechas y datos del JSON
        status = self._determine_reservation_status(data, start_date, end_date)
        
        return {
            'user': user,
            'vehicle': vehicle,
            'start_date': start_date,
            'end_date': end_date,
            'status': status,
            'code': code,
            'driver_name': driver_name,
            'comments': comments,
            'original_total_price': original_total_price,
            'discount_amount': discount_amount,
            'total_price': total_price,
            'created_at': created_at_dt,
        }
    
    def _determine_reservation_status(self, data, start_date, end_date):
        """Determina el status correcto de la reserva basándose en el campo estadoPedido del JSON.
        
        Mapeo de status válidos del modelo:
        - PRERESERVA = "prerreserva"
        - RESERVA = "reserva"
        - ALQUILER = "alquiler"
        - DEVOLUCION_FIANZA = "devolucion_fianza"
        - ANULADA = "anulada"
        """
        # Prioridad 1: Verificar si la reserva fue eliminada en el sistema original
        if data.get('eliminado') and str(data.get('eliminado')).strip():
            return 'anulada'
        
        # Prioridad 2: Usar el campo `estadoPedido` que mapea directamente los estados
        try:
            # Limpiamos el valor por si viene como string o con espacios
            estado_pedido = int(str(data.get('estadoPedido', '0')).strip())
        except (ValueError, TypeError):
            estado_pedido = 0
        
        # Mapeo de estados del sistema antiguo al nuevo
        status_map = {
            1: 'prerreserva',
            2: 'reserva',
            3: 'alquiler',
            4: 'devolucion_fianza',  # "Devuelta" se mapea a "Devolución fianza"
            5: 'devolucion_fianza',
        }
        
        # Si el estado está en nuestro mapeo, lo devolvemos
        if estado_pedido in status_map:
            return status_map[estado_pedido]
        
        # Prioridad 3 (Fallback): Si no hay estadoPedido, inferir por pagado/confirmado
        try:
            if int(data.get('pagado', 0)) and int(data.get('confirmado', 0)):
                return 'reserva'
        except (ValueError, TypeError):
            pass
        
        # Por defecto, asignar como prereserva
        return 'prerreserva'

    def _process_batch_with_immediate_commit(self, batch_data, batch_num, total_batches):
        """Procesa un lote de reservas con commit inmediato"""
        reservations_to_create_dict = {}
        reservations_to_update = []
        batch_stats = {'processed': 0, 'created': 0, 'updated': 0, 'skipped': 0, 'errors': 0}
        
        # Fase 1: Preparar datos
        self.stdout.write(f"  Preparando datos del lote {batch_num}...")
        for res_data in batch_data:
            batch_stats['processed'] += 1
            
            is_valid, reason = self._validate_reservation_data(res_data)
            if not is_valid:
                batch_stats['skipped'] += 1
                self.stats['skipped_count'] += 1
                self.stats['skip_stats'][reason] += 1
                continue

            try:
                vehicle, delegation = self._get_vehicle_and_delegation(res_data)
                user = self._get_user(res_data)
                mapped_data = self._map_reservation_data(res_data, user, vehicle)

                if not all([vehicle, mapped_data.get('start_date'), mapped_data.get('end_date')]):
                    batch_stats['skipped'] += 1
                    self.stats['skipped_count'] += 1
                    self.stats['skip_stats']['invalid_data_for_key'] += 1
                    continue

                if res_data['id'] in self.existing_reservations:
                    instance = self.existing_reservations[res_data['id']]
                    for key, value in mapped_data.items():
                        if key != 'created_at':
                            setattr(instance, key, value)
                    reservations_to_update.append(instance)
                    batch_stats['updated'] += 1
                else:
                    unique_tuple = (vehicle.id, mapped_data['start_date'], mapped_data['end_date'])
                    
                    if unique_tuple in self.active_reservation_tuples:
                        batch_stats['skipped'] += 1
                        self.stats['skipped_count'] += 1
                        self.stats['skip_stats']['db_conflict'] += 1
                        continue

                    new_reservation = Reservation(old_id=res_data['id'], **mapped_data)

                    if unique_tuple in reservations_to_create_dict:
                        existing_in_batch = reservations_to_create_dict[unique_tuple]
                        batch_stats['skipped'] += 1
                        self.stats['skipped_count'] += 1
                        self.stats['skip_stats']['intra_batch_duplicate'] += 1
                        
                        if new_reservation.created_at > existing_in_batch.created_at:
                            reservations_to_create_dict[unique_tuple] = new_reservation
                    else:
                        reservations_to_create_dict[unique_tuple] = new_reservation
                        batch_stats['created'] += 1

                if delegation:
                    self.stats['delegation_stats'][delegation.name] = self.stats['delegation_stats'].get(delegation.name, 0) + 1
            
            except Exception as e:
                batch_stats['errors'] += 1
                self.stats['error_count'] += 1

        reservations_to_create = list(reservations_to_create_dict.values())
        
        # Fase 2: Guardar en base de datos con commit inmediato
        self.stdout.write(f"  Guardando en BBDD: {len(reservations_to_create)} nuevas, {len(reservations_to_update)} actualizaciones...")
        
        if not self.dry_run:
            try:
                with transaction.atomic():
                    if reservations_to_update:
                        update_fields = [
                            'user', 'vehicle', 'start_date', 'end_date', 'status', 'code',
                            'driver_name', 'comments', 'total_price'
                        ]
                        Reservation.objects.bulk_update(reservations_to_update, update_fields, batch_size=100)
                        self.stdout.write(f"    ✓ {len(reservations_to_update)} reservas actualizadas")
                    
                    if reservations_to_create:
                        created_at_mapping = {res.old_id: res.created_at for res in reservations_to_create}
                        
                        Reservation.objects.bulk_create(reservations_to_create, batch_size=100, ignore_conflicts=False)
                        self.stdout.write(f"    ✓ {len(reservations_to_create)} reservas creadas")
                        
                        if created_at_mapping:
                            newly_created = Reservation.objects.filter(
                                old_id__in=created_at_mapping.keys()
                            ).only('id', 'old_id', 'created_at')
                            
                            for res in newly_created:
                                correct_date = created_at_mapping.get(res.old_id)
                                if correct_date:
                                    res.created_at = correct_date
                            
                            Reservation.objects.bulk_update(newly_created, ['created_at'], batch_size=100)
                    
                    # Actualizar el set de tuplas activas
                    for res in reservations_to_create:
                        unique_tuple = (res.vehicle.id, res.start_date, res.end_date)
                        self.active_reservation_tuples.add(unique_tuple)
                
                self.stdout.write(f"  ✅ Lote {batch_num} completado exitosamente")
                
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"  ❌ Error en lote {batch_num}: {e}"))
        
        # Actualizar estadísticas globales
        self.stats['created_count'] += batch_stats['created']
        self.stats['updated_count'] += batch_stats['updated']
        
        # Mostrar progreso del lote
        # Procesar pagos después de crear/actualizar reservas (solo si no es dry-run ni modo solo pagos)
        if not self.dry_run and not self.only_payments:
            all_reservations = reservations_to_create + reservations_to_update
            if all_reservations:
                self._process_payments_for_batch(all_reservations)

        self.stdout.write(f"  📊 Lote {batch_num}: {batch_stats['created']} creadas, {batch_stats['updated']} actualizadas, {batch_stats['skipped']} omitidas, {batch_stats['errors']} errores")

    def _generate_excel_report(self, filename):
        """Genera reporte Excel simplificado"""
        self.stdout.write(f"📋 Generando reporte Excel: {filename}")
        # Por ahora solo un mensaje, se puede implementar más tarde si es necesario

    def _process_payments_only_mode(self, reservations_data, batch_size):
        total_reservations = len(reservations_data)
        total_batches = math.ceil(total_reservations / batch_size) or 1
        self.stdout.write(f"Procesando pagos para {total_reservations} reservas en {total_batches} lotes...")

        for i in range(total_batches):
            start_idx = i * batch_size
            end_idx = start_idx + batch_size
            batch_data = reservations_data[start_idx:end_idx]
            old_ids = [res.get('id') for res in batch_data if res.get('id')]

            if not old_ids:
                continue

            reservations_batch = list(
                Reservation.objects.filter(old_id__in=old_ids)
                .only(
                    'id', 'old_id', 'total_price', 'start_date', 'end_date', 'status',
                    'deposit_amount', 'deposit_paid', 'deposit_payment_method', 'created_at'
                )
            )

            if not reservations_batch:
                continue

            self.stdout.write(f"\n--- Pagos Lote {i+1}/{total_batches} ({len(reservations_batch)} reservas existentes) ---")
            self._process_payments_for_batch(reservations_batch)

        self.stdout.write("\n✅ Procesamiento de pagos finalizado.")

    def _process_payments_for_batch(self, reservations):
        """Procesa pagos para un lote de reservas."""
        if not reservations:
            return

        batch_old_ids = [r.old_id for r in reservations if getattr(r, 'old_id', None) is not None]
        if not batch_old_ids:
            return

        reservations_from_db = {
            r.old_id: r for r in Reservation.objects.filter(old_id__in=batch_old_ids)
            .only(
                'id', 'old_id', 'total_price', 'start_date', 'end_date', 'status',
                'deposit_amount', 'deposit_paid', 'deposit_payment_method', 'code', 'created_at'
            )
        }

        if not reservations_from_db:
            return

        existing_payments = {
            p.transaction_id: p for p in ReservationPayment.objects.filter(
                reservation__old_id__in=batch_old_ids
            ).select_related('reservation').only(
                'id', 'transaction_id', 'reservation_id', 'amount', 'payment_date',
                'source', 'payment_method', 'status', 'notes'
            )
        }

        payments_to_create, payments_to_update = [], []
        payments_to_delete = []
        payment_count = 0

        for res_old_id, reservation_instance in reservations_from_db.items():
            pagos_data = self.pagos_mapping.get(res_old_id, [])
            total_price_alquiler = reservation_instance.total_price or Decimal('0.00')
            current_payments_for_res = []

            # 1. Procesar pagos TPV
            tpv_payments_for_res = []
            for pago_data in pagos_data:
                payment_count += 1
                transaction_id = f"migrated_{pago_data.get('id')}"
                payment_defaults = self._map_payment_data(pago_data, reservation_instance)
                payment = self._upsert_payment(
                    transaction_id,
                    payment_defaults,
                    existing_payments,
                    payments_to_create,
                    payments_to_update,
                )
                tpv_payments_for_res.append(payment)

            total_tpv = sum(p.amount for p in tpv_payments_for_res)

            # 2. Calcular pagos adicionales según total_pagado
            original_reservation_data = self.original_reservations_data.get(res_old_id)
            if original_reservation_data and original_reservation_data.get('total_pagado') is not None:
                total_pagado_value = self._parse_decimal(original_reservation_data.get('total_pagado', '0.00'))

                if total_pagado_value > Decimal('0.01'):
                    fianza_amount = Decimal('540.00')

                    if total_pagado_value < total_price_alquiler:
                        pago_delegacion_amount = total_price_alquiler - total_pagado_value
                        pago_transferencia_amount = total_pagado_value - total_tpv

                        if pago_delegacion_amount > Decimal('0.01'):
                            auto_transaction_id_delegacion = f"auto_delegacion_diferencia_{res_old_id}"
                            pago_delegacion = self._upsert_payment(
                                auto_transaction_id_delegacion,
                                {
                                    'reservation': reservation_instance,
                                    'amount': pago_delegacion_amount,
                                    'payment_date': reservation_instance.start_date,
                                    'source': 'delegacion',
                                    'payment_method': None,
                                    'status': 'completed',
                                    'notes': (
                                        f"Pago en delegación. Diferencia: {total_price_alquiler}€ - "
                                        f"{total_pagado_value}€ = {pago_delegacion_amount}€"
                                    ),
                                },
                                existing_payments,
                                payments_to_create,
                                payments_to_update,
                            )
                            current_payments_for_res.append(pago_delegacion)
                            self.stdout.write(
                                f"    - Reserva {res_old_id}: Pago DELEGACIÓN (diferencia) {pago_delegacion_amount}€"
                            )

                        if pago_transferencia_amount > Decimal('0.01'):
                            auto_transaction_id_transferencia = f"auto_transferencia_central_{res_old_id}"
                            pago_transferencia = self._upsert_payment(
                                auto_transaction_id_transferencia,
                                {
                                    'reservation': reservation_instance,
                                    'amount': pago_transferencia_amount,
                                    'payment_date': reservation_instance.start_date,
                                    'source': 'delegacion',
                                    'payment_method': 'transferencia',
                                    'status': 'completed',
                                    'notes': (
                                        f"Pago por transferencia (central). Total pagado: {total_pagado_value}€ - "
                                        f"TPV: {total_tpv}€ = {pago_transferencia_amount}€"
                                    ),
                                },
                                existing_payments,
                                payments_to_create,
                                payments_to_update,
                            )
                            current_payments_for_res.append(pago_transferencia)
                            self.stdout.write(
                                f"    - Reserva {res_old_id}: Pago TRANSFERENCIA (menor) {pago_transferencia_amount}€"
                            )

                    elif total_pagado_value > total_price_alquiler:
                        diferencia = total_pagado_value - total_price_alquiler
                        fianza_pagada = diferencia >= fianza_amount
                        total_ajustado = total_pagado_value - (fianza_amount if fianza_pagada else Decimal('0'))
                        desplazamiento_calculado = total_ajustado - total_price_alquiler if fianza_pagada else diferencia

                        if desplazamiento_calculado > Decimal('0.01'):
                            auto_transaction_id_desplazamiento = f"auto_desplazamiento_{res_old_id}"
                            pago_desplazamiento = self._upsert_payment(
                                auto_transaction_id_desplazamiento,
                                {
                                    'reservation': reservation_instance,
                                    'amount': desplazamiento_calculado,
                                    'payment_date': reservation_instance.start_date,
                                    'source': 'pagos_varios_delegacion',
                                    'payment_method': None,
                                    'status': 'completed',
                                    'notes': f"Pago en delegación - varios (desplazamiento). Excedente: {desplazamiento_calculado}€",
                                },
                                existing_payments,
                                payments_to_create,
                                payments_to_update,
                            )
                            current_payments_for_res.append(pago_desplazamiento)
                            self.stdout.write(
                                f"    - Reserva {res_old_id}: Pago DESPLAZAMIENTO {desplazamiento_calculado}€"
                            )

                        pago_transferencia_amount = total_price_alquiler + desplazamiento_calculado - total_tpv
                        if pago_transferencia_amount > Decimal('0.01'):
                            auto_transaction_id_transferencia = f"auto_transferencia_central_{res_old_id}"
                            pago_transferencia = self._upsert_payment(
                                auto_transaction_id_transferencia,
                                {
                                    'reservation': reservation_instance,
                                    'amount': pago_transferencia_amount,
                                    'payment_date': reservation_instance.start_date,
                                    'source': 'delegacion',
                                    'payment_method': 'transferencia',
                                    'status': 'completed',
                                    'notes': (
                                        f"Pago por transferencia (central). Cálculo: {total_price_alquiler}€ + "
                                        f"{desplazamiento_calculado}€ - {total_tpv}€ = {pago_transferencia_amount}€"
                                    ),
                                },
                                existing_payments,
                                payments_to_create,
                                payments_to_update,
                            )
                            current_payments_for_res.append(pago_transferencia)
                            self.stdout.write(
                                f"    - Reserva {res_old_id}: Pago TRANSFERENCIA (mayor) {pago_transferencia_amount}€"
                            )

                    else:
                        pago_transferencia_amount = total_price_alquiler - total_tpv
                        if pago_transferencia_amount > Decimal('0.01'):
                            auto_transaction_id_transferencia = f"auto_transferencia_central_{res_old_id}"
                            pago_transferencia = self._upsert_payment(
                                auto_transaction_id_transferencia,
                                {
                                    'reservation': reservation_instance,
                                    'amount': pago_transferencia_amount,
                                    'payment_date': reservation_instance.start_date,
                                    'source': 'delegacion',
                                    'payment_method': 'transferencia',
                                    'status': 'completed',
                                    'notes': (
                                        f"Pago por transferencia (central). Total alquiler: {total_price_alquiler}€ - "
                                        f"TPV: {total_tpv}€ = {pago_transferencia_amount}€"
                                    ),
                                },
                                existing_payments,
                                payments_to_create,
                                payments_to_update,
                            )
                            current_payments_for_res.append(pago_transferencia)
                            self.stdout.write(
                                f"    - Reserva {res_old_id}: Pago TRANSFERENCIA (igual) {pago_transferencia_amount}€"
                            )

            current_payments_for_res.extend(tpv_payments_for_res)

            for payment in current_payments_for_res:
                if payment.pk and payment not in payments_to_update:
                    payments_to_update.append(payment)
                elif not payment.pk and payment not in payments_to_create:
                    payments_to_create.append(payment)

        if self.dry_run:
            self.stdout.write(
                f"    [DRY RUN] Se crearían {len(payments_to_create)} pagos y se actualizarían {len(payments_to_update)}."
            )
            return

        if payments_to_update:
            ReservationPayment.objects.bulk_update(
                payments_to_update,
                ['amount', 'payment_date', 'status', 'notes', 'source', 'payment_method'],
                batch_size=50
            )
        if payments_to_create:
            ReservationPayment.objects.bulk_create(payments_to_create, batch_size=50)

        if payments_to_delete:
            pks_to_delete = [p.pk for p in payments_to_delete if p.pk]
            if pks_to_delete:
                ReservationPayment.objects.filter(pk__in=pks_to_delete).delete()
                self.stdout.write(f"    - Se han borrado {len(pks_to_delete)} pagos excedentes.")

        auto_payments_created = self._create_auto_payments_and_handle_deposits(reservations_from_db)
        total_processed = len(payments_to_create) + len(payments_to_update) + auto_payments_created
        if total_processed:
            self.stdout.write(
                f"    ✓ Pagos: {len(payments_to_create)} creados, {len(payments_to_update)} actualizados, {auto_payments_created} automáticos."
            )

    def _create_auto_payments_and_handle_deposits(self, reservations_from_db):
        auto_payments_to_create = []
        payments_to_update = []
        reservations_to_update = []

        all_reservation_ids = [r.id for r in reservations_from_db.values() if r.id is not None]
        if not all_reservation_ids:
            return 0

        payments = ReservationPayment.objects.filter(reservation_id__in=all_reservation_ids)
        payments_by_reservation = {}
        for payment in payments:
            payments_by_reservation.setdefault(payment.reservation_id, []).append(payment)

        for res_old_id, reservation_instance in reservations_from_db.items():
            if reservation_instance.status != 'devolucion_fianza' or not reservation_instance.id:
                continue

            reservation_payments = payments_by_reservation.get(reservation_instance.id, [])
            has_migrated_deposit = any(
                p.payment_method in ['delegacion_migration', 'transferencia_migration', 'deposit_from_tpv_migration']
                for p in reservation_payments
            )
            if has_migrated_deposit:
                continue

            has_total_pagado_payment = any('total_pagado' in (p.notes or '') for p in reservation_payments)
            if has_total_pagado_payment:
                total_paid_all = sum(p.amount for p in reservation_payments)
                total_price = reservation_instance.total_price or Decimal('0.00')
                if abs(total_paid_all - total_price) < Decimal('0.01') and not reservation_instance.deposit_paid:
                    reservation_instance.deposit_paid = True
                    reservation_instance.deposit_payment_method = 'delegacion'
                    reservations_to_update.append(reservation_instance)
                    self.stdout.write(
                        f"    - Reserva {res_old_id}: Fianza marcada como pagada en delegación (total_pagado)"
                    )
                continue

            total_paid_tpv = sum(p.amount for p in reservation_payments if p.payment_method == 'tpv_legacy')
            total_price = reservation_instance.total_price or Decimal('0.00')
            deposit_amount = reservation_instance.deposit_amount or Decimal('0.00')
            fianza_amount_check = Decimal('540.00')

            if total_paid_tpv > total_price and abs(total_paid_tpv - (total_price + fianza_amount_check)) < Decimal('0.01'):
                if not reservation_instance.deposit_paid:
                    reservation_instance.deposit_paid = True
                    reservation_instance.deposit_payment_method = 'tpv'
                    reservations_to_update.append(reservation_instance)
                    self.stdout.write(
                        f"    - Reserva {res_old_id}: Fianza marcada como pagada por TPV (incluida en pago)"
                    )
                continue

            elif abs(total_paid_tpv - total_price) < Decimal('0.01') and deposit_amount > 0:
                if not reservation_instance.deposit_paid:
                    reservation_instance.deposit_paid = True
                    reservation_instance.deposit_payment_method = 'delegacion'
                    reservations_to_update.append(reservation_instance)
                    self.stdout.write(f"    - Reserva {res_old_id}: Fianza marcada como pagada en delegación (TPV)")
                continue

        for res_old_id, reservation_instance in reservations_from_db.items():
            if not reservation_instance.id:
                continue
            if reservation_instance.status == Reservation.PRERESERVA:
                continue
            
            reservation_payments = payments_by_reservation.get(reservation_instance.id, [])
            total_paid = sum(p.amount for p in reservation_payments)
            total_price = reservation_instance.total_price or Decimal('0.00')
            pending_amount = total_price - total_paid

            if pending_amount > Decimal('0.01'):
                auto_transaction_id = f"auto_transfer_migration_{res_old_id}"
                if not any(p.transaction_id == auto_transaction_id for p in reservation_payments):
                    auto_payment = ReservationPayment(
                        transaction_id=auto_transaction_id,
                        reservation=reservation_instance,
                        amount=pending_amount,
                        payment_date=self._get_payment_reference_date(reservation_instance),
                        source='transferencia',
                        payment_method='transferencia_migration',
                        status='completed',
                        notes=(
                            "Pago automático generado en migración para cuadrar el alquiler. "
                            f"Saldo pendiente: {pending_amount}€."
                        )
                    )
                    auto_payments_to_create.append(auto_payment)
                    self.stdout.write(
                        f"    - Reserva {res_old_id}: Creado pago automático transferencia {pending_amount}€"
                    )

        if self.dry_run:
            self.stdout.write(
                f"    [DRY RUN] Se crearían {len(auto_payments_to_create)} pagos automáticos y se actualizarían {len(reservations_to_update)} reservas."
            )
            return len(auto_payments_to_create)

        if auto_payments_to_create:
            ReservationPayment.objects.bulk_create(auto_payments_to_create, batch_size=50)
        if payments_to_update:
            ReservationPayment.objects.bulk_update(payments_to_update, ['amount', 'notes'], batch_size=50)
        if reservations_to_update:
            Reservation.objects.bulk_update(reservations_to_update, ['deposit_paid', 'deposit_payment_method'], batch_size=50)

        return len(auto_payments_to_create)

    def _map_payment_data(self, pago_data, reservation_instance):
        return {
            'reservation': reservation_instance,
            'amount': self._parse_decimal(pago_data.get('importePagado', pago_data.get('importe_pagado', '0.00'))),
            'payment_date': self._parse_datetime_to_date(pago_data.get('fecha')) or reservation_instance.start_date,
            'source': 'online',
            'payment_method': 'tpv_legacy',
            'status': 'completed',
            'notes': f"Migrado TPV. Comisión: {pago_data.get('comision', '0')}€. ID original: {pago_data.get('id')}"
        }

    def _parse_datetime_to_date(self, datetime_str):
        dt = self._parse_datetime(datetime_str)
        return dt.date() if dt else None

    def _upsert_payment(self, transaction_id, payment_defaults, existing_payments, payments_to_create, payments_to_update):
        existing = existing_payments.get(transaction_id)
        if existing:
            changed = False
            for key, value in payment_defaults.items():
                if getattr(existing, key) != value:
                    setattr(existing, key, value)
                    changed = True
            if changed and existing not in payments_to_update:
                payments_to_update.append(existing)
            return existing

        payment = ReservationPayment(transaction_id=transaction_id, **payment_defaults)
        payments_to_create.append(payment)
        existing_payments[transaction_id] = payment
        return payment

    def _get_payment_reference_date(self, reservation_instance):
        created_at = getattr(reservation_instance, 'created_at', None)
        if created_at:
            return created_at.date()
        return reservation_instance.start_date or reservation_instance.end_date


