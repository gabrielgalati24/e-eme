# apps/users/management/commands/migration_stats.py

from django.core.management.base import BaseCommand
from django.db.models import Count, Q
from apps.users.models import CustomUser
from apps.users.decorators import get_user_migration_stats


class Command(BaseCommand):
    help = 'Muestra estadísticas de migración de usuarios'

    def add_arguments(self, parser):
        parser.add_argument(
            '--detailed',
            action='store_true',
            help='Muestra información detallada por usuario'
        )
        parser.add_argument(
            '--pending-only',
            action='store_true',
            help='Muestra solo usuarios pendientes de configurar contraseña'
        )
        parser.add_argument(
            '--send-reminders',
            action='store_true',
            help='Envía recordatorios por email a usuarios pendientes'
        )

    def handle(self, *args, **options):
        """Ejecutar el comando"""
        
        # Obtener estadísticas generales
        stats = get_user_migration_stats()
        
        self.stdout.write(self.style.SUCCESS('=== ESTADÍSTICAS DE MIGRACIÓN DE USUARIOS ==='))
        self.stdout.write(f"Total de usuarios: {stats['total_users']}")
        self.stdout.write(f"Usuarios migrados: {stats['migrated_users']}")
        self.stdout.write(f"Usuarios configurados: {stats['configured_users']}")
        self.stdout.write(f"Usuarios pendientes: {stats['pending_users']}")
        self.stdout.write(f"Tasa de configuración: {stats['configuration_rate']:.1f}%")
        
        # Mostrar información detallada si se solicita
        if options['detailed']:
            self._show_detailed_stats()
        
        # Mostrar solo usuarios pendientes si se solicita
        if options['pending_only']:
            self._show_pending_users()
        
        # Enviar recordatorios si se solicita
        if options['send_reminders']:
            self._send_reminders()

    def _show_detailed_stats(self):
        """Mostrar estadísticas detalladas por rol"""
        self.stdout.write('\n' + self.style.SUCCESS('=== ESTADÍSTICAS POR ROL ==='))
        
        # Estadísticas por rol
        role_stats = CustomUser.objects.values('role').annotate(
            total=Count('id'),
            migrated=Count('id', filter=Q(is_old_user=True)),
            configured=Count('id', filter=Q(is_old_user=True, password_is_migrated=True)),
            pending=Count('id', filter=Q(is_old_user=True, password_is_migrated=False))
        )
        
        for stat in role_stats:
            role = stat['role']
            total = stat['total']
            migrated = stat['migrated']
            configured = stat['configured']
            pending = stat['pending']
            
            self.stdout.write(f"\n{role.upper()}:")
            self.stdout.write(f"  Total: {total}")
            self.stdout.write(f"  Migrados: {migrated}")
            self.stdout.write(f"  Configurados: {configured}")
            self.stdout.write(f"  Pendientes: {pending}")
            
            if migrated > 0:
                config_rate = (configured / migrated) * 100
                self.stdout.write(f"  Tasa configuración: {config_rate:.1f}%")

    def _show_pending_users(self):
        """Mostrar usuarios pendientes de configurar contraseña"""
        self.stdout.write('\n' + self.style.WARNING('=== USUARIOS PENDIENTES DE CONFIGURAR CONTRASEÑA ==='))
        
        pending_users = CustomUser.objects.filter(
            is_old_user=True,
            password_is_migrated=False
        ).select_related('delegation').order_by('email')
        
        if not pending_users.exists():
            self.stdout.write(self.style.SUCCESS('¡No hay usuarios pendientes!'))
            return
        
        self.stdout.write(f"Total de usuarios pendientes: {pending_users.count()}")
        
        for user in pending_users:
            delegation = user.delegation.name if user.delegation else 'Sin delegación'
            self.stdout.write(
                f"  • {user.email} ({user.first_name} {user.last_name}) - "
                f"Rol: {user.role} - Delegación: {delegation}"
            )

    def _send_reminders(self):
        """Enviar recordatorios por email a usuarios pendientes"""
        self.stdout.write('\n' + self.style.WARNING('=== ENVIANDO RECORDATORIOS ==='))
        
        pending_users = CustomUser.objects.filter(
            is_old_user=True,
            password_is_migrated=False
        )
        
        if not pending_users.exists():
            self.stdout.write(self.style.SUCCESS('No hay usuarios pendientes para enviar recordatorios.'))
            return
        
        # Importar después para evitar dependencias circulares
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.http import urlsafe_base64_encode
        from django.utils.encoding import force_bytes
        from django.core.mail import send_mail
        from django.conf import settings
        from django.template.loader import render_to_string
        
        sent_count = 0
        error_count = 0
        
        for user in pending_users:
            try:
                # Generar token seguro
                token = default_token_generator.make_token(user)
                uid = urlsafe_base64_encode(force_bytes(user.pk))
                
                # Construir URL del frontend
                frontend_url = getattr(settings, 'FRONTEND_URL', 'http://localhost:3000')
                reset_url = f"{frontend_url}/auth/setup-password/{uid}/{token}/"
                
                # Contexto para el template
                context = {
                    'user': user,
                    'reset_url': reset_url,
                    'site_name': getattr(settings, 'SITE_NAME', 'E-Vans'),
                    'is_reminder': True,
                }
                
                # Renderizar template de email
                subject = f'Recordatorio: Configura tu nueva contraseña - {context["site_name"]}'
                html_message = render_to_string('emails/password_setup.html', context)
                plain_message = render_to_string('emails/password_setup.txt', context)
                
                # Enviar email
                send_mail(
                    subject=subject,
                    message=plain_message,
                    from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@e-vans.es'),
                    recipient_list=[user.email],
                    html_message=html_message,
                    fail_silently=False,
                )
                
                sent_count += 1
                self.stdout.write(f"  ✓ Enviado a {user.email}")
                
            except Exception as e:
                error_count += 1
                self.stdout.write(
                    self.style.ERROR(f"  ✗ Error enviando a {user.email}: {str(e)}")
                )
        
        self.stdout.write(f"\nRecordatorios enviados: {sent_count}")
        self.stdout.write(f"Errores: {error_count}")
        
        if error_count > 0:
            self.stdout.write(
                self.style.WARNING(
                    f"Se produjeron {error_count} errores al enviar recordatorios. "
                    "Revisa la configuración de email."
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"¡Todos los recordatorios se enviaron exitosamente! ({sent_count} emails)"
                )
            ) 