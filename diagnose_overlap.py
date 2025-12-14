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

def diagnose_overlap():
    """
    Diagnostica la superposición de períodos globales en julio.
    """
    
    print("=== DIAGNÓSTICO DE SUPERPOSICIÓN ===")
    
    # Buscar todos los períodos globales que cubren julio 2025
    july_periods = SeasonPeriod.objects.filter(
        delegation__isnull=True,  # Solo globales
        start_date__lte='2025-07-31',
        end_date__gte='2025-07-01'
    ).order_by('start_date')
    
    print(f"Períodos globales que cubren julio 2025:")
    for period in july_periods:
        print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
    
    # Analizar superposición específica para el 10 de julio
    test_date = date(2025, 7, 10)
    overlapping = []
    
    for period in july_periods:
        if period.start_date <= test_date <= period.end_date:
            overlapping.append(period)
    
    print(f"\nPeríodos que cubren {test_date}:")
    for period in overlapping:
        print(f"  ID {period.id}: {period.season_type} ({period.start_date} a {period.end_date})")
    
    if len(overlapping) > 1:
        print(f"\n❌ PROBLEMA DETECTADO: {len(overlapping)} períodos cubren la misma fecha")
        print("Esto causa ambigüedad en el endpoint")
        
        # Mostrar cuál tomaría la lógica actual (el primero)
        first_period = overlapping[0]
        print(f"📍 La lógica actual usaría: {first_period.season_type} (ID {first_period.id})")
        
        # Sugerir soluciones
        print(f"\n💡 SOLUCIONES POSIBLES:")
        print("1. Eliminar el período menos específico (más largo)")
        print("2. Modificar las fechas para que no se superpongan")
        print("3. Actualizar la lógica para usar el período más específico")
        
        # Identificar cuál es más específico
        shortest = min(overlapping, key=lambda p: (p.end_date - p.start_date).days)
        longest = max(overlapping, key=lambda p: (p.end_date - p.start_date).days)
        
        print(f"\nMás específico: ID {shortest.id} ({shortest.season_type}, {(shortest.end_date - shortest.start_date).days + 1} días)")
        print(f"Menos específico: ID {longest.id} ({longest.season_type}, {(longest.end_date - longest.start_date).days + 1} días)")
        
    else:
        print("✅ No hay superposición problemática")

if __name__ == "__main__":
    diagnose_overlap() 