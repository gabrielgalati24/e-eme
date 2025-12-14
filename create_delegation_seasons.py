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

def create_delegation_specific_seasons():
    """
    Crea temporadas específicas para todas las delegaciones del sistema.
    Mantiene los períodos globales como fallback.
    """
    
    print("🏢 === CREANDO TEMPORADAS ESPECÍFICAS POR DELEGACIÓN ===")
    
    # 1. Obtener todas las delegaciones
    delegations = Delegation.objects.all().order_by('name')
    print(f"\n📋 DELEGACIONES ENCONTRADAS ({delegations.count()}):")
    for delegation in delegations:
        print(f"  🏢 ID {delegation.id}: {delegation.name}")
    
    if delegations.count() == 0:
        print("❌ No se encontraron delegaciones")
        return
    
    # 2. Definir diferentes configuraciones de temporadas por delegación
    # Cada delegación tendrá una configuración ligeramente diferente
    delegation_configs = {
        # Madrid - Temporadas más conservadoras
        'madrid': [
            {'start': '2025-01-01', 'end': '2025-03-31', 'season': SeasonPeriod.SEASON_REDUCIDA},
            {'start': '2025-04-01', 'end': '2025-06-15', 'season': SeasonPeriod.SEASON_BAJA},
            {'start': '2025-06-16', 'end': '2025-09-15', 'season': SeasonPeriod.SEASON_ALTA},
            {'start': '2025-09-16', 'end': '2025-11-30', 'season': SeasonPeriod.SEASON_MEDIA},
            {'start': '2025-12-01', 'end': '2025-12-31', 'season': SeasonPeriod.SEASON_BAJA},
        ],
        
        # Barcelona - Temporadas premium (más temporada alta)
        'barcelona': [
            {'start': '2025-01-01', 'end': '2025-02-28', 'season': SeasonPeriod.SEASON_BAJA},
            {'start': '2025-03-01', 'end': '2025-05-31', 'season': SeasonPeriod.SEASON_MEDIA},
            {'start': '2025-06-01', 'end': '2025-09-30', 'season': SeasonPeriod.SEASON_ALTA},
            {'start': '2025-10-01', 'end': '2025-11-30', 'season': SeasonPeriod.SEASON_MEDIA_ALTA},
            {'start': '2025-12-01', 'end': '2025-12-31', 'season': SeasonPeriod.SEASON_MEDIA},
        ],
        
        # Valencia - Temporadas equilibradas
        'valencia': [
            {'start': '2025-01-01', 'end': '2025-02-28', 'season': SeasonPeriod.SEASON_REDUCIDA},
            {'start': '2025-03-01', 'end': '2025-05-31', 'season': SeasonPeriod.SEASON_BAJA},
            {'start': '2025-06-01', 'end': '2025-08-31', 'season': SeasonPeriod.SEASON_ALTA},
            {'start': '2025-09-01', 'end': '2025-10-31', 'season': SeasonPeriod.SEASON_MEDIA_ALTA},
            {'start': '2025-11-01', 'end': '2025-12-31', 'season': SeasonPeriod.SEASON_BAJA},
        ],
        
        # Sevilla - Temporadas similares a Valencia pero ajustadas al sur
        'sevilla': [
            {'start': '2025-01-01', 'end': '2025-03-15', 'season': SeasonPeriod.SEASON_REDUCIDA},
            {'start': '2025-03-16', 'end': '2025-05-31', 'season': SeasonPeriod.SEASON_MEDIA},
            {'start': '2025-06-01', 'end': '2025-09-15', 'season': SeasonPeriod.SEASON_ALTA},
            {'start': '2025-09-16', 'end': '2025-11-15', 'season': SeasonPeriod.SEASON_MEDIA},
            {'start': '2025-11-16', 'end': '2025-12-31', 'season': SeasonPeriod.SEASON_BAJA},
        ],
        
        # Bilbao - Temporadas del norte
        'bilbao': [
            {'start': '2025-01-01', 'end': '2025-04-30', 'season': SeasonPeriod.SEASON_REDUCIDA},
            {'start': '2025-05-01', 'end': '2025-06-30', 'season': SeasonPeriod.SEASON_BAJA},
            {'start': '2025-07-01', 'end': '2025-08-31', 'season': SeasonPeriod.SEASON_ALTA},
            {'start': '2025-09-01', 'end': '2025-10-31', 'season': SeasonPeriod.SEASON_MEDIA},
            {'start': '2025-11-01', 'end': '2025-12-31', 'season': SeasonPeriod.SEASON_BAJA},
        ],
    }
    
    # 3. Configuración por defecto para delegaciones no especificadas
    default_config = [
        {'start': '2025-01-01', 'end': '2025-02-28', 'season': SeasonPeriod.SEASON_REDUCIDA},
        {'start': '2025-03-01', 'end': '2025-04-30', 'season': SeasonPeriod.SEASON_BAJA},
        {'start': '2025-05-01', 'end': '2025-06-30', 'season': SeasonPeriod.SEASON_MEDIA},
        {'start': '2025-07-01', 'end': '2025-08-31', 'season': SeasonPeriod.SEASON_ALTA},
        {'start': '2025-09-01', 'end': '2025-10-31', 'season': SeasonPeriod.SEASON_MEDIA_ALTA},
        {'start': '2025-11-01', 'end': '2025-12-31', 'season': SeasonPeriod.SEASON_BAJA},
    ]
    
    # 4. Crear temporadas específicas para cada delegación
    print(f"\n🏗️ CREANDO TEMPORADAS ESPECÍFICAS...")
    
    total_created = 0
    season_names = {
        SeasonPeriod.SEASON_REDUCIDA: 'reducida',
        SeasonPeriod.SEASON_BAJA: 'baja',
        SeasonPeriod.SEASON_MEDIA: 'media',
        SeasonPeriod.SEASON_MEDIA_ALTA: 'media-alta',
        SeasonPeriod.SEASON_ALTA: 'alta'
    }
    
    for delegation in delegations:
        print(f"\n🏢 {delegation.name.upper()} (ID {delegation.id}):")
        
        # Buscar configuración específica o usar la por defecto
        delegation_name_lower = delegation.name.lower()
        config = None
        
        for config_key in delegation_configs.keys():
            if config_key in delegation_name_lower:
                config = delegation_configs[config_key]
                print(f"  📋 Usando configuración específica para {config_key}")
                break
        
        if not config:
            config = default_config
            print(f"  📋 Usando configuración por defecto")
        
        # Crear períodos para esta delegación
        created_for_delegation = 0
        for period_data in config:
            try:
                period = SeasonPeriod.objects.create(
                    start_date=period_data['start'],
                    end_date=period_data['end'],
                    season_type=period_data['season'],
                    delegation=delegation,
                    block_days=False
                )
                
                season_name = season_names.get(period_data['season'], 'desconocida')
                print(f"    ✅ {period_data['start']} a {period_data['end']}: {season_name}")
                created_for_delegation += 1
                total_created += 1
                
            except Exception as e:
                print(f"    ❌ Error creando período {period_data['start']}: {e}")
        
        print(f"  📊 Períodos creados para {delegation.name}: {created_for_delegation}")
    
    # 5. Resumen final
    print(f"\n📊 === RESUMEN FINAL ===")
    
    # Contar períodos por tipo
    total_periods = SeasonPeriod.objects.all().count()
    global_periods = SeasonPeriod.objects.filter(delegation__isnull=True).count()
    specific_periods = SeasonPeriod.objects.exclude(delegation__isnull=True).count()
    
    print(f"  📅 Total períodos en el sistema: {total_periods}")
    print(f"  🌍 Períodos globales: {global_periods}")
    print(f"  🏢 Períodos específicos: {specific_periods}")
    print(f"  ✅ Nuevos períodos creados: {total_created}")
    
    # Mostrar períodos por delegación
    print(f"\n🏢 PERÍODOS POR DELEGACIÓN:")
    for delegation in delegations:
        delegation_periods = SeasonPeriod.objects.filter(delegation=delegation).count()
        print(f"  📍 {delegation.name}: {delegation_periods} períodos")
    
    print(f"\n🎉 === CREACIÓN COMPLETADA ===")
    print(f"✅ Temporadas específicas creadas para {delegations.count()} delegaciones")
    print(f"✅ Cada delegación tiene su propia configuración de temporadas")
    print(f"✅ Los períodos globales siguen disponibles como fallback")
    print(f"✅ Sistema listo con configuración personalizada por delegación")

if __name__ == "__main__":
    create_delegation_specific_seasons() 