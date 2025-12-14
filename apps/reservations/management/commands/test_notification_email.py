#!/usr/bin/env python
"""
Comando de management para probar el envío de notificaciones por email.
"""
from django.core.management.base import BaseCommand, CommandError
from apps.reservations.models import NotificationConfig, Reservation
from apps.reservations.signals import send_email_with_resend
from django.utils import timezone


class Command(BaseCommand):
    help = 'Prueba el envío de notificaciones por email usando una reserva existente o datos de prueba'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reservation-id',
            type=int,
            help='ID de una reserva existente para usar como datos de prueba'
        )
        parser.add_argument(
            '--test-email',
            type=str,
            help='Email de destino para la prueba (opcional, usa el configurado por defecto)'
        )

    def handle(self, *args, **options):
        # Obtener email de notificación
        notification_email = NotificationConfig.get_notification_email()
        if not notification_email:
            raise CommandError(
                'No hay email de notificación configurado. '
                'Usa el comando set_notification_email para configurarlo.'
            )
        
        # Usar email de prueba si se proporciona
        test_email = options.get('test_email') or notification_email
        
        self.stdout.write(
            self.style.SUCCESS(f'Enviando email de prueba a: {test_email}')
        )
        
        # Obtener datos de reserva para la prueba
        reservation = None
        if options.get('reservation_id'):
            try:
                reservation = Reservation.objects.get(id=options['reservation_id'])
                self.stdout.write(
                    f'Usando datos de la reserva {reservation.code} para la prueba'
                )
            except Reservation.DoesNotExist:
                raise CommandError(f'No se encontró la reserva con ID {options["reservation_id"]}')
        else:
            # Usar la primera reserva disponible o crear datos de prueba
            reservation = Reservation.objects.first()
            if reservation:
                self.stdout.write(
                    f'Usando datos de la reserva {reservation.code} para la prueba'
                )
            else:
                raise CommandError(
                    'No hay reservas en el sistema. '
                    'Crea una reserva primero o especifica un reservation-id.'
                )
        
        try:
            # Crear contenido de prueba
            subject = f"PRUEBA - Notificación de Reserva: {reservation.code}"
            
            # Obtener información del usuario
            user_info = "Sin usuario"
            if reservation.user:
                if reservation.user.first_name or reservation.user.last_name:
                    user_info = f"{reservation.user.first_name} {reservation.user.last_name}".strip()
                else:
                    user_info = reservation.user.email
            
            # Obtener información del vehículo
            vehicle_info = "Sin vehículo"
            if reservation.vehicle:
                vehicle_info = f"{reservation.vehicle.vehicle_model} - {reservation.vehicle.license_plate}"
            
            # Obtener información de la delegación
            delegation_info = "Sin delegación"
            if reservation.vehicle and reservation.vehicle.delegation:
                delegation_info = reservation.vehicle.delegation.name
            
            # Calcular total de extras
            total_extras_amount = sum(extra.precio for extra in reservation.reservation_extras.all())
            final_total_price = reservation.total_price + total_extras_amount
            
            html_content = f"""
            <html>
            <head>
                <style>
                    body {{ font-family: Arial, sans-serif; margin: 20px; }}
                    .header {{ background-color: #2E86AB; color: white; padding: 15px; border-radius: 5px; }}
                    .content {{ margin: 20px 0; }}
                    .info-row {{ margin: 10px 0; }}
                    .label {{ font-weight: bold; color: #333; }}
                    .value {{ color: #666; }}
                    .status {{ 
                        padding: 5px 10px; 
                        border-radius: 3px; 
                        font-weight: bold;
                        color: white;
                    }}
                    .status-prerreserva {{ background-color: #FFA500; }}
                    .status-reserva {{ background-color: #28a745; }}
                    .status-alquiler {{ background-color: #007bff; }}
                    .status-devolucion_fianza {{ background-color: #6f42c1; }}
                    .status-anulada {{ background-color: #dc3545; }}
                    .test-banner {{ 
                        background-color: #FFD700; 
                        color: #000; 
                        padding: 10px; 
                        border-radius: 5px; 
                        margin-bottom: 20px;
                        text-align: center;
                        font-weight: bold;
                    }}
                </style>
            </head>
            <body>
                <div class="test-banner">
                    🧪 ESTE ES UN EMAIL DE PRUEBA - NOTIFICACIÓN DEL SISTEMA
                </div>
                
                <div class="header">
                    <h2>Notificación de Reserva MODIFICADA</h2>
                </div>
                
                <div class="content">
                    <div class="info-row">
                        <span class="label">Código de Reserva:</span>
                        <span class="value">{reservation.code}</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Estado:</span>
                        <span class="status status-{reservation.status}">{reservation.get_status_display()}</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Cliente:</span>
                        <span class="value">{user_info}</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Vehículo:</span>
                        <span class="value">{vehicle_info}</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Delegación:</span>
                        <span class="value">{delegation_info}</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Fechas:</span>
                        <span class="value">{reservation.start_date.strftime('%d/%m/%Y')} - {reservation.end_date.strftime('%d/%m/%Y')}</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Precio Total:</span>
                        <span class="value">{final_total_price:.2f}€</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Fianza:</span>
                        <span class="value">{reservation.deposit_amount:.2f}€</span>
                    </div>
                    
                    <div class="info-row">
                        <span class="label">Fianza Pagada:</span>
                        <span class="value">{'Sí' if reservation.deposit_paid else 'No'}</span>
                    </div>
                    
                    {f'<div class="info-row"><span class="label">Comentarios:</span><span class="value">{reservation.comments}</span></div>' if reservation.comments else ''}
                    
                    <div class="info-row">
                        <span class="label">Fecha de modificación:</span>
                        <span class="value">{timezone.now().strftime('%d/%m/%Y %H:%M')}</span>
                    </div>
                </div>
            </body>
            </html>
            """
            
            # Enviar el email de prueba
            success, error = send_email_with_resend(
                test_email,
                subject,
                html_content
            )
            
            if success:
                self.stdout.write(
                    self.style.SUCCESS(
                        f'✅ Email de prueba enviado correctamente a {test_email}'
                    )
                )
                self.stdout.write(
                    self.style.WARNING(
                        'Revisa tu bandeja de entrada (y carpeta de spam) para ver el email de prueba'
                    )
                )
            else:
                self.stdout.write(
                    self.style.ERROR(
                        f'❌ Error al enviar email de prueba: {error}'
                    )
                )
                
        except Exception as e:
            raise CommandError(f'Error al enviar email de prueba: {str(e)}') 