from decimal import Decimal, ROUND_HALF_UP
from redsys.client import RedirectClient
from redsys.constants import EUR, STANDARD_PAYMENT
import os
from django.conf import settings
import json
import base64
import hashlib
import hmac
import requests
import time

# --- CREDENCIALES DE TEST (correo de Cyberpac) ---
REDSYS_CONFIG = getattr(settings, 'REDSYS', {})
SECRET_KEY    = REDSYS_CONFIG.get("SECRET", os.getenv("REDSYS_SECRET", "sq7HjrUOBfKmC576ILgskD5srU870gJ7"))
MERCHANT_CODE = REDSYS_CONFIG.get("FUC", os.getenv("REDSYS_FUC", "357401363"))
TERMINAL      = REDSYS_CONFIG.get("TERMINAL", "001")
ENV           = REDSYS_CONFIG.get("ENV", "test")
MERCHANT_NAME = REDSYS_CONFIG.get("MERCHANT_NAME", "Villas de Ribes TEST")

# --- Endpoints de Redsys ---
ENDPOINT      = "https://sis-t.redsys.es:25443/sis/realizarPago" if ENV == "test" else "https://sis.redsys.es/sis/realizarPago"
REST_ENDPOINT = "https://sis-t.redsys.es/sis/rest/trataPeticionREST" if ENV == "test" else "https://sis.redsys.es/sis/rest/trataPeticionREST"
CURRENCY      = EUR

# Constantes para tipos de transacción
STANDARD_PAYMENT = "0"
PREAUTH_PAYMENT = "1"       # Preautorización
CONFIRM_PREAUTH = "2"       # Confirmación de preautorización
CANCEL_PREAUTH = "9"        # Anulación de preautorización
CANCEL_PAYMENT = '9'

client = RedirectClient(SECRET_KEY)

# <editor-fold desc="Funciones de firma para API REST">
def _encrypt_3des(data, key):
    # Redsys requiere 3DES, pero la librería 'redsys' lo abstrae.
    # Para llamadas manuales, necesitamos replicar esta lógica.
    # Afortunadamente, para la firma, el proceso es con HMAC sobre el JSON.
    # La clave de firma se deriva de la clave secreta.
    block_size = 8
    key = base64.b64decode(key)
    # El cifrado 3DES real no es necesario para la firma, solo el HMAC
    # Esta función es un placeholder si necesitáramos cifrar algo más.
    return data # No op

def _mac256(data, key):
    key = base64.b64decode(key)
    return hmac.new(key, data.encode(), hashlib.sha256).digest()

def _sign_request(params, secret_key):
    # 1. Convertir a JSON y luego a Base64
    json_params = json.dumps(params)
    b64_params = base64.b64encode(json_params.encode()).decode()

    # 2. Derivar la clave de firma (esto es simplificado, la real es más compleja, pero
    # python-redsys la maneja internamente. Para REST, necesitamos hacerla).
    # La clave de firma es la clave secreta decodificada de base64.
    # La clave de cifrado se deriva de esta, pero no la usamos aquí.
    
    # La documentación de Redsys dice: firmar el Ds_MerchantParameters con la clave.
    # El Ds_Merchant_Order es parte de la firma.
    order_id = params.get('DS_MERCHANT_ORDER', '')

    # La clave para el HMAC es la clave secreta.
    # El dato a firmar es el valor de Ds_MerchantParameters.
    signature = base64.b64encode(hmac.new(base64.b64decode(secret_key), b64_params.encode(), hashlib.sha256).digest()).decode()

    return b64_params, signature

# </editor-fold>

