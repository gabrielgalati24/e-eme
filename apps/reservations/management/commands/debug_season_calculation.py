from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import datetime, timedelta
from apps.reservations.models import Reservation, SeasonPeriod
from apps.reservations.serializers import ReservationSerializer
from apps.products.models import Vehicle


class Command(BaseCommand):
    help = 'Debugga el cálculo de temporadas para entender por qué no detecta temporada reducida'

    def add_arguments(self, parser):
        parser.add_argument(
            '--vehicle-id',
            type=int,
            required=True,
            help='ID del vehículo a analizar',
        )
        parser.add_argument(
            '--start-date',
            type=str,
            required=True,
            help='Fecha de inicio en formato YYYY-MM-DD',
        )
        parser.add_argument(
            '--end-date',
            type=str,
            required=True,
            help='Fecha de fin en formato YYYY-MM-DD',
        )

    def handle(self, *args, **options):
        vehicle_id = options['vehicle_id']
        start_date_str = options['start_date']
        end_date_str = options['end_date']

        # Parsear fechas
        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            self.stdout.write(self.style.ERROR('Formato de fecha incorrecto. Usa YYYY-MM-DD'))
            return

        # Obtener vehículo
        try:
            vehicle = Vehicle.objects.select_related('delegation').get(id=vehicle_id)
        except Vehicle.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'Vehículo con ID {vehicle_id} no encontrado'))
            return

        self.stdout.write(
            self.style.SUCCESS('🔍 DEBUG: Análisis detallado de cálculo de temporadas')
        )
        self.stdout.write('=' * 80)
        
        # Mostrar información del vehículo
        self.stdout.write(f'🚐 Vehículo: {vehicle.vehicle_model} (ID: {vehicle.id})')
        self.stdout.write(f'📍 Delegación: {vehicle.delegation.name if vehicle.delegation else "Sin delegación"}')
        self.stdout.write(f'📅 Fechas: {start_date} al {end_date}')
        
        # Calcular días
        days = (end_date - start_date).days + 1
        self.stdout.write(f'📊 Días totales: {days}')
        self.stdout.write('')

        # Mostrar precios del vehículo
        self.stdout.write('💰 PRECIOS DEL VEHÍCULO:')
        self.stdout.write(f'   Temporada reducida: {vehicle.reduced_season_price}€ (mín. {vehicle.reduced_season_min_days} días)')
        self.stdout.write(f'   Temporada baja: {vehicle.low_season_price}€ (mín. {vehicle.low_season_min_days} días)')
        self.stdout.write(f'   Temporada media: {vehicle.mid_season_price}€ (mín. {vehicle.mid_season_min_days} días)')
        self.stdout.write(f'   Temporada media-alta: {vehicle.mid_high_season_price}€ (mín. {vehicle.mid_high_season_min_days} días)')
        self.stdout.write(f'   Temporada alta: {vehicle.high_season_price}€ (mín. {vehicle.high_season_min_days} días)')
        self.stdout.write('')

        # Verificar períodos de temporada de la delegación
        if vehicle.delegation:
            season_periods = SeasonPeriod.objects.filter(delegation=vehicle.delegation)
            self.stdout.write(f'🏷️ PERÍODOS DE TEMPORADA EN {vehicle.delegation.name}:')
            
            if season_periods.exists():
                for period in season_periods:
                    self.stdout.write(f'   {period.season_type}: {period.start_date} al {period.end_date}')
                    
                    # Verificar si nuestras fechas coinciden con este período
                    if (start_date <= period.end_date and end_date >= period.start_date):
                        self.stdout.write(f'     ✅ COINCIDE con nuestras fechas')
                    else:
                        self.stdout.write(f'     ❌ No coincide con nuestras fechas')
            else:
                self.stdout.write('   ❌ No hay períodos de temporada configurados')
        else:
            self.stdout.write('   ⚠️ Sin delegación asignada')
        
        self.stdout.write('')

        # Ejecutar la lógica actual del serializer
        serializer = ReservationSerializer()
        
        self.stdout.write('🧮 EJECUTANDO LÓGICA DEL SERIALIZER:')
        try:
            result = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
            
            self.stdout.write(f'   📊 Días calculados: {(end_date - start_date).days + 1}')
            self.stdout.write(f'   🏷️ Temporada detectada: {result["season_type"]}')
            self.stdout.write(f'   💰 Precio diario: {result["daily_price"]}€')
            self.stdout.write(f'   💰 Precio total: {result["total_price"]}€')
            
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'   ❌ Error: {str(e)}'))
            import traceback
            self.stdout.write(traceback.format_exc())
        
        self.stdout.write('')

        # Análisis manual de qué temporada debería aplicarse
        self.stdout.write('🤔 ANÁLISIS MANUAL:')
        
        # Verificar si hay conflicto con períodos de temporada
        if vehicle.delegation:
            conflicting_periods = SeasonPeriod.objects.filter(
                delegation=vehicle.delegation,
                start_date__lte=end_date,
                end_date__gte=start_date
            )
            
            if conflicting_periods.exists():
                self.stdout.write('   🏷️ Se detectaron períodos de temporada que coinciden:')
                for period in conflicting_periods:
                    self.stdout.write(f'     - {period.season_type}: {period.start_date} al {period.end_date}')
                    
                    # Determinar precio según el período
                    if period.season_type == 'alta':
                        period_price = vehicle.high_season_price
                    elif period.season_type == 'media':
                        period_price = vehicle.mid_season_price
                    elif period.season_type == 'baja':
                        period_price = vehicle.low_season_price
                    else:
                        period_price = 'No definido'
                    
                    self.stdout.write(f'       Precio: {period_price}€')
            else:
                self.stdout.write('   ✅ No hay conflictos con períodos específicos')
        
        # Análisis de días mínimos
        self.stdout.write('')
        self.stdout.write('   📊 Análisis por días mínimos:')
        
        possible_seasons = []
        
        if days >= vehicle.reduced_season_min_days:
            possible_seasons.append(('reducida', vehicle.reduced_season_price))
            self.stdout.write(f'     ✅ Califica para temporada reducida ({vehicle.reduced_season_min_days}+ días): {vehicle.reduced_season_price}€')
        else:
            self.stdout.write(f'     ❌ NO califica para temporada reducida (necesita {vehicle.reduced_season_min_days}+ días, tiene {days})')
            
        if days >= vehicle.low_season_min_days:
            possible_seasons.append(('baja', vehicle.low_season_price))
            self.stdout.write(f'     ✅ Califica para temporada baja ({vehicle.low_season_min_days}+ días): {vehicle.low_season_price}€')
        else:
            self.stdout.write(f'     ❌ NO califica para temporada baja (necesita {vehicle.low_season_min_days}+ días, tiene {days})')
            
        if days >= vehicle.mid_season_min_days:
            possible_seasons.append(('media', vehicle.mid_season_price))
            self.stdout.write(f'     ✅ Califica para temporada media ({vehicle.mid_season_min_days}+ días): {vehicle.mid_season_price}€')
        else:
            self.stdout.write(f'     ❌ NO califica para temporada media (necesita {vehicle.mid_season_min_days}+ días, tiene {days})')
            
        if days >= vehicle.mid_high_season_min_days:
            possible_seasons.append(('media-alta', vehicle.mid_high_season_price))
            self.stdout.write(f'     ✅ Califica para temporada media-alta ({vehicle.mid_high_season_min_days}+ días): {vehicle.mid_high_season_price}€')
        else:
            self.stdout.write(f'     ❌ NO califica para temporada media-alta (necesita {vehicle.mid_high_season_min_days}+ días, tiene {days})')
            
        if days >= vehicle.high_season_min_days:
            possible_seasons.append(('alta', vehicle.high_season_price))
            self.stdout.write(f'     ✅ Califica para temporada alta ({vehicle.high_season_min_days}+ días): {vehicle.high_season_price}€')
        else:
            self.stdout.write(f'     ❌ NO califica para temporada alta (necesita {vehicle.high_season_min_days}+ días, tiene {days})')

        self.stdout.write('')
        if possible_seasons:
            # Encontrar la temporada más barata disponible
            cheapest = min(possible_seasons, key=lambda x: float(x[1]))
            self.stdout.write(f'   💡 Temporada más barata disponible: {cheapest[0]} ({cheapest[1]}€)')
        else:
            self.stdout.write('   ⚠️ No califica para ninguna temporada por días mínimos')

        self.stdout.write('')
        self.stdout.write('=' * 80) 