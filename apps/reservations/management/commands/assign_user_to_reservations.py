from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from apps.reservations.models import Reservation
from apps.users.models import CustomUser


class Command(BaseCommand):
    help = 'Asigna un usuario específico a las reservas que no tienen usuario asignado'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            type=str,
            default='zgabrielgalati@gmail.com',
            help='Email del usuario a asignar a las reservas',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta una simulación sin guardar cambios',
        )
        parser.add_argument(
            '--only-imported',
            action='store_true',
            help='Solo asignar usuario a reservas importadas (con old_id)',
        )

    def handle(self, *args, **options):
        email = options['email']
        dry_run = options['dry_run']
        only_imported = options['only_imported']
        
        self.stdout.write(f"{'[DRY RUN] ' if dry_run else ''}Asignando usuario {email} a reservas...")
        
        # Buscar el usuario
        try:
            user = CustomUser.objects.get(email=email)
            self.stdout.write(f"✅ Usuario encontrado: {user.email} (ID: {user.id})")
        except CustomUser.DoesNotExist:
            raise CommandError(f'Usuario con email "{email}" no existe')

        # Buscar reservas sin usuario
        reservations_query = Reservation.objects.filter(user__isnull=True)
        
        if only_imported:
            reservations_query = reservations_query.filter(old_id__isnull=False)
        
        reservations_to_update = reservations_query.all()
        
        if not reservations_to_update:
            self.stdout.write(self.style.SUCCESS("No hay reservas sin usuario para actualizar"))
            return

        self.stdout.write(f"Encontradas {len(reservations_to_update)} reservas sin usuario")
        
        # Mostrar información de las reservas
        for reservation in reservations_to_update[:5]:  # Mostrar solo las primeras 5
            vehicle_info = f"{reservation.vehicle.vehicle_model} - {reservation.vehicle.license_plate}"
            delegation_info = reservation.vehicle.delegation.name if reservation.vehicle.delegation else "Sin delegación"
            old_id_info = f" (old_id: {reservation.old_id})" if reservation.old_id else ""
            
            self.stdout.write(
                f"  - ID: {reservation.id}, Código: {reservation.code}, "
                f"Vehículo: {vehicle_info}, Delegación: {delegation_info}{old_id_info}"
            )
        
        if len(reservations_to_update) > 5:
            self.stdout.write(f"  ... y {len(reservations_to_update) - 5} más")

        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN - No se realizarán cambios"))
            return

        # Confirmar acción
        confirm = input(f"\n¿Confirmas asignar el usuario {email} a estas {len(reservations_to_update)} reservas? (s/N): ")
        if confirm.lower() != 's':
            self.stdout.write("Operación cancelada")
            return

        # Asignar usuario
        with transaction.atomic():
            updated_count = 0
            for reservation in reservations_to_update:
                reservation.user = user
                reservation.save()
                updated_count += 1
                
                if updated_count % 10 == 0:
                    self.stdout.write(f"Procesadas {updated_count} reservas...")

        self.stdout.write(
            self.style.SUCCESS(
                f"✅ Usuario asignado exitosamente a {updated_count} reservas"
            )
        )
        
        # Mostrar resumen por delegación
        self.stdout.write("\n📊 Resumen por delegación:")
        
        delegations_summary = {}
        for reservation in reservations_to_update:
            delegation_name = reservation.vehicle.delegation.name if reservation.vehicle.delegation else "Sin delegación"
            if delegation_name not in delegations_summary:
                delegations_summary[delegation_name] = 0
            delegations_summary[delegation_name] += 1
        
        for delegation, count in delegations_summary.items():
            self.stdout.write(f"  - {delegation}: {count} reservas") 