#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import SeasonPeriod

def fix_new_problems():
    """
    Corrige los nuevos problemas eliminando períodos duplicados y superpuestos.
    """
    
    print("🔧 === CORRIGIENDO NUEVOS PROBLEMAS ===")
    
    # 1. Eliminar superposición: ID 126 (período más corto y menos específico)
    print("\n1️⃣ ELIMINANDO SUPERPOSICIÓN (ID 126):")
    period_126 = SeasonPeriod.objects.filter(id=126).first()
    if period_126:
        print(f"Eliminando ID 126: {period_126.season_type} ({period_126.start_date} a {period_126.end_date})")
        period_126.delete()
        print("✅ ID 126 eliminado")
    else:
        print("⚠️ ID 126 no encontrado")
    
    # 2. Eliminar duplicado de Madrid: ID 124 (mantenemos el 123)
    print("\n2️⃣ ELIMINANDO DUPLICADO DE MADRID (ID 124):")
    period_124 = SeasonPeriod.objects.filter(id=124).first()
    if period_124:
        print(f"Eliminando ID 124: {period_124.delegation.name} - {period_124.season_type} ({period_124.start_date} a {period_124.end_date})")
        period_124.delete()
        print("✅ ID 124 eliminado")
    else:
        print("⚠️ ID 124 no encontrado")
    
    # 3. Verificar resultado
    print("\n3️⃣ VERIFICANDO RESULTADO:")
    
    # Verificar superposición julio
    july_periods = SeasonPeriod.objects.filter(
        delegation__isnull=True,
        start_date__lte='2025-07-31',
        end_date__gte='2025-07-16'
    ).order_by('start_date')
    
    print("Períodos globales que cubren 16-31 julio:")
    for period in july_periods:
        print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
    
    if july_periods.count() == 1:
        print("✅ Superposición eliminada")
    else:
        print("❌ Aún hay superposición")
    
    # Verificar duplicados Madrid
    from apps.delegation.models import Delegation
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if madrid:
        madrid_periods = SeasonPeriod.objects.filter(delegation=madrid)
        print(f"\nPeríodos específicos de Madrid ({madrid_periods.count()}):")
        for period in madrid_periods:
            print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
        
        if madrid_periods.count() <= 1:
            print("✅ Duplicados eliminados")
        else:
            print("⚠️ Aún hay múltiples períodos en Madrid")
    
    print("\n✅ CORRECCIONES COMPLETADAS")

if __name__ == "__main__":
    fix_new_problems() 