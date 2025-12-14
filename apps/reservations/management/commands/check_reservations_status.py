from django.core.management.base import BaseCommand
from django.db.models import Count, Q
from apps.reservations.models import Reservation
from apps.users.models import CustomUser


class Command(BaseCommand):
    help = 'Verifica el estado actual de las reservas (usuario, delegación, etc.)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--detailed',
            action='store_true',
            help='Muestra información detallada de las reservas sin usuario',
        )

    def handle(self, *args, **options):
        detailed = options['detailed']
        
        self.stdout.write("🔍 Verificando estado de las reservas...")
        
        # Conteo general
        total_reservations = Reservation.objects.count()
        self.stdout.write(f"📊 Total de reservas: {total_reservations}")
        
        # Reservas con y sin usuario
        with_user = Reservation.objects.filter(user__isnull=False).count()
        without_user = Reservation.objects.filter(user__isnull=True).count()
        
        self.stdout.write(f"👤 Reservas CON usuario: {with_user}")
        self.stdout.write(f"❌ Reservas SIN usuario: {without_user}")
        
        # Reservas importadas (con old_id)
        imported_total = Reservation.objects.filter(old_id__isnull=False).count()
        imported_with_user = Reservation.objects.filter(old_id__isnull=False, user__isnull=False).count()
        imported_without_user = Reservation.objects.filter(old_id__isnull=False, user__isnull=True).count()
        
        self.stdout.write(f"\n📥 Reservas IMPORTADAS (old_id):")
        self.stdout.write(f"  - Total importadas: {imported_total}")
        self.stdout.write(f"  - Con usuario: {imported_with_user}")
        self.stdout.write(f"  - Sin usuario: {imported_without_user}")
        
        # Verificar usuario objetivo
        target_email = 'zgabrielgalati@gmail.com'
        try:
            user = CustomUser.objects.get(email=target_email)
            user_reservations = Reservation.objects.filter(user=user).count()
            self.stdout.write(f"\n👤 Usuario {target_email}:")
            self.stdout.write(f"  - Existe: ✅")
            self.stdout.write(f"  - Reservas asignadas: {user_reservations}")
        except CustomUser.DoesNotExist:
            self.stdout.write(f"\n❌ Usuario {target_email} NO EXISTE")
        
        # Resumen por delegación
        self.stdout.write("\n🏢 Resumen por delegación:")
        delegation_summary = (
            Reservation.objects.select_related('vehicle__delegation')
            .values('vehicle__delegation__name')
            .annotate(
                total=Count('id'),
                with_user=Count('id', filter=Q(user__isnull=False)),
                without_user=Count('id', filter=Q(user__isnull=True))
            )
            .order_by('-total')
        )
        
        for item in delegation_summary:
            delegation_name = item['vehicle__delegation__name'] or 'Sin delegación'
            self.stdout.write(
                f"  - {delegation_name}: {item['total']} total "
                f"({item['with_user']} con usuario, {item['without_user']} sin usuario)"
            )
        
        # Información detallada si se solicita
        if detailed and without_user > 0:
            self.stdout.write("\n📋 Reservas SIN usuario (detalladas):")
            
            reservations_without_user = (
                Reservation.objects.filter(user__isnull=True)
                .select_related('vehicle__delegation')
                .order_by('-created_at')[:10]
            )
            
            for reservation in reservations_without_user:
                vehicle_info = f"{reservation.vehicle.vehicle_model} - {reservation.vehicle.license_plate}"
                delegation_info = reservation.vehicle.delegation.name if reservation.vehicle.delegation else "Sin delegación"
                old_id_info = f" (old_id: {reservation.old_id})" if reservation.old_id else ""
                date_info = f"Fechas: {reservation.start_date} - {reservation.end_date}"
                
                self.stdout.write(
                    f"  - ID: {reservation.id}, Código: {reservation.code}{old_id_info}"
                )
                self.stdout.write(f"    Vehículo: {vehicle_info}")
                self.stdout.write(f"    Delegación: {delegation_info}")
                self.stdout.write(f"    {date_info}")
                self.stdout.write(f"    Estado: {reservation.get_status_display()}")
                self.stdout.write("")
            
            if without_user > 10:
                self.stdout.write(f"  ... y {without_user - 10} más")
        
        # Recomendaciones
        self.stdout.write("\n💡 Recomendaciones:")
        if without_user > 0:
            self.stdout.write(f"  - Ejecutar: python manage.py assign_user_to_reservations --dry-run")
            self.stdout.write(f"  - Para aplicar: python manage.py assign_user_to_reservations")
        else:
            self.stdout.write("  - ✅ Todas las reservas tienen usuario asignado")
        
        self.stdout.write("\n✅ Verificación completada") 