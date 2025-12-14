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

def fix_overlap():
    """
    Corrige la superposición modificando el período largo para que empiece el 16 de julio.
    """
    
    print("=== CORRIGIENDO SUPERPOSICIÓN ===")
    
    # Buscar los períodos problemáticos
    period_baja = SeasonPeriod.objects.filter(
        id=125,
        delegation__isnull=True,
        season_type='baja'
    ).first()
    
    period_alta = SeasonPeriod.objects.filter(
        id=112,
        delegation__isnull=True,
        season_type='alta'
    ).first()
    
    if not period_baja:
        print("❌ No se encontró el período de temporada baja (ID 125)")
        return
    
    if not period_alta:
        print("❌ No se encontró el período de temporada alta (ID 112)")
        return
    
    print(f"📍 Estado actual:")
    print(f"  ID 125 (baja): {period_baja.start_date} a {period_baja.end_date}")
    print(f"  ID 112 (alta): {period_alta.start_date} a {period_alta.end_date}")
    
    # Verificar la superposición
    if period_alta.start_date <= period_baja.end_date:
        print(f"\n⚠️ Confirmada superposición detectada")
        
        # Calcular nueva fecha de inicio para el período alto
        new_start_date = date(2025, 7, 16)  # Día después de que termine el período bajo
        
        print(f"\n🔧 Aplicando corrección:")
        print(f"  Modificando período alta (ID 112):")
        print(f"    Fecha inicio: {period_alta.start_date} → {new_start_date}")
        print(f"    Fecha fin: {period_alta.end_date} (sin cambios)")
        
        # Actualizar el período
        period_alta.start_date = new_start_date
        period_alta.save()
        
        print(f"✅ Corrección aplicada exitosamente")
        
        # Verificar el resultado
        print(f"\n📊 Estado final:")
        period_alta.refresh_from_db()
        print(f"  ID 125 (baja): {period_baja.start_date} a {period_baja.end_date}")
        print(f"  ID 112 (alta): {period_alta.start_date} a {period_alta.end_date}")
        
        # Verificar que ya no hay superposición
        if period_alta.start_date > period_baja.end_date:
            print(f"✅ Ya no hay superposición")
        else:
            print(f"❌ Aún hay superposición")
            
    else:
        print(f"✅ No hay superposición que corregir")

if __name__ == "__main__":
    fix_overlap() 