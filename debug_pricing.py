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
from apps.products.models import Vehicle
from datetime import datetime, date

def debug_pricing():
    # Obtener delegaciones
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    murcia = Delegation.objects.filter(name__icontains='murcia').first()
    
    print(f"=== ANÁLISIS DE PRECIOS POR DELEGACIÓN ===")
    print(f"Madrid ID: {madrid.id if madrid else 'No encontrada'}")
    print(f"Murcia ID: {murcia.id if murcia else 'No encontrada'}")
    print()
    
    # Períodos de temporada específicos para cada delegación
    print("=== PERÍODOS DE TEMPORADA ===")
    
    madrid_periods = SeasonPeriod.objects.filter(delegation_id=madrid.id if madrid else None)
    murcia_periods = SeasonPeriod.objects.filter(delegation_id=murcia.id if murcia else None)
    global_periods = SeasonPeriod.objects.filter(delegation__isnull=True)
    
    print(f"Madrid tiene {madrid_periods.count()} períodos específicos")
    for period in madrid_periods:
        print(f"  - {period.season_type}: {period.start_date} a {period.end_date}")
    
    print(f"Murcia tiene {murcia_periods.count()} períodos específicos")
    for period in murcia_periods:
        print(f"  - {period.season_type}: {period.start_date} a {period.end_date}")
    
    print(f"Períodos globales: {global_periods.count()}")
    for period in global_periods:
        print(f"  - {period.season_type}: {period.start_date} a {period.end_date}")
    
    print()
    
    # Vehículos de cada delegación
    print("=== VEHÍCULOS POR DELEGACIÓN ===")
    madrid_vehicles = Vehicle.objects.filter(delegation_id=madrid.id if madrid else None)
    murcia_vehicles = Vehicle.objects.filter(delegation_id=murcia.id if murcia else None)
    
    print(f"Madrid tiene {madrid_vehicles.count()} vehículos")
    print(f"Murcia tiene {murcia_vehicles.count()} vehículos")
    
    # Ejemplo de precios de un vehículo de cada delegación
    if madrid_vehicles.exists():
        mv = madrid_vehicles.first()
        print(f"\nEjemplo vehículo Madrid ({mv.license_plate}):")
        print(f"  - Temporada alta: {mv.high_season_price}")
        print(f"  - Temporada media: {mv.mid_season_price}")
        print(f"  - Temporada baja: {mv.low_season_price}")
        print(f"  - Temporada reducida: {mv.reduced_season_price}")
    
    if murcia_vehicles.exists():
        muv = murcia_vehicles.first()
        print(f"\nEjemplo vehículo Murcia ({muv.license_plate}):")
        print(f"  - Temporada alta: {muv.high_season_price}")
        print(f"  - Temporada media: {muv.mid_season_price}")
        print(f"  - Temporada baja: {muv.low_season_price}")
        print(f"  - Temporada reducida: {muv.reduced_season_price}")
    
    # Simulación del endpoint para fecha actual
    print("\n=== SIMULACIÓN DEL ENDPOINT ===")
    today = date.today()
    print(f"Fecha actual: {today}")
    
    # Simular lógica del endpoint para Madrid
    if madrid:
        print(f"\nMadrid - Búsqueda de temporada para {today}:")
        madrid_season = SeasonPeriod.objects.filter(
            delegation_id=madrid.id,
            start_date__lte=today,
            end_date__gte=today
        ).first()
        
        if madrid_season:
            print(f"  - Encontrado período específico: {madrid_season.season_type}")
        else:
            global_season = SeasonPeriod.objects.filter(
                delegation__isnull=True,
                start_date__lte=today,
                end_date__gte=today
            ).first()
            if global_season:
                print(f"  - Usando período global: {global_season.season_type}")
            else:
                print(f"  - No hay períodos, usará temporada reducida por defecto")
    
    # Simular lógica del endpoint para Murcia
    if murcia:
        print(f"\nMurcia - Búsqueda de temporada para {today}:")
        murcia_season = SeasonPeriod.objects.filter(
            delegation_id=murcia.id,
            start_date__lte=today,
            end_date__gte=today
        ).first()
        
        if murcia_season:
            print(f"  - Encontrado período específico: {murcia_season.season_type}")
        else:
            global_season = SeasonPeriod.objects.filter(
                delegation__isnull=True,
                start_date__lte=today,
                end_date__gte=today
            ).first()
            if global_season:
                print(f"  - Usando período global: {global_season.season_type}")
            else:
                print(f"  - No hay períodos, usará temporada reducida por defecto")

if __name__ == "__main__":
    debug_pricing() 