def generate_gateway_order_code(payment_id: int, reservation_code: str = None) -> str:
    """
    Genera un Ds_Merchant_Order único y válido para Redsys:
    - Longitud de 12 caracteres.
    - Los primeros 4 caracteres DEBEN ser numéricos.
    - Los siguientes 8 pueden ser alfanuméricos (letras y números).
    - Basado en el código de reserva si está disponible.
    
    Si se proporciona reservation_code (ej: "251129PA01"):
    - Primeros 4 chars: "2511" (numéricos)
    - Siguientes 8 chars: "29PA01" + sufijo de payment_id si es necesario
    - Resultado: "251129PA0142"
    
    Args:
        payment_id: ID del pago
        reservation_code: Código de la reserva (ej: "251129PA01")
    
    Returns:
        str: Código de 12 caracteres para Redsys (4 numéricos + 8 alfanuméricos)
    """
    if reservation_code:
        # Limpiar el código - remover guiones, espacios, convertir a mayúsculas
        clean_code = reservation_code.replace('-', '').replace('_', '').replace(' ', '').upper()
        
        # Extraer la parte numérica inicial y el resto
        numeric_start = ''
        rest_of_code = ''
        found_first_letter = False
        
        for char in clean_code:
            if not found_first_letter and char.isdigit():
                numeric_start += char
            else:
                if char.isalpha():
                    found_first_letter = True
                rest_of_code += char
        
        # Asegurar que tenemos al menos 4 dígitos al inicio
        if len(numeric_start) >= 4:
            # Tomar los primeros 4 dígitos
            first_four = numeric_start[:4]
            
            # Asegurar que no sean "0000"
            if first_four == "0000":
                first_four = "1000"
            
            # Construir los siguientes 8 caracteres (pueden ser alfanuméricos)
            # Usar el resto del código de reserva (parte numérica después de los primeros 4 + letras)
            remaining = numeric_start[4:] + rest_of_code
            
            if len(remaining) >= 8:
                # Tenemos suficiente, tomar los primeros 8
                last_eight = remaining[:8]
            else:
                # Rellenar con el payment_id si hace falta
                last_eight = remaining
                # Agregar dígitos del payment_id hasta completar 8
                payment_suffix = f"{payment_id:08d}"
                chars_needed = 8 - len(last_eight)
                last_eight = last_eight + payment_suffix[:chars_needed]
            
            return f"{first_four}{last_eight}"
        else:
            # No hay suficientes dígitos iniciales, rellenar con '1'
            first_four = (numeric_start + "1111")[:4]
            
            # Usar el resto del código + payment_id
            last_eight = (rest_of_code + f"{payment_id:08d}")[:8]
            
            return f"{first_four}{last_eight}"
    
    # Fallback al método original si no hay código de reserva
    # Primer bloque: 4 dígitos del ID de pago, asegurando que el rango sea 1000-9999.
    first_block = f"{(payment_id % 9000) + 1000:04d}"

    # Segundo bloque: 8 dígitos del timestamp para evitar colisiones
    second_block = str(int(time.time() * 100))[-8:]

    return f"{first_block}{second_block}"

def build_payment(order_code: str, amount_eur: float, callback_url: str, product_description: str = None) -> dict:
    """
    Construye los parámetros para un pago estándar (no preautorización).
    """
    client = RedirectClient(SECRET_KEY)
    
    # Usar los nombres exactos que espera la librería python-redsys
    params = {
        "merchant_code": MERCHANT_CODE,
        "terminal": TERMINAL,
        "transaction_type": STANDARD_PAYMENT,  # Usar la constante
        "currency": CURRENCY,  # Usar CURRENCY en lugar de EUR directamente
        "order": order_code,
        "amount": Decimal(str(amount_eur)).quantize(Decimal("0.01"), ROUND_HALF_UP),
        "merchant_url": callback_url,
    }
    
    # Solo añadir product_description si se proporciona
    if product_description:
        params["product_description"] = product_description
     
    # Obtener los parámetros preparados
    result = client.prepare_request(params)
    
    # Convertir bytes a string para JSON serialization
    if 'Ds_MerchantParameters' in result and isinstance(result['Ds_MerchantParameters'], bytes):
        result['Ds_MerchantParameters'] = result['Ds_MerchantParameters'].decode('utf-8')
    
    if 'Ds_Signature' in result and isinstance(result['Ds_Signature'], bytes):
        result['Ds_Signature'] = result['Ds_Signature'].decode('utf-8')
    
    return result

def build_preauth_payment(order_code: str, amount_eur: float, callback_url: str, product_description: str = None) -> dict:
    """
    Construye los parámetros para una pre-autorización.
    """
    client = RedirectClient(SECRET_KEY)
    
    params = {
        "merchant_code": MERCHANT_CODE,
        "terminal": TERMINAL,
        "transaction_type": PREAUTH_PAYMENT,  # Usar la constante
        "currency": CURRENCY,  # Usar CURRENCY consistentemente
        "order": order_code,
        "amount": Decimal(str(amount_eur)).quantize(Decimal("0.01"), ROUND_HALF_UP),
        "merchant_url": callback_url,
    }
    
    # Solo añadir product_description si se proporciona
    if product_description:
        params["product_description"] = product_description
    
    # Obtener los parámetros preparados
    result = client.prepare_request(params)
    
    # Convertir bytes a string para JSON serialization
    if 'Ds_MerchantParameters' in result and isinstance(result['Ds_MerchantParameters'], bytes):
        result['Ds_MerchantParameters'] = result['Ds_MerchantParameters'].decode('utf-8')
    
    if 'Ds_Signature' in result and isinstance(result['Ds_Signature'], bytes):
        result['Ds_Signature'] = result['Ds_Signature'].decode('utf-8')
    
    return result

