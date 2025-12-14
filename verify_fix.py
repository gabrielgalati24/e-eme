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

def verify_fix():
    """
    Verifica que la corrección funcionó correctamente.
    """
    
    print("=== VERIFICACIÓN DE LA CORRECCIÓN ===")
    
    # Mostrar TODOS los períodos globales ordenados por fecha
    all_global_periods = SeasonPeriod.objects.filter(
        delegation__isnull=True
    ).order_by('start_date')
    
    print(f"Todos los períodos globales:")
    for period in all_global_periods:
        print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
    
    # Buscar específicamente los períodos que nos interesan
    period_125 = SeasonPeriod.objects.filter(id=125).first()
    period_112 = SeasonPeriod.objects.filter(id=112).first()
    
    print(f"\nPeríodos específicos:")
    if period_125:
        print(f"  ID 125: {period_125.season_type} ({period_125.start_date} a {period_125.end_date})")
    else:
        print(f"  ID 125: NO ENCONTRADO")
        
    if period_112:
        print(f"  ID 112: {period_112.season_type} ({period_112.start_date} a {period_112.end_date})")
    else:
        print(f"  ID 112: NO ENCONTRADO")
    
    # Probar fechas específicas
    test_dates = [
        date(2025, 7, 1),   # Inicio del período baja
        date(2025, 7, 10),  # Medio del período baja
        date(2025, 7, 15),  # Final del período baja
        date(2025, 7, 16),  # Inicio del período alta
        date(2025, 7, 31),  # Final de julio
        date(2025, 8, 15),  # Medio de agosto
    ]
    
    print(f"\nPrueba de fechas específicas:")
    for test_date in test_dates:
        # Buscar qué período global cubre esta fecha
        covering_periods = SeasonPeriod.objects.filter(
            delegation__isnull=True,
            start_date__lte=test_date,
            end_date__gte=test_date
        )
        
        if covering_periods.exists():
            periods_list = list(covering_periods)
            if len(periods_list) == 1:
                period = periods_list[0]
                print(f"  {test_date}: {period.season_type} (ID {period.id}) ✅")
            else:
                print(f"  {test_date}: SUPERPOSICIÓN - {len(periods_list)} períodos ❌")
                for p in periods_list:
                    print(f"    - {p.season_type} (ID {p.id})")
        else:
            print(f"  {test_date}: SIN COBERTURA - usaría temporada reducida por defecto")
    
    print(f"\n=== RESULTADO ESPERADO ===")
    print(f"✅ 1-15 julio: temporada baja")
    print(f"✅ 16-31 julio: temporada alta")
    print(f"✅ 1-31 agosto: temporada alta")

if __name__ == "__main__":
    verify_fix() 