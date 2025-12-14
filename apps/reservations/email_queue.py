"""
Sistema unificado de cola de correos electrónicos.
Permite encolar correos y procesarlos con rate limiting configurable.
"""
from django.db import models
from django.utils import timezone
from django.contrib.postgres.fields import JSONField
import json


class EmailQueue(models.Model):
    """
    Cola de correos electrónicos pendientes de envío.
    """
    STATUS_PENDING = 'pending'
    STATUS_SENDING = 'sending'
    STATUS_SENT = 'sent'
    STATUS_FAILED = 'failed'
    STATUS_CANCELLED = 'cancelled'
    
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pendiente'),
        (STATUS_SENDING, 'Enviando'),
        (STATUS_SENT, 'Enviado'),
        (STATUS_FAILED, 'Error'),
        (STATUS_CANCELLED, 'Cancelado'),
    ]
    
    # Identificación
    to_email = models.EmailField(help_text="Destinatario del correo")
    subject = models.CharField(max_length=500, help_text="Asunto del correo")
    
    # Contenido
    html_content = models.TextField(help_text="Contenido HTML del correo")
    template_name = models.CharField(max_length=100, blank=True, null=True, help_text="Nombre del template usado")
    template_data = models.TextField(blank=True, null=True, help_text="Datos JSON para el template")
    
    # Metadatos
    user_id = models.IntegerField(blank=True, null=True, help_text="ID del usuario relacionado")
    reservation_id = models.IntegerField(blank=True, null=True, help_text="ID de la reserva relacionada")
    delegation_id = models.IntegerField(blank=True, null=True, help_text="ID de la delegación relacionada")
    
    # Control de envío
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    priority = models.IntegerField(default=5, help_text="Prioridad (1=alta, 10=baja)")
    max_retries = models.IntegerField(default=3, help_text="Máximo número de reintentos")
    retry_count = models.IntegerField(default=0, help_text="Número de intentos realizados")
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    scheduled_at = models.DateTimeField(default=timezone.now, help_text="Cuándo enviar el correo")
    sent_at = models.DateTimeField(blank=True, null=True, help_text="Cuándo se envió el correo")
    
    # Resultado
    error_message = models.TextField(blank=True, null=True, help_text="Mensaje de error si falla")
    transaction_id = models.CharField(max_length=200, blank=True, null=True, help_text="ID de transacción de Resend")
    
    class Meta:
        ordering = ['priority', 'scheduled_at', 'created_at']
        indexes = [
            models.Index(fields=['status', 'scheduled_at']),
            models.Index(fields=['to_email']),
            models.Index(fields=['reservation_id']),
        ]
        verbose_name = "Email en cola"
        verbose_name_plural = "Emails en cola"
    
    def __str__(self):
        return f"Email a {self.to_email} - {self.subject[:50]} ({self.get_status_display()})"
    
    def get_template_data_dict(self):
        """Convierte template_data de JSON a diccionario."""
        if not self.template_data:
            return {}
        try:
            return json.loads(self.template_data)
        except json.JSONDecodeError:
            return {}
    
    def set_template_data_dict(self, data_dict):
        """Convierte diccionario a JSON y lo guarda en template_data."""
        self.template_data = json.dumps(data_dict, ensure_ascii=False, default=str)
    
    def mark_as_sending(self):
        """Marca el email como 'enviando'."""
        self.status = self.STATUS_SENDING
        self.save(update_fields=['status'])
    
    def mark_as_sent(self, transaction_id=None):
        """Marca el email como enviado exitosamente."""
        self.status = self.STATUS_SENT
        self.sent_at = timezone.now()
        if transaction_id:
            self.transaction_id = transaction_id
        self.save(update_fields=['status', 'sent_at', 'transaction_id'])
    
    def mark_as_failed(self, error_message):
        """Marca el email como fallido y registra el error."""
        self.retry_count += 1
        self.error_message = error_message
        
        if self.retry_count >= self.max_retries:
            self.status = self.STATUS_FAILED
        else:
            self.status = self.STATUS_PENDING
        
        self.save(update_fields=['status', 'retry_count', 'error_message'])
    
    def cancel(self):
        """Cancela el envío del email."""
        if self.status == self.STATUS_PENDING:
            self.status = self.STATUS_CANCELLED
            self.save(update_fields=['status'])
            return True
        return False


class EmailQueueConfig(models.Model):
    """
    Configuración del sistema de cola de emails.
    """
    key = models.CharField(max_length=100, unique=True, help_text="Clave de configuración")
    value = models.TextField(help_text="Valor de configuración")
    description = models.TextField(blank=True, help_text="Descripción de qué hace esta configuración")
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Configuración de cola de emails"
        verbose_name_plural = "Configuraciones de cola de emails"
    
    def __str__(self):
        return f"{self.key}: {self.value}"
    
    @classmethod
    def get_value(cls, key, default=None):
        """Obtiene el valor de una configuración."""
        try:
            config = cls.objects.get(key=key)
            return config.value
        except cls.DoesNotExist:
            return default
    
    @classmethod
    def set_value(cls, key, value, description=""):
        """Establece o actualiza el valor de una configuración."""
        config, created = cls.objects.update_or_create(
            key=key,
            defaults={'value': str(value), 'description': description}
        )
        return config
    
    @classmethod
    def get_delay_seconds(cls):
        """Obtiene el delay entre emails en segundos (default: 5)."""
        value = cls.get_value('email_delay_seconds', '5')
        try:
            return float(value)
        except ValueError:
            return 5.0
    
    @classmethod
    def get_batch_size(cls):
        """Obtiene el número de emails a procesar por lote (default: 10)."""
        value = cls.get_value('email_batch_size', '10')
        try:
            return int(value)
        except ValueError:
            return 10
    
    @classmethod
    def is_queue_enabled(cls):
        """Verifica si la cola está habilitada (default: True)."""
        value = cls.get_value('email_queue_enabled', 'true')
        return value.lower() in ('true', '1', 'yes', 'si', 'sí')
