# e-vans-backend/apps/reservations/signals.py
from decimal import Decimal
import html

from django.db.models.signals import post_save, pre_save, post_delete
from django.dispatch import receiver
from django.utils import timezone
from .models import ReservationPayment, Reservation, EmailUser, SeasonPeriod
from apps.products.models import Vehicle, VehicleBlockedDate
from utils.email import get_email_template
from utils.resend_email import send_email_with_resend
from .cache_utils import invalidate_vehicle_cache, invalidate_season_cache, invalidate_reservation_cache


@receiver(post_save, sender=ReservationPayment)
def update_reservation_status_on_payment(sender, instance, **kwargs):
    """
    Actualiza el estado de la reserva o de la fianza cuando un pago cambia.
    - Si el pago es de reserva y se completa -> Reserva.status = 'reserva'
    - Si el pago es de fianza y se preautoriza/completa -> Reserva.deposit_paid = True
    """
    payment = instance
    reservation = payment.reservation

    print(f"[DEBUG] Signal triggered for payment {payment.id}:")
    print(f"  - Payment status: '{payment.status}'")
    print(f"  - Payment method: '{payment.payment_method}'")
    print(f"  - Payment notes: '{payment.notes}'")
    print(f"  - Reservation {reservation.id} status: '{reservation.status}'")
    print(f"  - Reservation code: '{reservation.code}'")

    # --- Determinar si es un pago de fianza ---
    is_deposit_payment = False
    if payment.payment_method in ['redsys_preauth', 'redsys_confirm']:
        is_deposit_payment = True
    if payment.notes and 'fianza' in payment.notes.lower():
        is_deposit_payment = True

    print(f"  - Is deposit payment: {is_deposit_payment}")

    # --- Lógica para el pago de la fianza ---
    
    # Un pago de fianza es exitoso si está 'preauthorized' (bloqueo) o 'completed' (cobro directo)
    if payment.status in ['preauthorized', 'completed'] and is_deposit_payment:
        if not reservation.deposit_paid:
            reservation.deposit_paid = True
            reservation.deposit_paid_date = timezone.now().date()
            reservation.save(update_fields=['deposit_paid', 'deposit_paid_date'])
            print(f"Signal: Fianza de la reserva {reservation.code} marcada como pagada. (Status: {payment.status})")
        # Salimos para no procesar como pago de reserva
        print(f"[DEBUG] Exiting signal because this is a deposit payment")
        return

    # --- Lógica para el pago de la reserva ---

    print(f"[DEBUG] Checking reservation status update conditions:")
    print(f"  - payment.status: '{payment.status}'")
    print(f"  - reservation.status == '{Reservation.PRERESERVA}': {reservation.status == Reservation.PRERESERVA}")

    # Los pagos en estado pending aún no fueron confirmados, por lo que no deben cambiar el estado de la reserva
    is_valid_payment_status = payment.status not in ['failed', 'cancelled', 'pending']
    has_amount = (payment.amount or 0) > 0
    should_update_reservation = (
        reservation.status == Reservation.PRERESERVA
        and not is_deposit_payment
        and is_valid_payment_status
        and has_amount
    )

    print(f"  - is_valid_payment_status: {is_valid_payment_status}")
    print(f"  - has_amount: {has_amount}")
    print(f"  - should_update_reservation: {should_update_reservation}")

    if should_update_reservation:
        print(f"[DEBUG] UPDATING reservation status from '{reservation.status}' to '{Reservation.RESERVA}'")
        reservation.status = Reservation.RESERVA
        reservation.save(update_fields=['status'])
        print(f"Signal: Estado de la reserva {reservation.code} actualizado a '{Reservation.RESERVA}' por el pago {payment.id}.")
    else:
        print(f"[DEBUG] NOT updating reservation status - payment.status='{payment.status}', reservation.status='{reservation.status}', is_deposit_payment={is_deposit_payment}")

    # --- Envío de correo de confirmación de pago ---
    
    # Enviar correo cuando un pago se complete exitosamente (no fianza)
    if payment.status == 'completed' and not is_deposit_payment:
        try:
            # Solo enviar si el usuario tiene un email
            if not reservation.user or not reservation.user.email:
                print(f"ADVERTENCIA: No se envió correo de confirmación de pago para reserva {reservation.id} porque el usuario no tiene email.")
                return

            # Datos para la plantilla de email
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

            def _to_decimal(value):
                if value is None:
                    return Decimal('0.00')
                if isinstance(value, Decimal):
                    return value
                return Decimal(str(value))

            def _format_currency(value):
                return f"{_to_decimal(value).quantize(Decimal('0.01'))}"

            # --- Calcular importes base y descuentos ---
            original_total_price = _to_decimal(getattr(reservation, 'original_total_price', None))
            manual_discount = _to_decimal(getattr(reservation, 'discount_amount_manual', None))
            coupon_discount = _to_decimal(getattr(reservation, 'discount_amount', None))
            base_final_price = _to_decimal(getattr(reservation, 'total_price', None))

            # Asegurar coherencia si faltan datos
            if original_total_price == Decimal('0.00') and base_final_price > Decimal('0.00'):
                original_total_price = base_final_price + manual_discount + coupon_discount
            if base_final_price == Decimal('0.00') and original_total_price > Decimal('0.00'):
                base_final_price = max(Decimal('0.00'), original_total_price - manual_discount - coupon_discount)

            # Calcular total de extras (ReservationExtra)
            reservation_extras = list(reservation.reservation_extras.all()) if hasattr(reservation, 'reservation_extras') else []
            total_extras_amount = sum(_to_decimal(extra.precio) for extra in reservation_extras)

            # Totales finales
            total_with_extras = base_final_price + total_extras_amount
            deposit_amount = _to_decimal(getattr(reservation, 'deposit_amount', None))
            total_reservation_amount = total_with_extras + deposit_amount

            # Calcular cantidad pendiente de pagar (solo alquiler + extras)
            # Calcular cantidad pendiente de pagar
            from django.db.models import Sum

            total_paid = _to_decimal(
                reservation.payments.exclude(notes__icontains='fianza').aggregate(total=Sum('amount'))['total'] or 0
            )
            pending_amount = max(Decimal('0.00'), total_with_extras - total_paid)

            # Construir filas dinámicas de conceptos
            concept_rows = []
            concept_rows.append(
                f"<tr><td class=\"label\">Precio base (sin descuentos):</td><td class=\"value\">{_format_currency(original_total_price)} €</td></tr>"
            )

            if manual_discount > Decimal('0.00'):
                concept_rows.append(
                    f"<tr><td class=\"label discount\">Descuento especial:</td><td class=\"value discount\">-{_format_currency(manual_discount)} €</td></tr>"
                )

            coupon_code = (
                reservation.discount_coupon_code
                or getattr(reservation.discount_coupon, 'code', None)
                or getattr(reservation, 'coupon_code', None)
            )
            if coupon_discount > Decimal('0.00'):
                coupon_label = "Descuento cupón"
                if coupon_code:
                    coupon_label = f"{coupon_label} ({html.escape(str(coupon_code))})"
                concept_rows.append(
                    f"<tr><td class=\"label discount\">{coupon_label}:</td><td class=\"value discount\">-{_format_currency(coupon_discount)} €</td></tr>"
                )

            concept_rows.append(
                f"<tr><td class=\"label\">Total alquiler (con descuentos):</td><td class=\"value\">{_format_currency(base_final_price)} €</td></tr>"
            )

            extras_detail_html = ""
            if total_extras_amount > Decimal('0.00') and reservation_extras:
                extras_detail_items = "".join(
                    f"<div>• {html.escape(extra.nombre)}: {_format_currency(extra.precio)} €</div>"
                    for extra in reservation_extras
                )
                extras_detail_html = f"<tr><td colspan=\"2\" class=\"extras-detail\">{extras_detail_items}</td></tr>"
                concept_rows.append(
                    f"<tr><td class=\"label\">Extras añadidos:</td><td class=\"value\">{_format_currency(total_extras_amount)} €</td></tr>"
                )
                concept_rows.append(extras_detail_html)

            concept_rows.append(
                f"<tr><td class=\"label\">Total alquiler con extras:</td><td class=\"value\">{_format_currency(total_with_extras)} €</td></tr>"
            )

            if deposit_amount > Decimal('0.00'):
                concept_rows.append(
                    f"<tr><td class=\"label\">Fianza:</td><td class=\"value\">{_format_currency(deposit_amount)} €</td></tr>"
                )

            concept_rows.append(
                f"<tr class=\"total-row\"><td class=\"label\">Total reserva:</td><td class=\"value\">{_format_currency(total_reservation_amount)} €</td></tr>"
            )

            concept_rows_html = "".join(concept_rows)

            pending_note_html = ""
            if deposit_amount > Decimal('0.00'):
                pending_note_html = (
                    "<p class=\"pending-note\"><em>La cantidad pendiente no incluye la fianza.</em></p>"
                )

            email_data = {
                "driver_name": driver_name,
                "reservation_code": reservation.code,
                "payment_amount": f"{payment.amount:.2f}",
                "vehicle_model": vehicle.vehicle_model if vehicle else "N/A",
                "vehicle_license_plate": vehicle.license_plate if vehicle else "N/A",
                "delegation_name": delegation.name if delegation else "N/A",
                "start_date": reservation.start_date.strftime('%d-%m-%Y') if reservation.start_date else '',
                "end_date": reservation.end_date.strftime('%d-%m-%Y') if reservation.end_date else '',
                "total_price_with_vat": _format_currency(total_with_extras),
                "deposit_amount": _format_currency(deposit_amount),
                "pending_amount": _format_currency(pending_amount),
                "concept_rows": concept_rows_html,
                "pending_note_html": pending_note_html,
            }
            
            # Obtener plantilla y enviar correo
            user_template = get_email_template("payment_received", email_data)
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
            print(f"INFO: Correo de confirmación de pago enviado a {user.email} para reserva {reservation.id}")

        except Exception as e:
            print(f"[ERROR] Error al enviar correo de confirmación de pago para reserva {reservation.id}: {e}")


