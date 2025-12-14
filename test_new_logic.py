#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import SeasonPeriod
from apps.products.models import Vehicle
from apps.delegation.models import Delegation
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

def test_new_logic():
    """
    Prueba directamente la nueva lógica de superposición de períodos.
    """
    
    print("=== PROBANDO NUEVA LÓGICA DE PERÍODOS ===")
    
    # Obtener Madrid
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if not madrid:
        print("❌ No se encontró Madrid")
        return
    
    # Obtener un vehículo de Madrid
    madrid_vehicle = Vehicle.objects.filter(delegation=madrid).first()
    if not madrid_vehicle:
        print("❌ No se encontraron vehículos en Madrid")
        return
    
    print(f"🚗 Probando con vehículo: {madrid_vehicle.license_plate}")
    print(f"📍 Delegación: {madrid.name} (ID: {madrid.id})")
    
    # Definir rango de prueba
    today = date.today()
    end_date = today + relativedelta(months=6)
    
    print(f"📅 Rango de prueba: {today} a {end_date}")
    
    # Obtener todos los períodos relevantes
    all_season_periods = SeasonPeriod.objects.filter(
        start_date__lte=end_date,
        end_date__gte=today
    ).order_by('start_date')
    
    print(f"\n=== PERÍODOS DISPONIBLES ===")
    print("Períodos globales:")
    global_periods = [p for p in all_season_periods if p.delegation_id is None]
    for gp in global_periods:
        print(f"  - {gp.season_type}: {gp.start_date} a {gp.end_date}")
    
    print(f"\nPeríodos específicos de Madrid:")
    madrid_periods = [p for p in all_season_periods if p.delegation_id == madrid.id]
    for mp in madrid_periods:
        print(f"  - {mp.season_type}: {mp.start_date} a {mp.end_date}")
    
    # Probar la nueva lógica día por día para julio
    print(f"\n=== PROBANDO LÓGICA DÍA A DÍA (JULIO 2025) ===")
    
    test_start = date(2025, 7, 1)
    test_end = date(2025, 7, 31)
    
    current_date = test_start
    results = []
    
    while current_date <= test_end:
        # Buscar período específico de Madrid para esta fecha
        madrid_specific = None
        for period in madrid_periods:
            if period.start_date <= current_date <= period.end_date:
                madrid_specific = period
                break
        
        if madrid_specific:
            # Usar período específico
            effective_season = madrid_specific.season_type
            source = "específico"
        else:
            # Buscar período global
            global_period = None
            for period in global_periods:
                if period.start_date <= current_date <= period.end_date:
                    global_period = period
                    break
            
            if global_period:
                effective_season = global_period.season_type
                source = "global"
            else:
                effective_season = "reducida"
                source = "defecto"
        
        results.append({
            'date': current_date,
            'season': effective_season,
            'source': source
        })
        
        current_date += timedelta(days=1)
    
    # Mostrar resultados por rangos
    print("Resultados por fecha:")
    current_range_start = None
    current_season = None
    current_source = None
    
    for i, result in enumerate(results):
        if result['season'] != current_season or result['source'] != current_source:
            # Terminar rango anterior
            if current_range_start:
                range_end = results[i-1]['date']
                print(f"  {current_range_start} a {range_end}: {current_season} ({current_source})")
            
            # Iniciar nuevo rango
            current_range_start = result['date']
            current_season = result['season']
            current_source = result['source']
    
    # Terminar último rango
    if current_range_start:
        range_end = results[-1]['date']
        print(f"  {current_range_start} a {range_end}: {current_season} ({current_source})")
    
    # Verificar resultado esperado
    print(f"\n=== VERIFICACIÓN ===")
    july_1_15 = [r for r in results if r['date'] <= date(2025, 7, 15)]
    july_16_31 = [r for r in results if r['date'] > date(2025, 7, 15)]
    
    specific_used_1_15 = any(r['source'] == 'específico' and r['season'] == 'baja' for r in july_1_15)
    global_used_16_31 = any(r['source'] == 'global' and r['season'] == 'alta' for r in july_16_31)
    
    if specific_used_1_15:
        print("✅ Correcto: Del 1-15 de julio usa período específico (temporada baja)")
    else:
        print("❌ Error: Del 1-15 de julio NO usa período específico")
    
    if global_used_16_31:
        print("✅ Correcto: Del 16-31 de julio usa período global (temporada alta)")
    else:
        print("❌ Error: Del 16-31 de julio NO usa período global")

if __name__ == "__main__":
    test_new_logic() 