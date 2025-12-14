# apps/reservations/models.py

import json
import uuid

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.users.models import CustomUser
from apps.products.models import Vehicle
from apps.delegation.models import Extra


class Reservation(models.Model):
    # Campo para mantener el ID original del sistema anterior
    old_id = models.IntegerField(null=True, blank=True, unique=True, help_text="ID original de la reserva en el sistema anterior")
    
    PRERESERVA = "prerreserva"
    RESERVA = "reserva"
    ALQUILER = "alquiler"
    DEVOLUCION_FIANZA = "devolucion_fianza"
    ANULADA = "anulada"

    STATUS_CHOICES = [
        (PRERESERVA, "Prerreserva"),
        (RESERVA, "Reserva"),
        (ALQUILER, "Alquiler"),
        (DEVOLUCION_FIANZA, "Devolución fianza"),
        (ANULADA, "Anulada"),
    ]

    # Opciones para la forma de pago de la fianza
    DEPOSIT_PAYMENT_CHOICES = [
        ("tpv", "Pago TPV Online"),
        ("transferencia", "Transferencia Bancaria"), 
        ("online", "Pago Online (Sede Central)"), 
        ("delegation", "Pago en Delegación"),      
    ]

    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="reservations",
        null=True,
        blank=True,
    )
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.CASCADE, related_name="reservations"
    )
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PRERESERVA)
    created_at = models.DateTimeField(default=timezone.now)
    code = models.CharField(max_length=50, unique=True, blank=True, null=True)
    
    # Flags para envío de correos desde el panel de administración
    send_update_email = models.BooleanField(default=False, help_text="Indica si se debe enviar un correo de actualización general.")
    send_cancel_email = models.BooleanField(default=False, help_text="Indica si se debe enviar un correo al ANULAR la reserva.")
    send_finish_email = models.BooleanField(default=False, help_text="Indica si se debe enviar un correo al FINALIZAR la reserva (devolución de fianza).")
    send_payment_reminder = models.BooleanField(default=True, help_text="Indica si se debe enviar recordatorio de segundo pago para esta reserva.")

    # Datos del conductor
    driver_name = models.CharField(max_length=100, default="", blank=True)
    driver_last_name = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Apellidos del conductor",
    )
    dni_conductor = models.CharField(max_length=20, blank=True, null=True)
    name_conductor = models.CharField(max_length=100, blank=True, null=True)
    # Campo para la dirección del conductor
    driver_address = models.TextField(blank=True, null=True, help_text="Dirección completa del conductor")
    driver_city = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Ciudad de residencia del conductor",
    )
    driver_province = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Provincia de residencia del conductor",
    )
    driver_postal_code = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        help_text="Código postal del conductor",
    )
    driver_phone = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        help_text="Teléfono del conductor",
    )
    # Campos para imágenes de documentos (ambas caras)
    dni_front_image_url = models.URLField(max_length=500, blank=True, null=True)
    dni_back_image_url = models.URLField(max_length=500, blank=True, null=True)
    license_front_image_url = models.URLField(max_length=500, blank=True, null=True)
    license_back_image_url = models.URLField(max_length=500, blank=True, null=True)
    license_expiry_date = models.DateField(blank=True, null=True, help_text="Fecha de caducidad de la licencia de conducir")
    # Mantenemos el campo anterior por compatibilidad, se eliminará en el futuro
    license_image_url = models.URLField(max_length=200, blank=True, null=True)

    # Campos para el titular de la factura
    invoice_holder_name = models.CharField(max_length=100, blank=True, null=True)
    invoice_holder_dni = models.CharField(max_length=20, blank=True, null=True)
    
    # Campos para datos de facturación completos
    billing_name = models.CharField(max_length=200, blank=True, null=True, help_text="Nombre completo de la persona a facturar")
    billing_dni = models.CharField(max_length=20, blank=True, null=True, help_text="DNI/CIF de la persona a facturar")
    billing_address = models.TextField(blank=True, null=True, help_text="Dirección completa para facturación")
    billing_province = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        help_text="Provincia para facturación",
    )
    billing_postal_code = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        help_text="Código postal para facturación",
    )

    correo_enviado = models.BooleanField(default=False)
    datos_cliente_enviados = models.BooleanField(default=False)
    comentarios_enviados = models.BooleanField(default=False)

    comments = models.TextField(blank=True, null=True)

    # -------------------------
    # CAMPOS RELACIONADOS CON LA FIANZA
    # -------------------------
    deposit_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    deposit_payment_method = models.CharField(
        max_length=20, choices=DEPOSIT_PAYMENT_CHOICES, default="tpv"
    )
    deposit_paid = models.BooleanField(default=False)
    deposit_paid_date = models.DateField(null=True, blank=True, help_text="Fecha en que se pagó la fianza")
    deposit_returned = models.BooleanField(default=False)
    deposit_returned_date = models.DateField(null=True, blank=True)
    deposit_retained_amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=0.00
    )
    deposit_retention_reason = models.TextField(null=True, blank=True)
    deposit_invoice_generated = models.BooleanField(default=False)
    deposit_invoice_number = models.CharField(max_length=50, null=True, blank=True)
    
    DEPOSIT_STATUS_CHOICES = [
        ('generated', 'Generada'),
        ('bank_retained', 'Retenida en Banco'),
        ('released', 'Liberada'),
        ('amount_retained', 'Importe Retenido'),
        ('invoiced', 'Facturada'),
    ]
    deposit_status = models.CharField(
        max_length=20, 
        choices=DEPOSIT_STATUS_CHOICES, 
        default='generated',
        help_text="Estado actual de la fianza"
    )

    second_payment_notification_sent = models.BooleanField(default=False, help_text="Indica si ya se envió la notificación para el segundo pago")
    payment_pending = models.BooleanField(default=False, help_text="Indica si la reserva está pendiente de confirmación de pago")
    # NOTA: Después de agregar este campo, ejecutar: python manage.py makemigrations reservations

    # -------------------------
    # CAMPOS PARA ALMACENAR PRECIOS
    # -------------------------
    daily_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Precio por día por defecto según temporada")
    season_type = models.CharField(max_length=20, blank=True, null=True, help_text="Tipo de temporada al momento de la reserva")
    original_total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Precio total original calculado (sin descuentos)")
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Monto del descuento del cupón aplicado")
    discount_amount_manual = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Monto del descuento manual aplicado por admin (adicional al cupón)")
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Precio total final de la reserva (con todos los descuentos)")
    # Nuevo campo para indicar si usa precios personalizados por día
    custom_daily_prices = models.BooleanField(default=False, help_text="Indica si la reserva usa precios personalizados por día")
    
    # Campo para el cupón de descuento aplicado
    discount_coupon = models.ForeignKey(
        'DiscountCoupon',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reservations',
        help_text="Cupón de descuento aplicado a esta reserva"
    )
    discount_coupon_code = models.CharField(
        max_length=6,
        blank=True,
        null=True,
        help_text="Código del cupón aplicado (guardado por si el cupón se elimina)"
    )

    class Meta:

        constraints = [
            models.UniqueConstraint(
                fields=["vehicle", "start_date", "end_date"],
                condition=~models.Q(status="anulada"),
                name="unique_active_reservation",
            )
        ]

        permissions = [
            ("cancel_reservation", "Puede anular una reserva"),
            (
                "manage_reservation_docs",
                "Puede gestionar la documentación de la reserva",
            ),
        ]

    def __str__(self):
        return (
            f'Reserva de {self.user.email if self.user else "SIN USUARIO"} para {self.vehicle} '
            f"del {self.start_date} al {self.end_date} - Estado: {self.get_status_display()}"
        )
    
    def recalculate_total_price(self):
        """
        Recalcula el precio total basándose en:
        - original_total_price (precio base)
        - discount_amount (descuento del cupón)
        - discount_amount_manual (descuento manual del admin)
        
        Retorna el nuevo total_price pero NO lo guarda automáticamente.
        """
        from decimal import Decimal
        
        original = Decimal(str(self.original_total_price))
        coupon_discount = Decimal(str(self.discount_amount))
        manual_discount = Decimal(str(self.discount_amount_manual))
        
        # Total = Original - Descuento Cupón - Descuento Manual
        new_total = original - coupon_discount - manual_discount
        
        # Asegurar que no sea negativo
        new_total = max(Decimal('0.00'), new_total)
        
        return new_total

    def clean(self):
        # Si es una nueva reserva, se validan las fechas
        is_new_reservation = self.pk is None
        dates_changed = False

        if is_new_reservation:
            if self.start_date >= self.end_date:
                raise ValidationError({
                    "start_date": "La fecha de inicio debe ser anterior a la fecha de fin."
                })
            # ✅ COMENTADA LA VALIDACIÓN DE FECHAS PASADAS PARA PERMITIR MIGRACIÓN
            # if self.start_date < timezone.now().date():
            #     raise ValidationError({
            #         "start_date": "La fecha de inicio no puede ser en el pasado."
            #     })
        else:
            # Si se actualiza la reserva, verificar si se modificaron las fechas
            try:
                original = Reservation.objects.get(pk=self.pk)
                dates_changed = (original.start_date != self.start_date or 
                                original.end_date != self.end_date)
                
                if dates_changed:
                    if self.start_date >= self.end_date:
                        raise ValidationError({
                            "start_date": "La fecha de inicio debe ser anterior a la fecha de fin."
                        })
                    # ✅ SIEMPRE PERMITIR FECHAS EN EL PASADO PARA MIGRACIÓN
                    # if self.start_date < timezone.now().date():
                    #     pass  # Permitir fechas en el pasado para actualizaciones
            except Reservation.DoesNotExist:
                pass

        # Verificar superposición con otras reservas activas (se excluyen las anuladas)
        if is_new_reservation or dates_changed:
            overlapping = (
                Reservation.objects.filter(
                    vehicle=self.vehicle,
                    start_date__lt=self.end_date,
                    end_date__gt=self.start_date,
                )
                .exclude(pk=self.pk)
                .exclude(status="anulada")
            )
            if overlapping.exists():
                raise ValidationError({
                    "reservas_solapadas": "Las fechas seleccionadas se superponen con otra reserva activa."
                })

        if self.deposit_retained_amount > self.deposit_amount:
            raise ValidationError({
                "deposit_retained_amount": "No se puede retener un importe mayor a la fianza."
            })

        # Verificar temporadas bloqueadas solo si es nueva reserva o cambiaron las fechas
        if is_new_reservation or dates_changed:
            # Obtenemos la delegación del vehículo
            vehicle_delegation = getattr(self.vehicle, 'delegation', None)
            if vehicle_delegation:
                blocked_seasons = SeasonPeriod.objects.filter(
                    delegation=vehicle_delegation,
                    block_days=True,
                    start_date__lte=self.end_date,
                    end_date__gte=self.start_date,
                )
                if blocked_seasons.exists():
                    raise ValidationError({
                        "temporada_bloqueada": "Las fechas seleccionadas se encuentran dentro de un período de temporada bloqueada para esta delegación."
                    })

    def save(self, *args, **kwargs):
        # Generar código si es necesario
        if not self.code:
            self.code = self.generate_code()

        # Determinar si es una nueva reserva o una actualización
        is_new = self.pk is None
        
        # Si hay comentarios, marcar comentarios_enviados como True
        if self.comments and not self.comentarios_enviados:
            print(f"DEBUG: Comments detected, setting comentarios_enviados=True")
            self.comentarios_enviados = True
        
        print(f"DEBUG: Saving reservation {self.pk}, status={self.status}, is_new={is_new}")

        # Bypass todas las validaciones si el estado es "anulada"
        if self.status == self.ANULADA:
            print(f"DEBUG: Reservation {self.pk} is anulada, skipping validations")
            # Para anulaciones, saltamos todas las validaciones
            super().save(*args, **kwargs)
            return

        # Para nuevas reservas, siempre validamos
        if is_new:
            print(f"DEBUG: New reservation, performing full validation")
            self.full_clean()
            super().save(*args, **kwargs)
            return

        # Para actualizaciones de reservas existentes
        try:
            # Obtenemos la versión original de la base de datos
            original = Reservation.objects.get(pk=self.pk)
            
            # Verificamos si cambiaron las fechas
            dates_changed = (original.start_date != self.start_date or 
                            original.end_date != self.end_date)
            
            print(f"DEBUG: Reservation {self.pk}, dates_changed={dates_changed}, original_dates={original.start_date}/{original.end_date}, new_dates={self.start_date}/{self.end_date}")
            
            # Si las fechas no cambiaron, solo validamos aspectos básicos
            if not dates_changed:
                print(f"DEBUG: Dates not changed, skipping full validation")
                # Verificación mínima de fianza
                if self.deposit_retained_amount > self.deposit_amount:
                    raise ValidationError("No se puede retener un importe mayor a la fianza.")
                super().save(*args, **kwargs)
                return
            
            # Si las fechas cambiaron, validación completa
            print(f"DEBUG: Dates changed, performing full validation")
            self.full_clean()
            super().save(*args, **kwargs)
            
        except Reservation.DoesNotExist:
            # Por seguridad, si no encontramos la reserva original, validación completa
            print(f"DEBUG: Original reservation not found, performing full validation")
            self.full_clean()
            super().save(*args, **kwargs)

    def generate_code(self):
        """
        Genera un código único con el formato: YYMMDDPPNN

        - YYMMDD: fecha de inicio de la reserva en formato de dos dígitos.
        - PP: prefijo de dos letras configurado en la delegación.
        - NN: número correlativo de dos dígitos para la delegación en esa fecha.
        """
        from django.utils import timezone

        start_date = self.start_date or timezone.now().date()
        date_part = start_date.strftime("%y%m%d")

        delegation = None
        if self.vehicle_id:
            delegation = getattr(self.vehicle, "delegation", None)

        raw_prefix = None
        if delegation:
            raw_prefix = delegation.reservation_code_prefix or delegation.name

        if raw_prefix:
            prefix = ''.join(filter(str.isalpha, raw_prefix.upper()))[:2]
        else:
            prefix = "XX"

        prefix = prefix.ljust(2, 'X')

        base_code = f"{date_part}{prefix}"

        existing_codes = (
            type(self)
            .objects
            .filter(code__startswith=base_code)
            .exclude(pk=self.pk)
            .values_list("code", flat=True)
        )

        next_sequence = 1
        for code in existing_codes:
            suffix = code[len(base_code):]
            numeric_suffix = ''.join(filter(str.isdigit, suffix))[:2]
            if numeric_suffix:
                next_sequence = max(next_sequence, int(numeric_suffix) + 1)

        sequence_part = f"{min(next_sequence, 99):02d}"

        return f"{base_code}{sequence_part}"

    def get_total_with_extras(self):
        """
        Calcula el precio total del alquiler incluyendo los extras.
        
        Returns:
            Decimal: El precio total de la reserva más el total de todos los extras
        """
        from decimal import Decimal
        
        # Precio base de la reserva
        base_price = self.total_price or Decimal('0.00')
        
        # Sumar todos los extras
        extras_total = sum(
            extra.precio for extra in self.reservation_extras.all()
        ) if hasattr(self, 'reservation_extras') else Decimal('0.00')
        
        return base_price + Decimal(str(extras_total))

    @property
    def total_with_extras(self):
        """
        Property para acceder fácilmente al total con extras.
        """
        return self.get_total_with_extras()

    def get_final_total_with_extras(self):
        """
        Calcula el precio FINAL total incluyendo extras Y descuentos.
        
        Este método es el correcto para usar al calcular pagos ya que considera:
        - El precio original (original_total_price)
        - Los descuentos de cupones (discount_amount)
        - Los descuentos manuales (discount_amount_manual)
        - Los extras (reservation_extras)
        
        Returns:
            Decimal: El precio total final con descuentos y extras aplicados
        """
        from decimal import Decimal
        
        # Calcular precio base con descuentos usando recalculate_total_price()
        base_price_with_discounts = self.recalculate_total_price()
        
        # Sumar todos los extras
        extras_total = sum(
            extra.precio for extra in self.reservation_extras.all()
        ) if hasattr(self, 'reservation_extras') else Decimal('0.00')
        
        return base_price_with_discounts + Decimal(str(extras_total))

    @property
    def final_total_with_extras(self):
        """
        Property para acceder fácilmente al total final con descuentos y extras.
        Usar este método en lugar de total_with_extras para cálculos de pago.
        """
        return self.get_final_total_with_extras()

    def is_payment_expired(self, hours=24):
        """
        Verifica si una reserva con payment_pending=True ha expirado.
        Por defecto considera 24 horas desde la creación.
        """
        if not self.payment_pending:
            return False
        
        from django.utils import timezone
        from datetime import timedelta
        
        expiration_time = self.created_at + timedelta(hours=hours)
        return timezone.now() > expiration_time

    def cancel_expired_payment(self):
        """
        Cancela una reserva con pago expirado.
        Solo aplica si payment_pending=True y ha pasado el tiempo límite.
        """
        if self.payment_pending and self.is_payment_expired():
            self.status = self.ANULADA
            self.payment_pending = False
            self.save(update_fields=['status', 'payment_pending'])
            return True
        return False

    def delete(self, using=None, keep_parents=False, force=False):
        """
        Sobrescribe el borrado físico para realizar un 'Soft Delete' (Anulación).
        
        Args:
            using: Alias de la base de datos a usar.
            keep_parents: Si es True, no borra los modelos padres en herencia multi-tabla.
            force (bool): Si es True, fuerza el borrado físico del registro.
        """
        if force:
            return super().delete(using=using, keep_parents=keep_parents)
        
        # Soft Delete: Marcar como anulada en lugar de borrar
        print(f"🛡️ PROTECCIÓN MODELO: Intentando borrar reserva {self.code}. Se convertirá en ANULACIÓN.")
        
        if self.status != self.ANULADA:
            self.status = self.ANULADA
            self.payment_pending = False
            self.comments = (self.comments or "") + f"\n[PROTECCIÓN] Intento de borrado convertido a ANULACIÓN el {timezone.now()}"
            self.save(update_fields=['status', 'payment_pending', 'comments'])
            
        return (0, {})