@receiver(post_save, sender=Reservation)
def send_reservation_update_email(sender, instance, created, **kwargs):
    """
    Envía un correo de actualización si la reserva es modificada y
    el flag 'send_update_email' está activado usando EmailService.
    """
    # No actuar en la creación de la reserva, solo en actualizaciones
    if created:
        return

    # Comprobar si el flag de envío de email de actualización está activado
    if instance.send_update_email:
        # Solo enviar si el usuario tiene un email
        if not instance.user or not instance.user.email:
            print(f"ADVERTENCIA: No se puede enviar correo de actualización para reserva {instance.id}, el usuario no tiene email.")
            return

        try:
            # Usar el nuevo EmailService unificado
            from .email_service import EmailService
            
            email_queue = EmailService.send_reservation_updated(instance)
            
            # Registrar el envío en EmailUser para mantener compatibilidad
            EmailUser.objects.create(
                reservation=instance,
                subject=f"Actualización de Reserva: {instance.code}",
                body=f"Email encolado con ID {email_queue.id}",
                sent_to=instance.user.email,
                status='encolado',
                error_message=None
            )
            
            # Desactivar el flag para evitar envíos múltiples en futuras actualizaciones
            post_save.disconnect(send_reservation_update_email, sender=Reservation)
            try:
                instance.send_update_email = False
                instance.save(update_fields=['send_update_email'])
            finally:
                post_save.connect(send_reservation_update_email, sender=Reservation)
            
            print(f"INFO: Correo de actualización encolado (ID {email_queue.id}) para reserva {instance.id}")

        except Exception as e:
            print(f"[ERROR] al encolar correo de actualización para reserva {instance.id}: {e}")


