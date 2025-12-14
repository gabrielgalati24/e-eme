from django.contrib import admin
from .models import Reservation, DiscountCoupon
from .email_queue import EmailQueue, EmailQueueConfig

@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = ['code', 'user', 'vehicle', 'start_date', 'end_date', 'status', 'billing_name', 'discount_coupon_code']
    list_filter = ['status', 'created_at', 'start_date']
    search_fields = ['code', 'user__email', 'vehicle__license_plate', 'billing_name', 'billing_dni', 'dni_conductor', 'discount_coupon_code']
    
    fieldsets = (
        ('Información General', {
            'fields': ('user', 'vehicle', 'start_date', 'end_date', 'status', 'code')
        }),
        ('Datos del Conductor', {
            'fields': ('driver_name', 'dni_conductor', 'name_conductor', 'driver_address', 'driver_postal_code',
                      'license_expiry_date', 'dni_front_image_url', 'dni_back_image_url',
                      'license_front_image_url', 'license_back_image_url')
        }),
        ('Datos de Facturación', {
            'fields': ('billing_name', 'billing_dni', 'billing_address', 'billing_province', 'billing_postal_code',
                      'invoice_holder_name', 'invoice_holder_dni'),
            'description': 'Información de facturación del cliente'
        }),
        ('Descuentos', {
            'fields': ('discount_coupon', 'discount_coupon_code'),
            'description': 'Cupón de descuento aplicado a esta reserva'
        }),
        ('Precios', {
            'fields': ('daily_price', 'season_type', 'original_total_price', 
                      'discount_amount', 'discount_amount_manual', 'total_price', 'custom_daily_prices'),
            'description': 'Precio original calculado, descuentos (cupón y manual) y precio final'
        }),
        ('Fianza', {
            'fields': ('deposit_amount', 'deposit_payment_method', 'deposit_paid', 
                      'deposit_paid_date', 'deposit_returned', 'deposit_returned_date',
                      'deposit_retained_amount', 'deposit_retention_reason')
        }),
        ('Correos', {
            'fields': ('send_update_email', 'send_cancel_email', 'send_finish_email', 
                      'send_payment_reminder', 'correo_enviado', 'datos_cliente_enviados', 
                      'comentarios_enviados')
        }),
        ('Otros', {
            'fields': ('comments', 'payment_pending', 'second_payment_notification_sent')
        }),
    )
    
    readonly_fields = ['code', 'created_at', 'season_type', 'discount_coupon_code']


@admin.register(DiscountCoupon)
class DiscountCouponAdmin(admin.ModelAdmin):
    """
    Administración de cupones de descuento en el panel de Django Admin
    """
    list_display = ['code', 'name', 'coupon_type', 'discount_percentage', 'is_active', 'current_uses', 'max_uses', 'created_at']
    list_filter = ['is_active', 'coupon_type', 'created_at', 'valid_from', 'valid_until']
    search_fields = ['code', 'name', 'description']
    filter_horizontal = ['delegations', 'seasons']
    
    fieldsets = (
        ('Información Básica', {
            'fields': ('code', 'name', 'description')
        }),
        ('Configuración de Descuento', {
            'fields': ('discount_percentage', 'coupon_type', 'is_active'),
            'description': 'Tipo y porcentaje de descuento. GENERAL = sin fechas. DATE_RESTRICTED = con fechas.'
        }),
        ('Límites de Uso', {
            'fields': ('max_uses', 'current_uses'),
            'description': 'Dejar max_uses vacío para cupón ilimitado. current_uses es automático.'
        }),
        ('Restricciones por Delegación y Temporada (SeasonPeriod)', {
            'fields': ('delegations', 'seasons'),
            'description': 'Si no se selecciona delegación, aplica a todas. Seasons son períodos de SeasonPeriod.'
        }),
        ('Fechas Generales de Validez', {
            'fields': ('valid_from', 'valid_until'),
            'description': 'Período general en el que el cupón está vigente (aplica a todos los tipos)'
        }),
        ('DATE_RESTRICTED: Fechas para CREAR la reserva (Opcional)', {
            'fields': ('booking_valid_from', 'booking_valid_until'),
            'description': 'Solo para DATE_RESTRICTED: período en que se debe CREAR la reserva. Opcional.',
            'classes': ('collapse',)
        }),
        ('DATE_RESTRICTED: Fechas del VIAJE y Temporadas (Opcional)', {
            'fields': ('travel_start_date', 'travel_end_date', 'applicable_vehicle_seasons'),
            'description': 'Solo para DATE_RESTRICTED: fechas del viaje y temporadas. Al menos uno de los dos grupos (creación o viaje) debe tener valores. Temporadas: reduced, low, mid, mid_high, high',
            'classes': ('collapse',)
        }),
    )
    
    readonly_fields = ['created_at', 'updated_at', 'current_uses']
    
    def save_model(self, request, obj, form, change):
        """
        Personalización del guardado para convertir código a mayúsculas
        """
        obj.code = obj.code.upper()
        super().save_model(request, obj, form, change)
    
    class Media:
        css = {
            'all': ('admin/css/discount_coupon_admin.css',)
        }


