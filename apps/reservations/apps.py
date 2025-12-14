from django.apps import AppConfig
import os


class ReservationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.reservations"

    def ready(self):
        # Importar signals
        import apps.reservations.signals

        # Iniciar el scheduler solo en el proceso principal para evitar duplicados
        # y no durante las migraciones o comandos de manage.py que no sean 'runserver'.
        # La variable de entorno RUN_MAIN la pone Django al iniciar el servidor de desarrollo.
        if os.environ.get('RUN_MAIN'):
            from . import scheduler
            scheduler.start_scheduler()
