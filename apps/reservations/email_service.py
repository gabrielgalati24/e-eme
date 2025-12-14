"""
Servicio centralizado para gestión de correos electrónicos.
Unifica todos los tipos de email y maneja la cola de envío.
"""
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
from django.db.models import Sum
from .email_queue import EmailQueue, EmailQueueConfig
from utils.email import get_email_template


class EmailService:
    """
    Servicio centralizado para manejar todos los emails del sistema.
    """
    
    # Definición de tipos de email disponibles
    EMAIL_TYPES = {
        'customer_registration': 'Email de bienvenida a nuevo cliente',
        'confirm': 'Email de confirmación de reserva',
        'reservation_modified': 'Email de reserva modificada',
        'reservation_cancelled': 'Email de reserva cancelada',
        'reservation_deposit_returned': 'Email de devolución de fianza',
        'payment_reminder': 'Recordatorio de pago pendiente',
        'delegation_notification': 'Notificación a delegación',
        'reservation_completed': 'Email de finalización de reserva',
        # Agrega más tipos aquí fácilmente
    }
    
    @classmethod
    def enqueue_email(cls, template_name, to_email, template_data, 
                      user_id=None, reservation_id=None, delegation_id=None,
                      priority=5, scheduled_at=None, max_retries=3):
        """
        Encola un email para ser enviado.
        
        Args:
            template_name: Nombre del template a usar
            to_email: Email del destinatario
            template_data: Diccionario con datos para el template
            user_id: ID del usuario (opcional)
            reservation_id: ID de la reserva (opcional)
            delegation_id: ID de la delegación (opcional)
            priority: Prioridad del email (1=alta, 10=baja)
            scheduled_at: Cuándo enviar (None=ahora)
            max_retries: Máximo número de reintentos
        
        Returns:
            EmailQueue: Instancia del email encolado
        """
        print(f"[EMAIL_SERVICE] Encolando email tipo '{template_name}' para {to_email}")
        
        # Generar el contenido del email usando el template
        try:
            email_content = get_email_template(template_name, template_data)
            subject = email_content.get('subject', 'Email de E-vans')
            html_content = email_content.get('html', '')
        except Exception as e:
            print(f"[EMAIL_SERVICE] ERROR generando template: {e}")
            subject = f"Error al generar email {template_name}"
            html_content = f"<p>Error al generar contenido: {e}</p>"
        
        # Crear registro en la cola
        email_queue = EmailQueue.objects.create(
            to_email=to_email,
            subject=subject,
            html_content=html_content,
            template_name=template_name,
            user_id=user_id,
            reservation_id=reservation_id,
            delegation_id=delegation_id,
            priority=priority,
            scheduled_at=scheduled_at or timezone.now(),
            max_retries=max_retries,
            status=EmailQueue.STATUS_PENDING
        )
        
        # Guardar template_data como JSON
        email_queue.set_template_data_dict(template_data)
        email_queue.save(update_fields=['template_data'])
        
        print(f"[EMAIL_SERVICE] Email encolado con ID {email_queue.id}")
        return email_queue
    
    @classmethod
    def send_customer_registration_email(cls, user, password_hint=None):
        """
        Envía email de bienvenida a nuevo cliente.
        
        Args:
            user: Instancia de CustomUser
            password_hint: Hint de contraseña (opcional)
        """
        template_data = {
            'customer_name': f"{user.first_name} {user.last_name}".strip() or user.email,
            'customer_email': user.email,
            'password_hint': password_hint or "La que configuraste al registrarte",
            'account_url': 'https://www.e-vans.es/mi-cuenta',
        }
        
        return cls.enqueue_email(
            template_name='customer_registration',
            to_email=user.email,
            template_data=template_data,
            user_id=user.id,
            priority=3  # Alta prioridad para emails de registro
        )
    
    @classmethod
    def send_reservation_confirmation(cls, reservation):
        """
        Envía email de confirmación de reserva.
        
        Args:
            reservation: Instancia de Reservation
        """
        from .models import ReservationExtra
        
        # Preparar datos para el template
        template_data = cls._prepare_reservation_data(reservation)
        
        return cls.enqueue_email(
            template_name='confirm',
            to_email=reservation.user.email if reservation.user else template_data.get('driver_email', ''),
            template_data=template_data,
            user_id=reservation.user.id if reservation.user else None,
            reservation_id=reservation.id,
            delegation_id=reservation.vehicle.delegation.id if reservation.vehicle and reservation.vehicle.delegation else None,
            priority=2  # Muy alta prioridad
        )
    
    @classmethod
    def send_reservation_modified(cls, reservation):
        """
        Envía email de reserva modificada.
        
        Args:
            reservation: Instancia de Reservation
        """
        template_data = cls._prepare_reservation_data(reservation)
        
        return cls.enqueue_email(
            template_name='reservation_modified',
            to_email=reservation.user.email if reservation.user else template_data.get('driver_email', ''),
            template_data=template_data,
            user_id=reservation.user.id if reservation.user else None,
            reservation_id=reservation.id,
            priority=4
        )
    
    @classmethod
    def send_reservation_updated(cls, reservation):
        """
        Envía email de actualización de reserva (general).
        
        Args:
            reservation: Instancia de Reservation
        """
        template_data = {
            'driver_name': reservation.driver_name or (f"{reservation.user.first_name} {reservation.user.last_name}".strip() if reservation.user else "") or (reservation.user.email if reservation.user else ""),
            'reservation_code': reservation.code,
            'vehicle_model': reservation.vehicle.vehicle_model if reservation.vehicle else "N/A",
            'start_date': reservation.start_date.strftime('%d-%m-%Y') if reservation.start_date else '',
            'end_date': reservation.end_date.strftime('%d-%m-%Y') if reservation.end_date else '',
        }
        
        return cls.enqueue_email(
            template_name='reservation_updated',
            to_email=reservation.user.email if reservation.user else '',
            template_data=template_data,
            user_id=reservation.user.id if reservation.user else None,
            reservation_id=reservation.id,
            priority=4
        )
    
    @classmethod
    def send_reservation_cancelled(cls, reservation):
        """
        Envía email de reserva cancelada.
        
        Args:
            reservation: Instancia de Reservation
        """
        template_data = cls._prepare_reservation_data(reservation)
        
        return cls.enqueue_email(
            template_name='reservation_cancelled',
            to_email=reservation.user.email if reservation.user else template_data.get('driver_email', ''),
            template_data=template_data,
            user_id=reservation.user.id if reservation.user else None,
            reservation_id=reservation.id,
            priority=3
        )
    
    @classmethod
    def send_deposit_returned(cls, reservation):
        """
        Envía email de devolución de fianza.
        
        Args:
            reservation: Instancia de Reservation
        """
        template_data = cls._prepare_reservation_data(reservation)
        
        # Agregar URL de reseñas si está disponible
        if reservation.vehicle and reservation.vehicle.delegation:
            template_data['google_review_url'] = reservation.vehicle.delegation.url_resenas_google or "#"
        
        return cls.enqueue_email(
            template_name='reservation_deposit_returned',
            to_email=reservation.user.email if reservation.user else template_data.get('driver_email', ''),
            template_data=template_data,
            user_id=reservation.user.id if reservation.user else None,
            reservation_id=reservation.id,
            priority=4
        )
    
    @classmethod
    def send_payment_reminder(cls, reservation):
        """
        Envía recordatorio de pago pendiente.
        
        Args:
            reservation: Instancia de Reservation
        """
        template_data = cls._prepare_reservation_data(reservation)
        
        # Agregar monto pendiente
        from apps.reservations.models import ReservationPayment
        total_paid = sum(
            payment.amount for payment in ReservationPayment.objects.filter(
                reservation=reservation,
                status='completed'
            )
        )
        pending = reservation.total_price - total_paid
        template_data['pending_amount'] = f"{pending:.2f}"
        
        return cls.enqueue_email(
            template_name='payment_reminder',
            to_email=reservation.user.email if reservation.user else template_data.get('driver_email', ''),
            template_data=template_data,
            user_id=reservation.user.id if reservation.user else None,
            reservation_id=reservation.id,
            priority=6
        )
    
    @classmethod
    def send_delegation_notification(cls, reservation, delegation_email, subject=None, html_content=None):
        """
        Envía notificación de reserva a la delegación.
        Puede usar un template predefinido o HTML personalizado.
        
        Args:
            reservation: Instancia de Reservation
            delegation_email: Email de la delegación
            subject: Asunto personalizado (opcional)
            html_content: HTML personalizado (opcional, si no se usa template)
        """
        from django.utils import timezone
        
        # Si no hay HTML personalizado, usar template
        if not html_content:
            template_data = cls._prepare_reservation_data(reservation)
            
            return cls.enqueue_email(
                template_name='delegation_notification',
                to_email=delegation_email,
                template_data=template_data,
                reservation_id=reservation.id,
                delegation_id=reservation.vehicle.delegation.id if reservation.vehicle and reservation.vehicle.delegation else None,
                priority=5
            )
        
        # Si hay HTML personalizado, encolarlo directamente
        from .email_queue import EmailQueue
        
        email_queue = EmailQueue.objects.create(
            to_email=delegation_email,
            subject=subject or f"Notificación de Reserva: {reservation.code}",
            html_content=html_content,
            template_name='delegation_notification_custom',
            user_id=None,
            reservation_id=reservation.id,
            delegation_id=reservation.vehicle.delegation.id if reservation.vehicle and reservation.vehicle.delegation else None,
            priority=5,
            scheduled_at=timezone.now(),
            max_retries=3,
            status=EmailQueue.STATUS_PENDING
        )
        
        print(f"[EMAIL_SERVICE] Notificación a delegación encolada con ID {email_queue.id}")
        return email_queue

    @classmethod
    def send_custom_email(
        cls,
        *,
        to_email,
        subject,
        html_content,
        user_id=None,
        reservation_id=None,
        delegation_id=None,
        priority=5,
        scheduled_at=None,
        max_retries=3,
    ):
        """Encola un email con contenido personalizado (sin template)."""
        from django.utils import timezone

        scheduled_time = scheduled_at or timezone.now()

        email_queue = EmailQueue.objects.create(
            to_email=to_email,
            subject=subject,
            html_content=html_content,
            template_name='custom',
            user_id=user_id,
            reservation_id=reservation_id,
            delegation_id=delegation_id,
            priority=priority,
            scheduled_at=scheduled_time,
            max_retries=max_retries,
            status=EmailQueue.STATUS_PENDING,
        )

        print(
            "[EMAIL_SERVICE] Email personalizado encolado: id=%s to=%s subject=%s",
            email_queue.id,
            to_email,
            subject,
        )
        return email_queue
    
    @classmethod
    def _prepare_reservation_data(cls, reservation):
        """
        Prepara datos comunes de reserva para los templates.
        
        Args:
            reservation: Instancia de Reservation
        
        Returns:
            dict: Datos formateados para el template
        """
        from apps.reservations.models import ReservationPayment
        
        # Datos básicos
        data = {
            'reservation_code': reservation.code or f"RES-{reservation.id}",
            'reservation_date': reservation.created_at.strftime('%d-%m-%Y') if reservation.created_at else '',
            'start_date': reservation.start_date.strftime('%d/%m/%Y') if reservation.start_date else '',
            'end_date': reservation.end_date.strftime('%d/%m/%Y') if reservation.end_date else '',
            'driver_name': reservation.driver_name or (f"{reservation.user.first_name} {reservation.user.last_name}".strip() if reservation.user else ""),
            'driver_email': reservation.user.email if reservation.user else "",
        }
        
        # Datos del vehículo
        if reservation.vehicle:
            data.update({
                'vehicle_model': reservation.vehicle.vehicle_model or '',
                'vehicle_license_plate': reservation.vehicle.license_plate or '',
                'vehicle_model_plate': f"{reservation.vehicle.vehicle_model} ({reservation.vehicle.license_plate})",
            })
            
            if reservation.vehicle.delegation:
                data.update({
                    'delegation_name': reservation.vehicle.delegation.name,
                    'delegation_address': reservation.vehicle.delegation.direccion or '',
                    'delegation_phone': reservation.vehicle.delegation.telefono or '',
                })
        
        # ============ CÁLCULOS DE PRECIOS - SIGUIENDO LÓGICA DEL FRONTEND ============
        
        # 1. Obtener descuentos
        coupon_discount = reservation.discount_amount or Decimal('0.00')
        manual_discount = reservation.discount_amount_manual or Decimal('0.00')
        total_discounts = coupon_discount + manual_discount
        
        # 2. Calcular "Precio base (sin descuentos)" - basePriceBeforeDiscounts
        # Si existe original_total_price, usarlo; si no, calcular desde total_price + descuentos
        if reservation.original_total_price and reservation.original_total_price > Decimal('0.00'):
            base_price_before_discounts = reservation.original_total_price
        else:
            # Recuperar el precio bruto sumando los descuentos al total_price
            total_price = reservation.total_price or Decimal('0.00')
            base_price_before_discounts = total_price + total_discounts
        
        # 3. Calcular "IMPORTE ALQUILER (Base)" - netBasePrice (después de descuentos)
        # FIX: No confiar en reservation.total_price ya que a veces no tiene los descuentos aplicados.
        # Calcular explícitamente restando descuentos al precio base.
        net_base_price = base_price_before_discounts - total_discounts
        if net_base_price < Decimal('0.00'):
            net_base_price = Decimal('0.00')
        deposit_amount = reservation.deposit_amount or Decimal('0.00')
        
        # ============ FORMATEAR PRECIOS PARA EL TEMPLATE ============
        
        data.update({
            # Precios principales
            'original_total_price': f"{base_price_before_discounts:.2f}",  # Precio base SIN descuentos
            'subtotal': f"{net_base_price:.2f}",  # IMPORTE ALQUILER (Base) - después de descuentos
            'extras_amount': f"{total_extras:.2f}",  # EXTRAS
            'total_price': f"{total_reservation_amount:.2f}",  # TOTAL RESERVA (Base + Extras)
            'total_price_with_vat': f"{total_reservation_amount:.2f}",  # Mismo que total_price (legacy)
            'deposit_amount': f"{deposit_amount:.2f}",  # FIANZA
            
            # Descuentos
            'manual_discount': f"{manual_discount:.2f}",
            'coupon_discount': f"{coupon_discount:.2f}",
            'coupon_code': reservation.discount_coupon_code or '',
            
            # Método de pago de fianza
            'deposit_payment_method': reservation.get_deposit_payment_method_display() if reservation.deposit_payment_method else '',
        })
        
        # ============ CALCULAR PAGOS ============
        
        # Estados completados
        completed_statuses = ['completed', 'preauthorized']
        
        # Total pagado (todos los pagos válidos)
        payment_queryset = ReservationPayment.objects.filter(
            reservation=reservation,
            status__in=completed_statuses
        )
        total_paid = payment_queryset.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        data['total_paid'] = f"{total_paid:.2f}"
        
        # Pendiente de pagar
        pending = total_reservation_amount - total_paid
        if pending < Decimal('0.00'):
            pending = Decimal('0.00')
        data['pending_amount'] = f"{pending:.2f}"

        # Pagos varios (de delegación o central)
        pagos_varios_total = ReservationPayment.objects.filter(
            reservation=reservation,
            source__in=['pagos_varios_delegacion', 'pagos_varios_central'],
            status__in=completed_statuses
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        data['pagos_varios_amount'] = f"{pagos_varios_total:.2f}"

        # Estado de fianza
        data['deposit_paid'] = reservation.deposit_paid
        
        # ============ LOGS PARA DEBUG ============
        
        print("\n" + "="*50)
        print("CONCEPTOS EN EMAIL")
        print(f"Precio base (sin descuentos):\t{data.get('original_total_price', '0.00')} €")
        print(f"Descuento Manual:\t\t\t{data.get('manual_discount', '0.00')} €")
        print(f"Descuento Cupón:\t\t\t{data.get('coupon_discount', '0.00')} €")
        print(f"IMPORTE ALQUILER (Base):\t{data.get('subtotal', '0.00')} €")
        print(f"EXTRAS:\t\t\t\t\t\t{data.get('extras_amount', '0.00')} €")
        print(f"TOTAL RESERVA (Base + Extras)\t{data.get('total_price', '0.00')} €")
        print(f"FIANZA:\t\t\t\t\t\t{data.get('deposit_amount', '0.00')} €")
        print(f"Total Pagado:\t\t\t\t{data.get('total_paid', '0.00')} €")
        print(f"Pendiente de Pagar:\t\t\t{data.get('pending_amount', '0.00')} €")
        print("="*50 + "\n")

        return data

    
    @classmethod
    def get_pending_emails(cls, limit=None):
        """
        Obtiene emails pendientes de envío.
        
        Args:
            limit: Número máximo de emails a obtener
        
        Returns:
            QuerySet de EmailQueue
        """
        queryset = EmailQueue.objects.filter(
            status=EmailQueue.STATUS_PENDING,
            scheduled_at__lte=timezone.now()
        ).order_by('priority', 'scheduled_at')
        
        if limit:
            queryset = queryset[:limit]
        
        return queryset
    
    @classmethod
    def cancel_pending_emails_for_reservation(cls, reservation_id):
        """
        Cancela todos los emails pendientes para una reserva.
        
        Args:
            reservation_id: ID de la reserva
        
        Returns:
            int: Número de emails cancelados
        """
        cancelled = EmailQueue.objects.filter(
            reservation_id=reservation_id,
            status=EmailQueue.STATUS_PENDING
        ).update(status=EmailQueue.STATUS_CANCELLED)
        
        print(f"[EMAIL_SERVICE] Cancelados {cancelled} emails para reserva {reservation_id}")
        return cancelled
    
    @classmethod
    def get_stats(cls):
        """
        Obtiene estadísticas de la cola de emails.
        
        Returns:
            dict: Estadísticas
        """
        from django.db.models import Count
        
        stats = EmailQueue.objects.values('status').annotate(count=Count('id'))
        
        result = {status: 0 for status, _ in EmailQueue.STATUS_CHOICES}
        for stat in stats:
            result[stat['status']] = stat['count']
        
        result['total'] = EmailQueue.objects.count()
        result['queue_enabled'] = EmailQueueConfig.is_queue_enabled()
        result['delay_seconds'] = EmailQueueConfig.get_delay_seconds()
        result['batch_size'] = EmailQueueConfig.get_batch_size()
        
        return result
