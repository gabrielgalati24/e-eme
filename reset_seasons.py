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

def reset_all_seasons():
    """
    Reinicia todas las temporadas y crea una distribución completa 
    para 2025 y 2026 con períodos globales.
    """
    
    print("=== REINICIANDO TODAS LAS TEMPORADAS ===")
    
    # 1. Eliminar todos los períodos existentes
    existing_count = SeasonPeriod.objects.count()
    print(f"Eliminando {existing_count} períodos existentes...")
    SeasonPeriod.objects.all().delete()
    print("✅ Todos los períodos eliminados")
    
    # 2. Crear períodos globales para 2025 y 2026
    seasons_created = 0
    
    # Definir la distribución de temporadas durante el año
    season_distribution = [
        # 2025
        {"start": "2025-01-01", "end": "2025-02-28", "season": SeasonPeriod.SEASON_REDUCIDA, "year": 2025},
        {"start": "2025-03-01", "end": "2025-04-30", "season": SeasonPeriod.SEASON_BAJA, "year": 2025},
        {"start": "2025-05-01", "end": "2025-06-30", "season": SeasonPeriod.SEASON_MEDIA, "year": 2025},
        {"start": "2025-07-01", "end": "2025-08-31", "season": SeasonPeriod.SEASON_ALTA, "year": 2025},
        {"start": "2025-09-01", "end": "2025-10-31", "season": SeasonPeriod.SEASON_MEDIA_ALTA, "year": 2025},
        {"start": "2025-11-01", "end": "2025-12-31", "season": SeasonPeriod.SEASON_BAJA, "year": 2025},
        
        # 2026
        {"start": "2026-01-01", "end": "2026-02-28", "season": SeasonPeriod.SEASON_REDUCIDA, "year": 2026},
        {"start": "2026-03-01", "end": "2026-04-30", "season": SeasonPeriod.SEASON_BAJA, "year": 2026},
        {"start": "2026-05-01", "end": "2026-06-30", "season": SeasonPeriod.SEASON_MEDIA, "year": 2026},
        {"start": "2026-07-01", "end": "2026-08-31", "season": SeasonPeriod.SEASON_ALTA, "year": 2026},
        {"start": "2026-09-01", "end": "2026-10-31", "season": SeasonPeriod.SEASON_MEDIA_ALTA, "year": 2026},
        {"start": "2026-11-01", "end": "2026-12-31", "season": SeasonPeriod.SEASON_BAJA, "year": 2026},
    ]
    
    print("\n=== CREANDO PERÍODOS GLOBALES ===")
    
    for period_data in season_distribution:
        try:
            season_period = SeasonPeriod.objects.create(
                delegation=None,  # Global (sin delegación específica)
                start_date=period_data["start"],
                end_date=period_data["end"],
                season_type=period_data["season"],
                block_days=False
            )
            seasons_created += 1
            print(f"✅ {period_data['year']}: {period_data['season']} ({period_data['start']} a {period_data['end']})")
            
        except Exception as e:
            print(f"❌ Error creando período {period_data}: {e}")
    
    print(f"\n=== RESUMEN ===")
    print(f"✅ Períodos creados: {seasons_created}")
    print(f"📅 Cobertura: 2025-2026 completo")
    print(f"🌍 Tipo: Períodos globales (aplican a todas las delegaciones)")
    
    # 3. Verificar cobertura
    print(f"\n=== VERIFICANDO COBERTURA ===")
    total_periods = SeasonPeriod.objects.count()
    print(f"Total períodos en sistema: {total_periods}")
    
    # Verificar algunas fechas clave
    test_dates = [
        "2025-01-15", "2025-03-15", "2025-05-15", 
        "2025-07-15", "2025-09-15", "2025-11-15",
        "2026-01-15", "2026-07-15", "2026-12-15"
    ]
    
    print("\nVerificando fechas clave:")
    for test_date in test_dates:
        period = SeasonPeriod.objects.filter(
            delegation__isnull=True,
            start_date__lte=test_date,
            end_date__gte=test_date
        ).first()
        
        if period:
            print(f"✅ {test_date}: {period.season_type}")
        else:
            print(f"❌ {test_date}: Sin cobertura")
    
    print(f"\n=== DISTRIBUCIÓN DE TEMPORADAS ===")
    print(f"🟨 Temporada Reducida: Enero-Febrero (invierno)")
    print(f"🟢 Temporada Baja: Marzo-Abril y Noviembre-Diciembre") 
    print(f"🟦 Temporada Media: Mayo-Junio")
    print(f"🟣 Temporada Media-Alta: Septiembre-Octubre")
    print(f"🔴 Temporada Alta: Julio-Agosto (verano)")
    
    print(f"\n🎉 ¡Reinicio de temporadas completado exitosamente!")
    return seasons_created

if __name__ == "__main__":
    reset_all_seasons() 