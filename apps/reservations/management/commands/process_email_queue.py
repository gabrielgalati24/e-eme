"""
Comando para procesar la cola de emails.
Envía emails pendientes con delay configurable.
"""
from django.core.management.base import BaseCommand
from django.utils import timezone
import time

from apps.reservations.email_queue import EmailQueue, EmailQueueConfig
from utils.resend_email import send_email_with_resend


class Command(BaseCommand):
    help = 'Procesa la cola de emails pendientes'

    def add_arguments(self, parser):
        parser.add_argument(
            '--batch-size',
            type=int,
            default=None,
            help='Número de emails a procesar (por defecto: configuración en DB)'
        )
        parser.add_argument(
            '--delay',
            type=float,
            default=None,
            help='Segundos de delay entre emails (por defecto: configuración en DB)'
        )
        parser.add_argument(
            '--continuous',
            action='store_true',
            help='Ejecutar continuamente (modo daemon)'
        )
        parser.add_argument(
            '--loop-delay',
            type=int,
            default=30,
            help='Segundos entre iteraciones en modo continuo (default: 30)'
        )

    def handle(self, *args, **options):
        batch_size = options['batch_size'] or EmailQueueConfig.get_batch_size()
        delay_seconds = options['delay'] if options['delay'] is not None else EmailQueueConfig.get_delay_seconds()
        continuous = options['continuous']
        loop_delay = options['loop_delay']
        
        self.stdout.write(self.style.SUCCESS(
            f"🚀 Iniciando procesamiento de cola de emails"
        ))
        self.stdout.write(f"   📊 Batch size: {batch_size}")
        self.stdout.write(f"   ⏱️  Delay entre emails: {delay_seconds}s")
        self.stdout.write(f"   🔄 Modo continuo: {'Sí' if continuous else 'No'}")
        
        if not EmailQueueConfig.is_queue_enabled():
            self.stdout.write(self.style.WARNING(
                "⚠️  La cola de emails está DESHABILITADA en la configuración."
            ))
            return
        
        iteration = 0
        while True:
            iteration += 1
            
            if continuous:
                self.stdout.write(f"\n{'='*60}")
                self.stdout.write(f"🔄 Iteración #{iteration} - {timezone.now().strftime('%Y-%m-%d %H:%M:%S')}")
                self.stdout.write(f"{'='*60}")
            
            processed = self.process_batch(batch_size, delay_seconds)
            
            self.stdout.write(self.style.SUCCESS(
                f"✅ Procesados {processed} emails en esta iteración"
            ))
            
            if not continuous:
                break
            
            if processed == 0:
                self.stdout.write(f"😴 No hay emails pendientes. Esperando {loop_delay}s...")
            
            time.sleep(loop_delay)
    
    def process_batch(self, batch_size, delay_seconds):
        """
        Procesa un lote de emails.
        
        Returns:
            int: Número de emails procesados
        """
        # Obtener emails pendientes
        pending_emails_qs = EmailQueue.objects.filter(
            status=EmailQueue.STATUS_PENDING,
            scheduled_at__lte=timezone.now()
        ).order_by('priority', 'scheduled_at')[:batch_size]

        pending_emails = list(pending_emails_qs)
        total = len(pending_emails)
        
        if total == 0:
            return 0
        
        self.stdout.write(f"\n📧 Encontrados {total} emails pendientes")
        
        processed = 0
        for idx, email in enumerate(pending_emails, start=1):
            success = self.send_email(email)
            
            if success:
                processed += 1
            
            # Delay entre emails (excepto en el último)
            if delay_seconds > 0 and idx < total:
                time.sleep(delay_seconds)
        
        return processed
    
    def send_email(self, email_queue):
        """
        Envía un email de la cola.
        
        Args:
            email_queue: Instancia de EmailQueue
        
        Returns:
            bool: True si se envió exitosamente
        """
        self.stdout.write(
            f"\n📨 Enviando email #{email_queue.id} a {email_queue.to_email}"
        )
        self.stdout.write(f"   📋 Asunto: {email_queue.subject[:60]}")
        self.stdout.write(f"   🏷️  Template: {email_queue.template_name or 'N/A'}")
        self.stdout.write(f"   🔢 Intento: {email_queue.retry_count + 1}/{email_queue.max_retries}")
        
        # Marcar como enviando
        email_queue.mark_as_sending()
        
        try:
            # Enviar usando la función existente
            success, error = send_email_with_resend(
                to_email=email_queue.to_email,
                subject=email_queue.subject,
                html_content=email_queue.html_content,
                user_id=email_queue.user_id,
                delegation_id=email_queue.delegation_id
            )
            
            if success:
                email_queue.mark_as_sent()
                self.stdout.write(self.style.SUCCESS(
                    f"   ✅ Email enviado exitosamente"
                ))
                return True
            else:
                email_queue.mark_as_failed(error or "Error desconocido al enviar")
                self.stdout.write(self.style.ERROR(
                    f"   ❌ Error al enviar: {error}"
                ))
                
                if email_queue.retry_count < email_queue.max_retries:
                    self.stdout.write(self.style.WARNING(
                        f"   🔄 Se reintentará (intento {email_queue.retry_count}/{email_queue.max_retries})"
                    ))
                else:
                    self.stdout.write(self.style.ERROR(
                        f"   💀 Máximo de reintentos alcanzado. Email marcado como FAILED."
                    ))
                
                return False
                
        except Exception as e:
            error_msg = f"Excepción al procesar email: {str(e)}"
            email_queue.mark_as_failed(error_msg)
            self.stdout.write(self.style.ERROR(
                f"   💥 Excepción: {error_msg}"
            ))
            return False
