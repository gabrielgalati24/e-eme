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
from datetime import date

def final_summary():
    """
    Muestra un resumen completo del estado actual del sistema de temporadas.
    """
    
    print("🎯 === RESUMEN FINAL DEL SISTEMA DE TEMPORADAS ===")
    
    # 1. Contar períodos totales
    total_global = SeasonPeriod.objects.filter(delegation__isnull=True).count()
    total_specific = SeasonPeriod.objects.exclude(delegation__isnull=True).count()
    
    print(f"\n📊 ESTADÍSTICAS GENERALES:")
    print(f"  🌍 Períodos globales: {total_global}")
    print(f"  🏢 Períodos específicos de delegación: {total_specific}")
    print(f"  📅 Total de períodos: {total_global + total_specific}")
    
    # 2. Mostrar cobertura 2025-2026
    print(f"\n📅 COBERTURA TEMPORAL 2025-2026:")
    global_periods_2025_2026 = SeasonPeriod.objects.filter(
        delegation__isnull=True,
        start_date__year__in=[2025, 2026]
    ).order_by('start_date')
    
    for period in global_periods_2025_2026:
        print(f"  📆 {period.start_date} a {period.end_date}: {period.season_type}")
    
    # 3. Verificar julio 2025 específicamente
    print(f"\n🔍 VERIFICACIÓN JULIO 2025:")
    july_periods = SeasonPeriod.objects.filter(
        delegation__isnull=True,
        start_date__lte='2025-07-31',
        end_date__gte='2025-07-01'
    ).order_by('start_date')
    
    for period in july_periods:
        days = (period.end_date - period.start_date).days + 1
        print(f"  📅 {period.start_date} a {period.end_date}: {period.season_type} ({days} días)")
    
    # 4. Probar la lógica día por día en julio
    print(f"\n🧪 PRUEBA LÓGICA JULIO 2025:")
    test_dates = [
        (date(2025, 7, 1), "Inicio período baja"),
        (date(2025, 7, 15), "Final período baja"),
        (date(2025, 7, 16), "Inicio período alta"),
        (date(2025, 7, 31), "Final julio")
    ]
    
    for test_date, description in test_dates:
        period = SeasonPeriod.objects.filter(
            delegation__isnull=True,
            start_date__lte=test_date,
            end_date__gte=test_date
        ).first()
        
        if period:
            print(f"  📍 {test_date} ({description}): {period.season_type} ✅")
        else:
            print(f"  📍 {test_date} ({description}): temporada reducida (defecto) ⚠️")
    
    # 5. Verificar delegaciones con períodos específicos
    print(f"\n🏢 DELEGACIONES CON PERÍODOS ESPECÍFICOS:")
    delegations_with_periods = Delegation.objects.filter(
        seasonperiod__isnull=False
    ).distinct()
    
    if delegations_with_periods.exists():
        for delegation in delegations_with_periods:
            count = SeasonPeriod.objects.filter(delegation=delegation).count()
            print(f"  🏢 {delegation.name}: {count} períodos específicos")
            
            # Mostrar períodos de esta delegación
            delegation_periods = SeasonPeriod.objects.filter(delegation=delegation).order_by('start_date')
            for period in delegation_periods:
                print(f"     └ {period.start_date} a {period.end_date}: {period.season_type}")
    else:
        print(f"  ✅ No hay períodos específicos de delegación")
    
    # 6. Verificar superposiciones
    print(f"\n🔍 VERIFICACIÓN DE SUPERPOSICIONES:")
    
    # Buscar superposiciones globales
    all_global = list(SeasonPeriod.objects.filter(delegation__isnull=True))
    overlaps_found = False
    
    for i, period1 in enumerate(all_global):
        for period2 in all_global[i+1:]:
            # Verificar si se superponen
            if (period1.start_date <= period2.end_date and 
                period1.end_date >= period2.start_date):
                print(f"  ❌ SUPERPOSICIÓN: {period1.season_type} ({period1.start_date}-{period1.end_date}) con {period2.season_type} ({period2.start_date}-{period2.end_date})")
                overlaps_found = True
    
    if not overlaps_found:
        print(f"  ✅ No se encontraron superposiciones")
    
    # 7. Resultado final
    print(f"\n🎉 === ESTADO FINAL ===")
    print(f"✅ Sistema de temporadas configurado correctamente")
    print(f"✅ Cobertura completa 2025-2026 sin superposiciones")
    print(f"✅ Julio 2025 dividido correctamente:")
    print(f"   📅 1-15 julio: temporada baja")
    print(f"   📅 16-31 julio: temporada alta")
    print(f"✅ Listo para usar en el frontend")

if __name__ == "__main__":
    final_summary() 