from django.db import models

# DEPRECADO: Este modelo fue movido a apps.reservations.models.ReservationPayment
# Se mantiene comentado temporalmente para referencia, pero NO se debe usar.
# Usar: from apps.reservations.models import ReservationPayment
#
# class ReservationPayment(models.Model):
#     COMPLETED = 'completed'
#     DRAFT = 'draft'
#     PENDING = 'pending'
#     FAILED = 'failed'
#     PREAUTHORIZED = 'preauthorized'
#
#     STATUS_CHOICES = [
#         (COMPLETED, 'Completado'),
#         (DRAFT, 'Borrador'),
#         (PENDING, 'Pendiente'),
#         (FAILED, 'Fallido'),
#         (PREAUTHORIZED, 'Preautorizado'),
#     ]
#
#     reservation = models.ForeignKey(
#         'reservations.Reservation', 
#         on_delete=models.CASCADE, 
#         related_name='gateway_payments'
#     )
#     amount = models.DecimalField(max_digits=10, decimal_places=2)
#     status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)
#     gateway_order_id = models.CharField(max_length=100, unique=True, help_text="ID de la orden en la pasarela de pago")
#     gateway_response = models.TextField(blank=True, null=True, help_text="Respuesta completa de la pasarela")
#     notes = models.TextField(blank=True, null=True, help_text="Notas adicionales sobre el pago")
#
#     def __str__(self):
#         return f"Pago de {self.amount} para la reserva {self.reservation.code} - {self.get_status_display()}"
#
#     class Meta:
#         ordering = ['-created_at']
#         verbose_name = "Pago de Reserva"
#         verbose_name_plural = "Pagos de Reservas"


class RedsysNotification(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    raw_data = models.TextField()
    is_verified = models.BooleanField(default=False)
    response_code = models.CharField(max_length=10, blank=True, null=True)
    order_code = models.CharField(max_length=50, blank=True, null=True)
    processed = models.BooleanField(default=False)
    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"Redsys Notification for order {self.order_code} at {self.created_at}"

    class Meta:
        ordering = ['-created_at']
        verbose_name = "Redsys Notification"
        verbose_name_plural = "Redsys Notifications"
