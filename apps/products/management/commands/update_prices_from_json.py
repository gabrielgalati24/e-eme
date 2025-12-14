import json
import os
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from apps.products.models import Vehicle


class Command(BaseCommand):
    help = 'Actualiza los precios de temporada de vehículos usando el archivo price_vehiculos.json'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta el comando sin guardar cambios (solo muestra qué se actualizaría)',
        )
        parser.add_argument(
            '--json-file',
            type=str,
            default='price_vehiculos.json',
            help='Nombre del archivo JSON con los precios (por defecto: price_vehiculos.json)',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        json_filename = options['json_file']
        
        # Ruta del archivo JSON
        json_path = os.path.join(
            os.path.dirname(__file__),
            json_filename
        )
        
        if not os.path.exists(json_path):
            self.stdout.write(
                self.style.ERROR(f'El archivo {json_path} no existe')
            )
            return

        self.stdout.write(
            self.style.SUCCESS(f'Iniciando actualización de precios desde {json_filename}...')
        )
        if dry_run:
            self.stdout.write(self.style.WARNING('MODO DRY-RUN: No se guardarán cambios'))

        # Leer el archivo JSON
        try:
            with open(json_path, 'r', encoding='utf-8') as file:
                data = json.load(file)
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'Error al leer el archivo JSON: {e}')
            )
            return

        # Obtener los datos de la hoja
        vehicles_data = data.get('Sheet1', [])
        if not vehicles_data:
            self.stdout.write(
                self.style.ERROR('No se encontraron datos en Sheet1 del archivo JSON')
            )
            return

        self.stdout.write(f'Total de registros en JSON: {len(vehicles_data)}')

        # Contadores
        total_processed = 0
        vehicles_updated = 0
        vehicles_not_found = 0
        total_fields_updated = 0

        with transaction.atomic():
            for vehicle_data in vehicles_data:
                total_processed += 1
                matricula = vehicle_data.get('matricula', '').strip()
                
                if not matricula:
                    self.stdout.write(
                        self.style.WARNING(f'Registro {total_processed}: Matrícula vacía, saltando...')
                    )
                    continue

                # Buscar el vehículo por matrícula
                try:
                    # Limpiar matrícula de prefijos como (Z), (G), etc.
                    clean_matricula = matricula
                    if matricula.startswith('('):
                        # Extraer la matrícula después del paréntesis
                        parts = matricula.split(')')
                        if len(parts) > 1:
                            clean_matricula = parts[1].strip()
                    
                    # Buscar por matrícula exacta o limpia
                    vehicle = None
                    try:
                        vehicle = Vehicle.objects.get(license_plate=matricula)
                    except Vehicle.DoesNotExist:
                        if clean_matricula != matricula:
                            try:
                                vehicle = Vehicle.objects.get(license_plate=clean_matricula)
                            except Vehicle.DoesNotExist:
                                pass
                    
                    if not vehicle:
                        vehicles_not_found += 1
                        self.stdout.write(
                            self.style.WARNING(f'⚠️  Vehículo no encontrado: {matricula}')
                        )
                        continue

                except Exception as e:
                    self.stdout.write(
                        self.style.ERROR(f'Error al buscar vehículo {matricula}: {e}')
                    )
                    continue

                # Mapeo de precios del catálogo a campos del modelo
                # Según el mapeo proporcionado:
                # Precio Reducida (catálogo) → reduced_season_price
                # Precio Baja (catálogo) → low_season_price
                # Precio Media (catálogo) → mid_season_price
                # Precio Alta (catálogo) → mid_high_season_price
                # Precio Extra (catálogo) → high_season_price
                
                price_mappings = [
                    ('precio_reducida_catalogo', 'reduced_season_price'),
                    ('precio_baja_catalogo', 'low_season_price'),
                    ('precio_media_catalogo', 'mid_season_price'),
                    ('precio_alta_catalogo', 'mid_high_season_price'),
                    ('precio_extra_catalogo', 'high_season_price'),
                ]

                vehicle_updated = False
                fields_updated_in_vehicle = []

                for json_field, model_field in price_mappings:
                    if json_field in vehicle_data:
                        try:
                            new_price_str = vehicle_data[json_field]
                            if new_price_str and new_price_str.strip():
                                new_price = Decimal(str(new_price_str))
                                current_value = getattr(vehicle, model_field)
                                
                                # Solo actualizar si el precio es diferente
                                if current_value != new_price:
                                    if not dry_run:
                                        setattr(vehicle, model_field, new_price)
                                    
                                    fields_updated_in_vehicle.append({
                                        'field': model_field,
                                        'json_field': json_field,
                                        'old_value': current_value,
                                        'new_value': new_price
                                    })
                                    vehicle_updated = True
                                    total_fields_updated += 1
                        except (ValueError, TypeError) as e:
                            self.stdout.write(
                                self.style.WARNING(
                                    f'⚠️  Error al convertir precio {json_field} para {matricula}: {e}'
                                )
                            )

                if vehicle_updated:
                    vehicles_updated += 1
                    
                    # Mostrar información del vehículo actualizado
                    self.stdout.write(
                        self.style.HTTP_INFO(
                            f'🚐 Vehículo: {vehicle.vehicle_model} ({vehicle.license_plate})'
                        )
                    )
                    
                    for field_info in fields_updated_in_vehicle:
                        old_val = field_info['old_value'] if field_info['old_value'] is not None else 'NULL'
                        self.stdout.write(
                            f'   📊 {field_info["field"]} ({field_info["json_field"]}): {old_val} → {field_info["new_value"]}€'
                        )
                    
                    if not dry_run:
                        vehicle.save()
                        self.stdout.write(f'   ✅ Guardado exitosamente')
                    else:
                        self.stdout.write(f'   ⚠️  (No guardado - dry run)')
                    
                    self.stdout.write('')  # Línea en blanco para separar vehículos

            # Si es dry-run, hacer rollback de la transacción
            if dry_run:
                transaction.set_rollback(True)

        # Mostrar resumen final
        self.stdout.write('=' * 70)
        self.stdout.write(self.style.SUCCESS('RESUMEN DE ACTUALIZACIÓN:'))
        self.stdout.write(f'📊 Total de registros procesados: {total_processed}')
        self.stdout.write(f'🔄 Vehículos actualizados: {vehicles_updated}')
        self.stdout.write(f'❌ Vehículos no encontrados: {vehicles_not_found}')
        self.stdout.write(f'📈 Total de campos de precio actualizados: {total_fields_updated}')
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING('⚠️  Ningún cambio fue guardado (modo dry-run)')
            )
            self.stdout.write('Para aplicar los cambios, ejecuta el comando sin --dry-run')
        else:
            self.stdout.write(
                self.style.SUCCESS('✅ Todos los cambios han sido guardados exitosamente')
            )

        # Mostrar mapeo de campos utilizado
        self.stdout.write('')
        self.stdout.write(self.style.HTTP_INFO('MAPEO DE CAMPOS UTILIZADO:'))
        self.stdout.write('precio_reducida_catalogo → reduced_season_price (Temporada Reducida)')
        self.stdout.write('precio_baja_catalogo → low_season_price (Temporada Baja)')
        self.stdout.write('precio_media_catalogo → mid_season_price (Temporada Media)')
        self.stdout.write('precio_alta_catalogo → mid_high_season_price (Temporada Media-Alta)')
        self.stdout.write('precio_extra_catalogo → high_season_price (Temporada Alta)')
        
        self.stdout.write('=' * 70)