@receiver(post_save, sender=Reservation)
def send_reservation_final_status_email(sender, instance, created, **kwargs):
    """
    Envía un correo al usuario cuando la reserva alcanza un estado final
    y tiene activado el envío de correo de finalización usando EmailService.
    """
    print(f"[LOG] Signal 'send_reservation_final_status_email' triggered for reservation {instance.code}")
    # Si la reserva es nueva, no hacemos nada en esta señal
    if created:
        print(f"[LOG] Reservation {instance.code} is new. Skipping signal.")
        return

    # Comprobamos si el flag de envío está activado
    should_send = (instance.status == Reservation.ANULADA and instance.send_cancel_email) or \
                  (instance.status == Reservation.DEVOLUCION_FIANZA and instance.send_finish_email)
    
    if not should_send:
        print(f"[LOG] No email flag is active for the current status of reservation {instance.code}. Skipping.")
        return

    # Estados que consideramos "finales" para este correo
    final_statuses = [Reservation.ANULADA, Reservation.DEVOLUCION_FIANZA]

    # Obtenemos el estado y flags anteriores que guardamos en pre_save
    previous_status = getattr(instance, '_previous_status', None)
    previous_send_cancel_email = getattr(instance, '_previous_send_cancel_email', False)
    previous_send_finish_email = getattr(instance, '_previous_send_finish_email', False)

    print(f"[LOG] Reservation {instance.code}: Previous status='{previous_status}', Current status='{instance.status}'.")

    status_changed = instance.status != previous_status
    flag_activated = False
    if instance.status == Reservation.ANULADA:
        flag_activated = instance.send_cancel_email and not previous_send_cancel_email
    elif instance.status == Reservation.DEVOLUCION_FIANZA:
        flag_activated = instance.send_finish_email and not previous_send_finish_email

    # Verificamos si el estado actual es final y si ha cambiado o si el flag fue activado
    if should_send and instance.status in final_statuses and (status_changed or flag_activated):
        print(f"[LOG] Conditions met to send final status email for reservation {instance.code}.")
        # Solo enviar si el usuario tiene un email
        if not instance.user or not instance.user.email:
            print(f"ADVERTENCIA: No se envió correo de estado final para reserva {instance.id} porque el usuario no tiene email.")
            return

        try:
            # Usar el nuevo EmailService unificado
            from .email_service import EmailService
            
            # Determinar qué método usar según el estado
            if instance.status == Reservation.ANULADA:
                email_queue = EmailService.send_reservation_cancelled(instance)
                email_type = "cancelación"
            elif instance.status == Reservation.DEVOLUCION_FIANZA:
                email_queue = EmailService.send_deposit_returned(instance)
                email_type = "devolución de fianza"
            else:
                return

            print(f"[LOG] Email de {email_type} encolado con ID {email_queue.id} para reserva {instance.code}")

            # Registrar el envío en EmailUser para mantener compatibilidad
            EmailUser.objects.create(
                reservation=instance,
                subject=email_queue.subject,
                body=f"Email encolado con ID {email_queue.id}",
                sent_to=instance.user.email,
                status='encolado',
                error_message=None
            )
            
            # Desactivar el flag para no volver a enviar, evitando recursividad de la señal
            print(f"[LOG] Disabling relevant email flag for reservation {instance.code}.")
            
            post_save.disconnect(send_reservation_final_status_email, sender=Reservation)
            try:
                if instance.status == Reservation.ANULADA:
                    instance.send_cancel_email = False
                    instance.save(update_fields=['send_cancel_email'])
                elif instance.status == Reservation.DEVOLUCION_FIANZA:
                    instance.send_finish_email = False
                    instance.save(update_fields=['send_finish_email'])
            finally:
                post_save.connect(send_reservation_final_status_email, sender=Reservation)

            print(f"INFO: Correo de estado final '{instance.status}' encolado (ID {email_queue.id}) para reserva {instance.id}")

        except Exception as e:
            print(f"[ERROR] al encolar correo de estado final para reserva {instance.id}: {e}")
    else:
        print(f"[LOG] Conditions NOT met for reservation {instance.code}. (Status changed: {instance.status != previous_status}, Is final status: {instance.status in final_statuses})")


