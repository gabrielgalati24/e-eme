from django.core.management.base import BaseCommand
from django.db import transaction
from apps.products.models import Vehicle


class Command(BaseCommand):
    """
    Comando de Django para actualizar el sale_price de todos los vehículos a 100.
    Para ejecutar, usa: python manage.py update_sale_price --confirm
    """

    help = "Actualiza el sale_price de todos los vehículos a 100. Requiere confirmación."

    def add_arguments(self, parser):
        """
        Añade el argumento --confirm para evitar ejecuciones accidentales.
        """
        parser.add_argument(
            "--confirm",
            action="store_true",
            dest="confirm",
            help="Confirma que quieres actualizar el sale_price de todos los vehículos.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        """
        Lógica del comando.
        """
        if not options["confirm"]:
            self.stdout.write(
                self.style.ERROR(
                    "Este comando requiere confirmación. Usa --confirm para proceder."
                )
            )
            return

        # Obtener todos los vehículos
        vehicles = Vehicle.objects.all()
        total_vehicles = vehicles.count()

        if total_vehicles == 0:
            self.stdout.write(
                self.style.WARNING("No hay vehículos en la base de datos.")
            )
            return

        self.stdout.write(
            self.style.WARNING(
                f"Se actualizará el sale_price de {total_vehicles} vehículos a 100.00 €"
            )
        )

        try:
            # Actualizar todos los vehículos
            updated_count = vehicles.update(sale_price=100.00)
            
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Se actualizaron {updated_count} vehículos exitosamente."
                )
            )
            
            # Mostrar algunos ejemplos de vehículos actualizados
            sample_vehicles = Vehicle.objects.filter(sale_price=100.00)[:5]
            self.stdout.write(
                self.style.SUCCESS("\nEjemplos de vehículos actualizados:")
            )
            for vehicle in sample_vehicles:
                self.stdout.write(
                    f"- {vehicle.vehicle_model} ({vehicle.license_plate}): sale_price = {vehicle.sale_price} €"
                )
            
            if total_vehicles > 5:
                self.stdout.write(f"... y {total_vehicles - 5} más.")

        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"❌ Error al actualizar vehículos: {str(e)}")
            )
            raise

        self.stdout.write(
            self.style.SUCCESS(
                f"\n🎉 Proceso completado. {updated_count} vehículos tienen ahora sale_price = 100.00 €"
            )
        ) 