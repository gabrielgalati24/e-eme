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

def test_endpoint_filtering():
    """
    Simula las consultas del endpoint para verificar el filtrado correcto.
    """
    
    print("🧪 === PRUEBA DE FILTRADO DEL ENDPOINT ===")
    
    # 1. Probar filtro global=true
    print("\n1️⃣ FILTRO GLOBAL=TRUE:")
    global_periods = SeasonPeriod.objects.filter(delegation__isnull=True, start_date__year=2025)
    print(f"Períodos globales 2025: {global_periods.count()}")
    for period in global_periods:
        print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
    
    # 2. Probar filtro delegation_id=2 (Madrid)
    print("\n2️⃣ FILTRO DELEGATION_ID=2 (Madrid):")
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if madrid:
        madrid_specific_periods = SeasonPeriod.objects.filter(delegation_id=madrid.id, start_date__year=2025)
        print(f"Períodos específicos de Madrid 2025: {madrid_specific_periods.count()}")
        for period in madrid_specific_periods:
            print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
        
        if madrid_specific_periods.count() == 0:
            print("  ✅ No hay períodos específicos (correcto si solo hay globales)")
        elif madrid_specific_periods.count() == 1:
            print("  ✅ Solo 1 período específico (correcto, duplicado eliminado)")
        else:
            print("  ⚠️ Múltiples períodos específicos detectados")
    else:
        print("  ❌ Madrid no encontrado")
    
    # 3. Probar sin filtros (todos)
    print("\n3️⃣ SIN FILTROS (TODOS):")
    all_periods_2025 = SeasonPeriod.objects.filter(start_date__year=2025)
    print(f"Todos los períodos 2025: {all_periods_2025.count()}")
    
    global_count = all_periods_2025.filter(delegation__isnull=True).count()
    specific_count = all_periods_2025.exclude(delegation__isnull=True).count()
    
    print(f"  🌍 Globales: {global_count}")
    print(f"  🏢 Específicos: {specific_count}")
    
    # 4. Verificar resultado esperado
    print("\n📊 RESULTADO ESPERADO:")
    print("✅ Global=true → Solo períodos globales")
    print("✅ delegation_id=2 → Solo períodos específicos de Madrid")
    print("✅ Sin filtros → Todos los períodos")
    print("✅ No más duplicados ni superposiciones")

if __name__ == "__main__":
    test_endpoint_filtering() 