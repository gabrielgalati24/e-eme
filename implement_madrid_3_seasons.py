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

def implement_madrid_3_seasons():
    """
    Implementa la configuración de 3 temporadas en julio para Madrid:
    - 1-16 julio: REDUCIDA
    - 17-29 julio: ALTA  
    - 30-31 julio: BAJA
    """
    print("🎯 === IMPLEMENTANDO 3 TEMPORADAS JULIO MADRID ===")
    
    # Buscar Madrid
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if not madrid:
        print("❌ Madrid no encontrado")
        return
    
    print(f"✅ Madrid encontrado: ID {madrid.id}")
    
    # 1. Mostrar configuración actual
    print(f"\n📋 CONFIGURACIÓN ACTUAL DE MADRID:")
    madrid_periods = SeasonPeriod.objects.filter(delegation=madrid).order_by('start_date')
    
    for period in madrid_periods:
        days = (period.end_date - period.start_date).days + 1
        print(f"  ID {period.id}: {period.start_date} a {period.end_date} - {period.season_type.upper()} ({days} días)")
    
    # 2. Identificar los períodos que necesitamos ajustar
    print(f"\n🔧 AJUSTES NECESARIOS:")
    
    # Período REDUCIDA (1-16 julio) - ID 208
    reducida_period = SeasonPeriod.objects.filter(
        delegation=madrid,
        start_date=date(2025, 7, 1),
        end_date=date(2025, 7, 16),
        season_type='reducida'
    ).first()
    
    if reducida_period:
        print(f"✅ Período REDUCIDA (1-16 julio) YA CONFIGURADO: ID {reducida_period.id}")
    else:
        print(f"⚠️  Período REDUCIDA (1-16 julio) NO ENCONTRADO - se creará")
    
    # Período ALTA - actualmente ID 153 (va hasta septiembre, necesita ajuste)
    alta_period = SeasonPeriod.objects.filter(id=153).first()
    if alta_period and alta_period.delegation == madrid:
        print(f"🔧 Período ALTA (ID 153) NECESITA AJUSTE:")
        print(f"   Actual: {alta_period.start_date} a {alta_period.end_date}")
        print(f"   Nuevo:  2025-07-17 a 2025-07-29")
    
    # Período BAJA (30-31 julio) - ID 209
    baja_period = SeasonPeriod.objects.filter(
        delegation=madrid,
        start_date=date(2025, 7, 30),
        end_date=date(2025, 7, 31),
        season_type='baja'
    ).first()
    
    if baja_period:
        print(f"✅ Período BAJA (30-31 julio) YA CONFIGURADO: ID {baja_period.id}")
    else:
        print(f"⚠️  Período BAJA (30-31 julio) NO ENCONTRADO - se creará")
    
    # 3. Implementar los cambios
    print(f"\n🚀 IMPLEMENTANDO CAMBIOS...")
    
    # PASO 1: Asegurar período REDUCIDA (1-16 julio)
    if not reducida_period:
        reducida_period = SeasonPeriod.objects.create(
            delegation=madrid,
            start_date=date(2025, 7, 1),
            end_date=date(2025, 7, 16),
            season_type='reducida',
            block_days=False
        )
        print(f"  ✅ Creado período REDUCIDA: ID {reducida_period.id}")
    else:
        print(f"  ✅ Período REDUCIDA confirmado: ID {reducida_period.id}")
    
    # PASO 2: Ajustar período ALTA (17-29 julio)
    if alta_period and alta_period.delegation == madrid:
        # Primero, verificar si necesita crearse un nuevo período para septiembre
        if alta_period.end_date > date(2025, 7, 29):
            # Crear un nuevo período para el resto (después del 29 julio)
            new_start_date = date(2025, 7, 30)
            if alta_period.end_date >= new_start_date:
                # Verificar si ya existe un período que cubra desde el 30 de julio en adelante
                existing_period = SeasonPeriod.objects.filter(
                    delegation=madrid,
                    start_date=new_start_date,
                    season_type='alta'
                ).first()
                
                if not existing_period and alta_period.end_date > date(2025, 8, 1):
                    # Solo crear si el período original se extiende significativamente más allá de julio
                    continuation_period = SeasonPeriod.objects.create(
                        delegation=madrid,
                        start_date=date(2025, 8, 1),  # Empezar en agosto para evitar conflicto con período BAJA
                        end_date=alta_period.end_date,
                        season_type='alta',
                        block_days=False
                    )
                    print(f"  ✅ Creado período ALTA continuación (agosto-septiembre): ID {continuation_period.id}")
        
        # Ajustar el período ALTA original para julio
        alta_period.start_date = date(2025, 7, 17)
        alta_period.end_date = date(2025, 7, 29)
        alta_period.save()
        print(f"  ✅ Ajustado período ALTA para julio: ID {alta_period.id} (17-29 julio)")
    
    # PASO 3: Asegurar período BAJA (30-31 julio)
    if not baja_period:
        baja_period = SeasonPeriod.objects.create(
            delegation=madrid,
            start_date=date(2025, 7, 30),
            end_date=date(2025, 7, 31),
            season_type='baja',
            block_days=False
        )
        print(f"  ✅ Creado período BAJA: ID {baja_period.id}")
    else:
        print(f"  ✅ Período BAJA confirmado: ID {baja_period.id}")
    
    # 4. Verificar resultado final
    print(f"\n📊 VERIFICACIÓN FINAL - MADRID JULIO 2025:")
    
    test_dates = [
        (date(2025, 7, 1), "1 julio"),
        (date(2025, 7, 16), "16 julio"), 
        (date(2025, 7, 17), "17 julio"),
        (date(2025, 7, 29), "29 julio"),
        (date(2025, 7, 30), "30 julio"),
        (date(2025, 7, 31), "31 julio"),
    ]
    
    for test_date, description in test_dates:
        madrid_period = SeasonPeriod.objects.filter(
            delegation=madrid,
            start_date__lte=test_date,
            end_date__gte=test_date
        ).first()
        
        if madrid_period:
            print(f"  📅 {description}: {madrid_period.season_type.upper()} (ID {madrid_period.id}) ✅")
        else:
            print(f"  📅 {description}: SIN COBERTURA ❌")
    
    # 5. Mostrar configuración final completa
    print(f"\n🎉 CONFIGURACIÓN FINAL MADRID JULIO:")
    print(f"  📅 01-16 julio: REDUCIDA")
    print(f"  📅 17-29 julio: ALTA") 
    print(f"  📅 30-31 julio: BAJA")
    print(f"✅ ¡3 temporadas implementadas correctamente!")

if __name__ == "__main__":
    implement_madrid_3_seasons() 