from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta
from apps.reservations.models import Reservation
from apps.reservations.serializers import ReservationSerializer
from apps.products.models import Vehicle
from apps.users.models import CustomUser
from rest_framework.test import APIRequestFactory


class Command(BaseCommand):
    help = 'Prueba que las nuevas reservas se crean con precios correctos después del fix'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            type=str,
            required=True,
            help='Email del usuario para crear la reserva de prueba',
        )
        parser.add_argument(
            '--vehicle-id',
            type=int,
            default=61,
            help='ID del vehículo (por defecto: 61)',
        )

    def handle(self, *args, **options):
        user_email = options['email']
        vehicle_id = options['vehicle_id']

        self.stdout.write(
            self.style.SUCCESS('🧪 Probando creación de nueva reserva con precios corregidos...')
        )

        # Buscar usuario
        try:
            user = CustomUser.objects.get(email=user_email)
            self.stdout.write(f'👤 Usuario: {user.first_name} {user.last_name}')
        except CustomUser.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'❌ Usuario no encontrado: {user_email}'))
            return

        # Buscar vehículo
        try:
            vehicle = Vehicle.objects.get(id=vehicle_id)
            self.stdout.write(f'🚐 Vehículo: {vehicle.vehicle_model} (ID: {vehicle.id})')
        except Vehicle.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'❌ Vehículo no encontrado: {vehicle_id}'))
            return

        # Fechas de prueba (diferentes para evitar conflictos de unicidad)
        start_date = datetime(2025, 8, 18).date()  # Un mes después
        end_date = datetime(2025, 8, 20).date()
        
        self.stdout.write(f'📅 Fechas de prueba: {start_date} al {end_date}')
        self.stdout.write('')

        # Datos de la nueva reserva
        reservation_data = {
            'user_id': user.id,
            'vehicle_id': vehicle.id,
            'start_date': start_date,
            'end_date': end_date,
            'status': 'prerreserva',
            'num_passengers': 2,
        }

        # Crear un request falso
        factory = APIRequestFactory()
        request = factory.post('/api/reservations/', reservation_data)
        request.user = user
        
        # Crear el serializer
        serializer = ReservationSerializer(data=reservation_data, context={'request': request})
        
        if serializer.is_valid():
            try:
                self.stdout.write('💾 Creando nueva reserva...')
                reservation = serializer.save()
                
                self.stdout.write('')
                self.stdout.write('✅ NUEVA RESERVA CREADA:')
                self.stdout.write(f'   ID: {reservation.id}')
                self.stdout.write(f'   Código: {reservation.code}')
                self.stdout.write(f'   Fechas: {reservation.start_date} al {reservation.end_date}')
                self.stdout.write(f'   Días: {(reservation.end_date - reservation.start_date).days + 1}')
                self.stdout.write(f'   Temporada: {reservation.season_type}')
                self.stdout.write(f'   Precio diario: {reservation.daily_price}€')
                self.stdout.write(f'   Precio total: {reservation.total_price}€')
                self.stdout.write('')
                
                # Verificar si los valores son correctos
                expected_season = 'reducida'
                expected_daily_price = 5.0
                expected_total_price = 15.0
                
                all_correct = True
                
                if reservation.season_type != expected_season:
                    self.stdout.write(
                        self.style.ERROR(f'❌ Temporada incorrecta: esperaba "{expected_season}", obtuvo "{reservation.season_type}"')
                    )
                    all_correct = False
                else:
                    self.stdout.write(
                        self.style.SUCCESS(f'✅ Temporada correcta: {reservation.season_type}')
                    )
                
                if abs(float(reservation.daily_price) - expected_daily_price) > 0.01:
                    self.stdout.write(
                        self.style.ERROR(f'❌ Precio diario incorrecto: esperaba {expected_daily_price}€, obtuvo {reservation.daily_price}€')
                    )
                    all_correct = False
                else:
                    self.stdout.write(
                        self.style.SUCCESS(f'✅ Precio diario correcto: {reservation.daily_price}€')
                    )
                
                if abs(float(reservation.total_price) - expected_total_price) > 0.01:
                    self.stdout.write(
                        self.style.ERROR(f'❌ Precio total incorrecto: esperaba {expected_total_price}€, obtuvo {reservation.total_price}€')
                    )
                    all_correct = False
                else:
                    self.stdout.write(
                        self.style.SUCCESS(f'✅ Precio total correcto: {reservation.total_price}€')
                    )
                
                self.stdout.write('')
                if all_correct:
                    self.stdout.write(
                        self.style.SUCCESS('🎉 ¡TODOS LOS PRECIOS SON CORRECTOS!')
                    )
                    self.stdout.write('✅ La corrección del serializer funciona perfectamente')
                    self.stdout.write('✅ Las nuevas reservas ahora se crean con precios correctos')
                else:
                    self.stdout.write(
                        self.style.ERROR('❌ Algunos precios siguen siendo incorrectos')
                    )
                    self.stdout.write('❌ Revisar la lógica del serializer')
                
                # Limpiar - eliminar la reserva de prueba
                self.stdout.write('')
                self.stdout.write('🧹 Eliminando reserva de prueba...')
                reservation.delete()
                self.stdout.write('   ✅ Reserva eliminada')
                
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'❌ Error al crear reserva: {str(e)}'))
                import traceback
                self.stdout.write(traceback.format_exc())
                
        else:
            self.stdout.write(self.style.ERROR('❌ Datos no válidos:'))
            for field, errors in serializer.errors.items():
                self.stdout.write(f'      {field}: {errors}')

        self.stdout.write('')
        self.stdout.write('🏁 Prueba completada') 