class ReservationExtra(models.Model):
    """
    Modelo para almacenar los extras seleccionados en una reserva.
    """
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name='reservation_extras')
    extra = models.ForeignKey(Extra, on_delete=models.PROTECT)
    nombre = models.CharField(max_length=100, help_text="Nombre del extra al momento de la reserva")
    descripcion = models.TextField(blank=True, null=True, help_text="Descripción del extra al momento de la reserva")
    precio = models.DecimalField(max_digits=10, decimal_places=2, help_text="Precio del extra al momento de la reserva")
    
    def __str__(self):
        return f"{self.nombre} - {self.reservation.code}"

    class Meta:
        verbose_name = "Extra de reserva"
        verbose_name_plural = "Extras de reservas"


# apps/reservations/models.py


class SeasonPeriod(models.Model):
    SEASON_NONE = "none"
    SEASON_ALTA = "alta"
    SEASON_MEDIA = "media"
    SEASON_BAJA = "baja"
    SEASON_MEDIA_ALTA = "media-alta"
    SEASON_REDUCIDA = "reducida"

    SEASON_CHOICES = [
        (SEASON_NONE, "Sin temporada"),
        (SEASON_ALTA, "Temporada Alta"),
        (SEASON_MEDIA, "Temporada Media"),
        (SEASON_BAJA, "Temporada Baja"),
        (SEASON_MEDIA_ALTA, "Temporada Media-Alta"),
        (SEASON_REDUCIDA, "Temporada Reducida"),
    ]

    # Colores por defecto para cada temporada
    SEASON_COLORS = {
        SEASON_NONE: "#FFFFFF",  # Blanco
        SEASON_ALTA: "#FF4444",  # Rojo
        SEASON_MEDIA: "#FFA500",  # Naranja
        SEASON_BAJA: "#44FF44",  # Verde
        SEASON_MEDIA_ALTA: "#E91E63",  # Rosa (tomado de delegation.SeasonPrice)
        SEASON_REDUCIDA: "#FFEB3B",    # Amarillo (tomado de delegation.SeasonPrice)
    }

    delegation = models.ForeignKey(
        'delegation.Delegation', 
        on_delete=models.CASCADE, 
        related_name='season_periods',
        null=True,
        blank=True,
        help_text="Si no se especifica, el período se considera global para toda la compañía"
    )
    start_date = models.DateField()
    end_date = models.DateField()
    season_type = models.CharField(
        max_length=15, choices=SEASON_CHOICES, default=SEASON_NONE
    )
    color = models.CharField(
        max_length=7,
        default="#FFFFFF",
        help_text="Color en formato hexadecimal (ejemplo: #FF0000)"
    )
    block_days = models.BooleanField(default=False)

    def clean(self):
        """
        Validaciones:
        - La fecha inicial debe ser anterior a la fecha final.
        - Verifica que no se solapen rangos de temporada para la misma delegación o a nivel global.
        """
        if self.start_date >= self.end_date:
            raise ValidationError(
                "La fecha de inicio debe ser anterior a la fecha final."
            )

        # Verificar si se solapa con otra SeasonPeriod:
        # Si es un período para una delegación específica
        if self.delegation:
            overlapping = SeasonPeriod.objects.filter(
                delegation=self.delegation,
                start_date__lt=self.end_date, 
                end_date__gt=self.start_date
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(
                    "Este rango de temporada se solapa con otro ya definido para esta delegación."
                )
        # Si es un período global (sin delegación)
        else:
            overlapping = SeasonPeriod.objects.filter(
                delegation__isnull=True,
                start_date__lt=self.end_date, 
                end_date__gt=self.start_date
            ).exclude(pk=self.pk)
            if overlapping.exists():
                raise ValidationError(
                    "Este rango de temporada se solapa con otro ya definido a nivel global."
                )

    def save(self, *args, **kwargs):
        # Asignar color por defecto si no se especifica uno
        if not self.color:
            self.color = self.SEASON_COLORS.get(self.season_type, "#FFFFFF")
        super().save(*args, **kwargs)

    def __str__(self):
        if self.delegation:
            return f"Temporada {self.get_season_type_display()} del {self.start_date} al {self.end_date} - {self.delegation.name}"
        else:
            return f"Temporada GLOBAL {self.get_season_type_display()} del {self.start_date} al {self.end_date}"


class Fianza(models.Model):
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Fianza: {self.amount}"


class EmailDelegacion(models.Model):
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name='emails_delegacion')
    subject = models.CharField(max_length=200)
    body = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)
    sent_to = models.EmailField()
    status = models.CharField(max_length=20, choices=[
        ('enviado', 'Enviado'),
        ('error', 'Error'),
    ], default='enviado')
    error_message = models.TextField(null=True, blank=True)

    def __str__(self):
        return f"Email a Delegación: {self.subject} - {self.sent_at}"

    class Meta:
        ordering = ['-sent_at']


