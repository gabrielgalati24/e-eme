from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta
from apps.reservations.models import Reservation, EmailUser
from utils.email import get_email_template
from utils.resend_email import send_email_with_resend


class Command(BaseCommand):
    help = 'Envía correos de finalización de reserva a clientes cuyas reservas hayan terminado recientemente'

    def add_arguments(self, parser):
        parser.add_argument(
            '--days-ago',
            type=int,
            default=1,
            help='Número de días atrás para buscar reservas finalizadas (default: 1)'
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecutar en modo de prueba sin enviar correos reales'
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Forzar envío incluso si ya se envió un correo de finalización'
        )

    def handle(self, *args, **options):
        days_ago = options['days_ago']
        dry_run = options['dry_run']
        force = options['force']
        
        # Calcular la fecha objetivo (hace X días)
        target_date = timezone.now().date() - timedelta(days=days_ago)
        
        self.stdout.write(
            self.style.SUCCESS(f'Buscando reservas finalizadas el {target_date}...')
        )
        
        # Buscar reservas que terminaron en la fecha objetivo
        completed_reservations = Reservation.objects.filter(
            end_date=target_date,
            status__in=['confirmada', 'en_curso']  # Solo reservas activas
        ).select_related('user', 'vehicle__delegation')
        
        self.stdout.write(f'Encontradas {completed_reservations.count()} reservas finalizadas')
        
        sent_count = 0
        skipped_count = 0
        error_count = 0
        
        for reservation in completed_reservations:
            try:
                # Verificar si el usuario tiene email
                if not reservation.user or not reservation.user.email:
                    self.stdout.write(
                        self.style.WARNING(f'Reserva {reservation.code}: Usuario sin email')
                    )
                    skipped_count += 1
                    continue
                
                # Verificar si ya se envió un correo de finalización (a menos que se fuerce)
                if not force:
                    existing_email = EmailUser.objects.filter(
                        reservation=reservation,
                        subject__icontains='experiencia'
                    ).exists()
                    
                    if existing_email:
                        self.stdout.write(
                            self.style.WARNING(f'Reserva {reservation.code}: Ya se envió correo de finalización')
                        )
                        skipped_count += 1
                        continue
                
                # Preparar datos para la plantilla
                vehicle = reservation.vehicle
                delegation = vehicle.delegation if vehicle else None
                user = reservation.user
                
                # Construir el nombre del conductor
                driver_name = "Cliente"
                if reservation.driver_name:
                    driver_name = reservation.driver_name
                elif user:
                    if user.first_name or user.last_name:
                        driver_name = f"{user.first_name} {user.last_name}".strip()
                    elif user.email:
                        driver_name = user.email
                
                email_data = {
                    "driver_name": driver_name,
                    "reservation_code": reservation.code,
                    "start_date": reservation.start_date.strftime('%d/%m/%Y') if reservation.start_date else '',
                    "end_date": reservation.end_date.strftime('%d/%m/%Y') if reservation.end_date else '',
                    "vehicle_model": vehicle.vehicle_model if vehicle else "N/A",
                    "delegation_name": delegation.name if delegation else "N/A",
                }
                
                # Generar plantilla de correo
                user_template = get_email_template("reservation_completed", email_data)
                
                if dry_run:
                    self.stdout.write(
                        self.style.SUCCESS(f'[DRY RUN] Reserva {reservation.code}: Correo preparado para {user.email}')
                    )
                    sent_count += 1
                else:
                    # Enviar correo real
                    success, error = send_email_with_resend(
                        user.email,
                        user_template["subject"],
                        user_template["html"],
                        user_id=user.id
                    )
                    
                    # Registrar el envío del correo
                    EmailUser.objects.create(
                        reservation=reservation,
                        subject=user_template["subject"],
                        body=user_template["html"],
                        sent_to=user.email,
                        status='enviado' if success else 'error',
                        error_message=error
                    )
                    
                    if success:
                        self.stdout.write(
                            self.style.SUCCESS(f'Reserva {reservation.code}: Correo enviado a {user.email}')
                        )
                        sent_count += 1
                    else:
                        self.stdout.write(
                            self.style.ERROR(f'Reserva {reservation.code}: Error al enviar correo - {error}')
                        )
                        error_count += 1
                        
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f'Reserva {reservation.code}: Error inesperado - {str(e)}')
                )
                error_count += 1
        
        # Resumen final
        self.stdout.write(
            self.style.SUCCESS(f'\n=== RESUMEN ===')
        )
        self.stdout.write(f'Correos enviados: {sent_count}')
        self.stdout.write(f'Reservas omitidas: {skipped_count}')
        self.stdout.write(f'Errores: {error_count}')
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING('MODO DRY RUN: No se enviaron correos reales')
            ) 