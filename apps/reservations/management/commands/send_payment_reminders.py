# e-vans-backend/apps/reservations/management/commands/send_payment_reminders.py
import resend
from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
from django.db.models import Sum, Q
from django.conf import settings
from decimal import Decimal

from apps.reservations.models import Reservation
from utils.email import get_email_template

class Command(BaseCommand):
    help = 'Sends payment reminders to users with unpaid reservations starting in 15 days.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            type=str,
            help='Send reminder only to the user with this email address.',
            default=None
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.SUCCESS('--- [START] Sending payment reminders ---'))

        email_filter = options['email']

        try:
            resend.api_key = settings.RESEND_API_KEY
            if not resend.api_key:
                self.stdout.write(self.style.ERROR('RESEND_API_KEY no está configurada en los settings.'))
                return
        except AttributeError:
            self.stdout.write(self.style.ERROR('RESEND_API_KEY no se encuentra en la configuración de Django.'))
            return

        today = timezone.now().date()
        target_date = today + timedelta(days=15)

        reservations_to_notify = Reservation.objects.filter(
            start_date=target_date,
            status__in=[Reservation.PRERESERVA, Reservation.RESERVA],
            user__isnull=False,
            second_payment_notification_sent=False,
            send_payment_reminder=True
        ).exclude(user__email__exact='')

        if email_filter:
            reservations_to_notify = reservations_to_notify.filter(user__email=email_filter)
            self.stdout.write(self.style.SUCCESS(f"Filtering for email: {email_filter}"))

        self.stdout.write(f"Found {reservations_to_notify.count()} reservations starting on {target_date} to check.")

        for reservation in reservations_to_notify:
            # BLOQUEAR ENVÍO DE CORREOS EXCEPTO PARA USUARIO ID 44
            if reservation.user.id != 44:
                self.stdout.write(self.style.WARNING(
                    f"[BLOQUEADO] Correo de recordatorio NO enviado para reserva {reservation.code} - Usuario ID {reservation.user.id}. Solo se permite usuario ID 44."
                ))
                continue
            
            total_paid = reservation.payments.exclude(
                Q(notes__icontains='fianza') | Q(payment_method__icontains='preauth')
            ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

            pending_amount = reservation.total_price - total_paid

            if pending_amount > 0:
                self.stdout.write(self.style.WARNING(
                    f"Reservation {reservation.code} for user {reservation.user.email} has a pending amount of {pending_amount}."
                ))

                # Preparar datos para la plantilla de email
                # Esta estructura de datos debe coincidir con la que espera `get_email_template`
                vehicle = reservation.vehicle
                full_name = f"{reservation.user.first_name} {reservation.user.last_name}".strip()
                reservation_data = {
                    "driver_name": full_name if full_name else reservation.user.email,
                    "reservation_code": reservation.code,
                    "start_date": reservation.start_date.isoformat(),
                    "end_date": reservation.end_date.isoformat(),
                    "vehicle_model_plate": f"{vehicle.vehicle_model} ({vehicle.license_plate})",
                    "delegation_name": vehicle.delegation.name if vehicle.delegation else "N/A",
                    "total_price_with_vat": str(reservation.total_price),
                    "deposit_amount": str(reservation.deposit_amount),
                    "pending_amount": str(pending_amount),
                    "client_area_url": "https://www.e-vans.es/mi-cuenta", # Ajustar si es otra URL
                }

                try:
                    email_content = get_email_template('payment_reminder', reservation_data)

                    params = {
                        "from": "noreply@info.evansdev.xyz",
                        "to": [reservation.user.email],
                        "subject": email_content['subject'],
                        "html": email_content['html'],
                    }

                    email = resend.Emails.send(params)
                    self.stdout.write(self.style.SUCCESS(
                        f"Successfully sent payment reminder for reservation {reservation.code} to {reservation.user.email}. Email ID: {email['id']}"
                    ))
                    
                    # Marcar la notificación como enviada
                    reservation.second_payment_notification_sent = True
                    reservation.save(update_fields=['second_payment_notification_sent'])

                except Exception as e:
                    self.stderr.write(self.style.ERROR(
                        f"Error sending email for reservation {reservation.code}: {e}"
                    ))
            else:
                self.stdout.write(self.style.SUCCESS(
                    f"Reservation {reservation.code} is fully paid. No reminder needed."
                ))


        self.stdout.write(self.style.SUCCESS('--- [END] Payment reminder job finished ---')) 