class EmailUser(models.Model):
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name='emails_user')
    subject = models.CharField(max_length=200)
    body = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)
    sent_to = models.EmailField()
    status = models.CharField(max_length=20, choices=[
        ('enviado', 'Enviado'),
        ('error', 'Error'),
    ], default='enviado')
    error_message = models.TextField(null=True, blank=True)

    def __str__(self):
        return f"Email a Usuario: {self.subject} - {self.sent_at}"

    class Meta:
        ordering = ['-sent_at']


# class Comment(models.Model):
#     reservation = models.ForeignKey(
#         Reservation, on_delete=models.CASCADE, related_name="comments"
#     )
#     user = models.ForeignKey(CustomUser, on_delete=models.CASCADE)
#     text = models.TextField()
#     created_at = models.DateTimeField(auto_now_add=True)
#
#     def __str__(self):
#         return f"Comentario de {self.user.email} en {self.reservation.code}"


class ReservationDailyPrice(models.Model):
    """
    Modelo para almacenar el precio específico para cada día de una reserva.
    """
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name='daily_prices')
    date = models.DateField(help_text="Fecha específica")
    price = models.DecimalField(max_digits=10, decimal_places=2, help_text="Precio para este día específico")
    
    class Meta:
        unique_together = ['reservation', 'date']
        verbose_name = "Precio diario de reserva"
        verbose_name_plural = "Precios diarios de reservas"
        ordering = ['date']
    
    def __str__(self):
        return f"{self.reservation.code} - {self.date}: {self.price}€"


