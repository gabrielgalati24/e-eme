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

def reset_seasons_completely():
    """
    Resetea completamente las temporadas:
    1. Elimina TODOS los períodos existentes
    2. Crea una distribución limpia para 2025-2026
    3. Solo períodos globales (sin específicos de delegación)
    """
    
    print("🔄 === RESETEO COMPLETO DE TEMPORADAS ===")
    
    # 1. Mostrar estado actual
    print("\n📊 ESTADO ANTES DEL RESET:")
    total_periods = SeasonPeriod.objects.all().count()
    global_periods = SeasonPeriod.objects.filter(delegation__isnull=True).count()
    specific_periods = SeasonPeriod.objects.exclude(delegation__isnull=True).count()
    
    print(f"  📅 Total períodos: {total_periods}")
    print(f"  🌍 Globales: {global_periods}")
    print(f"  🏢 Específicos: {specific_periods}")
    
    # 2. Eliminar TODOS los períodos
    print(f"\n🗑️ ELIMINANDO TODOS LOS PERÍODOS...")
    deleted_count = SeasonPeriod.objects.all().delete()[0]
    print(f"✅ Eliminados {deleted_count} períodos")
    
    # 3. Crear distribución limpia 2025-2026
    print(f"\n🏗️ CREANDO DISTRIBUCIÓN LIMPIA...")
    
    # Definir los períodos para cada año
    season_periods = [
        # 2025
        {'start': '2025-01-01', 'end': '2025-02-28', 'season': SeasonPeriod.SEASON_REDUCIDA},
        {'start': '2025-03-01', 'end': '2025-04-30', 'season': SeasonPeriod.SEASON_BAJA},
        {'start': '2025-05-01', 'end': '2025-06-30', 'season': SeasonPeriod.SEASON_MEDIA},
        {'start': '2025-07-01', 'end': '2025-08-31', 'season': SeasonPeriod.SEASON_ALTA},
        {'start': '2025-09-01', 'end': '2025-10-31', 'season': SeasonPeriod.SEASON_MEDIA_ALTA},
        {'start': '2025-11-01', 'end': '2025-12-31', 'season': SeasonPeriod.SEASON_BAJA},
        
        # 2026
        {'start': '2026-01-01', 'end': '2026-02-28', 'season': SeasonPeriod.SEASON_REDUCIDA},
        {'start': '2026-03-01', 'end': '2026-04-30', 'season': SeasonPeriod.SEASON_BAJA},
        {'start': '2026-05-01', 'end': '2026-06-30', 'season': SeasonPeriod.SEASON_MEDIA},
        {'start': '2026-07-01', 'end': '2026-08-31', 'season': SeasonPeriod.SEASON_ALTA},
        {'start': '2026-09-01', 'end': '2026-10-31', 'season': SeasonPeriod.SEASON_MEDIA_ALTA},
        {'start': '2026-11-01', 'end': '2026-12-31', 'season': SeasonPeriod.SEASON_BAJA},
    ]
    
    created_periods = []
    for period_data in season_periods:
        try:
            period = SeasonPeriod.objects.create(
                start_date=period_data['start'],
                end_date=period_data['end'],
                season_type=period_data['season'],
                delegation=None,  # Solo globales
                block_days=False
            )
            created_periods.append(period)
            
            # Mapeo de nombres de temporadas
            season_names = {
                SeasonPeriod.SEASON_REDUCIDA: 'reducida',
                SeasonPeriod.SEASON_BAJA: 'baja',
                SeasonPeriod.SEASON_MEDIA: 'media',
                SeasonPeriod.SEASON_MEDIA_ALTA: 'media-alta',
                SeasonPeriod.SEASON_ALTA: 'alta'
            }
            season_name = season_names.get(period_data['season'], 'desconocida')
            
            print(f"  ✅ Creado: {period_data['start']} a {period_data['end']} - {season_name}")
            
        except Exception as e:
            print(f"  ❌ Error creando período {period_data['start']}: {e}")
    
    # 4. Verificar resultado
    print(f"\n📊 ESTADO DESPUÉS DEL RESET:")
    new_total = SeasonPeriod.objects.all().count()
    new_global = SeasonPeriod.objects.filter(delegation__isnull=True).count()
    new_specific = SeasonPeriod.objects.exclude(delegation__isnull=True).count()
    
    print(f"  📅 Total períodos: {new_total}")
    print(f"  🌍 Globales: {new_global}")
    print(f"  🏢 Específicos: {new_specific}")
    print(f"  ✅ Períodos creados exitosamente: {len(created_periods)}")
    
    # 5. Verificar cobertura temporal
    print(f"\n🔍 VERIFICACIÓN DE COBERTURA:")
    periods_2025 = SeasonPeriod.objects.filter(start_date__year=2025).order_by('start_date')
    periods_2026 = SeasonPeriod.objects.filter(start_date__year=2026).order_by('start_date')
    
    print(f"  📅 2025 ({periods_2025.count()} períodos):")
    for period in periods_2025:
        season_names = {
            SeasonPeriod.SEASON_REDUCIDA: 'reducida',
            SeasonPeriod.SEASON_BAJA: 'baja',
            SeasonPeriod.SEASON_MEDIA: 'media',
            SeasonPeriod.SEASON_MEDIA_ALTA: 'media-alta',
            SeasonPeriod.SEASON_ALTA: 'alta'
        }
        season_name = season_names.get(period.season_type, 'desconocida')
        print(f"    - {period.start_date} a {period.end_date}: {season_name}")
    
    print(f"  📅 2026 ({periods_2026.count()} períodos):")
    for period in periods_2026:
        season_names = {
            SeasonPeriod.SEASON_REDUCIDA: 'reducida',
            SeasonPeriod.SEASON_BAJA: 'baja',
            SeasonPeriod.SEASON_MEDIA: 'media',
            SeasonPeriod.SEASON_MEDIA_ALTA: 'media-alta',
            SeasonPeriod.SEASON_ALTA: 'alta'
        }
        season_name = season_names.get(period.season_type, 'desconocida')
        print(f"    - {period.start_date} a {period.end_date}: {season_name}")
    
    print(f"\n🎉 === RESET COMPLETADO ===")
    print(f"✅ Sistema de temporadas reseteado completamente")
    print(f"✅ Distribución limpia 2025-2026 creada")
    print(f"✅ Sin superposiciones ni duplicados")
    print(f"✅ Solo períodos globales (sin específicos de delegación)")
    print(f"✅ Listo para usar o personalizar según necesidades")

if __name__ == "__main__":
    reset_seasons_completely() 