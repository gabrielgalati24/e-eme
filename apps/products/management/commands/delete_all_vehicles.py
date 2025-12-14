from django.core.management.base import BaseCommand
from django.db import transaction
from apps.products.models import Vehicle


class Command(BaseCommand):
    """
    Comando de Django para eliminar todos los vehículos de la base de datos.
    Para ejecutar, usa: python manage.py delete_all_vehicles --confirm
    """

    help = "Elimina todos los vehículos de la base de datos. Requiere confirmación."

    def add_arguments(self, parser):
        """
        Añade el argumento --confirm para evitar ejecuciones accidentales.
        """
        parser.add_argument(
            "--confirm",
            action="store_true",
            dest="confirm",
            help="Confirma que quieres eliminar todos los vehículos.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        """
        Lógica del comando.
        """
        if not options["confirm"]:
            self.stdout.write(
                self.style.WARNING(
                    "Esta operación eliminará TODOS los vehículos de forma permanente. "
                    "Para confirmar, ejecuta el comando con la opción --confirm."
                )
            )
            return

        self.stdout.write(
            self.style.NOTICE("Procediendo a eliminar todos los vehículos...")
        )

        try:
            vehicle_count, _ = Vehicle.objects.all().delete()
            self.stdout.write(
                self.style.SUCCESS(
                    f"Se han eliminado {vehicle_count} vehículos exitosamente."
                )
            )
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"Ocurrió un error al eliminar los vehículos: {e}")
            ) 