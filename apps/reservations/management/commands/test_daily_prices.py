from django.core.management.base import BaseCommand
from apps.reservations.models import Reservation, ReservationDailyPrice
from datetime import datetime, timedelta


class Command(BaseCommand):
    help = 'Prueba el sistema de precios diarios para una reserva específica'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reservation-id',
            type=int,
            required=True,
            help='ID de la reserva a probar',
        )
        parser.add_argument(
            '--test-custom-prices',
            action='store_true',
            help='Activar precios personalizados de prueba',
        )
        parser.add_argument(
            '--disable-custom-prices',
            action='store_true',
            help='Desactivar precios personalizados',
        )

    def handle(self, *args, **options):
        reservation_id = options['reservation_id']
        test_custom = options['test_custom_prices']
        disable_custom = options['disable_custom_prices']

        try:
            reservation = Reservation.objects.get(id=reservation_id)
        except Reservation.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'❌ Reserva {reservation_id} no encontrada'))
            return

        self.stdout.write(
            self.style.SUCCESS(f'🔧 PRUEBA: Precios diarios de reserva {reservation.id}')
        )
        self.stdout.write('=' * 80)

        # Mostrar estado inicial
        self.show_reservation_status(reservation)

        if disable_custom:
            # Desactivar precios personalizados
            self.stdout.write('\n🔄 DESACTIVANDO precios personalizados...')
            ReservationDailyPrice.objects.filter(reservation=reservation).delete()
            reservation.custom_daily_prices = False
            
            # Recalcular precio total con el precio estándar
            days = (reservation.end_date - reservation.start_date).days + 1
            reservation.total_price = float(reservation.daily_price) * days
            reservation.save(update_fields=['custom_daily_prices', 'total_price'])
            
            self.stdout.write(self.style.SUCCESS('✅ Precios personalizados desactivados'))
            self.show_reservation_status(reservation)

        elif test_custom:
            # Activar precios personalizados de prueba
            self.stdout.write('\n🔄 ACTIVANDO precios personalizados de prueba...')
            
            # Eliminar precios anteriores
            ReservationDailyPrice.objects.filter(reservation=reservation).delete()
            
            # Crear precios de prueba para cada día
            total_price = 0
            current_date = reservation.start_date
            day_count = 1
            
            while current_date <= reservation.end_date:  # Incluir end_date para modelo inclusivo
                # Precio de prueba: día 1 = 5€, día 2 = 7€, etc.
                test_price = 5.0 + (day_count - 1) * 2
                
                ReservationDailyPrice.objects.create(
                    reservation=reservation,
                    date=current_date,
                    price=test_price
                )
                
                total_price += test_price
                self.stdout.write(f'   📅 {current_date}: {test_price}€')
                
                current_date += timedelta(days=1)
                day_count += 1
            
            # Actualizar la reserva
            reservation.custom_daily_prices = True
            reservation.total_price = total_price
            reservation.save(update_fields=['custom_daily_prices', 'total_price'])
            
            self.stdout.write(self.style.SUCCESS('✅ Precios personalizados activados'))
            self.show_reservation_status(reservation)

        self.stdout.write('\n✅ PRUEBA COMPLETADA')
        self.stdout.write('=' * 80)

    def show_reservation_status(self, reservation):
        """Muestra el estado actual de la reserva"""
        days = (reservation.end_date - reservation.start_date).days + 1
        
        self.stdout.write(f'\n📊 ESTADO ACTUAL:')
        self.stdout.write(f'   Fechas: {reservation.start_date} al {reservation.end_date}')
        self.stdout.write(f'   Días: {days}')
        self.stdout.write(f'   Precio diario base: {reservation.daily_price}€')
        self.stdout.write(f'   Precio total: {reservation.total_price}€')
        self.stdout.write(f'   Precios personalizados: {"Sí" if reservation.custom_daily_prices else "No"}')
        
        if reservation.custom_daily_prices:
            daily_prices = ReservationDailyPrice.objects.filter(reservation=reservation)
            self.stdout.write(f'   Precios por día:')
            for dp in daily_prices:
                self.stdout.write(f'     📅 {dp.date}: {dp.price}€') 