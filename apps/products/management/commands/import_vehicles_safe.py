import json
import os
from decimal import Decimal, InvalidOperation
from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_date
from django.db import transaction
from apps.products.models import Vehicle, Delegation

# Importar openpyxl para generar Excel
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


class Command(BaseCommand):
    help = 'Importa vehículos desde catalogo.json de forma segura usando old_id y genera reporte Excel'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta una simulación sin guardar cambios',
        )
        parser.add_argument(
            '--file',
            type=str,
            default='apps/products/management/commands/catalogo.json',
            help='Ruta al archivo JSON con los vehículos',
        )
        parser.add_argument(
            '--output-excel',
            type=str,
            default='reporte_importacion_vehiculos.xlsx',
            help='Nombre del archivo Excel de salida',
        )

    def handle(self, *args, **options):
        json_file = options['file']
        dry_run = options['dry_run']
        excel_output = options['output_excel']
        
        if not os.path.exists(json_file):
            raise CommandError(f'El archivo {json_file} no existe')

        self.stdout.write(f"{'[DRY RUN] ' if dry_run else ''}Iniciando importación de vehículos...")
        
        # Contadores
        created_count = 0
        updated_count = 0
        error_count = 0
        skipped_count = 0

        # Listas para el reporte Excel
        successful_vehicles = []
        failed_vehicles = []

        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                vehicles_data = json.load(f)
        except json.JSONDecodeError as e:
            # Intentar corregir JSON común
            self.stdout.write(self.style.WARNING(f"Error al parsear JSON: {e}"))
            self.stdout.write("Intentando corregir JSON...")
            
            with open(json_file, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Correcciones comunes
            corrected_content = self._fix_json_content(content)
            
            try:
                vehicles_data = json.loads(corrected_content)
                self.stdout.write(self.style.SUCCESS("JSON corregido exitosamente"))
            except json.JSONDecodeError as e2:
                raise CommandError(f'No se pudo parsear el JSON ni siquiera después de correcciones: {e2}')

        if not isinstance(vehicles_data, list):
            raise CommandError('El JSON debe contener una lista de vehículos')

        self.stdout.write(f"Encontrados {len(vehicles_data)} vehículos en el archivo")

        with transaction.atomic():
            for vehicle_data in vehicles_data:
                try:
                    result, vehicle_info = self._process_vehicle(vehicle_data, dry_run)
                    if result == 'created':
                        created_count += 1
                        successful_vehicles.append({**vehicle_info, 'accion': 'CREADO'})
                    elif result == 'updated':
                        updated_count += 1
                        successful_vehicles.append({**vehicle_info, 'accion': 'ACTUALIZADO'})
                    elif result == 'skipped':
                        skipped_count += 1
                        failed_vehicles.append({
                            **vehicle_info,
                            'motivo_error': 'OMITIDO (eliminado o baja)',
                            'detalle_error': f"eliminado: {vehicle_data.get('eliminado', 0)}, baja: {vehicle_data.get('baja', 0)}"
                        })
                        
                except Exception as e:
                    error_count += 1
                    error_msg = str(e)
                    self.stdout.write(
                        self.style.ERROR(
                            f"Error procesando vehículo ID {vehicle_data.get('id', 'Unknown')}: {error_msg}"
                        )
                    )
                    failed_vehicles.append({
                        'id_original': vehicle_data.get('id', 'Unknown'),
                        'nombre': vehicle_data.get('nombre', 'Sin nombre'),
                        'modelo': vehicle_data.get('Modelo', 'Sin modelo'),
                        'delegacion_id': vehicle_data.get('delegacion', 'Sin delegación'),
                        'matricula': vehicle_data.get('matricula', 'Sin matrícula'),
                        'motivo_error': 'ERROR EN PROCESAMIENTO',
                        'detalle_error': error_msg
                    })
                    continue

            if dry_run:
                self.stdout.write(self.style.WARNING("DRY RUN - Los cambios NO se han guardado"))
                # En dry run, hacemos rollback
                transaction.set_rollback(True)

        # Generar reporte Excel
        self._generate_excel_report(successful_vehicles, failed_vehicles, excel_output, dry_run)

        # Resumen
        self.stdout.write(self.style.SUCCESS(f"\nResumen de la importación:"))
        self.stdout.write(f"- Vehículos creados: {created_count}")
        self.stdout.write(f"- Vehículos actualizados: {updated_count}")
        self.stdout.write(f"- Vehículos omitidos: {skipped_count}")
        self.stdout.write(f"- Errores: {error_count}")
        self.stdout.write(f"- Reporte Excel generado: {excel_output}")
        
        if not dry_run:
            self.stdout.write(self.style.SUCCESS("✅ Importación completada exitosamente"))
        else:
            self.stdout.write(self.style.WARNING("ℹ️  Simulación completada. Ejecuta sin --dry-run para aplicar los cambios"))
    
    def _generate_excel_report(self, successful_vehicles, failed_vehicles, output_file, dry_run):
        """Genera un reporte Excel con los resultados de la importación"""
        
        wb = Workbook()
        
        # Eliminar la hoja por defecto
        default_sheet = wb.active
        wb.remove(default_sheet)
        
        # Crear hoja de vehículos exitosos
        ws_success = wb.create_sheet(title="Vehículos Importados")
        self._create_success_sheet(ws_success, successful_vehicles, dry_run)
        
        # Crear hoja de errores/omitidos
        ws_errors = wb.create_sheet(title="Errores y Omitidos")
        self._create_error_sheet(ws_errors, failed_vehicles, dry_run)
        
        # Guardar el archivo
        wb.save(output_file)
        
    def _create_success_sheet(self, worksheet, vehicles, dry_run):
        """Crea la hoja de vehículos importados exitosamente"""
        
        # Encabezados
        headers = [
            'Acción', 'ID Original', 'ID Django', 'Nombre', 'Modelo', 'Marca',
            'Delegación', 'Matrícula', 'Tipo Vehículo', 'Capacidad Dormir',
            'Precio Baja', 'Precio Media', 'Precio Alta', 'Fianza',
            'Visible Web', 'Fecha Compra', 'Fecha Venta'
        ]
        
        # Escribir encabezados con estilo
        for col, header in enumerate(headers, 1):
            cell = worksheet.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        
        # Escribir datos
        for row, vehicle in enumerate(vehicles, 2):
            worksheet.cell(row=row, column=1, value=vehicle.get('accion', ''))
            worksheet.cell(row=row, column=2, value=vehicle.get('id_original', ''))
            worksheet.cell(row=row, column=3, value=vehicle.get('id_django', ''))
            worksheet.cell(row=row, column=4, value=vehicle.get('nombre', ''))
            worksheet.cell(row=row, column=5, value=vehicle.get('modelo', ''))
            worksheet.cell(row=row, column=6, value=vehicle.get('marca', ''))
            worksheet.cell(row=row, column=7, value=vehicle.get('delegacion_nombre', ''))
            worksheet.cell(row=row, column=8, value=vehicle.get('matricula', ''))
            worksheet.cell(row=row, column=9, value=vehicle.get('tipo_vehiculo', ''))
            worksheet.cell(row=row, column=10, value=vehicle.get('capacidad_dormir', ''))
            worksheet.cell(row=row, column=11, value=vehicle.get('precio_baja', ''))
            worksheet.cell(row=row, column=12, value=vehicle.get('precio_media', ''))
            worksheet.cell(row=row, column=13, value=vehicle.get('precio_alta', ''))
            worksheet.cell(row=row, column=14, value=vehicle.get('fianza', ''))
            worksheet.cell(row=row, column=15, value=vehicle.get('visible_web', ''))
            worksheet.cell(row=row, column=16, value=vehicle.get('fecha_compra', ''))
            worksheet.cell(row=row, column=17, value=vehicle.get('fecha_venta', ''))
        
        # Ajustar ancho de columnas
        for col in range(1, len(headers) + 1):
            column_letter = get_column_letter(col)
            worksheet.column_dimensions[column_letter].width = 15
        
        # Agregar información del proceso
        info_row = len(vehicles) + 3
        worksheet.cell(row=info_row, column=1, value=f"Modo: {'DRY RUN (Simulación)' if dry_run else 'IMPORTACIÓN REAL'}")
        worksheet.cell(row=info_row + 1, column=1, value=f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        worksheet.cell(row=info_row + 2, column=1, value=f"Total procesados: {len(vehicles)}")
    
    def _create_error_sheet(self, worksheet, failed_vehicles, dry_run):
        """Crea la hoja de vehículos con errores u omitidos"""
        
        # Encabezados
        headers = [
            'ID Original', 'Nombre', 'Modelo', 'Delegación ID', 'Matrícula',
            'Motivo Error', 'Detalle Error'
        ]
        
        # Escribir encabezados con estilo
        for col, header in enumerate(headers, 1):
            cell = worksheet.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="C5504B", end_color="C5504B", fill_type="solid")
        
        # Escribir datos
        for row, vehicle in enumerate(failed_vehicles, 2):
            worksheet.cell(row=row, column=1, value=vehicle.get('id_original', ''))
            worksheet.cell(row=row, column=2, value=vehicle.get('nombre', ''))
            worksheet.cell(row=row, column=3, value=vehicle.get('modelo', ''))
            worksheet.cell(row=row, column=4, value=vehicle.get('delegacion_id', ''))
            worksheet.cell(row=row, column=5, value=vehicle.get('matricula', ''))
            worksheet.cell(row=row, column=6, value=vehicle.get('motivo_error', ''))
            worksheet.cell(row=row, column=7, value=vehicle.get('detalle_error', ''))
        
        # Ajustar ancho de columnas
        for col in range(1, len(headers) + 1):
            column_letter = get_column_letter(col)
            if col == 7:  # Columna de detalle error más ancha
                worksheet.column_dimensions[column_letter].width = 40
            else:
                worksheet.column_dimensions[column_letter].width = 15
        
        # Agregar información del proceso
        info_row = len(failed_vehicles) + 3
        worksheet.cell(row=info_row, column=1, value=f"Modo: {'DRY RUN (Simulación)' if dry_run else 'IMPORTACIÓN REAL'}")
        worksheet.cell(row=info_row + 1, column=1, value=f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        worksheet.cell(row=info_row + 2, column=1, value=f"Total con errores: {len(failed_vehicles)}")
    
    def _fix_json_content(self, content):
        """Aplica correcciones comunes a contenido JSON malformado"""
        # Remover caracteres de control y espacios problemáticos
        import re
        
        # Corregir comillas simples por dobles en valores de strings
        content = re.sub(r"'([^']*)':", r'"\1":', content)
        content = re.sub(r": '([^']*)'", r': "\1"', content)
        
        # Remover comas al final antes de }
        content = re.sub(r',(\s*})', r'\1', content)
        content = re.sub(r',(\s*])', r'\1', content)
        
        # Escapar comillas dentro de strings
        content = re.sub(r'": "([^"]*)"([^"]*)"([^"]*)"', r'": "\1\"\2\"\3"', content)
        
        return content

    def _process_vehicle(self, vehicle_data, dry_run=False):
        """Procesa un vehículo individual"""
        
        vehicle_id = vehicle_data.get('id')
        if not vehicle_id:
            raise ValueError("Vehículo sin ID")

        # Verificar si el vehículo está eliminado o de baja
        eliminado = self._parse_int(vehicle_data.get('eliminado', 0))
        baja = self._parse_int(vehicle_data.get('baja', 0))
        
        # Crear información básica del vehículo para el reporte
        basic_info = {
            'id_original': vehicle_id,
            'nombre': vehicle_data.get('nombre', 'Sin nombre'),
            'modelo': vehicle_data.get('Modelo', 'Sin modelo'),
            'delegacion_id': vehicle_data.get('delegacion', 'Sin delegación'),
            'matricula': vehicle_data.get('matricula', 'Sin matrícula')
        }

        if eliminado or baja:
            self.stdout.write(f"  Omitiendo vehículo ID {vehicle_id} (eliminado: {eliminado}, baja: {baja})")
            return 'skipped', basic_info

        # Buscar la delegación por old_id
        delegation_old_id = vehicle_data.get('delegacion')
        if not delegation_old_id:
            raise ValueError(f"Vehículo ID {vehicle_id} sin delegación")
            
        try:
            delegation = Delegation.objects.get(old_id=delegation_old_id)
        except Delegation.DoesNotExist:
            raise ValueError(f"No se encontró delegación con old_id {delegation_old_id}")

        # Mapear datos del vehículo
        vehicle_defaults = self._map_vehicle_data(vehicle_data, delegation)
        
        # Crear información completa para el Excel
        excel_info = {
            'id_original': vehicle_id,
            'nombre': vehicle_data.get('nombre', 'Sin nombre'),
            'modelo': vehicle_data.get('Modelo', 'Sin modelo'),
            'marca': self._extract_brand(vehicle_data.get('Modelo', '')),
            'delegacion_nombre': delegation.name,
            'matricula': vehicle_data.get('matricula', 'Sin matrícula'),
            'tipo_vehiculo': 'Segunda Mano' if self._parse_int(vehicle_data.get('segundaMano', 0)) else 'Alquiler',
            'capacidad_dormir': vehicle_data.get('Personas', 4),
            'precio_baja': vehicle_data.get('precioBaja', '0'),
            'precio_media': vehicle_data.get('precioMedia', '0'),
            'precio_alta': vehicle_data.get('precioAlta', '0'),
            'fianza': vehicle_data.get('fianza', '0'),
            'visible_web': 'Sí' if (vehicle_data.get('visible', 'no').lower() == 'si' or 
                                   vehicle_data.get('visibleDelegacion', 'no').lower() == 'si') else 'No',
            'fecha_compra': vehicle_data.get('fecha_compra', ''),
            'fecha_venta': vehicle_data.get('fecha_venta', '')
        }
        
        if dry_run:
            # En dry run, solo verificamos si existiría
            existing = Vehicle.objects.filter(old_id=vehicle_id).first()
            if existing:
                self.stdout.write(f"  [DRY RUN] Actualizaría vehículo: {vehicle_data.get('nombre', 'Sin nombre')} (ID: {vehicle_id})")
                excel_info['id_django'] = existing.id
                return 'updated', excel_info
            else:
                self.stdout.write(f"  [DRY RUN] Crearía vehículo: {vehicle_data.get('nombre', 'Sin nombre')} (ID: {vehicle_id})")
                excel_info['id_django'] = 'NUEVO'
                return 'created', excel_info
        
        # Crear o actualizar vehículo
        vehicle, created = Vehicle.objects.update_or_create(
            old_id=vehicle_id,
            defaults=vehicle_defaults
        )
        
        excel_info['id_django'] = vehicle.id
        
        action = "Creado" if created else "Actualizado"
        self.stdout.write(f"  {action} vehículo: {vehicle.vehicle_model} (ID: {vehicle_id})")
        
        return 'created' if created else 'updated', excel_info

    def _map_vehicle_data(self, data, delegation):
        """Mapea los datos del JSON al modelo Vehicle"""
        
        # Determinar tipo de vehículo
        segunda_mano = self._parse_int(data.get('segundaMano', 0))
        vehicle_type = Vehicle.SECOND_HAND if segunda_mano else Vehicle.ALQUILER
        
        # Fechas
        purchase_date = self._parse_date(data.get('fecha_compra'))
        sale_date = self._parse_date(data.get('fecha_venta'))
        
        # Precios
        purchase_price = self._parse_decimal(data.get('importe_compra'))
        sale_price = self._parse_decimal(data.get('importe_venta'))
        
        # Capacidades
        capacity_sleep = self._parse_int(data.get('Personas', 4))
        capacity_eat = self._parse_int(data.get('PersonasComer', capacity_sleep))
        capacity_travel = self._parse_int(data.get('PersonasViajar', capacity_sleep))
        
        # Precios por temporada
        reduced_price = self._parse_decimal(data.get('precioReducida', '0'))
        low_price = self._parse_decimal(data.get('precioBaja', '0'))
        mid_price = self._parse_decimal(data.get('precioMedia', '0'))
        high_price = self._parse_decimal(data.get('precioAlta', '0'))
        mid_high_price = self._parse_decimal(data.get('precioAltaExtra', '0'))
        
        # Días mínimos por temporada
        reduced_days = self._parse_int(data.get('periodoReducida', 3))
        low_days = self._parse_int(data.get('periodoBaja', 3))
        mid_days = self._parse_int(data.get('periodoMedia', 7))
        high_days = self._parse_int(data.get('periodoAlta', 7))
        mid_high_days = self._parse_int(data.get('periodoAltaExtra', 7))
        
        # Visible en web
        visible = data.get('visible', 'no').lower()
        visible_delegacion = data.get('visibleDelegacion', 'no').lower()
        visible_on_web = visible == 'si' or visible_delegacion == 'si'
        
        # Matrícula (puede estar vacía)
        license_plate = data.get('matricula', '').strip()
        if not license_plate:
            license_plate = f"TEMP-{data.get('id', 'XXX')}"  # Matrícula temporal
        
        # Fianza
        valor_fianza = self._parse_decimal(data.get('fianza', '0'))
        
        return {
            'vehicle_type': vehicle_type,
            'delegation': delegation,
            'visible_on_web': visible_on_web,
            'vehicle_model': data.get('Modelo', '').strip() or f"Modelo {data.get('nombre', '')}".strip(),
            'engine_power': data.get('Potencia1', '') or '140CV',  # Valor por defecto
            'license_plate': license_plate,
            'purchase_date': purchase_date,
            'sale_date': sale_date,
            'purchase_price': purchase_price,
            'sale_price': sale_price,
            'capacity_sleep': capacity_sleep,
            'capacity_eat': capacity_eat,
            'capacity_travel': capacity_travel,
            
            # Precios por temporada
            'reduced_season_min_days': reduced_days,
            'reduced_season_price': reduced_price,
            'low_season_min_days': low_days,
            'low_season_price': low_price,
            'mid_season_min_days': mid_days,
            'mid_season_price': mid_price,
            'mid_high_season_min_days': mid_high_days,
            'mid_high_season_price': mid_high_price,
            'high_season_min_days': high_days,
            'high_season_price': high_price,
            
            # Características básicas con valores por defecto
            'chassis_widened': False,
            'air_conditioning': True,
            'on_board_computer': True,
            'radio': True,
            'electric_mirrors': True,
            'cruise_control': True,
            
            # Camas (valores por defecto)
            'rear_bed_size': '190x140',
            'foldable_bed_size': '190x120',
            'overhead_bed_size': None,
            'dining_bed_size': '190x120',
            'garage_door_size': '120x60',
            
            # Cocina y equipamiento (valores por defecto)
            'kitchen_stove_burners': 3,
            'fridge_capacity': 90,
            'water_heater': 'Gas/Eléctrico',
            'heating_system': 'Truma Combi',
            'sockets_12v': 4,
            'usb_ports': 2,
            'sockets_220v': 2,
            'isofix': True,
            
            # Dimensiones (valores típicos)
            'length': Decimal('6.99'),
            'width': Decimal('2.32'),
            'height': Decimal('2.89'),
            'gross_weight': 3500,
            
            # Menaje (valores por defecto)
            'bed_sheets': capacity_sleep,
            'kitchen_cloths': 4,
            'pans': 2,
            'pots': 2,
            'plates': capacity_eat,
            'glasses': capacity_eat,
            'cutlery': capacity_eat,
            'knives': 2,
            'cutting_board': True,
            'toilet_chemical': True,
            'water_hose': True,
            'electricity_cable': True,
            'tv': True,
            'rear_camera': False,
            'reverse_sensor': True,
            'solar_panel': False,
            
            # Capacidades de depósitos (valores típicos)
            'fresh_water_capacity': 100,
            'grey_water_capacity': 95,
            'wc_capacity': 20,
            
            # Marca (extraer del modelo)
            'brand': self._extract_brand(data.get('Modelo', '')),
            
            # Otros campos
            'valor_fianza': valor_fianza,
            'url_pdf_instruction': None,
            'is_available': True,
        }

    def _extract_brand(self, modelo):
        """Extrae la marca del modelo"""
        modelo_lower = modelo.lower()
        if 'ford' in modelo_lower:
            return 'Ford'
        elif 'fiat' in modelo_lower:
            return 'Fiat'
        elif 'iveco' in modelo_lower:
            return 'Iveco'
        elif 'mercedes' in modelo_lower:
            return 'Mercedes'
        elif 'volkswagen' in modelo_lower or 'vw' in modelo_lower:
            return 'Volkswagen'
        else:
            return 'Otro'

    def _parse_int(self, value, default=0):
        """Convierte un valor a entero de forma segura"""
        if value is None or value == '':
            return default
        try:
            return int(value)
        except (ValueError, TypeError):
            return default

    def _parse_decimal(self, value, default='0.00'):
        """Convierte un valor a Decimal de forma segura"""
        if value is None or value == '' or value == '0000-00-00':
            return Decimal(str(default))
        try:
            # Limpiar el valor
            clean_value = str(value).replace(',', '.')
            return Decimal(clean_value)
        except (ValueError, TypeError, InvalidOperation):
            return Decimal(str(default))

    def _parse_date(self, date_str):
        """Convierte una fecha string a objeto date de forma segura"""
        if not date_str or date_str == '0000-00-00' or date_str == '':
            return None
        
        try:
            # Intentar formato YYYY-MM-DD
            return parse_date(date_str)
        except (ValueError, TypeError):
            return None 