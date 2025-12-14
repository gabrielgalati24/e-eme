# utils/email.py
from django.conf import settings
from datetime import datetime
from django.utils import timezone


def get_email_template(template_name, reservation):

    # 🚀 LOG INICIAL - DATOS DE ENTRADA
    print("="*80)
    print("🚀 INICIANDO GENERACIÓN DE EMAIL TEMPLATE")
    print(f"📧 Template solicitado: '{template_name}'")
    print(f"📋 Datos de reserva recibidos:")
    for key, value in reservation.items():
        print(f"   {key}: {value}")
    print("="*80)

    def format_to_spanish_currency(value_str):
        """Format with period for decimals (e.g., 675.00)"""
        if value_str == "N/A" or value_str is None:
            return "N/A"
        try:
            # Asegurar que es un número y tiene dos decimales
            num = float(value_str)
            # Manejar el signo negativo por separado
            sign = ""
            if num < 0:
                sign = "-"
                num = abs(num)
            
            # Formatear con punto decimal (formato estándar)
            return f"{sign}{num:.2f}"
        except (ValueError, TypeError):
            return value_str # Devolver original si no es un número válido

    def to_float(value):
        if value in (None, "", "N/A"):
            return 0.0
        try:
            return float(str(value))
        except (ValueError, TypeError):
            return 0.0

    driver_name = reservation.get("driver_name", "Cliente")
    start_date_raw = reservation.get("start_date", "")
    end_date_raw = reservation.get("end_date", "")

    customer_full_name = reservation.get("customer_full_name") or reservation.get("client_full_name") or driver_name or "Cliente"
    customer_email = reservation.get("customer_email", reservation.get("email", ""))
    customer_phone = reservation.get("customer_phone", reservation.get("telefono", ""))
    password_hint = reservation.get("password_hint", "Sólo tú la conoces")
    account_url = reservation.get("account_url", "https://www.e-vans.es/mi-cuenta")

    # 📅 LOG DE FECHAS EXTRAÍDAS
    print("📅 FECHAS EXTRAÍDAS DE LA RESERVA:")
    print(f"   start_date_raw: '{start_date_raw}' (tipo: {type(start_date_raw)})")
    print(f"   end_date_raw: '{end_date_raw}' (tipo: {type(end_date_raw)})")
    print(f"   driver_name: '{driver_name}'")
    print("-" * 60)

    # Formatear fechas a dd/mm/yyyy para la plantilla 'confirm' y uso general si es necesario.
    # Para otras plantillas, podríamos necesitar el formato original o uno diferente.
    formatted_start_date_display = "Fecha no especificada"
    if start_date_raw:
        try:
            if isinstance(start_date_raw, str):
                # Convertir a datetime y luego a date para evitar problemas de zona horaria
                if 'T' in start_date_raw or 'Z' in start_date_raw:
                    start_date_obj = datetime.fromisoformat(start_date_raw.replace('Z', '+00:00')).date()
                else:
                    # Si es solo fecha, intentar múltiples formatos
                    try:
                        # Intentar formato YYYY-MM-DD primero
                        start_date_obj = datetime.strptime(start_date_raw, '%Y-%m-%d').date()
                    except ValueError:
                        try:
                            # Intentar formato DD/MM/YYYY
                            start_date_obj = datetime.strptime(start_date_raw, '%d/%m/%Y').date()
                        except ValueError:
                            # Si nada funciona, usar el método original como fallback
                            start_date_obj = datetime.fromisoformat(start_date_raw.replace('Z', '+00:00')).date()
            else:
                start_date_obj = start_date_raw.date() if hasattr(start_date_raw, 'date') else start_date_raw
            
            formatted_start_date_display = start_date_obj.strftime("%d/%m/%Y")
        except ValueError:
            formatted_start_date_display = str(start_date_raw) # Mantener como string si no se puede parsear/formatear

    formatted_end_date_display = "Fecha no especificada"
    if end_date_raw:
        try:
            end_date_obj = datetime.fromisoformat(end_date_raw.replace('Z', '+00:00')) if isinstance(end_date_raw, str) else (end_date_raw if isinstance(end_date_raw, datetime) else None)
            if end_date_obj:
                formatted_end_date_display = end_date_obj.strftime("%d/%m/%Y")
        except ValueError:
            formatted_end_date_display = str(end_date_raw)

    # 🎨 LOG DE FECHAS FORMATEADAS
    print("🎨 FECHAS FORMATEADAS PARA DISPLAY:")
    print(f"   formatted_start_date_display: '{formatted_start_date_display}'")
    print(f"   formatted_end_date_display: '{formatted_end_date_display}'")
    print("-" * 60)

    # Obtener valores raw para cálculos y luego formatearlos
    deposit_amount_raw = reservation.get("deposit_amount", "0.00")

    # Preferimos 'subtotal' si viene del backend nuevo, si no, usamos el valor legacy 'total_price_with_vat'
    subtotal_raw = reservation.get("subtotal")
    if subtotal_raw in (None, ""):
        subtotal_raw = reservation.get("total_price_with_vat", "0.00")

    extras_raw = reservation.get("extras_amount", "0.00")  # Total de extras asociados

    # Total con extras: si no se provee explícitamente, lo calculamos
    total_price_raw = reservation.get("total_price")
    if total_price_raw in (None, ""):
        try:
            subtotal_float = float(subtotal_raw)
            extras_float = float(extras_raw)
            total_price_raw = f"{(subtotal_float + extras_float):.2f}"
        except (ValueError, TypeError):
            total_price_raw = subtotal_raw  # fallback
    else:
        total_price_raw = str(total_price_raw)
    
    # Obtener descuentos
    original_total_price_raw = reservation.get("original_total_price", "0.00")
    manual_discount_raw = reservation.get("manual_discount", "0.00")
    coupon_discount_raw = reservation.get("coupon_discount", "0.00")
    coupon_code = reservation.get("coupon_code", "")

    # Formatear precios para visualización
    deposit_amount_str = format_to_spanish_currency(deposit_amount_raw)
    total_price_str = format_to_spanish_currency(total_price_raw)
    subtotal_str = format_to_spanish_currency(subtotal_raw)
    extras_str = format_to_spanish_currency(extras_raw)
    
    # Formatear descuentos
    original_total_price_str = format_to_spanish_currency(original_total_price_raw)
    manual_discount_str = format_to_spanish_currency(manual_discount_raw)
    coupon_discount_str = format_to_spanish_currency(coupon_discount_raw)

    # 💰 LOG DE PRECIOS EXTRAÍDOS Y FORMATEADOS
    print("💰 PRECIOS EXTRAÍDOS Y FORMATEADOS:")
    print(f"   deposit_amount_raw: '{deposit_amount_raw}' -> formateado: '{deposit_amount_str}'")
    print(f"   total_price_raw: '{total_price_raw}' -> formateado: '{total_price_str}'")
    print(f"   subtotal_raw: '{subtotal_raw}' -> formateado: '{subtotal_str}'")
    print(f"   extras_raw: '{extras_raw}' -> formateado: '{extras_str}'")
    print("-" * 60)

    delegation_instructions_pdf_url = reservation.get(
        "delegation_pdf_instructions",
        "https://evans-images.nyc3.digitaloceanspaces.com/evans-images/77be3830-9125-4351-bfdc-6eed43cb1713.pdf", 
    )
    vehicle_instructions_pdf_url = reservation.get("vehicle_pdf_instruction", "#") 
    
    url_logo_evans = reservation.get("logo_url", "https://evans-images.nyc3.cdn.digitaloceanspaces.com/photo_2025-11-05_21-01-25.jpg")

    delegation_name = reservation.get("delegation_name", "Tu Delegación E-vans")
    vehicle_model_plate = reservation.get("vehicle_model_plate", "Autocaravana Ejemplo")
    reservation_code = reservation.get("reservation_code", "N/A")
    
    # Cuenta bancaria temporal solicitada por negocio
    bank_account_text = "IBAN - ES57 2100 0152 5802 0046 5508  (Titular Villas de Ribes S.L.)"

    # NUEVA LÓGICA: Calcular días restantes hasta la reserva y determinar porcentaje de pago
    days_until_reservation = 0
    payment_percentage = 25  # Por defecto 25%
    payment_method_text = "TRANSFERENCIA BANCARIA"
    payment_instructions = ""
    
    # 🧮 LOG INICIO CÁLCULO DE DÍAS
    print("🧮 INICIANDO CÁLCULO DE DÍAS HASTA LA RESERVA")
    print(f"   Valores iniciales: days_until_reservation={days_until_reservation}, payment_percentage={payment_percentage}")
    print("-" * 60)

    try:
        # Calcular días entre hoy y la fecha de inicio de la reserva
        # Usar el mismo método que el frontend para consistencia
        today = datetime.now().date()
        if start_date_raw:
            if isinstance(start_date_raw, str):
                # Convertir a datetime y luego a date para evitar problemas de zona horaria
                if 'T' in start_date_raw or 'Z' in start_date_raw:
                    start_date_obj = datetime.fromisoformat(start_date_raw.replace('Z', '+00:00')).date()
                else:
                    # Si es solo fecha, intentar múltiples formatos
                    try:
                        # Intentar formato YYYY-MM-DD primero
                        start_date_obj = datetime.strptime(start_date_raw, '%Y-%m-%d').date()
                    except ValueError:
                        try:
                            # Intentar formato DD/MM/YYYY
                            start_date_obj = datetime.strptime(start_date_raw, '%d/%m/%Y').date()
                        except ValueError:
                            # Si nada funciona, usar el método original como fallback
                            start_date_obj = datetime.fromisoformat(start_date_raw.replace('Z', '+00:00')).date()
            else:
                start_date_obj = start_date_raw.date() if hasattr(start_date_raw, 'date') else start_date_raw
            
            # Calcular diferencia en días usando el mismo método que el frontend
            # Frontend usa Math.ceil(), así que replicamos esa lógica
            diff_days = (start_date_obj - today).days
            # Asegurar que nunca sea negativo
            days_until_reservation = max(0, diff_days)
            
            # Debug adicional para verificar el cálculo
            print(f"🗓️ FECHA HOY: {today}")
            print(f"🗓️ FECHA INICIO: {start_date_obj}")
            print(f"📊 DIFERENCIA RAW: {diff_days}")
            print(f"📊 DÍAS CALCULADOS: {days_until_reservation}")
            
            # FORZAR VERIFICACIÓN EXTRA
            if diff_days > 15:
                print(f"✅ VERIFICACIÓN: {diff_days} > 15 = TRUE, debería ser 25%")
            else:
                print(f"❌ VERIFICACIÓN: {diff_days} <= 15 = FALSE, debería ser 100%")
                
    except (ValueError, TypeError, AttributeError) as e:
        print(f"❌ ERROR EN CÁLCULO DE DÍAS: {e}")
        print(f"❌ START_DATE_RAW era: {start_date_raw}")
        days_until_reservation = 0
    
    # Obtener método de pago de la fianza desde la reserva
    deposit_payment_method = reservation.get("deposit_payment_method", "tpv")  # Usar el nuevo default
    
    # 🔍 PRINT CLARO DEL MÉTODO DE PAGO PARA DEBUG
    print("="*60)
    print(f"🔍 MÉTODO DE PAGO RECIBIDO: '{deposit_payment_method}'")
    print(f"📅 DÍAS HASTA RESERVA: {days_until_reservation}")
    print(f"📋 CÓDIGO RESERVA: {reservation_code}")
    print(f"💰 PRECIO TOTAL: {total_price_raw}€")
    print(f"📅 START_DATE_RAW: {start_date_raw}")
    print(f"📅 TIPO START_DATE: {type(start_date_raw)}")
    print("="*60)
    
    # Aplicar lógica según las 5 opciones
    if days_until_reservation > 15:
        # Opciones 1, 3, 5 - Más de 15 días: 25% inicial
        payment_percentage = 25
        if deposit_payment_method == "transferencia":  # Usar el valor directo del modelo
            # Opción 1: Transferencia
            payment_method_text = "TRANSFERENCIA BANCARIA"
            payment_instructions = (
                "Debes realizar una transferencia de [AMOUNT]€ (25% de la reserva) al número de cuenta "
                f"<strong>{bank_account_text}</strong> indicando el número de la reserva "
                f"<strong>({reservation_code})</strong>."
            )
        else:
            # Opciones 3, 5: TPV Web (tpv, online, delegation)
            payment_method_text = "PAGO ONLINE (TPV WEB)"
            payment_instructions = f"Debes realizar un pago online de [AMOUNT]€ (25% de la reserva) a través de nuestra plataforma web. Accede a tu área de cliente para completar el pago."
    else:
        # Opciones 2, 4 - Menos de 15 días: 100% total
        payment_percentage = 100
        if deposit_payment_method == "transferencia":  # Usar el valor directo del modelo
            # Opción 2: Transferencia 100%
            payment_method_text = "TRANSFERENCIA BANCARIA"
            payment_instructions = (
                "Debes realizar una transferencia de [AMOUNT]€ (100% de la reserva) al número de cuenta "
                f"<strong>{bank_account_text}</strong> indicando el número de la reserva "
                f"<strong>({reservation_code})</strong>."
            )
        else:
            # Opción 4: TPV Web 100%
            payment_method_text = "PAGO ONLINE (TPV WEB)"
            payment_instructions = f"Debes realizar un pago online de [AMOUNT]€ (100% de la reserva) a través de nuestra plataforma web. Accede a tu área de cliente para completar el pago."

    # Calcular el importe a pagar según el porcentaje
    payment_due_amount_str = "N/A"
    payment_banner_text = ""
    try:
        # Usar el valor raw (sin formato español) para el cálculo
        total_price_float = float(total_price_raw) 
        payment_value = total_price_float * (payment_percentage / 100)
        # Formatear el resultado del cálculo
        payment_due_amount_str = format_to_spanish_currency(f"{payment_value:.2f}")
        
        # Actualizar las instrucciones con el importe calculado
        payment_instructions = payment_instructions.replace("[AMOUNT]", payment_due_amount_str)
        
        # Texto para el banner de pago
        if payment_percentage == 25:
            payment_banner_text = f"Para que la reserva sea efectiva debes realizar un pago de {payment_due_amount_str}€ (25% del coste del alquiler)"
        else:
            payment_banner_text = f"Para que la reserva sea efectiva debes realizar un pago de {payment_due_amount_str}€ (100% del coste del alquiler)"
            
    except ValueError:
        payment_instructions = payment_instructions.replace("[AMOUNT]", "N/A")
        payment_banner_text = "Para que la reserva sea efectiva debes realizar el pago correspondiente"

    # 💵 LOG DE CÁLCULOS FINALES
    print("💵 CÁLCULOS FINALES DE PAGO:")
    print(f"   💰 Precio total raw: {total_price_raw}")
    print(f"   📊 Porcentaje aplicado: {payment_percentage}%")
    print(f"   💸 Importe a pagar: {payment_due_amount_str}")
    print(f"   📢 Banner de pago: {payment_banner_text}")
    print(f"   📋 Instrucciones finales: {payment_instructions[:100]}...")
    print("-" * 60)

    created_at_raw = reservation.get("created_at", timezone.now()) 
    formatted_reservation_creation_date = "Fecha no disponible"
    if isinstance(created_at_raw, str):
        try:
            created_at_obj = datetime.fromisoformat(created_at_raw.replace('Z', '+00:00'))
            formatted_reservation_creation_date = created_at_obj.strftime("%d/%m/%Y")
        except ValueError:
             pass # formatted_reservation_creation_date remains "Fecha no disponible"
    elif isinstance(created_at_raw, datetime):
        formatted_reservation_creation_date = created_at_raw.strftime("%d/%m/%Y")
    

    client_full_name = reservation.get("client_full_name", driver_name if driver_name else "Estimado Cliente")

    enlace_pdf_consejos_alquiler_url = reservation.get("pdf_consejos_alquiler_url", "#") 

    current_year = datetime.now().year
    
    # Estilos base comunes para un diseño consistente (usado por otras plantillas)
    common_styles = """
    <style type="text/css">
        body { margin: 0; padding: 0; background-color: #f4f4f4; font-family: Arial, Helvetica, sans-serif; -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }
        table { border-collapse: collapse; }
        td { font-family: Arial, Helvetica, sans-serif; }
        .email-container { width: 100%; max-width: 600px; margin: 20px auto; background-color: #ffffff; border: 1px solid #dddddd; border-radius: 8px; overflow: hidden;}
        .header-banner { background-color: #003366; padding: 20px; text-align: center; }
        .header-banner img { max-width: 180px; height: auto; }
        .content-padding { padding: 20px 30px; color: #333333; line-height: 1.6; }
        .content-padding h2 { color: #003366; margin-top: 0; margin-bottom: 15px; font-size: 22px; }
        .content-padding p { margin: 0 0 15px 0; }
        .content-padding ul { margin: 0 0 15px 20px; padding: 0; }
        .content-padding li { margin-bottom: 5px; }
        .button-link { display: inline-block; background-color: #FF69B4; color: #ffffff; padding: 10px 20px; text-decoration: none; border-radius: 5px; font-weight: bold; }
        .footer-content { background-color: #f0f0f0; padding: 20px; text-align: center; font-size: 12px; color: #777777; border-top: 1px solid #dddddd; }
        .details-table { width: 100%; margin-bottom: 20px; }
        .details-table th, .details-table td { text-align: left; padding: 8px; border-bottom: 1px solid #eeeeee; }
        .details-table th { background-color: #f8f9fa; font-weight: bold; color: #003366; }
        .important-note { background-color: #fff3cd; border-left: 4px solid #ffeeba; color: #856404; padding: 15px; margin-bottom: 20px; }
        .total-row td { font-weight: bold; font-size: 1.1em; color: #003366; }
        .divider { border-bottom: 2px solid #003366; margin: 20px 0; }
        .legal-disclaimer { font-size: 11px; line-height: 1.5; color: #555555; text-align: left; margin-top: 15px; }
        .contact-bar { background-color: #c95678; color: #ffffff; text-align: center; font-size: 14px; font-weight: 600; padding: 16px 12px; }
        .contact-bar a { color: #ffffff; text-decoration: none; }
        .contact-bar a:hover { text-decoration: underline; }
    </style>
    """

    legal_notice_html = (
        "<div class=\"legal-disclaimer\">"
        "<strong>Responsable:</strong> Villas de Ribes S.L. <strong>Finalidades:</strong> Gestionar la relación precontractual/contractual entre las partes, así como las comunicaciones vía correo electrónico derivadas de la misma, proporcionarle información puntual, gestionar y ejecutar las actividades, acciones y obligaciones del Responsable. <strong>Legitimación:</strong> El interés legítimo por parte del Responsable. <strong>Destinatarios:</strong> Los destinatarios de sus datos serán las distintas áreas de nuestra entidad, así como los terceros a los que cedamos sus datos, cuando sea lícito conforme a lo dispuesto en la normativa vigente en materia de protección de datos. <strong>Transferencia internacional:</strong> No están previstas transferencias internacionales de los datos. <strong>Tiempo de conservación:</strong> Se conservarán durante el tiempo necesario para cumplir con la finalidad para la que se recabaron. <strong>Derechos:</strong> Tiene derecho a acceder, rectificar y suprimir los datos, así como otros derechos, como se explica en la información adicional sobre Protección de Datos que puede consultar en nuestra <a href=\"https://www.e-vans.es/\">Política de privacidad</a>. La información incluida en este mail es CONFIDENCIAL, siendo para uso exclusivo del destinatario arriba mencionado. Si Usted lee este mensaje y no es el destinatario indicado, le informamos que está totalmente prohibida cualquier utilización, divulgación, distribución y/o reproducción de esta comunicación sin autorización expresa en virtud de la legislación vigente. Si ha recibido este mensaje por error, le rogamos nos lo notifique inmediatamente por esta misma vía y proceda a su eliminación."
        "</div>"
    )

    if template_name == "confirm":
        subject = f"Confirmación de TU RESERVA e-VANS: {reservation_code}"
        # El HTML es el proporcionado por el usuario, adaptado con las variables de Python
        html_content = f'''<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Confirmación de Reserva</title>
<style>
    body {{
        margin: 0;
        padding: 0;
        background-color: #f4f4f4;
        font-family: Arial, sans-serif;
    }}
    .email-container {{
        width: 100%;
        max-width: 650px;
        margin: 20px auto;
        background-color: #ffffff;
        border: 1px solid #dddddd;
        color: #333333;
        font-size: 14px;
        line-height: 1.6;
    }}
    .header {{
        padding: 20px;
        border-bottom: 1px solid #eeeeee;
        background-color: #f5f5f5;
    }}
    .header img {{
        max-width: 120px;
        height: auto;
    }}
    .header-info {{
        text-align: right;
        font-size: 14px;
        line-height: 1.5;
    }}
    .header-info strong {{
        color: #333333;
        font-weight: bold;
    }}
    .content {{
        padding: 20px;
    }}
    .section {{
        margin-bottom: 20px;
    }}
    .section-title {{
        font-size: 16px;
        font-weight: bold;
        color: #d9534f;
        margin-bottom: 10px;
    }}
    .details-box {{
        background-color: #f9f9f9;
        padding: 15px;
        border: 1px solid #eeeeee;
        border-radius: 4px;
    }}
    .important-notice {{
        background-color: #fff3cd;
        border: 1px solid #ffeeba;
        color: #856404;
        padding: 15px;
        border-radius: 4px;
        margin-top: 15px;
        margin-bottom: 15px;
    }}
    .payment-banner {{
        background-color: #c95678;
        color: #ffffff;
        text-align: center;
        padding: 12px 15px;
        font-weight: bold;
        border-radius: 0;
        margin-top: 15px;
        margin-bottom: 15px;
        font-size: 15px;
    }}
    .autocaravana-box {{
        background-color: #e9ecef;
        padding: 15px;
        border-radius: 4px;
    }}
    .conceptos-table {{
        width: 100%;
        margin-top: 10px;
        border-collapse: collapse;
    }}
    .conceptos-table td {{
        padding: 8px 0;
        font-size: 14px;
    }}
    .conceptos-table .total {{
        font-weight: bold;
        border-top: 2px solid #333333;
        padding-top: 12px;
        font-size: 16px;
    }}
    a {{
        color: #007bff;
        text-decoration: none;
    }}
    a:hover {{
        text-decoration: underline;
    }}
    .footer {{
        padding: 20px;
        text-align: center;
        font-size: 12px;
        color: #777777;
        border-top: 1px solid #eeeeee;
    }}
</style>
</head>
<body>
    <table role="presentation" class="email-container" cellpadding="0" cellspacing="0" border="0">
        <tr>
            <td class="header">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                    <tr>
                        <td><img src="{url_logo_evans}" alt="e-VANS Logo"></td>
                        <td class="header-info">
                            <strong>autocaravanas, alquiler y venta</strong><br>
                            (t) 622 849 302 - www.e-vans.es
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
        <tr>
            <td class="content">
                <p>Estimado {client_full_name},</p>
                <p>estos son los datos de <strong style="color: #c95678;">TU RESERVA</strong>:</p>

                <div class="details-box section">
                    Nº (Número de referencia de la reserva): <strong>{reservation_code}</strong><br>
                    Fecha Reserva: {formatted_reservation_creation_date} (hora de verano de Europa central)<br>
                    Tipo de pago: <strong>{payment_method_text}</strong>
                </div>

                <p>{payment_instructions}</p>

                <p>Rogamos subas a la web copia del <strong>DNI y permiso de conducir</strong> o enviar a la dirección: <a href="mailto:reservas@e-vans.es">reservas@e-vans.es</a></p>

                <p>
                    Conserva este mail por si quieres acceder en cualquier momento a los datos de tu reserva para pagar los importes pendientes haciendo click aquí (<a href="http://www.e-vans.es/mi-cuenta" target="_blank">www.e-vans.es/mi-cuenta</a>).<br>
                    Recuerda que el total de la reserva deberá estar abonado como muy tarde 15 días antes del inicio de tu alquiler.
                </p>

                <div class="autocaravana-box section">
                    <h3 style="margin-top: 0; margin-bottom: 10px; color: #c95678;">AUTOCARAVANA</h3>
                    <strong>Modelo {vehicle_model_plate}</strong> / Delegación <strong>{delegation_name}</strong><br>
                    Fechas: del <strong>{formatted_start_date_display}</strong> al <strong>{formatted_end_date_display}</strong>
                </div>

                <div>
                    <h4 style="margin-top: 0; margin-bottom: 10px; color: #c95678;">CONCEPTOS</h4>
                    <table role="presentation" class="conceptos-table" cellpadding="0" cellspacing="0" border="0">
                        {"" if to_float(original_total_price_raw) == 0 else f'''<tr>
                            <td>Precio base (sin descuentos):</td>
                            <td style="text-align: right;">{original_total_price_str} €</td>
                        </tr>'''}
                        {"" if to_float(manual_discount_raw) == 0 else f'''<tr>
                            <td style="color: #c95678;">Descuento especial:</td>
                            <td style="text-align: right; color: #c95678;">-{manual_discount_str} €</td>
                        </tr>'''}
                        {"" if to_float(coupon_discount_raw) == 0 else f'''<tr>
                            <td style="color: #c95678;">Descuento cupón ({coupon_code}):</td>
                            <td style="text-align: right; color: #c95678;">-{coupon_discount_str} €</td>
                        </tr>'''}
                        <tr>
                            <td>IMPORTE ALQUILER (Base):</td>
                            <td style="text-align: right;">{subtotal_str} €</td>
                        </tr>
                        <tr>
                            <td>EXTRAS:</td>
                            <td style="text-align: right;">{extras_str} €</td>
                        </tr>
                        <tr class="total">
                            <td><strong>TOTAL ALQUILER (Base + Extras)</strong></td>
                            <td class="total" style="text-align: right;"><strong>{total_price_str} €</strong></td>
                        </tr>
                        <tr>
                            <td>FIANZA:</td>
                            <td style="text-align: right;">{deposit_amount_str} €</td>
                        </tr>
                </table>
                </div>

                <div class="payment-banner">
                    {payment_banner_text}
                </div>

                <p>Os enviamos algunos ficheros que pueden servir de utilidad:</p>

                <div class="section">
                    Ubicación: (<a href="{delegation_instructions_pdf_url}" target="_blank">Enlace al documento de ubicación</a>)<br>
                    Instrucciones: (<a href="{vehicle_instructions_pdf_url}" target="_blank">Enlace al documento de instrucciones</a>)<br>
                    Consejos para el alquiler: (<a href="{enlace_pdf_consejos_alquiler_url}" target="_blank">Enlace los PDF Generales</a>)
                </div>

                <p>Te recomiendo leer también las condiciones del alquiler si no lo has hecho. Las tienes pinchando en el siguiente enlace: <a href="http://www.e-vans.es/condiciones-alquiler/" target="_blank">http://www.e-vans.es/condiciones-alquiler/</a></p>

                <p>
                    Desde ahí podrás descargarte una copia del contrato de alquiler y descargarte los archivos para contratar el seguro de cancelación. <strong>Este seguro se contrataría a través de Zalba Caldú y tendría que ser contratado el mismo día de la recepción de este correo de confirmación de la reserva.</strong><br><br>
                    Mis compañeros de la delegación se pondrán en contacto con vosotros el día anterior a la recogida del vehículo, no es necesario que nos llames para decirnos la hora de recogida, la puedes concretar con ellos cuando os llamen y también preguntarles las dudas de última hora respecto a lo que llevar.<br><br>
                    No te olvides de enviarme por mail copia de tu DNI y carnet de conducir, si aún no lo hubieras. No te olvides de enviarme.
                </p>
            </td>
        </tr>
        <tr>
            <td class="footer">
                e-VANS Autocaravanas © {current_year}
                {legal_notice_html}
            </td>
        </tr>
    </table>
</body>
</html>'''
        
        # 🎯 LOG FINAL - RETORNANDO TEMPLATE CONFIRM
        print("🎯 FINALIZANDO GENERACIÓN DE EMAIL - TEMPLATE CONFIRM")
        print(f"   📧 Subject: {subject}")
        print(f"   📊 Porcentaje final en email: {payment_percentage}%")
        print(f"   💰 Importe final en email: {payment_due_amount_str}")
        print(f"   💳 Método final en email: {payment_method_text}")
        print(f"   📢 Banner final: {payment_banner_text[:100]}...")
        print("🏁 EMAIL TEMPLATE GENERADO EXITOSAMENTE")
        print("="*80)
        
        return {
            "subject": subject,
            "html": html_content,
            "attachPdf": True, 
        }
    elif template_name == "customer_registration":
        subject = "Bienvenido/a a e-VANS"
        html_content = f'''<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Bienvenida e-VANS</title>
<style>
    body {{
        margin: 0;
        padding: 0;
        background-color: #f4f4f4;
        font-family: Arial, sans-serif;
    }}
    .email-container {{
        width: 100%;
        max-width: 650px;
        margin: 20px auto;
        background-color: #ffffff;
        border: 1px solid #dddddd;
        color: #333333;
        font-size: 14px;
        line-height: 1.6;
    }}
    .header {{
        padding: 20px;
        border-bottom: 1px solid #eeeeee;
        background-color: #f5f5f5;
    }}
    .header img {{
        max-width: 140px;
        height: auto;
    }}
    .content {{
        padding: 24px 24px 32px 24px;
        font-size: 14px;
    }}
    .content p {{
        font-size: 14px;
        line-height: 1.6;
        margin: 0 0 15px 0;
    }}
    .highlight {{
        color: #c95678;
        font-weight: 600;
    }}
    .details-box {{
        background-color: #f9f9f9;
        padding: 18px 20px;
        border: 1px solid #eeeeee;
        border-radius: 4px;
        margin-bottom: 20px;
    }}
    .details-box p {{
        margin: 0 0 10px 0;
        font-size: 14px;
    }}
    .details-box strong {{
        color: #333333;
    }}
    .footer {{
        border-top: 1px solid #eeeeee;
        padding: 0;
        font-size: 12px;
        color: #777777;
    }}
    .account-link {{
        color: #c95678;
        font-weight: bold;
        text-decoration: none;
    }}
    .account-link:hover {{
        text-decoration: underline;
    }}
</style>
</head>
<body>
    <table role="presentation" class="email-container" cellpadding="0" cellspacing="0" border="0">
        <tr>
            <td class="header">
                <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">
                    <tr>
                        <td><img src="{url_logo_evans}" alt="e-VANS Logo"></td>
                        <td class="header-info" style="text-align:right; font-size:14px; line-height:1.5;">
                            <strong>autocaravanas, alquiler y venta</strong><br>
                            (t) 622 849 302 · www.e-vans.es
                        </td>
                    </tr>
                </table>
            </td>
        </tr>
        <tr>
            <td class="content">
                <p>Hola {customer_full_name},</p>
                <p class="highlight">Estos son tus datos de <strong>REGISTRO</strong>,</p>

                <div class="details-box">
                    <p><strong>Nombre y Apellidos:</strong> {customer_full_name}</p>
                    <p><strong>Teléfono:</strong> {customer_phone or 'No proporcionado'}</p>
                    <p><strong>Usuario / Email:</strong> <a href="mailto:{customer_email}" style="color:#003366;">{customer_email}</a></p>
                    <p><strong>Contraseña:</strong> {password_hint}</p>
                </div>

                <p>Para acceder a tu cuenta sigue el siguiente enlace de <a href="{account_url}" class="account-link">e-vans.es</a>.</p>
                <p><em>Te aconsejamos que guardes estos datos con precaución.</em></p>
            </td>
        </tr>
        <tr>
            <td class="contact-bar">
                <a href="mailto:info@e-vans.es">info@e-vans.es</a> · (t) 622 849 302 · <a href="https://www.e-vans.es">www.e-vans.es</a><br>
                Todos los derechos reservados · © {current_year}
            </td>
        </tr>
        <tr>
            <td class="footer">
                {legal_notice_html}
            </td>
        </tr>
    </table>
</body>
</html>'''

        return {
            "subject": subject,
            "html": html_content,
            "attachPdf": False,
        }

    elif template_name == "delegation_notification":
        # Usar start_date_raw y end_date_raw para el subject si se prefiere el formato original
        subject_start_date = start_date_raw if start_date_raw else "N/A"
        subject_end_date = end_date_raw if end_date_raw else "N/A"
        return {
            "subject": f"Nueva Reserva: {driver_name} ({subject_start_date} - {subject_end_date}) - Vehículo: {vehicle_model_plate}",
            "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
    <title>Nueva Reserva Recibida</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
    {common_styles}
</head>
<body style="margin: 0; padding: 0; background-color: #f4f4f4;">
    <table role="presentation" align="center" border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width: 600px;" class="email-container">
        <tr>
            <td>
                <div class="header-banner">
                    <img src="{url_logo_evans}" alt="Autocaravanas VANS Logo"/>
                </div>
            </td>
        </tr>
        <tr>
            <td class="content-padding">
        <h2>Nueva Reserva Recibida</h2>
                <p>Se ha registrado una nueva reserva en el sistema para la delegación: <strong>{delegation_name}</strong>.</p>
                <div class="divider"></div>
        <h3>Detalles de la Reserva:</h3>
                <table role="presentation" class="details-table">
                    <tr><th>Cliente:</th><td>{driver_name}</td></tr>
                    <tr><th>Vehículo:</th><td>{vehicle_model_plate}</td></tr>
                    <tr><th>Fechas:</th><td>Del {formatted_start_date_display} al {formatted_end_date_display}</td></tr>
                    <tr><th>Código Reserva:</th><td>{reservation_code}</td></tr>
                    <tr><th>Extras:</th><td>{extras_str} €</td></tr>
                    <tr><th>Fianza:</th><td>{deposit_amount_str} €</td></tr>
                    <tr><th>Precio Total:</th><td>{total_price_str} €</td></tr>
                </table>
                <div class="important-note">
                    <p style="margin-bottom:5px; font-weight:bold;">Acciones requeridas:</p>
                    <ol style="margin:0; padding-left:20px;">
                        <li>Verificar disponibilidad y estado del vehículo.</li>
                        <li>Preparar documentación necesaria para la entrega.</li>
                        <li>Confirmar recepción de la fianza ({deposit_amount_str}€) si aplica.</li>
                        <li>Contactar al cliente si es necesario.</li>
        </ol>
    </div>
                <p style="text-align:center; margin-top:25px;">
                    <a href="[URL_AL_PANEL_DE_ADMIN_RESERVA]" class="button-link">Ver Reserva en el Panel</a>
                </p>
            </td>
        </tr>
        <tr>
            <td class="footer-content">
                Este es un mensaje automático del sistema de reservas E-vans.<br/>Por favor, no respondas a este correo electrónico.
            </td>
        </tr>
    </table>
</body>
</html>''',
            "attachPdf": False,
        }
    
    elif template_name == "reservation_cancelled":
        return {
            "subject": f"Reserva {reservation_code} anulada",
            "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>Cancelación de Reserva</title>
  <style>
    body, table, td, p {{ margin: 0; padding: 0; }}
    img {{ border: 0; display: block; }}
    a {{ color: inherit; text-decoration: none; }}
    .email-wrapper {{
      width: 100%;
      background: #f1f1f1;
      padding: 20px 0;
      font-family: Arial, sans-serif;
      color: #333;
    }}
    .email-content {{
      max-width: 600px;
      margin: 0 auto;
      background: #fff;
      border-radius: 4px;
      overflow: hidden;
    }}
    .header {{
      background: #e6e6e6;
      padding: 12px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}
    .header .logo img {{
      max-height: 40px;
    }}
    .header .contact {{
      text-align: right;
      font-size: 14px;
      line-height: 1.4;
    }}
    .header .contact a {{
      color: #C72C55;
    }}
    .body {{
      padding: 20px;
      line-height: 1.6;
      font-size: 14px;
    }}
    .body p {{
      margin-bottom: 12px;
    }}
    .footer {{
      background: #C72C55;
      color: #fff;
      text-align: center;
      font-size: 14px;
      padding: 16px;
    }}
    .footer a {{
      color: #fff;
      text-decoration: none;
    }}
    .disclaimer {{
      padding: 15px 20px;
      font-size: 10px;
      color: #666;
      line-height: 1.4;
    }}
    .disclaimer strong {{ color: #333; }}
  </style>
</head>
<body>
  <div class="email-wrapper">
    <div class="email-content">
      <div class="header">
        <div class="logo">
          <img src="https://www.e-vans.es/assets/logo.png" alt="e-Vans">
        </div>
        <div class="contact">
          <strong>autocaravanas</strong>, alquiler y venta<br>
          (t) 622 849 302 · <a href="https://www.e-vans.es">www.e-vans.es</a>
        </div>
      </div>
      <div class="body">
        <p>Estimado {driver_name},</p>
        <p>Te informamos de que la reserva <strong>{reservation_code}</strong> ha sido <strong>anulada</strong>.  
        Si quisieras seguir adelante con la misma o no hubieras dado la orden de anulación, 
        ponte en contacto con nosotros cuanto antes, por favor.</p>
        <p>Un saludo y gracias por reservar en <a href="https://www.e-vans.es">e-vans.es</a></p>
      </div>
      <div class="footer">
        <p>
          <a href="mailto:info@e-vans.es">info@e-vans.es</a> · (t) 622 849 302 · 
          <a href="https://www.e-vans.es">www.e-vans.es</a><br>
          Todos los derechos reservados · © {current_year}
        </p>
      </div>
      <div class="disclaimer">
        <p><strong>Responsable:</strong> Villas de Ribes S.L.</p>
        <p><strong>Finalidades:</strong> Gestionar la relación precontractual/contractual entre las partes, así como las comunicaciones vía correo electrónico derivadas de la misma...</p>
        <p><strong>Destinatarios:</strong> Las distintas áreas de nuestra entidad, así como terceros a los que cedamos sus datos...</p>
        <p><strong>Transferencia internacional:</strong> No están previstas.</p>
        <p><strong>Tiempo de conservación:</strong> Se conservarán durante el tiempo necesario para cumplir con la finalidad.</p>
        <p><strong>Derechos:</strong> Tiene derecho a acceder, rectificar y suprimir sus datos. Para más información, consulte nuestra 
        <a href="https://www.e-vans.es/">Política de privacidad</a>.</p>
        <p>Si recibe este mensaje por error, le rogamos nos lo notifique inmediatamente y proceda a su eliminación.</p>
      </div>
    </div>
  </div>
</body>
</html>''',
            "attachPdf": False,
        }
    
    elif template_name == "deposit_returned":
        subject_start_date = start_date_raw if start_date_raw else "N/A"
        subject_end_date = end_date_raw if end_date_raw else "N/A"
        return {
            "subject": f"Devolución de Fianza Procesada - Reserva {reservation_code}",
            "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
    <title>Devolución de Fianza</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
    {common_styles}
</head>
<body style="margin: 0; padding: 0; background-color: #f4f4f4;">
    <table role="presentation" align="center" border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width: 600px;" class="email-container">
        <tr>
            <td>
                <div class="header-banner">
                    <img src="{url_logo_evans}" alt="Autocaravanas VANS Logo"/>
                </div>
            </td>
        </tr>
        <tr>
            <td class="content-padding">
        <h2>Fianza Devuelta</h2>
                <p>Estimado/a {driver_name},</p>
                <p>Nos complace informarle que la fianza correspondiente a su reserva del vehículo {vehicle_model_plate} (Reserva {reservation_code}), para las fechas del {formatted_start_date_display} al {formatted_end_date_display}, ha sido procesada para su devolución.</p>
    
                <div class="important-note" style="background-color: #d4edda; border-left-color: #c3e6cb; color: #155724;">
        <h3>Detalles de la Devolución:</h3>
                     <ul style="list-style-type:none; padding-left:0;">
            <li><strong>Cliente:</strong> {driver_name}</li>
                        <li><strong>Vehículo:</strong> {vehicle_model_plate}</li>
                        <li><strong>Reserva:</strong> {reservation_code} ({formatted_start_date_display} al {formatted_end_date_display})</li>
            <li><strong>Cantidad devuelta:</strong> {deposit_amount_str}€</li>
        </ul>
    </div>
                <p>El importe debería reflejarse en su cuenta bancaria en los próximos días hábiles, dependiendo de su entidad financiera.</p>
                <p>Agradecemos su confianza en Autocaravanas VANS. Esperamos verle de nuevo pronto.</p>
            </td>
        </tr>
        <tr>
            <td class="footer-content">
                Gracias por elegir Autocaravanas VANS.<br/>[URL_TU_WEB]
            </td>
        </tr>
    </table>
</body>
</html>''',
            "attachPdf": False,
        }

    elif template_name == "reservation_modified":
        # Variables específicas para la plantilla de modificación
        reservation_date_modified = reservation.get("reservation_date", formatted_reservation_creation_date)
        deposit_payment_method_modified = reservation.get("deposit_payment_method", "N/A")
        
        return {
            "subject": f"Su reserva {reservation_code} ha sido modificada",
            "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
    <title>Reserva Modificada</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
    {common_styles}
</head>
<body style="margin: 0; padding: 0; background-color: #f4f4f4;">
    <table role="presentation" align="center" border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width: 600px;" class="email-container">
        <tr>
            <td>
                <div class="header-banner">
                    <img src="{url_logo_evans}" alt="Autocaravanas VANS Logo"/>
                </div>
            </td>
        </tr>
        <tr>
            <td class="content-padding">
                <h2 style="color: #C72C55;">Su RESERVA HA SIDO MODIFICADA</h2>
                <p>Estimado/a {driver_name},</p>
                <p>Hemos hecho modificaciones en su reserva tal y como hemos hablado. Comprueba por favor que la modificación sea correcta.</p>
                
                <div class="details-table" style="margin: 20px 0;">
                    <table role="presentation" style="width: 100%; border-collapse: collapse;">
                        <tr><th style="text-align: left; padding: 8px; background-color: #f8f9fa; color: #003366;">Nº Reserva:</th><td style="padding: 8px;">{reservation_code}</td></tr>
                        <tr><th style="text-align: left; padding: 8px; background-color: #f8f9fa; color: #003366;">Fecha Reserva:</th><td style="padding: 8px;">{reservation_date_modified}</td></tr>
                        <tr><th style="text-align: left; padding: 8px; background-color: #f8f9fa; color: #003366;">Tipo de pago:</th><td style="padding: 8px;">{deposit_payment_method_modified}</td></tr>
                    </table>
                </div>

                <p>Le recordamos subir a la web en el apartado <strong>"Añadir datos del conductor"</strong> la copia del DNI y permiso de conducir o enviarlo a: <a href="mailto:reservas@evans.es">reservas@evans.es</a></p>

                <div class="important-note">
                    <h3>AUTOCARAVANA</h3>
                    <p><strong>Modelo y Matrícula:</strong> {vehicle_model_plate}</p>
                    <p><strong>Delegación:</strong> {delegation_name}</p>
                    <p><strong>Fechas:</strong> del {formatted_start_date_display} al {formatted_end_date_display}</p>
                </div>

                <div class="details-table">
                    <h4>CONCEPTOS</h4>
                    <table role="presentation" class="details-table">
                        {"" if to_float(original_total_price_raw) == 0 else f'''<tr><th>Precio base (sin descuentos):</th><td style="text-align: right;">{original_total_price_str} €</td></tr>'''}
                        {"" if to_float(manual_discount_raw) == 0 else f'''<tr><th style="color: #c95678;">Descuento especial:</th><td style="text-align: right; color: #c95678;">-{manual_discount_str} €</td></tr>'''}
                        {"" if to_float(coupon_discount_raw) == 0 else f'''<tr><th style="color: #c95678;">Descuento cupón ({coupon_code}):</th><td style="text-align: right; color: #c95678;">-{coupon_discount_str} €</td></tr>'''}
                        <tr><th>IMPORTE ALQUILER (Base):</th><td style="text-align: right;">{subtotal_str} €</td></tr>
                        <tr><th>EXTRAS:</th><td style="text-align: right;">{extras_str} €</td></tr>
                        <tr class="total-row"><th><strong>TOTAL ALQUILER (Base + Extras):</strong></th><td style="text-align: right;"><strong>{total_price_str} €</strong></td></tr>
                        <tr><th>FIANZA:</th><td style="text-align: right;">{deposit_amount_str} €</td></tr>
                    </table>
                </div>

                <p>Te recomiendo leer también las condiciones del alquiler si no lo has hecho: <a href="http://www.e-vans.es/condiciones-alquiler/">Condiciones de alquiler</a></p>
            </td>
        </tr>
        <tr>
            <td class="footer-content">
                <p>
                    <a href="mailto:info@e-vans.es">info@e-vans.es</a> · (t) 622 849 302 · 
                    <a href="https://www.e-vans.es">www.e-vans.es</a><br>
                    Todos los derechos reservados · © {current_year}
                </p>
                <p style="font-size: 10px; margin-top: 15px;">
                    <strong>Responsable:</strong> Villas de Ribes S.L.<br>
                    <strong>Finalidades:</strong> Gestionar la relación precontractual/contractual…<br>
                    <strong>Derechos:</strong> Tiene derecho a acceder, rectificar y suprimir sus datos…<br>
                    Si recibe este mensaje por error, le rogamos nos lo notifique y proceda a su eliminación.
                </p>
            </td>
        </tr>
    </table>
</body>
</html>''',
            "attachPdf": False,
        }

    elif template_name == "reservation_completed":
        return {
            "subject": f"Cuéntanos tu experiencia - Reserva {reservation_code}",
            "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>Cuéntanos tu experiencia</title>
  <style>
    body, table, td, p {{ margin: 0; padding: 0; }}
    img {{ border: 0; display: block; }}
    a {{ color: inherit; text-decoration: none; }}
    .email-wrapper {{
      width: 100%;
      background: #f1f1f1;
      padding: 20px 0;
      font-family: Arial, sans-serif;
      color: #333;
    }}
    .email-content {{
      max-width: 600px;
      margin: 0 auto;
      background: #fff;
      border-radius: 4px;
      overflow: hidden;
    }}
    .header {{
      background: #e6e6e6;
      padding: 12px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}
    .header .logo img {{
      max-height: 40px;
    }}
    .header .contact {{
      text-align: right;
      font-size: 14px;
      line-height: 1.4;
    }}
    .header .contact a {{
      color: #C72C55;
    }}
    .body {{
      padding: 20px;
      line-height: 1.6;
      font-size: 14px;
    }}
    .body p {{
      margin-bottom: 16px;
    }}
    .body strong {{
      color: #C72C55;
    }}
    .social {{
      text-align: center;
      padding: 20px 0 10px;
    }}
    .social p {{
      margin-bottom: 12px;
      color: #C72C55;
      font-size: 14px;
    }}
    .social-icons {{
      display: inline-block;
    }}
    .social-icons a {{
      margin: 0 8px;
      display: inline-block;
    }}
    .social-icons img {{
      width: 32px;
      height: 32px;
    }}
    .footer {{
      background: #C72C55;
      color: #fff;
      text-align: center;
      font-size: 14px;
      padding: 16px;
    }}
    .footer a {{
      color: #fff;
      text-decoration: none;
    }}
    .disclaimer {{
      padding: 15px 20px;
      font-size: 10px;
      color: #666;
      line-height: 1.4;
    }}
    .disclaimer strong {{ color: #333; }}
  </style>
</head>
<body>
  <div class="email-wrapper">
    <div class="email-content">
      <div class="header">
        <div class="logo">
          <img src="https://www.e-vans.es/assets/logo.png" alt="e-Vans">
        </div>
        <div class="contact">
          <strong>autocaravanas</strong>, alquiler y venta<br>
          (t) 622 849 302 · <a href="https://www.e-vans.es">www.e-vans.es</a>
        </div>
      </div>
      <div class="body">
        <p>Estimado {driver_name},</p>
        <p>Recibes este email porque <strong>recientemente alquilaste</strong> una de nuestras autocaravanas,  
        con la referencia de reserva <strong>{reservation_code}</strong>.</p>
        <p>Queremos mejorar, por lo que te invitamos a contarnos cómo fue tu experiencia  
        <a href="https://www.e-vans.es/encuesta?ref={reservation_code}">aquí</a> o en este  
        <a href="https://www.e-vans.es/encuesta?ref={reservation_code}">enlace</a>.</p>
      </div>
      <div class="social">
        <p>Además, si nos sigues en nuestras RRSS tendrás acceso a ofertas exclusivas</p>
        <div class="social-icons">
          <a href="https://www.tiktok.com/@evansautocaravanas">
            <img src="https://www.e-vans.es/assets/ico-tiktok.png" alt="TikTok" width="24">
          </a>
          <a href="https://www.instagram.com/e_vans.autocaravanas/">
            <img src="https://www.e-vans.es/assets/ico-instagram.png" alt="Instagram" width="24">
          </a>
          <a href="https://www.facebook.com/evansautocaravanas">
            <img src="https://www.e-vans.es/assets/ico-facebook.png" alt="Facebook" width="24">
          </a>
        </div>
      </div>
      <div class="body">
        <p>Un saludo y gracias por reservar en <a href="https://www.e-vans.es">e-vans.es</a></p>
      </div>
      <div class="footer">
        <p>
          <a href="mailto:info@e-vans.es">info@e-vans.es</a> · (t) 622 849 302 · 
          <a href="https://www.e-vans.es">www.e-vans.es</a><br>
          Todos los derechos reservados · © {current_year}
        </p>
      </div>
      <div class="disclaimer">
        <p><strong>Responsable:</strong> Villas de Ribes S.L.</p>
        <p><strong>Finalidades:</strong> Gestionar la relación precontractual/contractual entre las partes, así como las comunicaciones vía correo electrónico derivadas de la misma…</p>
        <p><strong>Destinatarios:</strong> Las distintas áreas de nuestra entidad, así como terceros a los que cedamos sus datos…</p>
        <p><strong>Transferencia internacional:</strong> No están previstas.</p>
        <p><strong>Tiempo de conservación:</strong> Se conservarán durante el tiempo necesario para cumplir con la finalidad.</p>
        <p><strong>Derechos:</strong> Tiene derecho a acceder, rectificar y suprimir sus datos. Para más información, consulte nuestra  
        <a href="https://www.e-vans.es/">Política de privacidad</a>.</p>
        <p>Si recibe este mensaje por error, le rogamos nos lo notifique inmediatamente y proceda a su eliminación.</p>
      </div>
    </div>
  </div>
</body>
</html>''',
            "attachPdf": False,
        }

    elif template_name == "payment_received":
        return {
            "subject": f"Pago recibido - Reserva {reservation_code}",
            "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <title>Confirmación de Pago</title>
  <style>
    body, table, td, p {{ margin: 0; padding: 0; }}
    img {{ border: 0; display: block; }}
    a {{ color: inherit; text-decoration: none; }}
    .email-wrapper {{
      width: 100%;
      background: #f1f1f1;
      padding: 20px 0;
      font-family: Arial, sans-serif;
      color: #333;
    }}
    .email-content {{
      max-width: 600px;
      margin: 0 auto;
      background: #fff;
      border-radius: 4px;
      overflow: hidden;
    }}
    .header {{
      background: #e6e6e6;
      padding: 12px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}
    .header .logo img {{
      max-height: 40px;
    }}
    .header .contact {{
      text-align: right;
      font-size: 14px;
      line-height: 1.4;
    }}
    .header .contact a {{
      color: #C72C55;
    }}
    .body {{
      padding: 20px;
      line-height: 1.6;
      font-size: 14px;
    }}
    .body p {{
      margin-bottom: 12px;
    }}
    .body strong {{
      color: #C72C55;
    }}
    .reserve-table {{
      width: 100%;
      border-collapse: collapse;
      margin: 0 20px 0 20px;
      font-size: 14px;
    }}
    .reserve-table th {{
      padding: 8px 12px;
      background: #f9f9f9;
      color: #C72C55;
      text-align: left;
      font-size: 16px;
    }}
    .reserve-table td {{
      padding: 6px 12px;
    }}
    .reserve-table .label {{ width: 70%; }}
    .reserve-table .value {{ width: 30%; text-align: right; }}
    .reserve-table .total-row .label {{ font-weight: bold; }}
    .reserve-table .total-row .value {{ font-weight: bold; }}
    .reserve-table .discount {{ color: #C72C55; font-style: italic; }}
    .reserve-table .extras-detail {{ padding: 6px 12px; font-size: 13px; color: #555; background: #fdf2f7; }}
    .pending-bar {{
      background: #C72C55;
      color: #fff;
      text-align: center;
      font-size: 16px;
      padding: 12px;
      margin: 20px 0;
    }}
    .pending-bar strong {{
      font-size: 18px;
    }}
    .pending-note {{
      font-size: 12px;
      color: #666;
      margin: 10px 20px 0 20px;
      text-align: center;
    }}
    .footer {{
      background: #C72C55;
      color: #fff;
      text-align: center;
      font-size: 14px;
      padding: 16px;
    }}
    .footer a {{
      color: #fff;
      text-decoration: none;
    }}
    .disclaimer {{
      padding: 15px 20px;
      font-size: 10px;
      color: #666;
      line-height: 1.4;
    }}
    .disclaimer strong {{ color: #333; }}
  </style>
</head>
<body>
  <div class="email-wrapper">
    <div class="email-content">
      <div class="header">
        <div class="logo">
          <img src="https://www.e-vans.es/assets/logo.png" alt="e-Vans">
        </div>
        <div class="contact">
          <strong>autocaravanas</strong>, alquiler y venta<br>
          (t) 622 849 302 · <a href="https://www.e-vans.es">www.e-vans.es</a>
        </div>
      </div>
      <div class="body">
        <p>Estimado {driver_name},</p>
        <p>Te escribimos en relación a los datos de tu reserva <strong>{reservation_code}</strong>.</p>
        <p>Te confirmo que hemos recibido el ingreso de <strong>{payment_amount} €</strong>.<br>
           Recuerda subir tus documentos y datos si no lo hubieras hecho aún.</p>
      </div>
      <table class="reserve-table">
        <tr>
          <th colspan="2">AUTOCARAVANA</th>
        </tr>
        <tr>
          <td colspan="2">
            <strong>Modelo:</strong> {vehicle_model} / <strong>Matrícula:</strong> {vehicle_license_plate} / <strong>Delegación:</strong> {delegation_name}<br>
            <strong>Fechas:</strong> del {start_date} al {end_date}
          </td>
        </tr>
        <tr>
          <th colspan="2">CONCEPTOS</th>
        </tr>
        {concept_rows}
      </table>
      <div class="pending-bar">
        Cantidad pendiente de pagar <strong>{pending_amount} €</strong>*
      </div>
      {pending_note_html}
      <div class="body">
        <p>Te recomiendo leer también las condiciones del alquiler si no lo has hecho:
        <a href="http://www.e-vans.es/condiciones-alquiler/">Condiciones de alquiler</a></p>
        <p>Desde ahí podrás descargarte una copia del contrato de alquiler y los archivos para contratar el seguro de cancelación...</p>
        <p>No te olvides de enviarme por mail copia de tu DNI y carnet de conducir, si aún no lo hubieras enviado, ambos documentos por las dos caras.</p>
        <p>Un saludo y gracias por reservar en <a href="https://www.e-vans.es">e-vans.es</a></p>
      </div>
      <div class="footer">
        <p>
          <a href="mailto:info@e-vans.es">info@e-vans.es</a> · (t) 622 849 302 · 
          <a href="https://www.e-vans.es">www.e-vans.es</a><br>
          Todos los derechos reservados · © {current_year}
        </p>
      </div>
      <div class="disclaimer">
        <p><strong>Responsable:</strong> Villas de Ribes S.L.</p>
        <p><strong>Finalidades:</strong> Gestionar la relación precontractual/contractual y las comunicaciones derivadas…</p>
        <p><strong>Destinatarios:</strong> Las distintas áreas de nuestra entidad y terceros colaboradores…</p>
        <p><strong>Transferencia internacional:</strong> No están previstas.</p>
        <p><strong>Tiempo de conservación:</strong> Durante el tiempo necesario para la finalidad.</p>
        <p><strong>Derechos:</strong> Acceso, rectificación y supresión. Consulte nuestra 
        <a href="https://www.e-vans.es/">Política de privacidad</a>.</p>
        <p>Si recibe este mensaje por error, notifíquenos e elimínelo.</p>
      </div>
    </div>
  </div>
</body>
</html>''',
            "attachPdf": False,
        }

    elif template_name == "deposit_return_survey":
        return {
            "subject": f"Cuéntanos tu experiencia - Reserva {reservation_code}",
            "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>Email e-Vans</title>
  <style>
    body {{ margin: 0; padding: 0; background-color: #f4f4f4; }}
    table {{ border-collapse: collapse; }}
    img {{ border: 0; display: block; }}
    a {{ color: #D34A5A; text-decoration: underline; }}
    /* Adaptación móvil */
    @media only screen and (max-width: 620px) {{
      .container {{ width: 100% !important; }}
      .responsive-stack td {{ display: block !important; width: 100% !important; text-align: center !important; }}
      .responsive-stack img {{ margin: 0 auto !important; }}
    }}
  </style>
</head>
<body>
  <table width="100%" bgcolor="#f4f4f4" cellpadding="0" cellspacing="0">
    <tr>
      <td align="center">
        <table class="container" width="600" bgcolor="#ffffff" cellpadding="0" cellspacing="0">
          
          <!-- HEADER -->
          <tr>
            <td style="background-color: #eeeeee; padding: 20px;">
              <table width="100%" cellpadding="0" cellspacing="0" class="responsive-stack">
                <tr>
                  <td align="left">
                    <!-- Logo -->
                    <img src="https://www.e-vans.es/assets/logo.png" alt="Autocaravanas e-Vans" width="120">
                  </td>
                  <td align="right" style="font-family: Arial, sans-serif; font-size: 14px; color: #333333;">
                    <p style="margin:0;">autocaravanas, alquiler y venta</p>
                    <p style="margin:5px 0 0 0; color:#D34A5A;">
                      (t) 622 849 302 · 
                      <a href="https://www.e-vans.es" style="color:#D34A5A; text-decoration:none;">www.e-vans.es</a>
                    </p>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          
          <!-- CUERPO -->
          <tr>
            <td style="padding:20px; font-family:Arial, sans-serif; font-size:16px; color:#333333;">
              <p style="margin:0 0 15px 0;">Estimado {client_full_name},</p>
              <p style="margin:0 0 15px 0;">
                Recibes este email porque <strong>recientemente alquilaste</strong> una de nuestras autocaravanas, con la referencia de reserva <strong>{reservation_code}</strong>.
              </p>
              <p style="margin:0 0 15px 0;">
                Queremos mejorar, por lo que te invitamos a contarnos cómo fue tu experiencia 
                <a href="https://www.e-vans.es/encuesta?ref={reservation_code}" style="font-weight:bold;">aquí</a> 
                o en 
                <a href="https://www.e-vans.es/encuesta?ref={reservation_code}" style="font-weight:bold;">este enlace</a>.
              </p>
            </td>
          </tr>
          
          <!-- REDES SOCIALES -->
          <tr>
            <td align="center" style="padding:10px;">
              <table cellpadding="0" cellspacing="0">
                <tr>
                  <td style="padding:0 10px;"><a href="https://www.tiktok.com/@evansautocaravanas"><img src="https://www.e-vans.es/assets/ico-tiktok.png" alt="TikTok" width="24"></a></td>
                  <td style="padding:0 10px;"><a href="https://www.instagram.com/e_vans.autocaravanas/"><img src="https://www.e-vans.es/assets/ico-instagram.png" alt="Instagram" width="24"></a></td>
                  <td style="padding:0 10px;"><a href="https://www.facebook.com/evansautocaravanas"><img src="https://www.e-vans.es/assets/ico-facebook.png" alt="Facebook" width="24"></a></td>
                </tr>
              </table>
            </td>
          </tr>
          
          <!-- FOOTER PRINCIPAL -->
          <tr>
            <td style="background-color:#D34A5A; padding:20px; text-align:center;">
              <p style="margin:0; font-family:Arial, sans-serif; font-size:14px; color:#ffffff;">
                info@e-vans.es · (t) 622 849 302 · www.e-vans.es
              </p>
              <p style="margin:5px 0 0 0; font-family:Arial, sans-serif; font-size:14px; color:#ffffff;">
                Todos los derechos reservados · © {current_year}
              </p>
            </td>
          </tr>
          
          <!-- TEXTO LEGAL -->
          <tr>
            <td style="padding:20px; font-family:Arial, sans-serif; font-size:10px; color:#666666; line-height:14px;">
              <p style="margin:0;">
                <strong>Responsable:</strong> Villas de Ribes S.L. 
                <strong>Finalidades:</strong> Gestionar la relación precontractual/contractual entre las partes...
              </p>
              <p style="margin:10px 0 0 0;">
                <strong>Destinatarios:</strong> Los destinatarios de sus datos serán...
                <strong>Transferencia internacional:</strong> No están previstas...
                <strong>Tiempo de conservación:</strong> Se conservarán...
                <strong>Derechos:</strong> Tiene derecho a acceder...
                Consulte nuestra política de privacidad en 
                <a href="https://www.e-vans.es/" style="color:#666666; text-decoration:underline;">
                  https://www.e-vans.es/
                </a>.
                Si ha recibido este mensaje por error, por favor notifíquelo y elimínelo.
              </p>
            </td>
          </tr>
          
        </table>
      </td>
    </tr>
  </table>
</body>
</html>''',
            "attachPdf": False,
        }

    # 🔍 DEBUG ADICIONAL PARA VERIFICAR LA LÓGICA APLICADA
    print(f"✅ LÓGICA APLICADA:")
    print(f"   📊 Porcentaje a pagar: {payment_percentage}%")
    print(f"   💳 Método de pago: {payment_method_text}")
    print(f"   🎯 Condición aplicada: {'Más de 15 días' if days_until_reservation > 15 else 'Menos o igual a 15 días'}")
    print(f"   🔍 Evaluación: {days_until_reservation} > 15 = {days_until_reservation > 15}")
    print(f"   💻 Método original: '{deposit_payment_method}'")
    print(f"   📝 Instrucciones (sin reemplazar): {payment_instructions[:100]}...")
    print("-" * 60)

    # Manejar plantillas de finalización
    if template_name in ["reservation_deposit_returned", "reservation_cancelled"]:
        reservation_code = reservation.get("reservation_code", "N/A")
        
        if template_name == "reservation_deposit_returned":
            google_review_url = reservation.get("google_review_url", "#")
            subject = "¡Gracias por viajar con E-vans! Cuéntanos tu experiencia"
            html_content = f"""
                <p>Estimado/a {driver_name},</p>
                <p>Recibes este email porque recientemente alquilaste una de nuestras autocaravanas, con la referencia de reserva <strong>{reservation_code}</strong>.</p>
                <p>Queremos mejorar, por lo que te invitamos a contarnos cómo fue tu experiencia <a href="{google_review_url}">haciendo clic aquí</a>.</p>
                <p>Además, si nos sigues en nuestras RRSS tendrás acceso a ofertas exclusivas.</p>
                <p>¡Gracias por tu tiempo y esperamos verte pronto!</p>
            """
        else: # reservation_cancelled
            subject = f"Confirmación de anulación de reserva: {reservation_code}"
            html_content = f"""
                <p>Estimado/a {driver_name},</p>
                <p>Le confirmamos que su reserva con código <strong>{reservation_code}</strong> ha sido anulada correctamente.</p>
                <p>Si tiene alguna pregunta, no dude en ponerse en contacto con nosotros.</p>
            """

        # Envolvemos el contenido en la plantilla base
        # La función get_base_template no es necesaria, ya que el resto del código construye el HTML completo.
        # Asumimos que la plantilla base se aplica fuera o que este es el contenido completo.
        # Por ahora, simplemente devolvemos un diccionario con el subject y el html.
        # Si se necesita la plantilla completa, hay que construirla aquí.
        # NOTA: Por ahora, para mantenerlo simple, solo devolveré el contenido.
        # Si el correo llega sin formato, necesitaremos construir el HTML completo aquí.
        
        # Re-creando la estructura completa del correo para estas plantillas.
        full_html = build_full_html_template(subject, html_content, reservation.get("logo_url", "https://i.imgur.com/Lp6J10V.png"))

        return {"subject": subject, "html": full_html}

    elif template_name == "payment_reminder":
        pending_amount_str = format_to_spanish_currency(reservation.get("pending_amount", "0.00"))
        total_price_str = format_to_spanish_currency(reservation.get("total_price_with_vat", "0.00"))
        deposit_amount_str = format_to_spanish_currency(reservation.get("deposit_amount", "0.00"))

        subject = f"Recordatorio de pago para tu reserva {reservation_code}"
        html_content = f"""
            <p>Estimado/a {driver_name},</p>
            <p>Te escribimos en relación con los datos de tu reserva (<strong>{reservation_code}</strong>).</p>
            <p>Te recordamos que el total de la reserva deberá estar abonada como muy tarde 15 días antes del inicio de tu alquiler.</p>
            <p>Puede realizar el segundo pago:</p>
            <ul style="list-style-type:- ' '; padding-left: 20px;">
                <li><strong>TRANSFERENCIA BANCARIA</strong>, indicando en el concepto el número de reserva.</li>
                <li><strong>EN LA WEB</strong>, en el apartado de "Mis reservas", y clicando en "Realizar pago".</li>
            </ul>
            <p>Te adjuntamos el resumen de tu reserva:</p>

            <div class="details-box" style="background-color: #f9f9f9; padding: 15px; border: 1px solid #eeeeee; border-radius: 4px; margin-bottom: 20px;">
                <h3 style="margin-top: 0; margin-bottom: 10px; color: #003366;">AUTOCARAVANA</h3>
                <p style="margin:0;">{vehicle_model_plate} / Delegación {delegation_name}</p>
                <p style="margin:0;">Fechas: del {formatted_start_date_display} al {formatted_end_date_display}</p>
            </div>

            <div class="details-table" style="width: 100%; margin-bottom: 20px;">
                <h4 style="margin-top: 0; margin-bottom: 5px; color: #003366;">CONCEPTOS</h4>
                <table role="presentation" style="width: 100%; border-collapse: collapse;">
                    <tr><td style="padding: 8px; border-bottom: 1px solid #eeeeee;">IMPORTE ALQUILER (Base + Extras):</td><td style="text-align: right; padding: 8px; border-bottom: 1px solid #eeeeee;">{total_price_str} €</td></tr>
                    <tr class="total-row"><td style="font-weight: bold; font-size: 1.1em; color: #003366; padding: 8px;">FIANZA</td><td style="text-align: right; font-weight: bold; font-size: 1.1em; color: #003366; padding: 8px;">{deposit_amount_str} €</td></tr>
                </table>
            </div>

            <div class="important-note" style="background-color: #fff3cd; border-left: 4px solid #ffeeba; color: #856404; padding: 15px; margin-bottom: 20px;">
                Cantidad pendiente de pagar <strong>{pending_amount_str}€*</strong>
            </div>

            <p>Un saludo y gracias por reservar en e-vans.es</p>
            <p>Te recomiendo leer también las condiciones del alquiler si no lo has hecho. Las tienes pinchando en el siguiente enlace: <a href="http://www.e-vans.es/condiciones-alquiler/">http://www.e-vans.es/condiciones-alquiler/</a></p>
            <p>Desde ahí podrás descargarte una copia del contrato de alquiler y descargarte los archivos para contratar el seguro de cancelación. Este seguro se contrataría a través de Zalba Caldú y tendría que ser contratado el mismo día de la recepción de este correo de confirmación de la reserva.</p>
            <p>Mis compañeros de la delegación se pondrán en contacto con vosotros el día anterior a la recogida del vehículo, no es necesario que nos llames para decirnos la hora de recogida, la puedes concretar con ellos cuando os llamen y también preguntarles las dudas de última hora respecto a lo que llevar.</p>
        """

        full_html = build_full_html_template(subject, html_content, reservation.get("logo_url", "https://i.imgur.com/Lp6J10V.png"))

        return {"subject": subject, "html": full_html}

    # Plantilla por defecto
    subject_start_date = start_date_raw if start_date_raw else "N/A"
    subject_end_date = end_date_raw if end_date_raw else "N/A"
    return {
        "subject": f"Notificación de E-vans: Reserva {reservation_code}",
        "html": f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta http-equiv="Content-Type" content="text/html; charset=UTF-8" />
    <title>Notificación de Reserva</title>
    <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
    {common_styles}
</head>
<body style="margin: 0; padding: 0; background-color: #f4f4f4;">
    <table role="presentation" align="center" border="0" cellpadding="0" cellspacing="0" width="100%" style="max-width: 600px;" class="email-container">
        <tr>
            <td>
                <div class="header-banner">
                    <img src="{url_logo_evans}" alt="Autocaravanas VANS Logo"/>
                </div>
            </td>
        </tr>
        <tr>
            <td class="content-padding">
    <h2>Notificación de Reserva</h2>
                <p>Estimado/a {driver_name},</p>
                <p>Se ha registrado una actividad relacionada con su reserva {reservation_code} ({subject_start_date} al {subject_end_date}) para el vehículo {vehicle_model_plate}.</p>
                <p>Por favor, revise su panel de cliente o póngase en contacto con nosotros si tiene alguna duda.</p>
                 <p style="text-align:center; margin-top:25px;">
                    <a href="[URL_AL_PANEL_DE_USUARIO]" class="button-link">Ir a Mis Reservas</a>
                </p>
            </td>
        </tr>
        <tr>
            <td class="footer-content">
                Atentamente, el equipo de Autocaravanas VANS.<br/>[URL_TU_WEB]
            </td>
        </tr>
    </table>
</body>
</html>''',
        "attachPdf": False,
    }

def build_full_html_template(subject, content, logo_url="https://i.imgur.com/Lp6J10V.png"):
    """
    Función para construir plantillas HTML completas con header, footer y estilos.
    """
    return f"""
    <!DOCTYPE html>
    <html lang="es">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>{subject}</title>
        <style>
            body {{ margin: 0; padding: 0; background-color: #f4f4f4; font-family: Arial, sans-serif; }}
            .email-container {{ width: 100%; max-width: 600px; margin: 20px auto; background-color: #ffffff; border: 1px solid #dddddd; border-radius: 8px; overflow: hidden; }}
            .header-banner {{ background-color: #003366; padding: 20px; text-align: center; }}
            .header-banner img {{ max-width: 180px; height: auto; }}
            .content {{ padding: 20px 30px; color: #333333; line-height: 1.6; }}
            .footer {{ background-color: #f0f0f0; padding: 20px; text-align: center; font-size: 12px; color: #777777; }}
        </style>
    </head>
    <body>
        <div class="email-container">
            <div class="header-banner">
                <img src="{logo_url}" alt="e-VANS Logo">
            </div>
            <div class="content">
                {content}
            </div>
            <div class="footer">
                <p>&copy; {datetime.now().year} e-VANS. Todos los derechos reservados.</p>
                <p>autocaravanas, alquiler y venta | (t) 622 849 302 | www.e-vans.es</p>
            </div>
        </div>
    </body>
    </html>
    """

def send_reservation_modified_email(reservation):
    """
    Envía emails de notificación de modificación de reserva al cliente, delegación y central.
    
    Args:
        reservation: Objeto de reserva de Django con todos los datos necesarios
    """
    from utils.resend_email import send_email_with_resend
    from apps.reservations.models import NotificationConfig
    
    results = {
        'client': False,
        'delegation': False,
        'central': False
    }
    
    try:
        
        # Convertir el objeto de reserva a diccionario para usar con get_email_template
        
        # ============ CÁLCULOS DE PRECIOS - SIGUIENDO LÓGICA DEL FRONTEND ============
        from decimal import Decimal
        
        # 1. Obtener descuentos
        coupon_discount = reservation.discount_amount or Decimal('0.00')
        manual_discount = reservation.discount_amount_manual or Decimal('0.00')
        total_discounts = coupon_discount + manual_discount
        
        # 2. Calcular "Precio base (sin descuentos)" - basePriceBeforeDiscounts
        if reservation.original_total_price and reservation.original_total_price > Decimal('0.00'):
            base_price_before_discounts = reservation.original_total_price
        else:
            total_price = reservation.total_price or Decimal('0.00')
            base_price_before_discounts = total_price + total_discounts
        
        # 3. Calcular "IMPORTE ALQUILER (Base)" - netBasePrice (después de descuentos)
        net_base_price = base_price_before_discounts - total_discounts
        if net_base_price < Decimal('0.00'):
            net_base_price = Decimal('0.00')
        
        # 4. Calcular "IMPORTE EXTRAS"
        total_extras = sum([extra.precio for extra in reservation.reservation_extras.all()])
        
        # 5. Calcular "TOTAL RESERVA" (Base + Extras)
        total_reservation_amount = net_base_price + total_extras
        
        reservation_data = {
            'driver_name': reservation.driver_name,
            'client_full_name': getattr(reservation, 'client_full_name', reservation.driver_name),
            'start_date': reservation.start_date.isoformat() if reservation.start_date else '',
            'end_date': reservation.end_date.isoformat() if reservation.end_date else '',
            'reservation_code': reservation.code,
            'vehicle_model': reservation.vehicle.vehicle_model if reservation.vehicle else 'Vehículo no especificado',
            'vehicle_license_plate': reservation.vehicle.license_plate if reservation.vehicle else '',
            'vehicle_model_plate': f"{reservation.vehicle.vehicle_model} - {reservation.vehicle.license_plate}" if reservation.vehicle else 'Vehículo no especificado',
            'delegation_name': reservation.vehicle.delegation.name if (reservation.vehicle and reservation.vehicle.delegation) else 'Delegación no especificada',
            
            # Precios calculados según lógica del frontend
            'original_total_price': str(base_price_before_discounts),  # Precio base SIN descuentos
            'manual_discount': str(manual_discount),  # Descuento manual
            'coupon_discount': str(coupon_discount),  # Descuento cupón
            'coupon_code': reservation.discount_coupon_code or '',
            'subtotal': str(net_base_price),  # IMPORTE ALQUILER (Base) - después de descuentos
            'extras_amount': str(total_extras),  # EXTRAS
            'total_price': str(total_reservation_amount),  # TOTAL RESERVA (Base + Extras)
            'total_price_with_vat': str(total_reservation_amount),  # Mismo que total_price (legacy)
            'deposit_amount': str(reservation.deposit_amount) if hasattr(reservation, 'deposit_amount') else '0.00',
            
            'deposit_payment_method': reservation.deposit_payment_method if hasattr(reservation, 'deposit_payment_method') else 'tpv',
            'reservation_date': reservation.created_at.strftime('%d-%m-%Y') if reservation.created_at else '',
            'created_at': reservation.created_at.isoformat() if reservation.created_at else '',
            'logo_url': 'https://i.imgur.com/Lp6J10V.png',
            'delegation_pdf_instructions': getattr(reservation.vehicle.delegation, 'pdf_instructions', '#') if (reservation.vehicle and reservation.vehicle.delegation) else '#',
            'vehicle_pdf_instruction': getattr(reservation.vehicle, 'url_pdf_instruction', '#') if reservation.vehicle else '#',
            'pdf_consejos_alquiler_url': '#',
        }
        
        # Generar el template de modificación (usando el template 'confirm' como base)
        email_data = get_email_template('confirm', reservation_data)
        
        # Modificar el subject para indicar que es una modificación
        subject = f"MODIFICACIÓN de tu reserva e-VANS: {reservation.code}"
        
        # Modificar el contenido del email para indicar que es una modificación
        modified_html = email_data['html'].replace(
            'estos son los datos de <strong>TU RESERVA</strong>:',
            'tu reserva ha sido <strong>MODIFICADA</strong>. Estos son los nuevos datos:'
        ).replace(
            'Confirmación de TU RESERVA e-VANS:',
            'MODIFICACIÓN de tu reserva e-VANS:'
        )
        
        # 1. Enviar al cliente
        if reservation.user and reservation.user.email:
            try:
                response = send_email_with_resend(
                    to_email=reservation.user.email,
                    subject=subject,
                    html_content=modified_html
                )
                print(f"✅ Email de modificación enviado al CLIENTE ({reservation.user.email}) para la reserva {reservation.code}")
                results['client'] = True
            except Exception as e:
                print(f"❌ Error enviando email de modificación al cliente: {str(e)}")
        else:
            print(f"⚠️ No se pudo enviar email al cliente porque no tiene email configurado")
        
        # 2. Enviar a la delegación
        if reservation.vehicle and reservation.vehicle.delegation and reservation.vehicle.delegation.email:
            try:
                delegation_subject = f"MODIFICACIÓN de reserva: {reservation.code}"
                response = send_email_with_resend(
                    to_email=reservation.vehicle.delegation.email,
                    subject=delegation_subject,
                    html_content=modified_html
                )
                print(f"✅ Email de modificación enviado a la DELEGACIÓN ({reservation.vehicle.delegation.email}) para la reserva {reservation.code}")
                results['delegation'] = True
            except Exception as e:
                print(f"❌ Error enviando email de modificación a la delegación: {str(e)}")
        else:
            print(f"⚠️ No se pudo enviar email a la delegación porque no tiene email configurado")
        
        # 3. Enviar a la central (pueden ser varios destinatarios)
        central_emails = []
        try:
            central_emails = NotificationConfig.get_notification_emails()
        except Exception as e:
            print(f"No se pudo obtener emails de central desde NotificationConfig: {e}")

        if not central_emails:
            central_emails = ["reservas@e-vans.es"]

        unique_central_emails = {email.strip() for email in central_emails if email}
        if not unique_central_emails:
            print("⚠️ No se pudo enviar email a la central porque no hay emails configurados")
        else:
            for central_email in unique_central_emails:
                try:
                    central_subject = f"MODIFICACIÓN de reserva: {reservation.code}"
                    response = send_email_with_resend(
                        to_email=central_email,
                        subject=central_subject,
                        html_content=modified_html
                    )
                    print(f"✅ Email de modificación enviado a la CENTRAL ({central_email}) para la reserva {reservation.code}")
                    results['central'] = True
                except Exception as e:
                    print(f"❌ Error enviando email de modificación a la central ({central_email}): {str(e)}")
        
        # Retornar True si al menos un email se envió exitosamente
        success = any(results.values())
        if success:
            print(f"✅ Emails de modificación procesados para la reserva {reservation.code}")
            print(f"📊 Resultados: Cliente={results['client']}, Delegación={results['delegation']}, Central={results['central']}")
        
        return success
        
    except Exception as e:
        print(f"❌ Error general enviando emails de modificación para la reserva {reservation.code}: {str(e)}")
        raise e
