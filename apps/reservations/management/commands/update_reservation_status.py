from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.reservations.models import Reservation

class Command(BaseCommand):
    help = 'Updates reservation statuses based on their dates (Reserva -> Alquiler, Alquiler -> Devolución fianza).'

    def handle(self, *args, **options):
        today = timezone.now().date()
        self.stdout.write(f"[{timezone.now()}] Running update_reservation_status command...")

        # 1. Transición de Reserva -> Alquiler
        # Cambia a 'Alquiler' si hoy está dentro del período de la reserva.
        reservations_to_start = Reservation.objects.filter(
            status=Reservation.RESERVA,
            start_date__lte=today
        ).exclude(end_date__lt=today) # Excluir reservas que ya han terminado

        updated_to_alquiler = 0
        for res in reservations_to_start:
            res.status = Reservation.ALQUILER
            res.save(update_fields=['status'])
            updated_to_alquiler += 1
            self.stdout.write(self.style.SUCCESS(f"Reservation {res.code} status changed to {Reservation.ALQUILER}"))

        if updated_to_alquiler > 0:
            self.stdout.write(f"Total reservations updated to '{Reservation.ALQUILER}': {updated_to_alquiler}")
        else:
            self.stdout.write("No reservations to update to 'Alquiler'.")


        # 2. Transición de Alquiler -> Devolución Fianza
        # Cambia a 'Devolución fianza' si la fecha de fin de la reserva ya pasó.
        reservations_to_finish = Reservation.objects.filter(
            status=Reservation.ALQUILER,
            end_date__lt=today
        )
        
        updated_to_devolucion = 0
        for res in reservations_to_finish:
            res.status = Reservation.DEVOLUCION_FIANZA
            res.save(update_fields=['status'])
            updated_to_devolucion += 1
            self.stdout.write(self.style.SUCCESS(f"Reservation {res.code} status changed to {Reservation.DEVOLUCION_FIANZA}"))

        if updated_to_devolucion > 0:
            self.stdout.write(f"Total reservations updated to '{Reservation.DEVOLUCION_FIANZA}': {updated_to_devolucion}")
        else:
            self.stdout.write("No reservations to update to 'Devolución fianza'.")


        self.stdout.write(self.style.SUCCESS('Reservation status update process finished.')) 