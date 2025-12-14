from django.core.management.base import BaseCommand
from django.db import transaction
from datetime import timedelta
from apps.reservations.models import Reservation, SeasonPeriod
from apps.reservations.serializers import ReservationSerializer


class Command(BaseCommand):
    help = 'Revisa y corrige todos los aspectos de precios en las reservas: temporadas, precio diario, precio total'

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
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Mostrar información detallada de cada reserva',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        user_email = options.get('email')
        reservation_id = options.get('reservation_id')
        verbose = options['verbose']

        self.stdout.write(
            self.style.SUCCESS('🔧 Iniciando revisión completa de precios de reservas...')
        )
        if dry_run:
            self.stdout.write(self.style.WARNING('MODO DRY-RUN: No se guardarán cambios'))

        # Filtrar reservas
        reservations = Reservation.objects.select_related('user', 'vehicle', 'vehicle__delegation').all()
        
        if reservation_id:
            reservations = reservations.filter(id=reservation_id)
        elif user_email:
            reservations = reservations.filter(user__email=user_email)

        total_reservations = reservations.count()
        problems_found = {
            'season_type': 0,
            'daily_price': 0,
            'total_price_days': 0,
            'total_price_calculation': 0
        }
        fixed_reservations = 0

        self.stdout.write(f'📊 Total de reservas a procesar: {total_reservations}')
        self.stdout.write('')

        # Crear serializer para usar métodos de cálculo
        serializer = ReservationSerializer()

        with transaction.atomic():
            for reservation in reservations:
                if not reservation.vehicle:
                    if verbose:
                        self.stdout.write(f'⚠️ Reserva {reservation.id}: Sin vehículo asignado, saltando...')
                    continue

                # Información básica
                start_date = reservation.start_date
                end_date = reservation.end_date
                vehicle = reservation.vehicle
                
                if verbose:
                    self.stdout.write(f'🔍 Analizando Reserva {reservation.id} ({reservation.code})')
                    self.stdout.write(f'   📅 Fechas: {start_date} al {end_date}')
                    self.stdout.write(f'   🚐 Vehículo: {vehicle.vehicle_model}')

                # PASO 1: Calcular qué debería ser correcto
                try:
                    correct_data = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
                    correct_daily_price = correct_data['daily_price']
                    correct_season_type = correct_data['season_type']
                    correct_total_by_method = correct_data['total_price']
                except Exception as e:
                    self.stdout.write(f'❌ Error calculando precios para reserva {reservation.id}: {str(e)}')
                    continue

                # PASO 2: Calcular días correctos
                correct_days = (end_date - start_date).days + 1
                old_method_days = (end_date - start_date).days

                # PASO 3: Detectar problemas
                has_problems = False
                current_daily_price = float(reservation.daily_price)
                current_total_price = float(reservation.total_price)
                current_season_type = reservation.season_type

                # Problema 1: Tipo de temporada incorrecto
                season_problem = current_season_type != correct_season_type
                if season_problem:
                    problems_found['season_type'] += 1
                    has_problems = True

                # Problema 2: Precio diario incorrecto
                daily_price_problem = abs(current_daily_price - correct_daily_price) > 0.01
                if daily_price_problem:
                    problems_found['daily_price'] += 1
                    has_problems = True

                # Problema 3: Problema de días (método antiguo)
                expected_total_with_current_price = current_daily_price * correct_days
                old_method_total = current_daily_price * old_method_days
                days_problem = (
                    abs(current_total_price - old_method_total) < 0.01 and  # Coincide con método incorrecto
                    abs(current_total_price - expected_total_with_current_price) > 0.01  # No coincide con método correcto
                )
                if days_problem:
                    problems_found['total_price_days'] += 1
                    has_problems = True

                # Problema 4: Total mal calculado en general
                correct_total_price = correct_daily_price * correct_days
                total_calculation_problem = abs(current_total_price - correct_total_price) > 0.01
                if total_calculation_problem:
                    problems_found['total_price_calculation'] += 1
                    has_problems = True

                if has_problems:
                    self.stdout.write(
                        self.style.HTTP_INFO(f'🔍 Problemas encontrados en Reserva {reservation.id} ({reservation.code})')
                    )
                    
                    if verbose or True:  # Siempre mostrar problemas
                        self.stdout.write(f'   📅 Fechas: {start_date} al {end_date} ({correct_days} días)')
                        
                        if season_problem:
                            self.stdout.write(f'   🏷️ Temporada: {current_season_type} → {correct_season_type}')
                        
                        if daily_price_problem:
                            self.stdout.write(f'   💰 Precio diario: {current_daily_price}€ → {correct_daily_price}€')
                        
                        if days_problem:
                            self.stdout.write(f'   📊 Problema de días: usa {old_method_days} días, debería usar {correct_days} días')
                        
                        if total_calculation_problem:
                            self.stdout.write(f'   💰 Precio total: {current_total_price}€ → {correct_total_price}€')
                            
                        # Mostrar cálculo detallado
                        self.stdout.write(f'   🧮 Cálculo: {correct_daily_price}€/día × {correct_days} días = {correct_total_price}€')

                    if not dry_run:
                        # Aplicar correcciones
                        changes_made = []
                        
                        if season_problem:
                            reservation.season_type = correct_season_type
                            changes_made.append('season_type')
                        
                        if daily_price_problem:
                            reservation.daily_price = correct_daily_price
                            changes_made.append('daily_price')
                        
                        if total_calculation_problem:
                            reservation.total_price = correct_total_price
                            changes_made.append('total_price')
                        
                        if changes_made:
                            reservation.save(update_fields=changes_made + ['updated_at'] if hasattr(reservation, 'updated_at') else changes_made)
                            self.stdout.write(
                                self.style.SUCCESS(f'   ✅ Corregido: {", ".join(changes_made)}')
                            )
                            fixed_reservations += 1
                    else:
                        self.stdout.write(
                            self.style.WARNING(f'   ⚠️ Se corregiría: temporada, precio diario y/o total')
                        )
                    
                    self.stdout.write('')

                elif verbose:
                    self.stdout.write(f'   ✅ Sin problemas')

            # Si es dry-run, hacer rollback
            if dry_run:
                transaction.set_rollback(True)

        # Resumen final
        self.stdout.write('=' * 80)
        self.stdout.write(self.style.SUCCESS('RESUMEN COMPLETO:'))
        self.stdout.write(f'📊 Total de reservas procesadas: {total_reservations}')
        self.stdout.write('')
        self.stdout.write('🔍 PROBLEMAS ENCONTRADOS:')
        self.stdout.write(f'   🏷️ Tipo de temporada incorrecto: {problems_found["season_type"]}')
        self.stdout.write(f'   💰 Precio diario incorrecto: {problems_found["daily_price"]}')
        self.stdout.write(f'   📊 Problema de días (método antiguo): {problems_found["total_price_days"]}')
        self.stdout.write(f'   🧮 Precio total mal calculado: {problems_found["total_price_calculation"]}')
        
        total_problems = sum(problems_found.values())
        
        if dry_run:
            self.stdout.write('')
            self.stdout.write(
                self.style.WARNING(f'🔧 Reservas que se corregirían: {len(set(range(total_problems)))}')
            )
            self.stdout.write('Para aplicar las correcciones, ejecuta el comando sin --dry-run')
        else:
            self.stdout.write('')
            self.stdout.write(
                self.style.SUCCESS(f'✅ Reservas corregidas: {fixed_reservations}')
            )

        self.stdout.write('=' * 80)
        
        # Explicación de los problemas
        if total_problems > 0:
            self.stdout.write('')
            self.stdout.write(self.style.HTTP_INFO('🔍 EXPLICACIÓN DE LOS PROBLEMAS:'))
            self.stdout.write('')
            self.stdout.write('1. 🏷️ TEMPORADA INCORRECTA:')
            self.stdout.write('   El sistema no detectó correctamente la temporada según las fechas')
            self.stdout.write('   y la configuración de períodos de temporada de la delegación.')
            self.stdout.write('')
            self.stdout.write('2. 💰 PRECIO DIARIO INCORRECTO:')
            self.stdout.write('   El precio diario no coincide con el precio configurado para')
            self.stdout.write('   la temporada correspondiente en el vehículo.')
            self.stdout.write('')
            self.stdout.write('3. 📊 PROBLEMA DE DÍAS:')
            self.stdout.write('   El precio total se calculó con el método anterior que no')
            self.stdout.write('   incluía el día de inicio: (end_date - start_date).days')
            self.stdout.write('   En lugar del correcto: (end_date - start_date).days + 1')
            self.stdout.write('')
            self.stdout.write('4. 🧮 PRECIO TOTAL MAL CALCULADO:')
            self.stdout.write('   El precio total no coincide con: precio_diario × días_correctos')
            
        elif total_reservations > 0:
            self.stdout.write('')
            self.stdout.write(
                self.style.SUCCESS('🎉 ¡No se encontraron problemas de precios en las reservas!')
            )
            
        self.stdout.write('')
        self.stdout.write('💡 TIP: Usa --verbose para ver información detallada de cada reserva') 