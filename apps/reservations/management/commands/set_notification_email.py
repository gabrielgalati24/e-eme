#!/usr/bin/env python
"""
Comando de management para configurar el email de notificación del sistema.
"""
from django.core.management.base import BaseCommand, CommandError
from apps.reservations.models import NotificationConfig


class Command(BaseCommand):
    help = 'Configura el email de notificación del sistema para recibir notificaciones cuando se crean o modifican reservas'

    def add_arguments(self, parser):
        parser.add_argument(
            'email',
            type=str,
            help='Email de notificación a configurar'
        )
        parser.add_argument(
            '--show',
            action='store_true',
            help='Mostrar el email de notificación actual sin modificarlo'
        )

    def handle(self, *args, **options):
        if options['show']:
            # Solo mostrar el email actual
            current_email = NotificationConfig.get_notification_email()
            if current_email:
                self.stdout.write(
                    self.style.SUCCESS(f'Email de notificación actual: {current_email}')
                )
            else:
                self.stdout.write(
                    self.style.WARNING('No hay email de notificación configurado')
                )
            return

        email = options['email']
        
        # Validar formato de email básico
        if '@' not in email or '.' not in email:
            raise CommandError('El email proporcionado no tiene un formato válido')
        
        try:
            # Configurar el email
            NotificationConfig.set_notification_email(email)
            
            self.stdout.write(
                self.style.SUCCESS(
                    f'Email de notificación configurado correctamente: {email}'
                )
            )
            
            # Mostrar información adicional
            self.stdout.write(
                self.style.WARNING(
                    'A partir de ahora, este email recibirá notificaciones cuando:'
                )
            )
            self.stdout.write('  - Se cree una nueva reserva')
            self.stdout.write('  - Se modifique una reserva existente')
            self.stdout.write('')
            self.stdout.write(
                self.style.SUCCESS(
                    'Las notificaciones incluirán información detallada de la reserva'
                )
            )
            
        except Exception as e:
            raise CommandError(f'Error al configurar el email de notificación: {str(e)}') 