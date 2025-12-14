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

def fix_madrid_overlaps():
    """
    Identifica y corrige las superposiciones en Madrid julio
    """
    print("🔧 === CORRIGIENDO SUPERPOSICIONES MADRID JULIO ===")
    
    # Buscar Madrid
    madrid = Delegation.objects.filter(name__icontains='madrid').first()
    if not madrid:
        print("❌ Madrid no encontrado")
        return
    
    print(f"✅ Madrid encontrado: ID {madrid.id}")
    
    # 1. Mostrar todos los períodos específicos de Madrid
    print(f"\n📋 TODOS LOS PERÍODOS ESPECÍFICOS DE MADRID:")
    madrid_periods = SeasonPeriod.objects.filter(delegation=madrid).order_by('start_date')
    
    for period in madrid_periods:
        days = (period.end_date - period.start_date).days + 1
        print(f"  ID {period.id}: {period.start_date} a {period.end_date} - {period.season_type.upper()} ({days} días)")
    
    # 2. Identificar períodos problemáticos específicamente
    print(f"\n🚨 PERÍODOS PROBLEMÁTICOS IDENTIFICADOS:")
    
    # ID 153 - alta
    period_153 = SeasonPeriod.objects.filter(id=153).first()
    if period_153:
        print(f"  ID 153: {period_153.start_date} a {period_153.end_date} - {period_153.season_type.upper()}")
        print(f"          Delegación: {period_153.delegation.name if period_153.delegation else 'GLOBAL'}")
    
    # ID 209 - baja  
    period_209 = SeasonPeriod.objects.filter(id=209).first()
    if period_209:
        print(f"  ID 209: {period_209.start_date} a {period_209.end_date} - {period_209.season_type.upper()}")
        print(f"          Delegación: {period_209.delegation.name if period_209.delegation else 'GLOBAL'}")
    
    # 3. Analizar qué configuración quieres mantener
    print(f"\n💭 ANÁLISIS DEL PROBLEMA:")
    print(f"Tienes mencionado que los últimos 2 días de julio deberían ser temporada BAJA.")
    print(f"Actualmente tienes:")
    print(f"  - Período ALTA (ID 153) que cubre varios días incluyendo finales de julio")
    print(f"  - Período BAJA (ID 209) que termina el 31 julio")
    print(f"\nEsto crea superposición donde la lógica no sabe cuál elegir.")
    
    # 4. Proponer solución
    print(f"\n💡 SOLUCIÓN PROPUESTA:")
    print(f"Opción A: Mantener solo el período BAJA para los últimos días")
    print(f"  - Ajustar período ALTA (ID 153) para que termine el 29 julio")
    print(f"  - Mantener período BAJA (ID 209) para 30-31 julio")
    print(f"\nOpción B: Crear configuración específica")
    print(f"  - 1-16 julio: REDUCIDA (ya tienes ID 208)")
    print(f"  - 17-29 julio: ALTA")
    print(f"  - 30-31 julio: BAJA")
    
    # 5. Implementar la corrección
    response = input(f"\n¿Quieres implementar la Opción A (ajustar períodos existentes)? (s/n): ")
    
    if response.lower() in ['s', 'si', 'sí', 'y', 'yes']:
        print(f"\n🔧 IMPLEMENTANDO CORRECCIÓN...")
        
        # Ajustar período ALTA (ID 153) para que termine el 29 de julio
        if period_153 and period_153.delegation == madrid:
            original_end = period_153.end_date
            period_153.end_date = date(2025, 7, 29)
            period_153.save()
            print(f"  ✅ Período ALTA (ID 153) ajustado:")
            print(f"     Antes: {period_153.start_date} a {original_end}")
            print(f"     Después: {period_153.start_date} a {period_153.end_date}")
        
        # Verificar que el período BAJA (ID 209) cubra 30-31 julio
        if period_209 and period_209.delegation == madrid:
            print(f"  ✅ Período BAJA (ID 209) mantiene: {period_209.start_date} a {period_209.end_date}")
            
            # Si el período baja no empieza el 30, ajustarlo
            if period_209.start_date != date(2025, 7, 30):
                period_209.start_date = date(2025, 7, 30)
                period_209.save()
                print(f"     🔧 Ajustado para empezar el 30 julio")
        
        # 6. Verificar resultado
        print(f"\n✅ VERIFICACIÓN POST-CORRECCIÓN:")
        
        # Verificar días problemáticos
        from datetime import date
        test_dates = [date(2025, 7, 29), date(2025, 7, 30), date(2025, 7, 31)]
        
        for test_date in test_dates:
            madrid_periods_for_date = SeasonPeriod.objects.filter(
                delegation=madrid,
                start_date__lte=test_date,
                end_date__gte=test_date
            )
            
            print(f"  📅 {test_date.strftime('%d/%m/%Y')}: {madrid_periods_for_date.count()} período(s)")
            for period in madrid_periods_for_date:
                print(f"     - ID {period.id}: {period.season_type.upper()}")
    
    else:
        print(f"\n⏭️ No se realizaron cambios. Puedes ajustar manualmente los períodos.")

if __name__ == "__main__":
    from datetime import date
    fix_madrid_overlaps() 