@admin.register(EmailQueue)
class EmailQueueAdmin(admin.ModelAdmin):
    """
    Administración de la cola de emails
    """
    from .models import EmailQueue
    
    list_display = ['id', 'to_email', 'subject_short', 'template_name', 'status', 'priority', 
                    'retry_count', 'scheduled_at', 'created_at']
    list_filter = ['status', 'template_name', 'priority', 'created_at', 'scheduled_at']
    search_fields = ['to_email', 'subject', 'template_name']
    readonly_fields = ['created_at', 'sent_at', 'transaction_id', 'retry_count']
    
    fieldsets = (
        ('Destinatario', {
            'fields': ('to_email', 'subject', 'template_name')
        }),
        ('Contenido', {
            'fields': ('html_content', 'template_data'),
            'classes': ('collapse',)
        }),
        ('Relaciones', {
            'fields': ('user_id', 'reservation_id', 'delegation_id')
        }),
        ('Control de Envío', {
            'fields': ('status', 'priority', 'max_retries', 'retry_count', 'scheduled_at')
        }),
        ('Resultado', {
            'fields': ('sent_at', 'transaction_id', 'error_message'),
            'classes': ('collapse',)
        }),
    )
    
    actions = ['mark_as_pending', 'cancel_emails', 'delete_failed']
    
    def subject_short(self, obj):
        """Muestra el asunto recortado"""
        return obj.subject[:60] + '...' if len(obj.subject) > 60 else obj.subject
    subject_short.short_description = 'Asunto'
    
    def mark_as_pending(self, request, queryset):
        """Marca emails seleccionados como pendientes (reintentar)"""
        updated = queryset.filter(status__in=['failed', 'cancelled']).update(
            status=EmailQueue.STATUS_PENDING,
            retry_count=0,
            error_message=None
        )
        self.message_user(request, f'{updated} emails marcados como pendientes.')
    mark_as_pending.short_description = 'Marcar como pendiente (reintentar)'
    
    def cancel_emails(self, request, queryset):
        """Cancela emails pendientes"""
        updated = queryset.filter(status=EmailQueue.STATUS_PENDING).update(
            status=EmailQueue.STATUS_CANCELLED
        )
        self.message_user(request, f'{updated} emails cancelados.')
    cancel_emails.short_description = 'Cancelar emails pendientes'
    
    def delete_failed(self, request, queryset):
        """Elimina emails fallidos"""
        deleted, _ = queryset.filter(status=EmailQueue.STATUS_FAILED).delete()
        self.message_user(request, f'{deleted} emails fallidos eliminados.')
    delete_failed.short_description = 'Eliminar emails fallidos'


@admin.register(EmailQueueConfig)
class EmailQueueConfigAdmin(admin.ModelAdmin):
    """
    Administración de la configuración de la cola de emails
    """
    from .models import EmailQueueConfig
    
    list_display = ['key', 'value', 'description', 'updated_at']
    search_fields = ['key', 'description']
    readonly_fields = ['updated_at']
    
    fieldsets = (
        (None, {
            'fields': ('key', 'value', 'description')
        }),
        ('Metadata', {
            'fields': ('updated_at',),
            'classes': ('collapse',)
        }),
    )
    
    def has_delete_permission(self, request, obj=None):
        """Prevenir eliminación accidental de configuraciones críticas"""
        if obj and obj.key in ['email_delay_seconds', 'email_batch_size', 'email_queue_enabled']:
            return False
        return super().has_delete_permission(request, obj)