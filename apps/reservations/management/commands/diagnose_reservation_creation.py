from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta
from apps.reservations.models import Reservation
from apps.reservations.serializers import ReservationSerializer
from apps.products.models import Vehicle
from apps.users.models import CustomUser
from rest_framework.test import APIRequestFactory


class Command(BaseCommand):
    help = 'Diagnostica el flujo completo de creación de reservas para encontrar problemas'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            type=str,
            required=True,
            help='Email del usuario para crear la reserva de prueba',
        )

    def handle(self, *args, **options):
        user_email = options['email']

        self.stdout.write(
            self.style.SUCCESS('🔧 Diagnosticando flujo de creación de reservas...')
        )

        # Buscar usuario
        try:
            user = CustomUser.objects.get(email=user_email)
            self.stdout.write(f'👤 Usuario encontrado: {user.first_name} {user.last_name}')
        except CustomUser.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'❌ Usuario no encontrado: {user_email}'))
            return

        # Buscar un vehículo disponible
        vehicle = Vehicle.objects.first()
        if not vehicle:
            self.stdout.write(self.style.ERROR('❌ No hay vehículos disponibles'))
            return

        self.stdout.write(f'🚐 Vehículo seleccionado: {vehicle.vehicle_model}')
        self.stdout.write(f'   ID: {vehicle.id}')
        self.stdout.write(f'   Precio temporada baja: {vehicle.low_season_price}€')
        self.stdout.write(f'   Precio temporada media: {vehicle.mid_season_price}€')
        self.stdout.write(f'   Precio temporada alta: {vehicle.high_season_price}€')

        # Fechas de prueba (3 días) - usando fechas más lejanas para evitar conflictos
        start_date = timezone.now().date() + timedelta(days=365)  # Un año en el futuro
        end_date = start_date + timedelta(days=2)  # 3 días total

        self.stdout.write('')
        self.stdout.write(f'📅 Fechas de prueba: {start_date} al {end_date}')
        
        # Calcular días manualmente
        calculated_days = (end_date - start_date).days + 1
        old_method_days = (end_date - start_date).days
        
        self.stdout.write(f'📊 Días calculados (método correcto): {calculated_days}')
        self.stdout.write(f'📊 Días calculados (método anterior): {old_method_days}')

        # Probar el método _calculate_price_and_season_type
        self.stdout.write('')
        self.stdout.write('🔍 PASO 1: Probando _calculate_price_and_season_type')
        
        serializer = ReservationSerializer()
        try:
            price_data = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
            self.stdout.write(f'   ✅ daily_price: {price_data["daily_price"]}€')
            self.stdout.write(f'   ✅ season_type: {price_data["season_type"]}')
            self.stdout.write(f'   ✅ total_price: {price_data["total_price"]}€')
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'   ❌ Error: {str(e)}'))
            return

        # Simular datos de creación de reserva
        self.stdout.write('')
        self.stdout.write('🔍 PASO 2: Simulando creación de reserva')
        
        reservation_data = {
            'user_id': user.id,
            'vehicle_id': vehicle.id,
            'start_date': start_date,
            'end_date': end_date,
            'driver_name': f'{user.first_name} {user.last_name}',
            'status': 'prerreserva'
        }

        # Crear un request falso para el contexto
        factory = APIRequestFactory()
        request = factory.post('/api/reservations/', reservation_data)
        request.user = user
        
        # Crear el serializer con contexto
        serializer = ReservationSerializer(data=reservation_data, context={'request': request})
        
        self.stdout.write('   📝 Validando datos...')
        if serializer.is_valid():
            self.stdout.write('   ✅ Datos válidos')
            
            # Obtener validated_data antes de guardar
            validated_data = serializer.validated_data.copy()
            self.stdout.write('')
            self.stdout.write('📊 VALIDATED_DATA ANTES DE GUARDAR:')
            for key, value in validated_data.items():
                if key in ['daily_price', 'total_price', 'season_type']:
                    self.stdout.write(f'   {key}: {value}')
            
            try:
                self.stdout.write('')
                self.stdout.write('💾 Guardando reserva...')
                reservation = serializer.save()
                
                self.stdout.write('')
                self.stdout.write('✅ RESERVA CREADA:')
                self.stdout.write(f'   ID: {reservation.id}')
                self.stdout.write(f'   Código: {reservation.code}')
                self.stdout.write(f'   Precio diario guardado: {reservation.daily_price}€')
                self.stdout.write(f'   Tipo de temporada: {reservation.season_type}')
                self.stdout.write(f'   Precio total guardado: {reservation.total_price}€')
                self.stdout.write(f'   Precios personalizados: {reservation.custom_daily_prices}')
                
                # Verificar si el cálculo es correcto
                expected_total = float(reservation.daily_price) * calculated_days
                actual_total = float(reservation.total_price)
                
                self.stdout.write('')
                self.stdout.write('🧮 VERIFICACIÓN:')
                self.stdout.write(f'   Precio esperado: {reservation.daily_price}€ × {calculated_days} días = {expected_total}€')
                self.stdout.write(f'   Precio guardado: {actual_total}€')
                
                if abs(expected_total - actual_total) < 0.01:
                    self.stdout.write(self.style.SUCCESS('   ✅ ¡CÁLCULO CORRECTO!'))
                else:
                    self.stdout.write(self.style.ERROR(f'   ❌ CÁLCULO INCORRECTO! Diferencia: {abs(expected_total - actual_total)}€'))
                
                # Limpiar - eliminar la reserva de prueba
                self.stdout.write('')
                self.stdout.write('🧹 Eliminando reserva de prueba...')
                reservation.delete()
                self.stdout.write('   ✅ Reserva eliminada')
                
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'   ❌ Error al guardar: {str(e)}'))
                import traceback
                self.stdout.write(traceback.format_exc())
                
        else:
            self.stdout.write(self.style.ERROR('   ❌ Datos no válidos'))
            for field, errors in serializer.errors.items():
                self.stdout.write(f'      {field}: {errors}')

        self.stdout.write('')
        self.stdout.write('🏁 Diagnóstico completado') 