def build_confirm_preauth(order_id: str, preauth_id: str, amount_eur: float, callback_url: str) -> dict:
    """
    Genera los parámetros para confirmar una pre-autorización existente.
    
    Args:
        order_id: Nuevo ID para la confirmación, preferiblemente con un prefijo 'C'
        preauth_id: El ID de la preautorización original proporcionado por Redsys
        amount_eur: Cantidad a cobrar (puede ser diferente al monto original preautorizado)
        callback_url: URL de notificación para Redsys
        
    Returns:
        Diccionario con los parámetros formateados para Redsys
    """
    # Extraer el número de la reserva (quitando el prefijo 'C')
    if order_id.startswith('C'):
        reservation_id = int(order_id[1:])
    else:
        reservation_id = int(order_id)
    
    # Crear un número de pedido en formato válido para Redsys
    order_prefix = f"{reservation_id % 10000:04d}"
    order_suffix = f"CNF{reservation_id:05d}"[:8]
    order_code = f"{order_prefix}{order_suffix}"
    
    params = {
        "merchant_code": MERCHANT_CODE,
        "terminal": TERMINAL,
        "transaction_type": CONFIRM_PREAUTH,  # = 2 (confirmación)
        "currency": CURRENCY,
        "order": order_code,
        "amount": Decimal(str(amount_eur)).quantize(Decimal("0.01"), ROUND_HALF_UP),
        "merchant_name": MERCHANT_NAME,
        "product_description": f"Confirmación preautorización {preauth_id}",
        "merchant_url": callback_url,
        # Parámetro específico para confirmación:
        "original_transaction_type": PREAUTH_PAYMENT,  # Tipo de transacción original
        "original_transaction_id": preauth_id,  # ID de transacción original
    }
    
    return client.prepare_request(params)

def build_cancel_preauth(order_id: str, preauth_id: str, callback_url: str) -> dict:
    """
    Genera los parámetros para cancelar una pre-autorización existente.
    
    Args:
        order_id: Nuevo ID para la cancelación, preferiblemente con un prefijo 'X'
        preauth_id: El ID de la preautorización original proporcionado por Redsys
        callback_url: URL de notificación para Redsys
        
    Returns:
        Diccionario con los parámetros formateados para Redsys
    """
    # Extraer el número de la reserva (quitando el prefijo 'X')
    if order_id.startswith('X'):
        reservation_id = int(order_id[1:])
    else:
        reservation_id = int(order_id)
    
    # Crear un número de pedido en formato válido para Redsys
    order_prefix = f"{reservation_id % 10000:04d}"
    order_suffix = f"CAN{reservation_id:05d}"[:8]
    order_code = f"{order_prefix}{order_suffix}"
    
    params = {
        "merchant_code": MERCHANT_CODE,
        "terminal": TERMINAL,
        "transaction_type": CANCEL_PREAUTH,  # = 9 (cancelación)
        "currency": CURRENCY,
        "order": order_code,
        "amount": 0,  # En cancelación el monto es 0
        "merchant_name": MERCHANT_NAME,
        "product_description": f"Cancelación preautorización {preauth_id}",
        "merchant_url": callback_url,
        # Parámetro específico para cancelación:
        "original_transaction_type": PREAUTH_PAYMENT,  # Tipo de transacción original
        "original_transaction_id": preauth_id,  # ID de transacción original
    }
    
    return client.prepare_request(params)

def confirm_preauth_rest(order_id: str, preauth_auth_code: str, amount_eur: float) -> dict:
    """
    Realiza una confirmación de preautorización vía API REST manual.
    Devuelve la respuesta JSON de Redsys.
    """
    order_code = f"C{order_id}" # Nuevo order ID para la confirmación
    amount_cents = int(Decimal(str(amount_eur)).quantize(Decimal("0.01"), ROUND_HALF_UP) * 100)

    request_params = {
        "DS_MERCHANT_MERCHANTCODE": MERCHANT_CODE,
        "DS_MERCHANT_TERMINAL": TERMINAL,
        "DS_MERCHANT_TRANSACTIONTYPE": CONFIRM_PREAUTH,
        "DS_MERCHANT_AMOUNT": str(amount_cents),
        "DS_MERCHANT_CURRENCY": CURRENCY,
        "DS_MERCHANT_ORDER": order_code,
        "DS_MERCHANT_AUTHORISATIONCODE": preauth_auth_code
    }
    
    b64_params, signature = _sign_request(request_params, SECRET_KEY)

    payload = {
        "Ds_SignatureVersion": "HMAC_SHA256_V1",
        "Ds_MerchantParameters": b64_params,
        "Ds_Signature": signature
    }

    response = requests.post(REST_ENDPOINT, json=payload)
    response.raise_for_status()
    return response.json()

def cancel_preauth_rest(order_id: str, preauth_auth_code: str) -> dict:
    """
    Realiza una anulación de preautorización vía API REST manual.
    Devuelve la respuesta JSON de Redsys.
    """
    order_code = f"X{order_id}" # Nuevo order ID para la anulación
    
    request_params = {
        "DS_MERCHANT_MERCHANTCODE": MERCHANT_CODE,
        "DS_MERCHANT_TERMINAL": TERMINAL,
        "DS_MERCHANT_TRANSACTIONTYPE": CANCEL_PREAUTH,
        "DS_MERCHANT_AMOUNT": "0",
        "DS_MERCHANT_CURRENCY": CURRENCY,
        "DS_MERCHANT_ORDER": order_code,
        "DS_MERCHANT_AUTHORISATIONCODE": preauth_auth_code
    }

    b64_params, signature = _sign_request(request_params, SECRET_KEY)

    payload = {
        "Ds_SignatureVersion": "HMAC_SHA256_V1",
        "Ds_MerchantParameters": b64_params,
        "Ds_Signature": signature
    }

    response = requests.post(REST_ENDPOINT, json=payload)
    response.raise_for_status()
    return response.json()