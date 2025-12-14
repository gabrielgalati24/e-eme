#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from rest_framework.test import APIRequestFactory
from apps.reservations.views import VehiclePricingBySeasonView
import json

def test_corrected_endpoint():
    """
    Prueba el endpoint corregido para verificar que maneja correctamente
    la superposición de períodos específicos sobre globales.
    """
    
    print("=== PROBANDO ENDPOINT CORREGIDO ===")
    
    factory = APIRequestFactory()
    view = VehiclePricingBySeasonView()
    
    # Crear una request simulada para Madrid
    request = factory.get('/api/vehicle-pricing-by-season/', {
        'delegation_id': 2,
        'months_lookahead': 6
    })
    
    try:
        response = view.get(request)
        
        if response.status_code == 200:
            data = response.data
            
            print(f"✅ Respuesta exitosa del endpoint")
            print(f"📊 Número de vehículos: {len(data.get('vehicles', []))}")
            
            # Buscar un vehículo de Madrid para verificar los precios
            madrid_vehicles = [v for v in data.get('vehicles', []) if v.get('delegation_name') == 'Madrid']
            
            if madrid_vehicles:
                vehicle = madrid_vehicles[0]
                print(f"\n🚗 Vehículo ejemplo: {vehicle['license_plate']}")
                print(f"📍 Delegación: {vehicle['delegation_name']}")
                
                print(f"\n💰 Precios por temporada:")
                for season in vehicle.get('pricing_by_season', []):
                    season_name = season['season_type_name']
                    price = season['price_per_day']
                    periods = season['periods']
                    
                    print(f"  - {season_name}: {price}€/día")
                    for period in periods:
                        print(f"    └ {period['start_date']} a {period['end_date']}")
                    
                    # Verificar si hay períodos de temporada baja en julio
                    if season['season_type_key'] == 'low_season':  # temporada baja
                        july_periods = [p for p in periods if '2025-07' in p['start_date']]
                        if july_periods:
                            print(f"    🎯 ¡CORRECTO! Encontrada temporada baja en julio (período específico)")
                            for jp in july_periods:
                                print(f"       - {jp['start_date']} a {jp['end_date']}")
                
            else:
                print("❌ No se encontraron vehículos de Madrid")
                
        else:
            print(f"❌ Error en el endpoint: {response.status_code}")
            print(f"Contenido: {response.data}")
            
    except Exception as e:
        print(f"❌ Excepción en el endpoint: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_corrected_endpoint() 