class ReservationPayment(models.Model):
    """
    Modelo para gestionar los pagos asociados a una reserva.
    """
    PAYMENT_SOURCE_CHOICES = [
        ('transferencia', 'Transferencia bancaria'),
        ('online', 'Pago online'),
        ('delegacion', 'Pago en delegación'),
        ('pagos_varios_delegacion', 'Pagos Varios Delegación'),
        ('pagos_varios_central', 'Pagos Varios Central'),
    ]
    
    PAYMENT_STATUS_CHOICES = [
        ('completed', 'Completado'),
        ('pending', 'Pendiente'),
        ('failed', 'Fallido'),
        ('preauthorized', 'Pre-autorizado'),
        ('cancelled', 'Cancelado'),
    ]
    
    reservation = models.ForeignKey(Reservation, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=10, decimal_places=2, help_text="Importe del pago")
    payment_date = models.DateField(default=timezone.now, help_text="Fecha en que se realizó el pago")
    source = models.CharField(max_length=30, choices=PAYMENT_SOURCE_CHOICES, default='online', help_text="Fuente del pago")
    payment_method = models.CharField(max_length=50, blank=True, null=True, help_text="Método de pago utilizado (redsys, redsys_preauth, etc.)")
    status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='pending', help_text="Estado del pago")
    transaction_id = models.CharField(max_length=100, blank=True, null=True, help_text="ID de transacción del proveedor de pagos")
    gateway_order_id = models.CharField(max_length=50, blank=True, null=True, unique=True, help_text="ID de pedido único para la pasarela de pago")
    gateway_response = models.TextField(blank=True, null=True, help_text="Respuesta completa JSON de la pasarela de pago")
    notes = models.TextField(blank=True, null=True, help_text="Notas adicionales sobre el pago")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Pago de reserva"
        verbose_name_plural = "Pagos de reservas"
        ordering = ['-payment_date']

    def __str__(self):
        return f"Pago de {self.amount}€ para la reserva {self.reservation.code} - {self.payment_date}"


