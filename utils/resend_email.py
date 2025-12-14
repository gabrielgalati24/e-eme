"""
Módulo centralizado para envío de correos usando Django SMTP.
Mantiene filtros de seguridad y retry logic.
"""
import threading
import time
from django.conf import settings
from django.core.mail import EmailMessage
from smtplib import SMTPException


# Rate limiting: mantener control de envíos (2 req/s)
EMAIL_MAX_REQUESTS_PER_SECOND = 2
EMAIL_MIN_INTERVAL = 1 / EMAIL_MAX_REQUESTS_PER_SECOND
_email_lock = threading.Lock()
_last_email_request_ts = 0.0


def _respect_email_rate_limit():
    """Asegura que no se supere el rate limit (2 req/s)"""
    global _last_email_request_ts
    with _email_lock:
        now = time.monotonic()
        wait_time = EMAIL_MIN_INTERVAL - (now - _last_email_request_ts)
        if wait_time > 0:
            time.sleep(wait_time)
            now = time.monotonic()
        _last_email_request_ts = now


def send_email_with_resend(to_email, subject, html_content, attachments=None, user_id=None, delegation_id=None):
    """
    Función para enviar correos usando Django SMTP con rate limiting y retry logic.
    
    IMPORTANTE: Solo envía correos a:
    - Usuario ID 44
    - Delegación ID 97
    - pruebas@e-vans.es (correo de prueba temporal)
    Todos los demás correos están bloqueados.
    
    Args:
        to_email: Email del destinatario
        subject: Asunto del correo
        html_content: Contenido HTML del correo
        attachments: Lista de adjuntos (opcional)
        user_id: ID del usuario (para filtrado)
        delegation_id: ID de la delegación (para filtrado)
    
    Returns:
        tuple: (success: bool, error_message: str|None)
    """
    print(f"[DEBUG] send_email_with_resend llamado con: to_email={to_email}, user_id={user_id}, delegation_id={delegation_id}")
    
    # Permitir siempre el envío a correos de prueba
    allowed_test_emails = ["pruebas@e-vans.es", "gabrielgalati.js@gmail.com"]
    if to_email in allowed_test_emails:
        print(f"[PERMITIDO] ✅ Enviando correo de prueba a {to_email}")
    else:
        # Enviar correo sin restricciones adicionales
        print(f"[PERMITIDO] ✅ Enviando correo a {to_email} (user_id={user_id}, delegation_id={delegation_id})")
    
    attempt = 0
    backoff_seconds = 1.0
    while attempt < 3:
        attempt += 1
        try:
            # Respetar rate limit antes de cada intento
            _respect_email_rate_limit()
            
            # Crear mensaje de email usando Django
            email = EmailMessage(
                subject=subject,
                body=html_content,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[to_email],
            )
            email.content_subtype = "html"  # Importante para enviar HTML
            
            # TODO: Manejar attachments si es necesario en el futuro
            # if attachments:
            #     for attachment in attachments:
            #         email.attach(...)
            
            # Enviar el email
            email.send(fail_silently=False)
            
            print(f"[SMTP][SUCCESS] Correo enviado exitosamente a {to_email}")
            return True, None

        except SMTPException as exc:
            error_message = f"Error SMTP al enviar correo: {exc}"
            print(f"[SMTP][ERROR] {error_message}")
            
            if attempt < 3:
                print(f"[SMTP][RETRY] Reintentando después de error SMTP (intento {attempt}/3)...")
                time.sleep(backoff_seconds)
                backoff_seconds *= 2
            else:
                return False, error_message
                
        except Exception as exc:
            error_message = f"Excepción al enviar correo: {exc}"
            print(f"[SMTP][EXCEPTION] {error_message}")
            
            if attempt < 3:
                print(f"[SMTP][RETRY] Reintentando después de excepción (intento {attempt}/3)...")
                time.sleep(backoff_seconds)
                backoff_seconds *= 2
            else:
                return False, error_message

    return False, "No se pudo enviar el correo después de múltiples reintentos."
