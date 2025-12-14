from django.core.management.base import BaseCommand
from apps.reservations.models import Reservation
from apps.reservations.serializers import ReservationSerializer


class Command(BaseCommand):
    help = 'Recalcula el precio de una reserva específica usando la lógica corregida'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reservation-id',
            type=int,
            required=True,
            help='ID de la reserva a recalcular',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Solo mostrar qué cambiaría sin guardar',
        )

    def handle(self, *args, **options):
        reservation_id = options['reservation_id']
        dry_run = options['dry_run']

        try:
            reservation = Reservation.objects.get(id=reservation_id)
        except Reservation.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'❌ Reserva {reservation_id} no encontrada'))
            return

        self.stdout.write(
            self.style.SUCCESS(f'🔧 RECALCULO: Precio de reserva {reservation.id}')
        )
        self.stdout.write('=' * 80)

        # Mostrar estado actual
        self.stdout.write(f'📊 ESTADO ACTUAL:')
        self.stdout.write(f'   Código: {reservation.code}')
        self.stdout.write(f'   Fechas: {reservation.start_date} al {reservation.end_date}')
        self.stdout.write(f'   Días: {(reservation.end_date - reservation.start_date).days + 1}')
        self.stdout.write(f'   Precio diario: {reservation.daily_price}€')
        self.stdout.write(f'   Temporada: {reservation.season_type}')
        self.stdout.write(f'   Precio total: {reservation.total_price}€')

        # Usar la lógica del serializer para recalcular
        serializer = ReservationSerializer()
        new_price_data = serializer._calculate_price_and_season_type(
            reservation.vehicle,
            reservation.start_date,
            reservation.end_date
        )

        self.stdout.write(f'\n🧮 CÁLCULO NUEVO:')
        self.stdout.write(f'   Precio diario: {new_price_data["daily_price"]}€')
        self.stdout.write(f'   Temporada: {new_price_data["season_type"]}')
        self.stdout.write(f'   Precio total: {new_price_data["total_price"]}€')

        # Verificar si hay cambios
        has_changes = (
            float(reservation.daily_price) != new_price_data["daily_price"] or
            reservation.season_type != new_price_data["season_type"] or
            float(reservation.total_price) != new_price_data["total_price"]
        )

        if not has_changes:
            self.stdout.write(f'\n✅ NO HAY CAMBIOS NECESARIOS')
            return

        self.stdout.write(f'\n📝 CAMBIOS DETECTADOS:')
        if float(reservation.daily_price) != new_price_data["daily_price"]:
            self.stdout.write(f'   Precio diario: {reservation.daily_price}€ → {new_price_data["daily_price"]}€')
        if reservation.season_type != new_price_data["season_type"]:
            self.stdout.write(f'   Temporada: {reservation.season_type} → {new_price_data["season_type"]}')
        if float(reservation.total_price) != new_price_data["total_price"]:
            self.stdout.write(f'   Precio total: {reservation.total_price}€ → {new_price_data["total_price"]}€')

        if dry_run:
            self.stdout.write(f'\n🚫 DRY RUN - No se guardaron cambios')
        else:
            # Aplicar cambios
            reservation.daily_price = new_price_data["daily_price"]
            reservation.season_type = new_price_data["season_type"]
            reservation.total_price = new_price_data["total_price"]
            reservation.save(update_fields=['daily_price', 'season_type', 'total_price'])
            
            self.stdout.write(f'\n✅ CAMBIOS GUARDADOS')

        self.stdout.write('=' * 80) 