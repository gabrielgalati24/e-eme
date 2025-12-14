from django.core.management.base import BaseCommand
from django.db import transaction
from apps.reservations.models import Reservation
from datetime import timedelta


class Command(BaseCommand):
    help = 'Diagnostica y corrige problemas de cálculo de precios en las reservas'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta sin guardar cambios (solo muestra qué se corregiría)',
        )
        parser.add_argument(
            '--email',
            type=str,
            help='Solo procesar reservas de un usuario específico',
        )
        parser.add_argument(
            '--reservation-id',
            type=int,
            help='Solo procesar una reserva específica',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        user_email = options.get('email')
        reservation_id = options.get('reservation_id')

        self.stdout.write(
            self.style.SUCCESS('🔧 Iniciando diagnóstico de precios de reservas...')
        )
        if dry_run:
            self.stdout.write(self.style.WARNING('MODO DRY-RUN: No se guardarán cambios'))

        # Filtrar reservas
        reservations = Reservation.objects.select_related('user', 'vehicle').all()
        
        if reservation_id:
            reservations = reservations.filter(id=reservation_id)
        elif user_email:
            reservations = reservations.filter(user__email=user_email)

        total_reservations = reservations.count()
        problematic_reservations = 0
        fixed_reservations = 0

        self.stdout.write(f'📊 Total de reservas a procesar: {total_reservations}')
        self.stdout.write('')

        with transaction.atomic():
            for reservation in reservations:
                # Diagnóstico del cálculo actual
                current_days = (reservation.end_date - reservation.start_date).days
                correct_days = (reservation.end_date - reservation.start_date).days + 1  # Incluir día de inicio
                
                # Calcular precio correcto (asumiendo que no tienen precios personalizados)
                current_calculated_price = float(reservation.daily_price) * current_days
                correct_calculated_price = float(reservation.daily_price) * correct_days
                
                stored_price = float(reservation.total_price)
                
                # Diagnosticar si hay problema
                has_price_problem = (
                    abs(stored_price - correct_calculated_price) > 0.01 and  # Diferencia mayor a 1 centavo
                    abs(stored_price - current_calculated_price) < 0.01      # Pero coincide con el cálculo incorrecto
                )
                
                if has_price_problem:
                    problematic_reservations += 1
                    
                    self.stdout.write(
                        self.style.HTTP_INFO(f'🔍 Reserva: {reservation.code} (ID: {reservation.id})')
                    )
                    self.stdout.write(f'   📅 Fechas: {reservation.start_date} al {reservation.end_date}')
                    self.stdout.write(f'   📊 Días (método incorrecto): {current_days}')
                    self.stdout.write(f'   📊 Días (método correcto): {correct_days}')
                    self.stdout.write(f'   💰 Precio diario: {reservation.daily_price}€')
                    self.stdout.write(f'   💰 Precio almacenado: {stored_price}€')
                    self.stdout.write(f'   💰 Precio calculado (incorrecto): {current_calculated_price}€')
                    self.stdout.write(f'   💰 Precio calculado (correcto): {correct_calculated_price}€')
                    
                    if not dry_run:
                        # Corregir el precio
                        old_price = reservation.total_price
                        reservation.total_price = correct_calculated_price
                        reservation.save(update_fields=['total_price'])
                        
                        self.stdout.write(
                            self.style.SUCCESS(f'   ✅ Corregido: {old_price}€ → {correct_calculated_price}€')
                        )
                        fixed_reservations += 1
                    else:
                        self.stdout.write(
                            self.style.WARNING(f'   ⚠️  Se corregiría: {stored_price}€ → {correct_calculated_price}€')
                        )
                    
                    self.stdout.write('')

            # Si es dry-run, hacer rollback
            if dry_run:
                transaction.set_rollback(True)

        # Resumen final
        self.stdout.write('=' * 60)
        self.stdout.write(self.style.SUCCESS('RESUMEN DEL DIAGNÓSTICO:'))
        self.stdout.write(f'📊 Total de reservas procesadas: {total_reservations}')
        self.stdout.write(f'⚠️  Reservas con problemas de precio: {problematic_reservations}')
        
        if dry_run:
            self.stdout.write(
                self.style.WARNING(f'🔧 Reservas que se corregirían: {problematic_reservations}')
            )
            self.stdout.write('Para aplicar las correcciones, ejecuta el comando sin --dry-run')
        else:
            self.stdout.write(
                self.style.SUCCESS(f'✅ Reservas corregidas: {fixed_reservations}')
            )

        self.stdout.write('=' * 60)
        
        # Explicación del problema
        if problematic_reservations > 0:
            self.stdout.write('')
            self.stdout.write(self.style.HTTP_INFO('🔍 EXPLICACIÓN DEL PROBLEMA:'))
            self.stdout.write('El método (end_date - start_date).days calcula la DIFERENCIA entre fechas,')
            self.stdout.write('no incluye el día de inicio. Para una reserva del 17 al 19 de junio:')
            self.stdout.write('- Método incorrecto: (19-17).days = 2 días')
            self.stdout.write('- Método correcto: (19-17).days + 1 = 3 días (17, 18, 19)')
            self.stdout.write('')
            self.stdout.write('Esto causa que el precio calculado sea menor al correcto.')
            
        elif total_reservations > 0:
            self.stdout.write('')
            self.stdout.write(
                self.style.SUCCESS('🎉 ¡No se encontraron problemas de cálculo de precios!')
            ) 