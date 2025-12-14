#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import SeasonPeriod
from apps.delegation.models import Delegation
from datetime import date, timedelta

def check_madrid_july():
    """
    Verifica la configuración actual de Madrid en julio 2025
    """
    print("🔍 === VERIFICACIÓN MADRID JULIO 2025 ===")
    
    # Buscar Madrid
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if not madrid:
        print("❌ Madrid no encontrado")
        return
    
    print(f"✅ Madrid encontrado: ID {madrid.id}")
    
    # 1. Verificar todos los períodos específicos de Madrid
    print(f"\n📋 PERÍODOS ESPECÍFICOS DE MADRID:")
    madrid_periods = SeasonPeriod.objects.filter(delegation=madrid).order_by('start_date')
    
    for period in madrid_periods:
        days = (period.end_date - period.start_date).days + 1
        print(f"  📅 {period.start_date} a {period.end_date}: {period.season_type.upper()} ({days} días)")
    
    # 2. Verificar períodos globales que cubren julio
    print(f"\n🌍 PERÍODOS GLOBALES QUE CUBREN JULIO 2025:")
    global_july_periods = SeasonPeriod.objects.filter(
        delegation__isnull=True,
        start_date__lte=date(2025, 7, 31),
        end_date__gte=date(2025, 7, 1)
    ).order_by('start_date')
    
    for period in global_july_periods:
        days = (period.end_date - period.start_date).days + 1
        print(f"  📅 {period.start_date} a {period.end_date}: {period.season_type.upper()} ({days} días)")
    
    # 3. Probar la lógica día por día para julio en Madrid
    print(f"\n🧪 LÓGICA DÍA POR DÍA - JULIO 2025 MADRID:")
    
    # Días clave para verificar
    test_dates = [
        date(2025, 7, 1),   # Primer día
        date(2025, 7, 16),  # Supuesto cambio de temporada
        date(2025, 7, 17),  # Día después del cambio
        date(2025, 7, 29),  # Últimos días (29)
        date(2025, 7, 30),  # Últimos días (30)
        date(2025, 7, 31),  # Último día
    ]
    
    for test_date in test_dates:
        # Buscar período específico de Madrid
        madrid_specific = SeasonPeriod.objects.filter(
            delegation=madrid,
            start_date__lte=test_date,
            end_date__gte=test_date
        ).first()
        
        if madrid_specific:
            effective_season = madrid_specific.season_type
            source = f"específico Madrid (ID {madrid_specific.id})"
        else:
            # Buscar período global
            global_period = SeasonPeriod.objects.filter(
                delegation__isnull=True,
                start_date__lte=test_date,
                end_date__gte=test_date
            ).first()
            
            if global_period:
                effective_season = global_period.season_type
                source = f"global (ID {global_period.id})"
            else:
                effective_season = "reducida"
                source = "defecto"
        
        print(f"  📍 {test_date.strftime('%d/%m/%Y')}: {effective_season.upper()} ({source})")
    
    # 4. Verificar si hay algún período que cubra los últimos días de julio específicamente
    print(f"\n🎯 VERIFICACIÓN ESPECÍFICA - ÚLTIMOS DÍAS JULIO:")
    
    # Buscar períodos que cubran 29, 30, 31 julio
    last_days = [date(2025, 7, 29), date(2025, 7, 30), date(2025, 7, 31)]
    
    for day in last_days:
        periods_covering_day = []
        
        # Períodos específicos de Madrid
        madrid_covering = SeasonPeriod.objects.filter(
            delegation=madrid,
            start_date__lte=day,
            end_date__gte=day
        )
        
        for period in madrid_covering:
            periods_covering_day.append(f"Madrid específico: {period.season_type} (ID {period.id})")
        
        # Períodos globales
        global_covering = SeasonPeriod.objects.filter(
            delegation__isnull=True,
            start_date__lte=day,
            end_date__gte=day
        )
        
        for period in global_covering:
            periods_covering_day.append(f"Global: {period.season_type} (ID {period.id})")
        
        print(f"  📅 {day.strftime('%d/%m/%Y')}:")
        if periods_covering_day:
            for period_info in periods_covering_day:
                print(f"    - {period_info}")
        else:
            print(f"    - SIN COBERTURA (usaría temporada reducida por defecto)")
    
    # 5. Sugerencias basadas en lo encontrado
    print(f"\n💡 ANÁLISIS:")
    
    # Verificar si hay algún período específico de Madrid que termine en los últimos días de julio
    july_end_madrid_periods = SeasonPeriod.objects.filter(
        delegation=madrid,
        end_date__in=[date(2025, 7, 29), date(2025, 7, 30), date(2025, 7, 31)]
    )
    
    if july_end_madrid_periods.exists():
        print("✅ Hay períodos específicos de Madrid que terminan en los últimos días de julio")
        for period in july_end_madrid_periods:
            print(f"   - {period.season_type} termina el {period.end_date}")
    else:
        print("⚠️  No hay períodos específicos de Madrid que terminen en los últimos días de julio")
        print("   - Esto significa que los últimos días usan períodos globales o configuración por defecto")

if __name__ == "__main__":
    check_madrid_july() 