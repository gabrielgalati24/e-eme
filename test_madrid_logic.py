#!/usr/bin/env python
import os
import sys
import django

# Configurar Django - ajustado para funcionar desde e-vans-backend
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.serializers import ReservationSerializer
from apps.products.models import Vehicle
from datetime import date

def test_madrid_july_logic():
    """
    Prueba la nueva lógica del serializer para Madrid en julio
    """
    print("🧪 === PRUEBA LÓGICA MADRID JULIO ===")
    
    # Buscar vehículo 47 de Madrid
    try:
        vehicle = Vehicle.objects.get(id=47)
        print(f"✅ Vehículo encontrado: {vehicle.vehicle_model} (ID {vehicle.id})")
        print(f"   Delegación: {vehicle.delegation.name if vehicle.delegation else 'Sin delegación'}")
    except Vehicle.DoesNotExist:
        print("❌ Vehículo 47 no encontrado")
        return
    
    # Crear instancia del serializer
    serializer = ReservationSerializer()
    
    # Prueba 1: 1-10 julio (debería ser REDUCIDA)
    print(f"\n🔍 PRUEBA 1: 1-10 julio 2025")
    start_date = date(2025, 7, 1)
    end_date = date(2025, 7, 10)
    
    result1 = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
    print(f"   Temporada: {result1['season_type']}")
    print(f"   Precio diario: {result1['daily_price']}€")
    print(f"   Precio total: {result1['total_price']}€")
    print(f"   Desglose: {result1['season_breakdown']}")
    
    # Prueba 2: 20-25 julio (debería ser ALTA)
    print(f"\n🔍 PRUEBA 2: 20-25 julio 2025")
    start_date = date(2025, 7, 20)
    end_date = date(2025, 7, 25)
    
    result2 = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
    print(f"   Temporada: {result2['season_type']}")
    print(f"   Precio diario: {result2['daily_price']}€")
    print(f"   Precio total: {result2['total_price']}€")
    print(f"   Desglose: {result2['season_breakdown']}")
    
    # Prueba 3: 10-25 julio (período mixto - debería ser predominante)
    print(f"\n🔍 PRUEBA 3: 10-25 julio 2025 (período mixto)")
    start_date = date(2025, 7, 10)
    end_date = date(2025, 7, 25)
    
    result3 = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
    print(f"   Temporada predominante: {result3['season_type']}")
    print(f"   Precio diario: {result3['daily_price']}€")
    print(f"   Precio total: {result3['total_price']}€")
    print(f"   Desglose detallado: {result3['season_breakdown']}")
    
    # Análisis del resultado
    print(f"\n📊 === ANÁLISIS ===")
    if 'reducida' in result3['season_breakdown'] and 'alta' in result3['season_breakdown']:
        reducida_days = result3['season_breakdown']['reducida']
        alta_days = result3['season_breakdown']['alta']
        print(f"   Días reducida: {reducida_days}")
        print(f"   Días alta: {alta_days}")
        print(f"   Temporada predominante: {result3['season_type']} ({'correcta' if (alta_days > reducida_days and result3['season_type'] == 'alta') or (reducida_days > alta_days and result3['season_type'] == 'reducida') else 'incorrecta'})")
    
    print(f"\n🎉 Pruebas completadas")

if __name__ == "__main__":
    test_madrid_july_logic() 