class ReservationPdf(models.Model):
    """
    Modelo para gestionar documentos PDF asociados a una reserva.
    """
    PDF_TYPE_CHOICES = [
        ('consejos', 'Consejos'),
        ('plano', 'Plano'),
        ('instrucciones', 'Instrucciones'),
    ]
    
    type = models.CharField(max_length=20, choices=PDF_TYPE_CHOICES, help_text="Tipo de documento PDF")
    file_url = models.URLField(max_length=500, help_text="URL del documento PDF")
    filename = models.CharField(max_length=100, help_text="Nombre original del archivo")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    delegation = models.ForeignKey('delegation.Delegation', on_delete=models.CASCADE, related_name='pdfs', 
                                  null=True, blank=True, help_text="Delegación asociada al documento")
    global_file = models.BooleanField(default=False, help_text="Indica si el documento es global para todas las delegaciones")
    
    class Meta:
        verbose_name = "PDF de reserva"
        verbose_name_plural = "PDFs de reservas"
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(
                fields=['type', 'delegation'],
                condition=~models.Q(delegation=None),
                name='unique_pdf_type_per_delegation'
            ),
            models.UniqueConstraint(
                fields=['type'],
                condition=models.Q(global_file=True),
                name='unique_global_pdf_type'
            )
        ]
    
    def clean(self):
        """
        Validación personalizada para el modelo:
        1. Si global_file es True, delegation debe ser None
        2. Si global_file es False, delegation no debe ser None
        3. No debe haber duplicados de tipo para la misma delegación
        """
        if self.global_file and self.delegation:
            raise ValidationError({"delegation": "Un documento global no debe estar asociado a una delegación específica."})
        
        if not self.global_file and not self.delegation:
            raise ValidationError({"delegation": "Se requiere una delegación para documentos no globales."})
        
        # Verificar duplicados - documentos globales
        if self.global_file:
            duplicates = ReservationPdf.objects.filter(
                type=self.type,
                global_file=True
            ).exclude(pk=self.pk)
            
            if duplicates.exists():
                raise ValidationError({"type": f"Ya existe un documento global de tipo '{self.get_type_display()}'."})
        
        # Verificar duplicados - documentos por delegación
        elif self.delegation:
            duplicates = ReservationPdf.objects.filter(
                type=self.type,
                delegation=self.delegation
            ).exclude(pk=self.pk)
            
            if duplicates.exists():
                raise ValidationError({"type": f"Ya existe un documento de tipo '{self.get_type_display()}' para esta delegación."})
    
    def save(self, *args, **kwargs):
        # Ejecutar validación personalizada
        self.clean()
        # Guardar el modelo
        super().save(*args, **kwargs)
    
    def __str__(self):
        if self.delegation:
            return f"{self.get_type_display()} - {self.delegation.name} - {self.filename}"
        else:
            return f"{self.get_type_display()} - Global - {self.filename}"


