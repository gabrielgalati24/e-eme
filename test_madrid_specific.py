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

def test_madrid_specific():
    """
    Crea el período específico para Madrid y verifica la nueva lógica.
    """
    
    print("=== CREANDO PERÍODO ESPECÍFICO PARA MADRID ===")
    
    # Obtener Madrid
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if not madrid:
        print("❌ No se encontró Madrid")
        return
    
    print(f"Madrid encontrado: ID {madrid.id}")
    
    # Verificar si ya existe el período
    existing = SeasonPeriod.objects.filter(
        delegation=madrid,
        start_date='2025-07-01',
        end_date='2025-07-15',
        season_type='baja'
    ).first()
    
    if existing:
        print(f"⚠️ El período ya existe: {existing}")
        period = existing
    else:
        # Crear el período específico para Madrid
        try:
            period = SeasonPeriod.objects.create(
                delegation=madrid,
                start_date='2025-07-01',
                end_date='2025-07-15',
                season_type='baja',
                block_days=False
            )
            print(f"✅ Período creado: {period}")
        except Exception as e:
            print(f"❌ Error creando período: {e}")
            return
    
    print(f"\n=== VERIFICACIÓN ACTUAL ===")
    
    # Mostrar períodos globales para julio
    global_periods = SeasonPeriod.objects.filter(
        delegation__isnull=True,
        start_date__lte='2025-07-15',
        end_date__gte='2025-07-01'
    )
    
    print("Períodos globales que cubren 2025-07-01 a 2025-07-15:")
    for gp in global_periods:
        print(f"  - {gp.season_type}: {gp.start_date} a {gp.end_date}")
    
    # Mostrar períodos específicos de Madrid para julio
    madrid_periods = SeasonPeriod.objects.filter(
        delegation=madrid,
        start_date__lte='2025-07-15',
        end_date__gte='2025-07-01'
    )
    
    print(f"\nPeríodos específicos de Madrid que cubren 2025-07-01 a 2025-07-15:")
    for mp in madrid_periods:
        print(f"  - {mp.season_type}: {mp.start_date} a {mp.end_date}")
    
    print(f"\n=== ESTADO ESPERADO ===")
    print(f"📅 Fechas: 2025-07-01 a 2025-07-15")
    print(f"🌍 Global: temporada 'alta' (2025-07-01 a 2025-08-31)")
    print(f"🏢 Madrid específico: temporada 'baja' (2025-07-01 a 2025-07-15)")
    print(f"✅ Resultado esperado: Madrid debería usar temporada 'baja' en esas fechas")
    
    # Simular la nueva lógica
    print(f"\n=== SIMULACIÓN DE NUEVA LÓGICA ===")
    test_date = '2025-07-10'  # Fecha dentro del rango específico
    
    # Buscar período específico de Madrid para esa fecha
    madrid_specific = SeasonPeriod.objects.filter(
        delegation=madrid,
        start_date__lte=test_date,
        end_date__gte=test_date
    ).first()
    
    if madrid_specific:
        print(f"🎯 Para {test_date}, Madrid usaría: {madrid_specific.season_type} (período específico)")
    else:
        # Buscar período global
        global_period = SeasonPeriod.objects.filter(
            delegation__isnull=True,
            start_date__lte=test_date,
            end_date__gte=test_date
        ).first()
        
        if global_period:
            print(f"🌍 Para {test_date}, Madrid usaría: {global_period.season_type} (período global)")
        else:
            print(f"❌ No hay cobertura para {test_date}")

if __name__ == "__main__":
    test_madrid_specific() 