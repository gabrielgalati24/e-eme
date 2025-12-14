from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.reservations.models import Reservation


class Command(BaseCommand):
    help = 'Cancela reservas con pagos pendientes que han expirado'

    def add_arguments(self, parser):
        parser.add_argument(
            '--hours',
            type=int,
            default=24,
            help='Número de horas después de las cuales el pago se considera expirado (por defecto: 24)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Solo mostrar qué reservas serían canceladas, sin ejecutar la cancelación'
        )

    def handle(self, *args, **options):
        hours = options['hours']
        dry_run = options['dry_run']
        
        self.stdout.write(f"🔍 Buscando reservas con payment_pending=True expiradas (>{hours} horas)...")
        
        # Buscar reservas con pago pendiente
        expired_reservations = []
        pending_reservations = Reservation.objects.filter(payment_pending=True)
        
        for reservation in pending_reservations:
            if reservation.is_payment_expired(hours=hours):
                expired_reservations.append(reservation)
        
        if not expired_reservations:
            self.stdout.write(
                self.style.SUCCESS("✅ No se encontraron reservas con pagos expirados.")
            )
            return
        
        self.stdout.write(f"📋 Encontradas {len(expired_reservations)} reservas con pagos expirados:")
        
        for reservation in expired_reservations:
            time_since_creation = timezone.now() - reservation.created_at
            hours_since = time_since_creation.total_seconds() / 3600
            
            self.stdout.write(
                f"  🔸 Reserva {reservation.code} (ID: {reservation.id}) - "
                f"Creada hace {hours_since:.1f} horas"
            )
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING("🔶 DRY RUN: No se cancelaron las reservas. Use --dry-run=False para ejecutar.")
            )
            return
        
        # Cancelar las reservas expiradas
        cancelled_count = 0
        for reservation in expired_reservations:
            if reservation.cancel_expired_payment():
                cancelled_count += 1
                self.stdout.write(
                    f"  ✅ Reserva {reservation.code} cancelada exitosamente"
                )
            else:
                self.stdout.write(
                    f"  ❌ Error al cancelar reserva {reservation.code}"
                )
        
        self.stdout.write(
            self.style.SUCCESS(f"🎉 Proceso completado. {cancelled_count} reservas canceladas.")
        )
