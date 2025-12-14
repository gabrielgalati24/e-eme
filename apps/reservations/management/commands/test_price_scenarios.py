from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta
from apps.reservations.models import Reservation, SeasonPeriod
from apps.reservations.serializers import ReservationSerializer
from apps.products.models import Vehicle
from apps.users.models import CustomUser
from rest_framework.test import APIRequestFactory


class Command(BaseCommand):
    help = 'Prueba diferentes escenarios de cálculo de precios'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            type=str,
            required=True,
            help='Email del usuario para crear las reservas de prueba',
        )

    def handle(self, *args, **options):
        user_email = options['email']

        self.stdout.write(
            self.style.SUCCESS('🧪 Probando diferentes escenarios de precios...')
        )

        # Buscar usuario
        try:
            user = CustomUser.objects.get(email=user_email)
            self.stdout.write(f'👤 Usuario: {user.first_name} {user.last_name}')
        except CustomUser.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'❌ Usuario no encontrado: {user_email}'))
            return

        # Buscar vehículo
        vehicle = Vehicle.objects.first()
        if not vehicle:
            self.stdout.write(self.style.ERROR('❌ No hay vehículos disponibles'))
            return

        self.stdout.write(f'🚐 Vehículo: {vehicle.vehicle_model}')

        # Crear un request falso
        factory = APIRequestFactory()
        
        scenarios = [
            {
                'name': 'Reserva de 2 días (antes: 1 día, ahora: 2 días)',
                'start_offset': 370,
                'duration': 1  # end_date = start_date + 1 día = 2 días totales
            },
            {
                'name': 'Reserva de 3 días (antes: 2 días, ahora: 3 días)',
                'start_offset': 375,
                'duration': 2  # end_date = start_date + 2 días = 3 días totales
            },
            {
                'name': 'Reserva de 7 días (antes: 6 días, ahora: 7 días)',
                'start_offset': 380,
                'duration': 6  # end_date = start_date + 6 días = 7 días totales
            }
        ]

        for scenario in scenarios:
            self.stdout.write('')
            self.stdout.write('=' * 60)
            self.stdout.write(f'🧪 PROBANDO: {scenario["name"]}')
            self.stdout.write('=' * 60)
            
            # Calcular fechas
            start_date = timezone.now().date() + timedelta(days=scenario['start_offset'])
            end_date = start_date + timedelta(days=scenario['duration'])
            
            # Calcular días
            correct_days = (end_date - start_date).days + 1
            old_method_days = (end_date - start_date).days
            
            self.stdout.write(f'📅 Fechas: {start_date} al {end_date}')
            self.stdout.write(f'📊 Días (método anterior): {old_method_days}')
            self.stdout.write(f'📊 Días (método correcto): {correct_days}')
            
            # Probar cálculo manual
            serializer = ReservationSerializer()
            price_data = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
            
            self.stdout.write(f'💰 Precio diario calculado: {price_data["daily_price"]}€')
            self.stdout.write(f'🏷️  Temporada: {price_data["season_type"]}')
            self.stdout.write(f'💰 Total calculado: {price_data["total_price"]}€')
            
            # Crear reserva
            reservation_data = {
                'user_id': user.id,
                'vehicle_id': vehicle.id,
                'start_date': start_date,
                'end_date': end_date,
                'driver_name': f'{user.first_name} {user.last_name}',
                'status': 'prerreserva'
            }

            request = factory.post('/api/reservations/', reservation_data)
            request.user = user
            
            serializer = ReservationSerializer(data=reservation_data, context={'request': request})
            
            if serializer.is_valid():
                try:
                    reservation = serializer.save()
                    
                    # Verificar resultados
                    expected_total = float(reservation.daily_price) * correct_days
                    actual_total = float(reservation.total_price)
                    old_method_total = float(reservation.daily_price) * old_method_days
                    
                    self.stdout.write('')
                    self.stdout.write('📊 RESULTADOS:')
                    self.stdout.write(f'   Precio diario guardado: {reservation.daily_price}€')
                    self.stdout.write(f'   Precio total guardado: {actual_total}€')
                    self.stdout.write('')
                    self.stdout.write('🧮 COMPARACIÓN:')
                    self.stdout.write(f'   Método anterior: {old_method_days} días × {reservation.daily_price}€ = {old_method_total}€')
                    self.stdout.write(f'   Método corregido: {correct_days} días × {reservation.daily_price}€ = {expected_total}€')
                    self.stdout.write(f'   Diferencia: +{expected_total - old_method_total}€')
                    
                    if abs(expected_total - actual_total) < 0.01:
                        self.stdout.write(self.style.SUCCESS('   ✅ ¡CORRECTO! El precio se calculó bien'))
                    else:
                        self.stdout.write(self.style.ERROR(f'   ❌ INCORRECTO! Diferencia: {abs(expected_total - actual_total)}€'))
                    
                    # Eliminar reserva de prueba
                    reservation.delete()
                    
                except Exception as e:
                    self.stdout.write(self.style.ERROR(f'   ❌ Error al crear reserva: {str(e)}'))
            else:
                self.stdout.write(self.style.ERROR('   ❌ Datos no válidos:'))
                for field, errors in serializer.errors.items():
                    self.stdout.write(f'      {field}: {errors}')

        self.stdout.write('')
        self.stdout.write('🎯 RESUMEN:')
        self.stdout.write('Si todos los escenarios muestran "✅ CORRECTO", el cálculo funciona bien.')
        self.stdout.write('Si hay "❌ INCORRECTO", hay un problema en el flujo.') 