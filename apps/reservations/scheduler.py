from apscheduler.schedulers.background import BackgroundScheduler
from django.core.management import call_command
import logging

logger = logging.getLogger(__name__)

def send_payment_reminders_job():
    """
    Job que ejecuta el comando de Django para enviar recordatorios de pago.
    """
    try:
        logger.info("Scheduler: Ejecutando send_payment_reminders...")
        call_command('send_payment_reminders')
        logger.info("Scheduler: send_payment_reminders ejecutado exitosamente.")
    except Exception as e:
        logger.error(f"Scheduler: Error ejecutando send_payment_reminders: {e}", exc_info=True)

def start_scheduler():
    """
    Inicia el planificador de tareas y añade el job de recordatorios.
    """
    scheduler = BackgroundScheduler()
    
    # Ejecuta el job todos los días a las 12:00
    scheduler.add_job(
        send_payment_reminders_job,
        'cron',
        hour=12,
        minute=0,
        id='send_payment_reminders_daily',
        replace_existing=True
    )
    
    scheduler.start()
    logger.info("Planificador de tareas iniciado. Job 'send_payment_reminders' programado para las 12:00 todos los días.") 