class NotificationConfig(models.Model):
    """
    Modelo para gestionar la configuración de notificaciones del sistema.
    """
    key = models.CharField(max_length=50, unique=True, help_text="Clave de configuración")
    value = models.TextField(help_text="Valor de configuración")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Configuración de Notificación"
        verbose_name_plural = "Configuraciones de Notificaciones"
        ordering = ['key']
    
    def __str__(self):
        return f"{self.key}: {self.value}"
    
    @classmethod
    def get_notification_emails(cls):
        """Devuelve la lista normalizada de emails configurados para notificaciones."""
        try:
            config = cls.objects.get(key='notification_email')
        except cls.DoesNotExist:
            return []

        raw_value = config.value or ""
        if not raw_value:
            return []

        emails: list[str] = []

        try:
            parsed = json.loads(raw_value)
        except json.JSONDecodeError:
            parsed = None

        if isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, str):
                    cleaned = item.strip()
                    if cleaned:
                        emails.append(cleaned)
            return emails

        if isinstance(raw_value, str):
            # Compatibilidad con el formato anterior (string simple o separado por coma/punto y coma)
            for part in raw_value.replace(";", ",").split(","):
                cleaned = part.strip()
                if cleaned:
                    emails.append(cleaned)

        return emails

    @classmethod
    def get_notification_email(cls):
        """Compatibilidad: devuelve el primer email configurado o None."""
        emails = cls.get_notification_emails()
        return emails[0] if emails else None

    @classmethod
    def set_notification_emails(cls, emails):
        """Persiste la lista normalizada de emails para las notificaciones."""
        normalized = []
        for email in emails:
            if not isinstance(email, str):
                continue
            cleaned = email.strip()
            if cleaned:
                normalized.append(cleaned)

        config, _ = cls.objects.get_or_create(
            key='notification_email',
            defaults={'value': json.dumps(normalized)}
        )
        if config.value != json.dumps(normalized):
            config.value = json.dumps(normalized)
            config.save(update_fields=['value', 'updated_at'])
        return config

    @classmethod
    def set_notification_email(cls, email):
        """Compatibilidad: establece un único email."""
        return cls.set_notification_emails([email] if email else [])


