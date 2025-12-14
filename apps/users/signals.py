from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import CustomUser


@receiver(post_save, sender=CustomUser)
def send_customer_registration_email(sender, instance, created, **kwargs):
    """Envía correo de bienvenida cuando se crea un nuevo cliente usando EmailService."""
    if not created or instance.role != CustomUser.CUSTOMER:
        return

    print(f"[SIGNAL] Encolando email de bienvenida para {instance.email}")

    # Usar el nuevo EmailService unificado
    from apps.reservations.email_service import EmailService
    
    try:
        email_queue = EmailService.send_customer_registration_email(
            user=instance,
            password_hint="La que configuraste al registrarte"
        )
        print(f"[SIGNAL] ✅ Email encolado con ID {email_queue.id} para {instance.email}")
    except Exception as e:
        print(f"[SIGNAL] ❌ Error al encolar email de bienvenida: {e}")
