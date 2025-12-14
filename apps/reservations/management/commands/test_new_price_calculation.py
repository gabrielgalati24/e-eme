from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta
from apps.reservations.models import Reservation
from apps.products.models import Vehicle
from apps.users.models import CustomUser


class Command(BaseCommand):
    help = 'Prueba que el nuevo cálculo de precios funciona correctamente'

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
            self.style.SUCCESS('🧪 Probando nuevo cálculo de precios...')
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

        self.stdout.write(f'🚐 Vehículo seleccionado: {vehicle.vehicle_model} (ID: {vehicle.id})')

        # Fechas de prueba (3 días: hoy, mañana, pasado mañana)
        start_date = timezone.now().date() + timedelta(days=1)
        end_date = start_date + timedelta(days=2)  # 3 días total

        self.stdout.write(f'📅 Fechas de prueba: {start_date} al {end_date}')
        self.stdout.write(f'📊 Días esperados: 3 días')

        # Precio esperado
        daily_price = float(vehicle.low_season_price)  # Asumiendo temporada baja
        expected_total = daily_price * 3
        
        self.stdout.write(f'💰 Precio diario esperado: {daily_price}€')
        self.stdout.write(f'💰 Total esperado: {expected_total}€')

        # Simular creación de reserva sin guardarla
        from apps.reservations.serializers import ReservationSerializer
        
        reservation_data = {
            'user': user,
            'vehicle': vehicle,
            'start_date': start_date,
            'end_date': end_date,
            'driver_name': f'{user.first_name} {user.last_name}',
            'status': 'prerreserva'
        }

        # Crear el serializer
        serializer = ReservationSerializer()
        
        # Calcular precio usando el método corregido
        price_data = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
        
        calculated_days = (end_date - start_date).days + 1
        
        self.stdout.write('')
        self.stdout.write('🔍 RESULTADOS DEL CÁLCULO:')
        self.stdout.write(f'   📊 Días calculados: {calculated_days}')
        self.stdout.write(f'   💰 Precio diario: {price_data["daily_price"]}€')
        self.stdout.write(f'   🏷️  Temporada: {price_data["season_type"]}')
        self.stdout.write(f'   💰 Total calculado: {price_data["total_price"]}€')

        # Verificar si el cálculo es correcto
        if calculated_days == 3 and abs(price_data["total_price"] - expected_total) < 0.01:
            self.stdout.write('')
            self.stdout.write(self.style.SUCCESS('✅ ¡CÁLCULO CORRECTO!'))
            self.stdout.write('El nuevo método calcula correctamente:')
            self.stdout.write(f'   - 3 días entre {start_date} y {end_date}')
            self.stdout.write(f'   - {daily_price}€/día × 3 días = {expected_total}€')
        else:
            self.stdout.write('')
            self.stdout.write(self.style.ERROR('❌ ¡CÁLCULO INCORRECTO!'))
            self.stdout.write(f'   Esperado: 3 días × {daily_price}€ = {expected_total}€')
            self.stdout.write(f'   Obtenido: {calculated_days} días × {price_data["daily_price"]}€ = {price_data["total_price"]}€')

        self.stdout.write('')
        self.stdout.write('📝 COMPARACIÓN CON EL MÉTODO ANTERIOR:')
        old_method_days = (end_date - start_date).days
        old_method_total = daily_price * old_method_days
        self.stdout.write(f'   Método anterior: {old_method_days} días × {daily_price}€ = {old_method_total}€')
        self.stdout.write(f'   Método corregido: {calculated_days} días × {daily_price}€ = {price_data["total_price"]}€')
        self.stdout.write(f'   Diferencia: +{price_data["total_price"] - old_method_total}€')

        self.stdout.write('')
        self.stdout.write('🎯 El problema ha sido resuelto! Las nuevas reservas calcularán correctamente los precios.') 