@receiver(pre_save, sender=Reservation)
def cache_previous_status_on_pre_save(sender, instance, **kwargs):
    """
    En pre_save, guarda el estado actual de la reserva antes de que se modifique.
    """
    if instance.pk:
        try:
            previous_instance = Reservation.objects.get(pk=instance.pk)
            instance._previous_status = previous_instance.status
            instance._previous_send_cancel_email = previous_instance.send_cancel_email
            instance._previous_send_finish_email = previous_instance.send_finish_email
        except Reservation.DoesNotExist:
            instance._previous_status = None
            instance._previous_send_cancel_email = False
            instance._previous_send_finish_email = False
    else:
        # El objeto es nuevo, no tiene estado previo.
        instance._previous_status = None
        instance._previous_send_cancel_email = False
        instance._previous_send_finish_email = False


@receiver(post_save, sender=Reservation)
def send_notification_email_on_reservation_change(sender, instance, created, **kwargs):
    """
    [DESACTIVADO] Envía un correo de notificación al email configurado cuando se modifica una reserva.
    Ahora los correos de modificación se envían manualmente mediante el endpoint:
    POST /api/reservations/{id}/send-modification-email/
    """
    # No actuar en la creación de la reserva, solo en actualizaciones
    if created:
        return
    
    # El envío automático ha sido desactivado a petición.
    pass


