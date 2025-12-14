import random
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from apps.products.models import Vehicle


class Command(BaseCommand):
    help = 'Actualiza los precios de temporada de vehículos que tengan valor null o 0 con valores aleatorios entre 50 y 200'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta el comando sin guardar cambios (solo muestra qué se actualizaría)',
        )
        parser.add_argument(
            '--min-price',
            type=float,
            default=50.0,
            help='Precio mínimo para generar (por defecto: 50)',
        )
        parser.add_argument(
            '--max-price',
            type=float,
            default=200.0,
            help='Precio máximo para generar (por defecto: 200)',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        min_price = Decimal(str(options['min_price']))
        max_price = Decimal(str(options['max_price']))

        # Validación de parámetros
        if min_price >= max_price:
            self.stdout.write(
                self.style.ERROR('El precio mínimo debe ser menor que el precio máximo')
            )
            return

        self.stdout.write(
            self.style.SUCCESS(f'Iniciando actualización de precios de vehículos...')
        )
        self.stdout.write(f'Rango de precios: {min_price}€ - {max_price}€')
        if dry_run:
            self.stdout.write(self.style.WARNING('MODO DRY-RUN: No se guardarán cambios'))

        # Obtener todos los vehículos
        vehicles = Vehicle.objects.all()
        total_vehicles = vehicles.count()
        updated_vehicles = 0
        total_fields_updated = 0

        self.stdout.write(f'Total de vehículos encontrados: {total_vehicles}')

        # Campos de precios de temporada a verificar
        price_fields = [
            'reduced_season_price',
            'low_season_price', 
            'mid_season_price',
            'mid_high_season_price',
            'high_season_price'
        ]

        with transaction.atomic():
            for vehicle in vehicles:
                vehicle_updated = False
                fields_updated_in_vehicle = []

                for field_name in price_fields:
                    current_value = getattr(vehicle, field_name)
                    
                    # Verificar si el valor es null o 0
                    if current_value is None or current_value == 0:
                        # Generar precio aleatorio entre min_price y max_price
                        new_price = Decimal(str(random.uniform(float(min_price), float(max_price))))
                        # Redondear a 2 decimales
                        new_price = new_price.quantize(Decimal('0.01'))
                        
                        if not dry_run:
                            setattr(vehicle, field_name, new_price)
                        
                        fields_updated_in_vehicle.append({
                            'field': field_name,
                            'old_value': current_value,
                            'new_value': new_price
                        })
                        vehicle_updated = True
                        total_fields_updated += 1

                if vehicle_updated:
                    updated_vehicles += 1
                    
                    # Mostrar información del vehículo actualizado
                    self.stdout.write(
                        self.style.HTTP_INFO(
                            f'🚐 Vehículo: {vehicle.vehicle_model} ({vehicle.license_plate})'
                        )
                    )
                    
                    for field_info in fields_updated_in_vehicle:
                        old_val = field_info['old_value'] if field_info['old_value'] is not None else 'NULL'
                        self.stdout.write(
                            f'   📊 {field_info["field"]}: {old_val} → {field_info["new_value"]}€'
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
        self.stdout.write('=' * 60)
        self.stdout.write(self.style.SUCCESS('RESUMEN DE ACTUALIZACIÓN:'))
        self.stdout.write(f'📊 Total de vehículos procesados: {total_vehicles}')
        self.stdout.write(f'🔄 Vehículos actualizados: {updated_vehicles}')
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

        self.stdout.write('=' * 60) 