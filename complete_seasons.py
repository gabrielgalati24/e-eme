#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
sys.path.append(os.path.dirname(__file__))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import SeasonPeriod

def complete_missing_seasons():
    """
    Completa los períodos faltantes para 2026.
    """
    
    print("=== COMPLETANDO PERÍODOS FALTANTES ===")
    
    # Períodos faltantes para 2026
    missing_periods = [
        {"start": "2026-03-01", "end": "2026-04-30", "season": SeasonPeriod.SEASON_BAJA, "year": 2026},
    ]
    
    seasons_created = 0
    
    for period_data in missing_periods:
        try:
            # Verificar si ya existe
            exists = SeasonPeriod.objects.filter(
                delegation__isnull=True,
                start_date=period_data["start"],
                end_date=period_data["end"],
                season_type=period_data["season"]
            ).exists()
            
            if not exists:
                season_period = SeasonPeriod.objects.create(
                    delegation=None,
                    start_date=period_data["start"],
                    end_date=period_data["end"],
                    season_type=period_data["season"],
                    block_days=False
                )
                seasons_created += 1
                print(f"✅ Creado: {period_data['season']} ({period_data['start']} a {period_data['end']})")
            else:
                print(f"⚠️ Ya existe: {period_data['season']} ({period_data['start']} a {period_data['end']})")
                
        except Exception as e:
            print(f"❌ Error: {e}")
    
    # Mostrar todos los períodos actuales
    print(f"\n=== PERÍODOS ACTUALES EN SISTEMA ===")
    periods = SeasonPeriod.objects.filter(delegation__isnull=True).order_by('start_date')
    
    for period in periods:
        print(f"{period.start_date} a {period.end_date}: {period.season_type}")
    
    print(f"\n✅ Total períodos: {periods.count()}")
    print(f"✅ Nuevos creados: {seasons_created}")

if __name__ == "__main__":
    complete_missing_seasons() 