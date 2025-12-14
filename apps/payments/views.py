from django.shortcuts import render
import logging
import re
import base64
import json
import hmac
import hashlib
from Crypto.Cipher import DES3
from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.csrf import csrf_exempt
from django.utils import timezone
from redsys.client import RedirectClient
from .redsys_utils import SECRET_KEY, PREAUTH_PAYMENT, CONFIRM_PREAUTH, CANCEL_PREAUTH
from .models import RedsysNotification
from apps.reservations.models import ReservationPayment  # CORREGIDO: usar el modelo correcto
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny

logger = logging.getLogger(__name__)  # Configura un logger

@csrf_exempt
@api_view(['POST'])
@permission_classes([AllowAny])
def redsys_notification_view(request):
    """
    Vista para recibir notificaciones de Redsys (webhook).
    """
    notification = RedsysNotification.objects.create(
        raw_data=request.POST.urlencode(),
        ip_address=request.META.get('REMOTE_ADDR')
    )

    print("--- [RED-NOTIFY-START] ---")
    print(f"INFO: Recibida notificación de Redsys (webhook). ID de Notificación: {notification.id}")

    try:
        parameters = request.POST
        print(f"DEBUG: Raw POST data received: {parameters}")
        
        b64_params = parameters.get('Ds_MerchantParameters')
        signature_from_redsys = parameters.get('Ds_Signature')

        if not b64_params or not signature_from_redsys:
            print("ERROR: Faltan 'Ds_MerchantParameters' o 'Ds_Signature' en la respuesta de Redsys.")
            return HttpResponseBadRequest("Parámetros incompletos.")

        # --- Verificación de la firma ---
        
        # 1. Decodificar los parámetros para obtener el número de pedido.
        # Los parámetros vienen en Base64URL, por lo que usamos urlsafe_b64decode.
        # Es necesario añadir padding manualmente si falta.
        padding_needed = len(b64_params) % 4
        if padding_needed:
            padded_b64_params = b64_params + '=' * (4 - padding_needed)
        else:
            padded_b64_params = b64_params
        
        decoded_params = base64.urlsafe_b64decode(padded_b64_params)
        data = json.loads(decoded_params.decode('utf-8'))
        order_code = data.get('Ds_Order')
        
        if not order_code:
            print("ERROR: 'Ds_Order' no encontrado en los parámetros decodificados.")
            return HttpResponseBadRequest("Ds_Order no encontrado.")

        # 2. Derivar la clave para el HMAC (3DES con Zero-Padding)
        # La clave secreta comercial se decodifica de Base64.
        key_3des = base64.b64decode(SECRET_KEY)
        iv = b'\0' * 8
        des3 = DES3.new(key_3des, DES3.MODE_CBC, iv)
        
        # Redsys requiere 'Zero Padding' para el número de pedido.
        order_bytes = order_code.encode('utf-8')
        zero_pad_len = (8 - (len(order_bytes) % 8)) % 8
        padded_order = order_bytes + (b'\0' * zero_pad_len)
        
        hmac_key = des3.encrypt(padded_order)
        
        # 3. Calcular el HMAC-SHA256 de los parámetros originales (Ds_MerchantParameters)
        hasher = hmac.new(hmac_key, b64_params.encode('utf-8'), hashlib.sha256)
        
        # 4. Codificar el resultado en Base64 estándar.
        expected_signature = base64.b64encode(hasher.digest()).decode('utf-8')
        
        # 5. Convertir la firma de Redsys de Base64URL a Base64 estándar para comparar.
        if not signature_from_redsys:
            return HttpResponseBadRequest("Firma no proporcionada.")
        signature_from_redsys_std = signature_from_redsys.replace('-', '+').replace('_', '/')
        
        # 6. Comparar las firmas de forma segura.
        if not hmac.compare_digest(signature_from_redsys_std, expected_signature):
            notification.notes = "Firma inválida."
            notification.save()
            print("ERROR: Firma de Redsys inválida.")
            print(f"  - Firma recibida (original): {signature_from_redsys}")
            print(f"  - Firma recibida (convertida): {signature_from_redsys_std}")
            print(f"  - Firma esperada: {expected_signature}")
            return HttpResponseBadRequest("Firma inválida.")
        
        notification.is_verified = True
        notification.order_code = order_code
        notification.save()
        print("INFO: Firma de Redsys validada correctamente.")
        
        # --- Lógica de procesamiento ---
        response_code = int(data.get('Ds_Response', '-1'))
        amount_cents = int(data.get('Ds_Amount', 0))
        amount_eur = float(amount_cents) / 100
        auth_code = data.get('Ds_AuthorisationCode')
        
        print(f"INFO: Procesando Pedido de Pasarela: {order_code}, Código Respuesta: {response_code}, Importe: {amount_eur} EUR")

        # Buscar el pago pendiente usando el gateway_order_id.
        # NOTA: Buscamos en estados 'pending' O 'draft' para evitar race conditions
        print(f"DEBUG: Buscando pago con gateway_order_id='{order_code}' y status in ['pending', 'draft']")
        
        # Agregar delay más largo para dar tiempo a que la transacción se commitee
        import time
        time.sleep(0.5)  # 500ms delay (aumentado de 100ms)
        
        # DEBUG: Verificar TODOS los pagos antes de buscar el específico
        all_payments_count = ReservationPayment.objects.all().count()
        print(f"DEBUG: Total de pagos en la base de datos: {all_payments_count}")
        
        # DEBUG: Buscar pagos recientes (últimos 5 minutos)
        from django.utils import timezone
        from datetime import timedelta
        recent_time = timezone.now() - timedelta(minutes=5)
        recent_payments = ReservationPayment.objects.filter(created_at__gte=recent_time).values_list('id', 'gateway_order_id', 'status', 'created_at')
        print(f"DEBUG: Pagos creados en los últimos 5 minutos:")
        for p in recent_payments:
            print(f"  - ID: {p[0]}, Gateway: {p[1]}, Status: {p[2]}, Created: {p[3]}")
        
        try:
            payment = ReservationPayment.objects.filter(
                gateway_order_id=order_code,
                status__in=['pending', 'draft']
            ).first()
            
            if not payment:
                raise ReservationPayment.DoesNotExist
                
            reservation = payment.reservation
            print(f"INFO: Pago encontrado para la reserva: {reservation.code} (ID: {reservation.id}), Status actual: '{payment.status}'")
        except ReservationPayment.DoesNotExist:
            print(f"ERROR: No se encontró ningún pago pendiente con el ID de pasarela '{order_code}'.")
            
            # DEBUG: Buscar TODOS los pagos con este gateway_order_id (sin filtro de status)
            all_payments = ReservationPayment.objects.filter(gateway_order_id=order_code)
            print(f"DEBUG: Pagos encontrados con gateway_order_id='{order_code}': {all_payments.count()}")
            
            for p in all_payments:
                print(f"DEBUG: - Pago ID: {p.id}, Status: '{p.status}', Method: '{p.payment_method}', Amount: {p.amount}, Created: {p.created_at}")
            
            # También buscar pagos similares (por si hay problema de formato)
            similar_payments = ReservationPayment.objects.filter(
                gateway_order_id__icontains=order_code[:8]
            ).order_by('-created_at')[:5]
            print(f"DEBUG: Pagos con gateway_order_id similar (primeros 8 dígitos): {similar_payments.count()}")
            for p in similar_payments:
                print(f"DEBUG: - Pago ID: {p.id}, Gateway: '{p.gateway_order_id}', Status: '{p.status}'")
            
            # También podría ser una transacción ya procesada, lo cual es un caso aceptable.
            # Verificamos si existe algún pago (no necesariamente pendiente) con este ID
            if ReservationPayment.objects.filter(gateway_order_id=order_code).exists():
                print("INFO: Ya existe un pago procesado con este ID de pasarela. Ignorando notificación para evitar duplicados.")
                return HttpResponse("OK. Already processed.")
            return HttpResponse("OK. Payment not found or already processed.")

        # Verificar si la operación ya fue procesada (doble chequeo usando transaction_id)
        if auth_code and ReservationPayment.objects.filter(transaction_id=auth_code).exists():
            print(f"WARN: La transacción con AuthCode {auth_code} para la reserva {reservation.id} ya ha sido procesada. Ignorando.")
            return HttpResponse("OK. Already processed.")
            
        # Determinar tipo de transacción
        transaction_type = data.get('Ds_TransactionType')
        print(f"INFO: Tipo de transacción: {transaction_type}")

        # Procesar según el resultado
        if 0 <= response_code <= 99:
            print(f"INFO: Operación AUTORIZADA (Código: {response_code})")
            
            # VALIDACIÓN ADICIONAL: Solo procesar si hay código de autorización
            # Esto evita que se validen pagos prematuramente cuando solo se abre la web de Redsys
            if not auth_code or auth_code.strip() == "":
                print(f"WARN: Operación autorizada pero sin código de autorización. Posible apertura prematura de la web de Redsys. Ignorando.")
                return HttpResponse("OK. No authorization code provided.")
            
            # VALIDACIÓN ADICIONAL: Verificar que el código de respuesta sea exactamente 0000 (éxito)
            # Los códigos 1-99 pueden indicar autorizaciones parciales o con advertencias
            if response_code != 0:
                print(f"WARN: Código de respuesta {response_code} no es 0000 (éxito completo). Marcando como pendiente para revisión manual.")
                payment.notes = f"Pago con advertencia. Código: {response_code}, Auth: {auth_code}. Requiere revisión manual."
                payment.save()
                return HttpResponse("OK. Payment requires manual review.")
            
            # Actualizar el pago existente solo si es código 0000 y hay auth_code
            payment.status = "completed"
            payment.gateway_response = json.dumps(data)
            payment.transaction_id = auth_code  # Guardar el código de autorización
            payment.notes = f"Pago completado vía Redsys. Auth: {auth_code}."
            
            if transaction_type == PREAUTH_PAYMENT:
                payment.status = "preauthorized"
                payment.notes = f"Pre-autorización de fianza. Auth: {auth_code}."
                
                # Marcar la fianza como pagada en la reserva
                print(f"INFO: Marcando fianza como pagada para reserva {reservation.id}")
                reservation.deposit_paid = True
                reservation.deposit_paid_date = timezone.now().date()
                reservation.save(update_fields=['deposit_paid', 'deposit_paid_date'])
                print(f"INFO: Fianza marcada como pagada. deposit_paid=True, deposit_paid_date={reservation.deposit_paid_date}")

            payment.save()
            print(f"INFO: Registro de pago '{payment.status}' actualizado para la reserva {reservation.id}.")
            
            # Limpiar el flag de payment_pending cuando el pago sea exitoso
            # La actualización del estado de la reserva se maneja en el signal update_reservation_status_on_payment
            # que se dispara automáticamente cuando el pago se marca como 'completed'
            if reservation.payment_pending:
                reservation.payment_pending = False
                reservation.save(update_fields=['payment_pending'])
                print(f"INFO: Reserva {reservation.id} marcada como payment_pending=False. El signal actualizará el estado.")

        else:
            print(f"WARN: Operación DENEGADA (Código: {response_code})")
            
            # Actualizar el pago existente a 'failed'
            payment.status = "failed"
            payment.gateway_response = json.dumps(data)
            payment.notes = f"Operación fallida. Código: {response_code}."
            payment.save()

            # Mantener la reserva en payment_pending=True para que se pueda intentar de nuevo o cancelar
            print(f"INFO: Registro de pago 'failed' actualizado para la reserva {reservation.id}.")
            print(f"INFO: Reserva {reservation.id} mantiene payment_pending=True para nuevo intento de pago.")

        print("--- [RED-NOTIFY-END] ---")
        return HttpResponse("OK. Processed.")

    except Exception as e:
        print(f"--- [RED-NOTIFY-CRITICAL-ERROR] ---")
        print(f"CRITICAL: Error inesperado al procesar notificación de Redsys: {str(e)}")
        logger.exception("Detalles del error inesperado en la notificación de Redsys:")
        return HttpResponse("OK. Internal Error.")

# Mantener la vista original para compatibilidad
@csrf_exempt
def redsys_notify(request):
    return redsys_notification_view(request)