class DiscountCoupon(models.Model):
    """
    Modelo para gestionar cupones de descuento.
    
    Tipos de cupones:
    1. GENERAL: Cupones para colectivos (tercera edad, militares, etc.) - sin restricciones temporales
    2. DATE_RESTRICTED: Cupones con restricciones de fechas (creación y/o viaje)
       - Puede tener fechas de creación de reserva (booking_valid_from/until)
       - Puede tener fechas de viaje + temporadas (travel_start/end_date + applicable_vehicle_seasons)
       - Puede tener ambos tipos de restricciones
       - Al menos uno debe estar presente
    """
    
    # Tipos de cupón
    COUPON_TYPE_GENERAL = 'general'
    COUPON_TYPE_DATE_RESTRICTED = 'date_restricted'
    
    COUPON_TYPE_CHOICES = [
        (COUPON_TYPE_GENERAL, 'General (Colectivos)'),
        (COUPON_TYPE_DATE_RESTRICTED, 'Con Restricción de Fechas'),
    ]
    
    # Temporadas del vehículo (para TRAVEL_DATE)
    SEASON_REDUCED = 'reduced'
    SEASON_LOW = 'low'
    SEASON_MID = 'mid'
    SEASON_MID_HIGH = 'mid_high'
    SEASON_HIGH = 'high'
    
    VEHICLE_SEASON_CHOICES = [
        (SEASON_REDUCED, 'Temporada Reducida'),
        (SEASON_LOW, 'Temporada Baja'),
        (SEASON_MID, 'Temporada Media'),
        (SEASON_MID_HIGH, 'Temporada Media-Alta'),
        (SEASON_HIGH, 'Temporada Alta'),
    ]
    
    # Campos básicos
    code = models.CharField(
        max_length=6, 
        unique=True, 
        help_text="Código alfanumérico de 6 caracteres"
    )
    name = models.CharField(
        max_length=200, 
        help_text="Título de la oferta"
    )
    description = models.TextField(
        blank=True, 
        null=True,
        help_text="Descripción de la oferta"
    )

    conditions_of_use = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Condiciones de uso del cupón"
    )
    
    # Campo de descuento (porcentaje)
    discount_percentage = models.DecimalField(
        max_digits=5, 
        decimal_places=2,
        help_text="Porcentaje de descuento (ej: 10.00 para 10%)"
    )
    
    # Tipo de cupón
    coupon_type = models.CharField(
        max_length=20,
        choices=COUPON_TYPE_CHOICES,
        default=COUPON_TYPE_GENERAL,
        help_text="Tipo de cupón: general, por fecha de reserva, o por fecha de viaje"
    )
    
    # Límites de uso
    max_uses = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text="Número máximo de usos del cupón. Dejar vacío para ilimitado"
    )
    current_uses = models.PositiveIntegerField(
        default=0,
        help_text="Contador de usos actuales del cupón"
    )
    
    # Estado
    is_active = models.BooleanField(
        default=True,
        help_text="Si está activo, el cupón se puede aplicar"
    )
    
    # Delegaciones aplicables (relación muchos a muchos)
    delegations = models.ManyToManyField(
        'delegation.Delegation',
        blank=True,
        related_name='discount_coupons',
        help_text="Delegaciones donde aplica. Si está vacío, aplica a todas"
    )
    
    # Temporadas aplicables (relación muchos a muchos)
    seasons = models.ManyToManyField(
        SeasonPeriod,
        blank=True,
        related_name='discount_coupons',
        help_text="Temporadas donde aplica el descuento. Si está vacío, no se filtra por temporada"
    )
    
    # Fechas de validez del cupón (fechas de alta - cuando se puede USAR el cupón)
    valid_from = models.DateField(
        blank=True,
        null=True,
        help_text="Fecha desde la cual el cupón es válido para usar"
    )
    valid_until = models.DateField(
        blank=True,
        null=True,
        help_text="Fecha hasta la cual el cupón es válido para usar"
    )
    
    # Fechas para BOOKING_DATE: período en que se puede CREAR la reserva
    booking_valid_from = models.DateField(
        blank=True,
        null=True,
        help_text="Para tipo BOOKING_DATE: fecha desde que se puede crear la reserva"
    )
    booking_valid_until = models.DateField(
        blank=True,
        null=True,
        help_text="Para tipo BOOKING_DATE: fecha hasta que se puede crear la reserva"
    )
    
    # Fechas para TRAVEL_DATE: fechas del viaje al que aplica
    travel_start_date = models.DateField(
        blank=True,
        null=True,
        help_text="Para tipo TRAVEL_DATE: fecha de inicio del viaje desde la cual aplica"
    )
    travel_end_date = models.DateField(
        blank=True,
        null=True,
        help_text="Para tipo TRAVEL_DATE: fecha de fin del viaje hasta la cual aplica"
    )
    
    # Temporadas del vehículo para TRAVEL_DATE (múltiples opciones)
    applicable_vehicle_seasons = models.JSONField(
        default=list,
        blank=True,
        help_text="Para tipo TRAVEL_DATE: lista de temporadas de vehículo a las que aplica ['reduced', 'low', 'mid', 'mid_high', 'high']"
    )
    
    # Metadatos
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "Cupón de Descuento"
        verbose_name_plural = "Cupones de Descuento"
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.code} - {self.name} ({self.discount_percentage}%)"
    
    def clean(self):
        """
        Validaciones del modelo según el tipo de cupón.
        """
        # Validar descuento
        if self.discount_percentage <= 0 or self.discount_percentage > 100:
            raise ValidationError({
                "discount_percentage": "El descuento debe estar entre 0.01 y 100."
            })
        
        # Validar límites de uso
        if self.max_uses is not None and self.max_uses < 1:
            raise ValidationError({
                "max_uses": "El número máximo de usos debe ser mayor a 0."
            })
        
        if self.current_uses < 0:
            raise ValidationError({
                "current_uses": "El contador de usos no puede ser negativo."
            })

        if self.conditions_of_use:
            if len(self.conditions_of_use) > 50:
                raise ValidationError({
                    "conditions_of_use": "Las condiciones de uso no pueden exceder 50 caracteres."
                })

        # Validar fechas de validez general
        if self.valid_from and self.valid_until:
            if self.valid_from > self.valid_until:
                raise ValidationError({
                    "valid_until": "La fecha de fin de validez debe ser posterior a la fecha de inicio."
                })
        
        # Validaciones específicas por tipo
        if self.coupon_type == self.COUPON_TYPE_DATE_RESTRICTED:
            # Para DATE_RESTRICTED debe tener al menos uno de los dos grupos de fechas
            has_booking_dates = bool(self.booking_valid_from or self.booking_valid_until)
            has_travel_dates = bool(self.travel_start_date or self.travel_end_date)
            has_seasons = bool(self.applicable_vehicle_seasons)
            
            if not has_booking_dates and not has_travel_dates and not has_seasons:
                raise ValidationError({
                    "coupon_type": "Para cupones con restricción de fechas, debe definir al menos: "
                                  "fechas de creación de reserva O fechas de viaje/temporadas."
                })
            
            # Validar fechas de creación de reserva
            if self.booking_valid_from and self.booking_valid_until:
                if self.booking_valid_from > self.booking_valid_until:
                    raise ValidationError({
                        "booking_valid_until": "La fecha final debe ser posterior a la fecha inicial."
                    })
            elif (self.booking_valid_from and not self.booking_valid_until) or (not self.booking_valid_from and self.booking_valid_until):
                raise ValidationError({
                    "booking_valid_from": "Debe especificar ambas fechas de creación o ninguna."
                })
            
            # Validar fechas de viaje
            if self.travel_start_date and self.travel_end_date:
                if self.travel_start_date > self.travel_end_date:
                    raise ValidationError({
                        "travel_end_date": "La fecha final del viaje debe ser posterior a la fecha inicial."
                    })
            elif (self.travel_start_date and not self.travel_end_date) or (not self.travel_start_date and self.travel_end_date):
                raise ValidationError({
                    "travel_start_date": "Debe especificar ambas fechas de viaje o ninguna."
                })
            
            # Validar temporadas del vehículo
            if self.applicable_vehicle_seasons:
                valid_seasons = [choice[0] for choice in self.VEHICLE_SEASON_CHOICES]
                for season in self.applicable_vehicle_seasons:
                    if season not in valid_seasons:
                        raise ValidationError({
                            "applicable_vehicle_seasons": f"Temporada inválida: {season}. Opciones válidas: {valid_seasons}"
                        })
    
    def save(self, *args, **kwargs):
        # Convertir el código a mayúsculas automáticamente
        self.code = self.code.upper()
        # Ejecutar validación personalizada
        self.full_clean()
        super().save(*args, **kwargs)
    
    def has_uses_available(self):
        """
        Verifica si el cupón tiene usos disponibles.
        """
        if self.max_uses is None:
            return True  # Ilimitado
        return self.current_uses < self.max_uses
    
    def increment_uses(self):
        """
        Incrementa el contador de usos del cupón.
        """
        self.current_uses += 1
        self.save(update_fields=['current_uses'])
    
    def is_valid_for_date(self, check_date=None):
        """
        Verifica si el cupón es válido en una fecha determinada.
        Si no se proporciona fecha, usa la fecha actual.
        """
        if check_date is None:
            check_date = timezone.now().date()
        
        if not self.is_active:
            return False
        
        # Verificar límite de usos
        if not self.has_uses_available():
            return False
        
        if self.valid_from and check_date < self.valid_from:
            return False
        
        if self.valid_until and check_date > self.valid_until:
            return False
        
        return True
    
    def applies_to_reservation(self, reservation_start, reservation_end, delegation=None, vehicle_season=None, booking_date=None):
        """
        Verifica si el cupón aplica a una reserva específica según su tipo.
        
        Args:
            reservation_start: Fecha de inicio del viaje
            reservation_end: Fecha de fin del viaje
            delegation: Delegación del vehículo (opcional)
            vehicle_season: Temporada del vehículo para ese período (opcional, para TRAVEL_DATE)
            booking_date: Fecha en que se crea la reserva (opcional, para BOOKING_DATE)
        
        Returns:
            dict con 'applicable' (bool), 'reason' (str) y 'days_applicable' (int)
        """
        if not self.is_active:
            return {'applicable': False, 'reason': 'Cupón no activo', 'days_applicable': 0}
        
        # Verificar validez del cupón (fechas generales y límite de usos)
        if not self.is_valid_for_date():
            return {'applicable': False, 'reason': 'Cupón no disponible (expirado o sin usos)', 'days_applicable': 0}
        
        # Verificar delegación (aplica a todos los tipos)
        if delegation and self.delegations.exists():
            if not self.delegations.filter(id=delegation.id).exists():
                return {'applicable': False, 'reason': 'Cupón no válido para esta delegación', 'days_applicable': 0}
        
        total_days = (reservation_end - reservation_start).days + 1
        
        # Validación según tipo de cupón
        if self.coupon_type == self.COUPON_TYPE_GENERAL:
            # GENERAL: Sin restricciones adicionales, aplica siempre
            return {'applicable': True, 'days_applicable': total_days}
        
        elif self.coupon_type == self.COUPON_TYPE_DATE_RESTRICTED:
            # DATE_RESTRICTED: Verificar restricciones de fechas (puede tener una o ambas)
            
            days_applicable = total_days
            
            # 1. Verificar fechas de CREACIÓN de reserva (si están definidas)
            if self.booking_valid_from or self.booking_valid_until:
                if booking_date is None:
                    booking_date = timezone.now().date()
                
                if self.booking_valid_from and booking_date < self.booking_valid_from:
                    return {
                        'applicable': False, 
                        'reason': 'La reserva debe crearse después del ' + self.booking_valid_from.strftime('%d/%m/%Y'), 
                        'days_applicable': 0
                    }
                
                if self.booking_valid_until and booking_date > self.booking_valid_until:
                    return {
                        'applicable': False, 
                        'reason': 'La reserva debe crearse antes del ' + self.booking_valid_until.strftime('%d/%m/%Y'), 
                        'days_applicable': 0
                    }
            
            # 2. Verificar fechas del VIAJE (si están definidas)
            if self.travel_start_date or self.travel_end_date:
                overlap_start = max(
                    reservation_start,
                    self.travel_start_date if self.travel_start_date else reservation_start
                )
                overlap_end = min(
                    reservation_end,
                    self.travel_end_date if self.travel_end_date else reservation_end
                )
                
                if overlap_start > overlap_end:
                    return {
                        'applicable': False, 
                        'reason': 'El viaje está fuera del período de aplicación', 
                        'days_applicable': 0
                    }
                
                days_applicable = (overlap_end - overlap_start).days + 1
            
            # 3. Verificar TEMPORADA del vehículo (si están definidas)
            if self.applicable_vehicle_seasons and vehicle_season:
                if vehicle_season not in self.applicable_vehicle_seasons:
                    season_names = dict(self.VEHICLE_SEASON_CHOICES)
                    return {
                        'applicable': False,
                        'reason': f'Cupón no válido para temporada {season_names.get(vehicle_season, vehicle_season)}',
                        'days_applicable': 0
                    }
            
            return {'applicable': True, 'days_applicable': days_applicable}
        
        # Tipo desconocido
        return {'applicable': False, 'reason': 'Tipo de cupón desconocido', 'days_applicable': 0}
    
    def calculate_discount(self, base_price, applicable_days=None, total_days=None):
        """
        Calcula el monto de descuento para un precio base.
        
        Args:
            base_price: Precio base total de la reserva
            applicable_days: Días a los que aplica el descuento (opcional)
            total_days: Total de días de la reserva (opcional)
        
        Returns:
            Decimal con el monto del descuento
        """
        from decimal import Decimal
        
        if applicable_days is not None and total_days is not None and total_days > 0:
            # Descuento proporcional a los días aplicables
            proportion = Decimal(str(applicable_days)) / Decimal(str(total_days))
            effective_price = Decimal(str(base_price)) * proportion
        else:
            # Descuento sobre el precio total
            effective_price = Decimal(str(base_price))
        
        discount_amount = effective_price * (Decimal(str(self.discount_percentage)) / Decimal('100'))
        return discount_amount.quantize(Decimal('0.01'))

# Importar modelos de email queue para que sean accesibles desde apps.reservations.models
from .email_queue import EmailQueue, EmailQueueConfig
