#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.products.models import Vehicle
from apps.delegation.models import Delegation

def fix_murcia_prices():
    """
    Ajusta los precios de los vehículos de Murcia para que sean más realistas.
    """
    
    print("=== CORRIGIENDO PRECIOS DE MURCIA ===")
    
    # Obtener delegación de Murcia
    murcia = Delegation.objects.filter(name__icontains='murcia').first()
    
    if not murcia:
        print("❌ No se encontró la delegación de Murcia")
        return
    
    # Obtener vehículos de Murcia
    murcia_vehicles = Vehicle.objects.filter(delegation=murcia)
    
    print(f"Encontrados {murcia_vehicles.count()} vehículos en Murcia")
    
    updated_count = 0
    
    # Precios sugeridos más realistas
    new_prices = {
        'reduced_season_price': 50.00,   # Era 5.00
        'low_season_price': 60.00,       # Era 10.00  
        'mid_season_price': 80.00,       # Era 15.00
        'mid_high_season_price': 100.00, # No existía antes
        'high_season_price': 120.00,     # Era 20.00
    }
    
    for vehicle in murcia_vehicles:
        print(f"\n📋 Vehículo: {vehicle.license_plate}")
        print(f"   Precios anteriores:")
        print(f"     - Temporada reducida: {vehicle.reduced_season_price}")
        print(f"     - Temporada baja: {vehicle.low_season_price}")
        print(f"     - Temporada media: {vehicle.mid_season_price}")
        print(f"     - Temporada media-alta: {vehicle.mid_high_season_price}")
        print(f"     - Temporada alta: {vehicle.high_season_price}")
        
        # Actualizar precios
        vehicle.reduced_season_price = new_prices['reduced_season_price']
        vehicle.low_season_price = new_prices['low_season_price']
        vehicle.mid_season_price = new_prices['mid_season_price']
        vehicle.mid_high_season_price = new_prices['mid_high_season_price']
        vehicle.high_season_price = new_prices['high_season_price']
        
        vehicle.save()
        updated_count += 1
        
        print(f"   Precios nuevos:")
        print(f"     - Temporada reducida: {vehicle.reduced_season_price}")
        print(f"     - Temporada baja: {vehicle.low_season_price}")
        print(f"     - Temporada media: {vehicle.mid_season_price}")
        print(f"     - Temporada media-alta: {vehicle.mid_high_season_price}")
        print(f"     - Temporada alta: {vehicle.high_season_price}")
        print(f"   ✅ Actualizado")
    
    print(f"\n=== RESUMEN ===")
    print(f"✅ Vehículos actualizados: {updated_count}")
    print(f"📈 Los precios de Murcia ahora son más competitivos")
    
    # Mostrar comparación con Madrid
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if madrid:
        madrid_vehicle = Vehicle.objects.filter(delegation=madrid).first()
        if madrid_vehicle:
            print(f"\n📊 COMPARACIÓN CON MADRID:")
            print(f"{'Temporada':<15} {'Madrid':<10} {'Murcia':<10} {'Diferencia'}")
            print(f"{'-'*50}")
            print(f"{'Reducida':<15} {madrid_vehicle.reduced_season_price:<10} {new_prices['reduced_season_price']:<10} {float(madrid_vehicle.reduced_season_price) - new_prices['reduced_season_price']}")
            print(f"{'Baja':<15} {madrid_vehicle.low_season_price:<10} {new_prices['low_season_price']:<10} {float(madrid_vehicle.low_season_price) - new_prices['low_season_price']}")
            print(f"{'Media':<15} {madrid_vehicle.mid_season_price:<10} {new_prices['mid_season_price']:<10} {float(madrid_vehicle.mid_season_price) - new_prices['mid_season_price']}")
            print(f"{'Media-Alta':<15} {madrid_vehicle.mid_high_season_price:<10} {new_prices['mid_high_season_price']:<10} {float(madrid_vehicle.mid_high_season_price) - new_prices['mid_high_season_price']}")
            print(f"{'Alta':<15} {madrid_vehicle.high_season_price:<10} {new_prices['high_season_price']:<10} {float(madrid_vehicle.high_season_price) - new_prices['high_season_price']}")

if __name__ == "__main__":
    fix_murcia_prices() 