import openpyxl
from openpyxl.styles import Font, Alignment
import json
from decimal import Decimal, InvalidOperation
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.products.models import Vehicle
from apps.delegation.models import Delegation
import os
from datetime import datetime

class Command(BaseCommand):
    help = 'Importa y actualiza vehículos desde un JSON de forma masiva y eficiente.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--file-path',
            type=str,
            help='Ruta al archivo JSON de vehículos a importar. Por defecto, busca "vehiculos_catalogo_todo.json".'
        )
        parser.add_argument(
            '--output-file',
            type=str,
            default='reporte_importacion_vehiculos.xlsx',
            help='Ruta para guardar el reporte Excel.'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta el script sin realizar cambios en la base de datos.'
        )
        parser.add_argument(
            '--skip-missing-delegations',
            action='store_true',
            help='Omite los vehículos cuya delegación no existe.'
        )
        parser.add_argument(
            '--default-delegation-id',
            type=int,
            help='ID de Django de la delegación por defecto para vehículos sin delegación o con delegación inválida.'
        )
        parser.add_argument(
            '--delete-existing',
            action='store_true',
            help='Borra todos los vehículos existentes antes de la importación.'
        )
        parser.add_argument(
            '--prices-file',
            type=str,
            help='(Opcional) Ruta al JSON con precios para sobrescribir los del archivo principal.'
        )

    @transaction.atomic
    def handle(self, *args, **options):
        dry_run = options['dry_run']
        if dry_run:
            self.stdout.write(self.style.WARNING('--- EJECUTANDO EN MODO DRY RUN (NO SE GUARDARÁN CAMBIOS) ---'))

        # --- 1. Borrado (si se solicita) ---
        if options['delete_existing']:
            if not dry_run:
                count, _ = Vehicle.objects.all().delete()
                self.stdout.write(self.style.SUCCESS(f'Se han borrado {count} vehículos existentes.'))
            else:
                self.stdout.write(self.style.NOTICE('[DRY RUN] Se borrarían todos los vehículos existentes.'))

        # --- 2. Carga de datos y preparación ---
        vehicles_data = self._load_vehicles_from_json(options['file_path'])
        delegations = {d.name.strip().lower(): d for d in Delegation.objects.all()}
        default_delegation = Delegation.objects.get(id=options['default_delegation_id']) if options['default_delegation_id'] else None

        # --- 3. Procesamiento y optimización ---
        vehicles_to_create, vehicles_to_update = [], []
        successful, failed = [], []
        
        json_old_ids = {data.get('ID Original') or data.get('id') for data in vehicles_data if data.get('ID Original') or data.get('id')}
        existing_vehicles_map = {v.old_id: v for v in Vehicle.objects.filter(old_id__in=json_old_ids)}
        
        # Obtener la lista de campos a actualizar a partir del primer vehículo
        fields_to_update = list(self._map_vehicle_data(vehicles_data[0], next(iter(delegations.values()))).keys()) if vehicles_data and delegations else []
        if 'old_id' in fields_to_update:
            fields_to_update.remove('old_id')

        for data in vehicles_data:
            old_id = data.get('ID Original') or data.get('id')
            if not old_id:
                failed.append({'error': 'Falta el ID del vehículo', **data})
                continue

            delegation_name = data.get('Delegación') or data.get('delegacion')
            delegation = delegations.get(delegation_name.strip().lower()) if delegation_name else None

            if not delegation:
                if default_delegation:
                    delegation = default_delegation
                elif options['skip_missing_delegations']:
                    failed.append({'error': f'Delegación "{delegation_name}" no encontrada (omitido).', **data})
                    continue
                else:
                    failed.append({'error': f'Delegación "{delegation_name}" no encontrada.', **data})
                    continue
            
            try:
                mapped_data = self._map_vehicle_data(data, delegation)
                
                if old_id in existing_vehicles_map:
                    vehicle = existing_vehicles_map[old_id]
                    has_changed = False
                    for key, value in mapped_data.items():
                        if getattr(vehicle, key) != value:
                            setattr(vehicle, key, value)
                            has_changed = True
                    if has_changed:
                        vehicles_to_update.append(vehicle)
                        successful.append({'accion': 'ACTUALIZADO', 'id_original': old_id, 'id_django': vehicle.id, 'matricula': vehicle.license_plate, 'nombre': vehicle.vehicle_model, 'delegacion': delegation.name})
                    else:
                        successful.append({'accion': 'SIN CAMBIOS', 'id_original': old_id, 'id_django': vehicle.id, 'matricula': vehicle.license_plate, 'nombre': vehicle.vehicle_model, 'delegacion': delegation.name})
                else:
                    vehicles_to_create.append(Vehicle(**mapped_data))
                    successful.append({'accion': 'CREADO', 'id_original': old_id, 'id_django': '(Nuevo)', 'matricula': mapped_data['license_plate'], 'nombre': mapped_data['vehicle_model'], 'delegacion': delegation.name})

            except Exception as e:
                failed.append({'error': str(e), **data})

        # --- 4. Ejecución en Base de Datos ---
        if not dry_run:
            if vehicles_to_create:
                Vehicle.objects.bulk_create(vehicles_to_create)
            if vehicles_to_update and fields_to_update:
                Vehicle.objects.bulk_update(vehicles_to_update, fields_to_update)
        
        self.stdout.write(self.style.SUCCESS(f'Procesamiento finalizado. {len(vehicles_to_create)} para crear, {len(vehicles_to_update)} para actualizar.'))

        # --- 5. Actualización de precios (opcional) ---
        if options['prices_file']:
            self.stdout.write(self.style.NOTICE(f'\n--- Actualizando precios desde {options["prices_file"]} ---'))
            if not dry_run:
                self._update_prices_from_json(options['prices_file'])
            else:
                self.stdout.write(self.style.NOTICE('[DRY RUN] Se omite la actualización de precios.'))
        
        # --- 6. Reporte Final ---
        self._generate_excel_report(successful, failed, options['output_file'], dry_run)
        self.stdout.write(self.style.SUCCESS(f'Importación finalizada. {len(successful)} procesados, {len(failed)} fallidos. Reporte generado.'))

        if dry_run:
            transaction.set_rollback(True)
            self.stdout.write(self.style.WARNING("\n[DRY RUN] Todos los cambios han sido revertidos."))

    def _load_vehicles_from_json(self, json_file_path):
        if not json_file_path:
            json_file_path = os.path.join(os.path.dirname(__file__), 'vehiculos_catalogo_todo.json')
            self.stdout.write(self.style.NOTICE(f'Usando archivo por defecto: {json_file_path}'))
        if not os.path.exists(json_file_path):
            raise CommandError(f'El archivo no existe: {json_file_path}')
        
        with open(json_file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        try:
            json_data = json.loads(content)
            vehicles_data = json_data.get("Excel descargado de Admin")
            if vehicles_data is not None:
                return vehicles_data
            # Si no, intentar parsear como formato antiguo
            return json.loads(self._fix_json_content(content))
        except (json.JSONDecodeError, KeyError) as e:
            raise CommandError(f"Error al procesar el archivo JSON: {e}")

    def _update_prices_from_json(self, file_path):
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                prices_data = json.load(f).get('Sheet1', [])
        except (FileNotFoundError, json.JSONDecodeError) as e:
            self.stdout.write(self.style.ERROR(f'Error al leer el archivo de precios: {e}'))
            return

        price_map = {item['matricula'].strip(): item for item in prices_data if 'matricula' in item}
        vehicles_to_update = []
        price_fields = {
            'reduced_season_price': 'precio_reducida_catalogo',
            'low_season_price': 'precio_baja_catalogo',
            'mid_season_price': 'precio_media_catalogo',
            'high_season_price': 'precio_alta_catalogo',
            'mid_high_season_price': 'precio_media_alta_vehiculo',
        }

        for vehicle in Vehicle.objects.filter(license_plate__in=price_map.keys()):
            price_info = price_map.get(vehicle.license_plate)
            if not price_info: continue

            updated = False
            for model_field, json_key in price_fields.items():
                price_str = price_info.get(json_key)
                if price_str is not None:
                    try:
                        new_price = Decimal(str(price_str).replace(',', '.'))
                        if getattr(vehicle, model_field) != new_price:
                            setattr(vehicle, model_field, new_price)
                            updated = True
                    except InvalidOperation:
                        continue
            if updated:
                vehicles_to_update.append(vehicle)
        
        if vehicles_to_update:
            Vehicle.objects.bulk_update(vehicles_to_update, list(price_fields.keys()))
            self.stdout.write(self.style.SUCCESS(f'Se actualizaron los precios de {len(vehicles_to_update)} vehículos.'))
        else:
            self.stdout.write(self.style.WARNING('No se encontraron vehículos para actualizar precios.'))

    def _generate_excel_report(self, successful, failed, output_file, dry_run):
        wb = openpyxl.Workbook()
        ws_success = wb.active
        ws_success.title = "Resultados"
        ws_success.append(['Acción', 'ID Original', 'ID Django', 'Matrícula', 'Nombre', 'Delegación'])
        for item in successful:
            ws_success.append([item['accion'], item['id_original'], item['id_django'], item['matricula'], item['nombre'], item['delegacion']])

        if failed:
            ws_errors = wb.create_sheet("Errores")
            ws_errors.append(['ID Original', 'Matrícula', 'Nombre', 'Delegación (nombre)', 'Error'])
            for item in failed:
                delegation_name = item.get('Delegación') or item.get('delegacion')
                ws_errors.append([item.get('ID Original') or item.get('id'), item.get('Matrícula') or item.get('matricula'), item.get('Modelo') or item.get('nombre'), delegation_name, item.get('error')])
        
        if not dry_run:
            try:
                wb.save(output_file)
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"No se pudo guardar el reporte: {e}"))

    def _fix_json_content(self, content):
        content = content.strip()
        if content.endswith(','): content = content[:-1]
        if content.startswith('[') and content.endswith(']'):
            return content.replace('},]', '}]')
        return content

    def _map_vehicle_data(self, data, delegation):
        def to_bool(value, default=False):
            if value is None:
                return default
            val_lower = str(value).strip().lower()
            if val_lower in ['sí', 'si', 'yes', 'true', '1']:
                return True
            # Consideramos 'no' explícitamente como False, el resto según el default
            if val_lower in ['no', 'false', '0']:
                return False
            return default

        old_id = data.get('ID Original') or data.get('id')
        
        # --- DEBUG: Imprimir las claves del JSON ---
        if 'Visible Web' not in data and 'visible' not in data:
            self.stdout.write(self.style.WARNING(f"Vehículo ID {old_id} no tiene 'Visible Web' ni 'visible'. Claves disponibles: {list(data.keys())}"))
        # --- FIN DEBUG ---

        # Visibilidad: aceptar varias variantes de clave
        raw_visible = data.get('Visible Web') if 'Visible Web' in data else data.get('visible')
        print(raw_visible)
        return {
            'old_id': old_id,
            'vehicle_type': (data.get('Tipo') or 'rental').lower(),
            'delegation': delegation,
            'visible_on_web': to_bool(raw_visible, default=True),
            'is_available': to_bool(data.get('Disponible'), default=True),
            'vehicle_model': (data.get('Modelo') or 'Desconocido').strip(),
            'engine_power': (data.get('Potencia Motor') or '140CV').strip(),
            'license_plate': (data.get('Matrícula') or f"TEMP-{old_id}").strip(),
            'purchase_date': self._parse_date(data.get('Fecha Compra')),
            'purchase_price': self._parse_decimal(data.get('Precio Compra')),
            'capacity_sleep': self._parse_int(data.get('Capacidad Dormir')),
            'capacity_eat': self._parse_int(data.get('Capacidad Comer')),
            'capacity_travel': self._parse_int(data.get('Capacidad Viajar')),
            'reduced_season_min_days': self._parse_int(data.get('Días Min Reducida'), 3),
            'reduced_season_price': self._parse_decimal(data.get('Precio Reducida')),
            'low_season_min_days': self._parse_int(data.get('Días Min Baja'), 3),
            'low_season_price': self._parse_decimal(data.get('Precio Baja')),
            'mid_season_min_days': self._parse_int(data.get('Días Min Media'), 7),
            'mid_season_price': self._parse_decimal(data.get('Precio Media')),
            'mid_high_season_min_days': self._parse_int(data.get('Días Min Media-Alta'), 7),
            'mid_high_season_price': self._parse_decimal(data.get('Precio Media-Alta')),
            'high_season_min_days': self._parse_int(data.get('Días Min Alta'), 7),
            'high_season_price': self._parse_decimal(data.get('Precio Alta')),
            'chassis_widened': to_bool(data.get('Chasis Ensanchado')),
            'air_conditioning': to_bool(data.get('Aire Acondicionado')),
            'on_board_computer': to_bool(data.get('Ordenador Bordo')),
            'radio': to_bool(data.get('Radio')),
            'electric_mirrors': to_bool(data.get('Espejos Eléctricos')),
            'cruise_control': to_bool(data.get('Control Crucero')),
            'rear_bed_size': data.get('Tamaño Cama Trasera', ''),
            'foldable_bed_size': data.get('Tamaño Cama Plegable', ''),
            'overhead_bed_size': data.get('Tamaño Cama Cenital', ''),
            'dining_bed_size': data.get('Tamaño Cama Comedor', ''),
            'garage_door_size': data.get('Tamaño Puerta Garaje', ''),
            'kitchen_stove_burners': self._parse_int(data.get('Quemadores Cocina')),
            'fridge_capacity': self._parse_int(data.get('Capacidad Nevera')),
            'water_heater': data.get('Calentador Agua', ''),
            'heating_system': data.get('Sistema Calefacción', ''),
            'sockets_12v': self._parse_int(data.get('Enchufes 12V')),
            'usb_ports': self._parse_int(data.get('Puertos USB')),
            'sockets_220v': self._parse_int(data.get('Enchufes 220V')),
            'isofix': to_bool(data.get('Isofix')),
            'length': self._parse_decimal(data.get('Largo')),
            'width': self._parse_decimal(data.get('Ancho')),
            'height': self._parse_decimal(data.get('Alto')),
            'gross_weight': self._parse_int(data.get('Peso Bruto')),
            'bed_sheets': self._parse_int(data.get('Sábanas')),
            'kitchen_cloths': self._parse_int(data.get('Paños Cocina')),
            'pans': self._parse_int(data.get('Sartenes')),
            'pots': self._parse_int(data.get('Ollas')),
            'plates': self._parse_int(data.get('Platos')),
            'glasses': self._parse_int(data.get('Vasos')),
            'cutlery': self._parse_int(data.get('Cubiertos')),
            'knives': self._parse_int(data.get('Cuchillos')),
            'cutting_board': to_bool(data.get('Tabla Cortar')),
            'toilet_chemical': to_bool(data.get('Químico WC')),
            'water_hose': to_bool(data.get('Manguera Agua')),
            'electricity_cable': to_bool(data.get('Cable Eléctrico')),
            'tv': to_bool(data.get('TV')),
            'rear_camera': to_bool(data.get('Cámara Trasera')),
            'reverse_sensor': to_bool(data.get('Sensor Marcha Atrás')),
            'solar_panel': to_bool(data.get('Panel Solar')),
            'fresh_water_capacity': self._parse_int(data.get('Capacidad Agua Limpia')),
            'grey_water_capacity': self._parse_int(data.get('Capacidad Aguas Grises')),
            'wc_capacity': self._parse_int(data.get('Capacidad WC')),
            'brand': (data.get('Marca') or 'Desconocida').strip(),
            'valor_fianza': self._parse_decimal(data.get('Valor Fianza'), '1500.00'),
        }

    def _parse_int(self, value, default=0):
        if value is None or value == '':
            return default
        try:
            return int(value)
        except (ValueError, TypeError):
            return default

    def _parse_decimal(self, value, default='0.00'):
        if value is None or value == '':
            return Decimal(default)
        try:
            return Decimal(str(value).replace(',', '.'))
        except InvalidOperation:
            return Decimal(default)

    def _parse_date(self, date_str):
        if not date_str or '0000-00-00' in str(date_str): 
            return None
        try:
            if '/' in str(date_str):
                return datetime.strptime(str(date_str), '%d/%m/%Y').date()
            return datetime.strptime(str(date_str).split('T')[0], '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return None