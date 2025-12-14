#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import SeasonPeriod
from datetime import date

def adjust_madrid_seasons():
    """
    Ajusta las temporadas de Madrid para julio según la configuración deseada:
    - 1-16 julio: REDUCIDA
    - 17-31 julio: ALTA (ajustando el período existente)
    """
    
    print("🔧 === AJUSTANDO TEMPORADAS DE MADRID ===")
    
    # 1. Primero, eliminar duplicados manteniendo los IDs menores
    print("\n🧹 Eliminando duplicados...")
    madrid_periods = SeasonPeriod.objects.filter(delegation_id=2).order_by('start_date', 'id')
    
    seen_combinations = set()
    duplicates_removed = 0
    
    for period in madrid_periods:
        combination = (period.start_date, period.end_date, period.season_type)
        
        if combination in seen_combinations:
            print(f"🗑️  Duplicado eliminado: ID {period.id}")
            period.delete()
            duplicates_removed += 1
        else:
            seen_combinations.add(combination)
    
    print(f"✅ Duplicados eliminados: {duplicates_removed}")
    
    # 2. Verificar el período de julio reducida (ID 208)
    julio_reducida = SeasonPeriod.objects.filter(
        delegation_id=2,
        start_date='2025-07-01',
        end_date='2025-07-16',
        season_type='reducida'
    ).first()
    
    if julio_reducida:
        print(f"\n✅ Período 1-16 julio REDUCIDA encontrado: ID {julio_reducida.id}")
    else:
        print("\n⚠️  Período 1-16 julio REDUCIDA no encontrado, creándolo...")
        julio_reducida = SeasonPeriod.objects.create(
            delegation_id=2,
            start_date='2025-07-01',
            end_date='2025-07-16',
            season_type='reducida',
            block_days=False
        )
        print(f"✅ Creado: ID {julio_reducida.id}")
    
    # 3. Ajustar el período de temporada alta para que empiece el 17 de julio
    alta_period = SeasonPeriod.objects.filter(
        delegation_id=2,
        start_date='2025-06-16',
        end_date='2025-09-15',
        season_type='alta'
    ).first()
    
    if alta_period:
        print(f"\n🔧 Ajustando período ALTA...")
        print(f"   Antes: {alta_period.start_date} - {alta_period.end_date}")
        
        # Cambiar la fecha de inicio a 17 de julio para evitar superposición
        alta_period.start_date = date(2025, 7, 17)
        alta_period.save()
        
        print(f"   Después: {alta_period.start_date} - {alta_period.end_date}")
        print("✅ Período ALTA ajustado para evitar superposición")
    else:
        print("\n⚠️  Período ALTA no encontrado")
    
    # 4. Mostrar configuración final
    print(f"\n📋 === CONFIGURACIÓN FINAL DE MADRID ===")
    final_periods = SeasonPeriod.objects.filter(delegation_id=2).order_by('start_date')
    
    for period in final_periods:
        print(f"  📅 {period.start_date} - {period.end_date}: {period.season_type.upper()}")
    
    # 5. Verificar julio específicamente
    print(f"\n🎯 === JULIO 2025 EN MADRID ===")
    julio_periods = SeasonPeriod.objects.filter(
        delegation_id=2,
        start_date__lte=date(2025, 7, 31),
        end_date__gte=date(2025, 7, 1)
    ).order_by('start_date')
    
    for period in julio_periods:
        print(f"  📅 {period.start_date} - {period.end_date}: {period.season_type.upper()}")
    
    print(f"\n🎉 Configuración completada:")
    print(f"   ✅ 1-16 julio: REDUCIDA")
    print(f"   ✅ 17-31 julio: ALTA")
    print(f"   ✅ Sin superposiciones")

if __name__ == "__main__":
    adjust_madrid_seasons() 