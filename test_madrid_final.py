#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.serializers import ReservationSerializer
from apps.products.models import Vehicle
from datetime import date

def test_madrid_final():
    """
    Prueba final de la configuración de 3 temporadas en Madrid julio
    """
    print("🧪 === PRUEBA FINAL: 3 TEMPORADAS MADRID JULIO ===")
    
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
    
    print(f"\n🔍 PROBANDO LAS 3 TEMPORADAS:")
    
    # Prueba 1: 1-10 julio (debería ser REDUCIDA)
    print(f"\n1️⃣ TEMPORADA REDUCIDA (1-10 julio):")
    start_date = date(2025, 7, 1)
    end_date = date(2025, 7, 10)
    
    result1 = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
    print(f"   📅 Fechas: {start_date} a {end_date}")
    print(f"   🏷️  Temporada: {result1['season_type'].upper()}")
    print(f"   💰 Precio diario: {result1['daily_price']}€")
    print(f"   💸 Precio total: {result1['total_price']}€")
    print(f"   📊 Desglose: {result1['season_breakdown']}")
    
    # Prueba 2: 20-25 julio (debería ser ALTA)
    print(f"\n2️⃣ TEMPORADA ALTA (20-25 julio):")
    start_date = date(2025, 7, 20)
    end_date = date(2025, 7, 25)
    
    result2 = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
    print(f"   📅 Fechas: {start_date} a {end_date}")
    print(f"   🏷️  Temporada: {result2['season_type'].upper()}")
    print(f"   💰 Precio diario: {result2['daily_price']}€")
    print(f"   💸 Precio total: {result2['total_price']}€")
    print(f"   📊 Desglose: {result2['season_breakdown']}")
    
    # Prueba 3: 30-31 julio (debería ser BAJA)
    print(f"\n3️⃣ TEMPORADA BAJA (30-31 julio):")
    start_date = date(2025, 7, 30)
    end_date = date(2025, 7, 31)
    
    result3 = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
    print(f"   📅 Fechas: {start_date} a {end_date}")
    print(f"   🏷️  Temporada: {result3['season_type'].upper()}")
    print(f"   💰 Precio diario: {result3['daily_price']}€")
    print(f"   💸 Precio total: {result3['total_price']}€")
    print(f"   📊 Desglose: {result3['season_breakdown']}")
    
    # Prueba 4: Período completo mixto (1-31 julio)
    print(f"\n4️⃣ PERÍODO COMPLETO MIXTO (1-31 julio):")
    start_date = date(2025, 7, 1)
    end_date = date(2025, 7, 31)
    
    result4 = serializer._calculate_price_and_season_type(vehicle, start_date, end_date)
    print(f"   📅 Fechas: {start_date} a {end_date}")
    print(f"   🏷️  Temporada predominante: {result4['season_type'].upper()}")
    print(f"   💰 Precio diario (predominante): {result4['daily_price']}€")
    print(f"   💸 Precio total: {result4['total_price']}€")
    print(f"   📊 Desglose detallado: {result4['season_breakdown']}")
    
    # Análisis del resultado completo
    print(f"\n📊 === ANÁLISIS PERÍODO COMPLETO ===")
    breakdown = result4['season_breakdown']
    total_days = sum(breakdown.values())
    
    print(f"   📅 Total días: {total_days}")
    for season, days in breakdown.items():
        percentage = (days / total_days) * 100
        print(f"   🏷️  {season.capitalize()}: {days} días ({percentage:.1f}%)")
    
    # Verificar que la lógica es correcta
    expected_breakdown = {
        'reducida': 16,  # 1-16 julio
        'alta': 13,      # 17-29 julio  
        'baja': 2        # 30-31 julio
    }
    
    print(f"\n✅ VERIFICACIÓN:")
    all_correct = True
    for season, expected_days in expected_breakdown.items():
        actual_days = breakdown.get(season, 0)
        if actual_days == expected_days:
            print(f"   ✅ {season.capitalize()}: {actual_days} días (correcto)")
        else:
            print(f"   ❌ {season.capitalize()}: {actual_days} días (esperado: {expected_days})")
            all_correct = False
    
    if all_correct:
        print(f"\n🎉 ¡TODAS LAS TEMPORADAS ESTÁN CONFIGURADAS CORRECTAMENTE!")
        print(f"   ✅ 1-16 julio: REDUCIDA (16 días)")
        print(f"   ✅ 17-29 julio: ALTA (13 días)")
        print(f"   ✅ 30-31 julio: BAJA (2 días)")
    else:
        print(f"\n⚠️  Hay discrepancias en la configuración")
    
    print(f"\n🎯 Madrid julio está listo para usar en el endpoint de precios")

if __name__ == "__main__":
    test_madrid_final() 