# ===== SIGNALS PARA INVALIDACIÓN DE CACHE =====

@receiver([post_save, post_delete], sender=Reservation)
def invalidate_cache_on_reservation_change(sender, instance, **kwargs):
    """
    Invalida el cache cuando se crean, modifican o eliminan reservas.
    """
    try:
        vehicle_id = instance.vehicle_id if instance.vehicle else None
        delegation_id = instance.vehicle.delegation_id if instance.vehicle and instance.vehicle.delegation else None
        
        invalidate_reservation_cache(vehicle_id=vehicle_id, delegation_id=delegation_id)
        
    except Exception as e:
        print(f"[ERROR] Error al invalidar cache por cambio en reserva: {e}")


@receiver([post_save, post_delete], sender=Vehicle)
def invalidate_cache_on_vehicle_change(sender, instance, **kwargs):
    """
    Invalida el cache cuando se modifican vehículos.
    """
    try:
        invalidate_vehicle_cache(
            vehicle_id=instance.id,
            delegation_id=instance.delegation_id
        )
        
    except Exception as e:
        print(f"[ERROR] Error al invalidar cache por cambio en vehículo: {e}")


@receiver([post_save, post_delete], sender=VehicleBlockedDate)
def invalidate_cache_on_blocked_date_change(sender, instance, **kwargs):
    """
    Invalida el cache cuando se modifican fechas bloqueadas de vehículos.
    """
    try:
        vehicle_id = instance.vehicle_id if instance.vehicle else None
        delegation_id = instance.vehicle.delegation_id if instance.vehicle and instance.vehicle.delegation else None
        
        invalidate_vehicle_cache(vehicle_id=vehicle_id, delegation_id=delegation_id)
        
    except Exception as e:
        print(f"[ERROR] Error al invalidar cache por cambio en fecha bloqueada: {e}")


@receiver([post_save, post_delete], sender=SeasonPeriod)
def invalidate_cache_on_season_change(sender, instance, **kwargs):
    """
    Invalida el cache cuando se modifican períodos de temporada.
    """
    try:
        delegation_id = instance.delegation_id if instance.delegation else None
        invalidate_season_cache(delegation_id=delegation_id)
        
    except Exception as e:
        print(f"[ERROR] Error al invalidar cache por cambio en temporada: {e}")