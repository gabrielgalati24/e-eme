"""
Management command para operaciones de cache de vehículos optimizados.
"""

from django.core.management.base import BaseCommand
from django.core.cache import cache, caches
from apps.reservations.cache_utils import (
    invalidate_vehicle_cache, 
    invalidate_season_cache, 
    warm_up_cache,
    get_cache_stats
)


class Command(BaseCommand):
    help = 'Operaciones de cache para endpoints optimizados de vehículos'

    def add_arguments(self, parser):
        parser.add_argument(
            'action',
            choices=['clear', 'warmup', 'stats', 'invalidate'],
            help='Acción a realizar con el cache'
        )
        parser.add_argument(
            '--vehicle-id',
            type=int,
            help='ID del vehículo específico para invalidar'
        )
        parser.add_argument(
            '--delegation-id',
            type=int,
            help='ID de la delegación específica para invalidar'
        )
        parser.add_argument(
            '--cache-type',
            choices=['all', 'vehicles', 'seasons', 'default'],
            default='all',
            help='Tipo de cache a limpiar'
        )

    def handle(self, *args, **options):
        action = options['action']
        
        if action == 'clear':
            self.clear_cache(options)
        elif action == 'warmup':
            self.warmup_cache()
        elif action == 'stats':
            self.show_stats()
        elif action == 'invalidate':
            self.invalidate_cache(options)

    def clear_cache(self, options):
        """Limpia el cache según el tipo especificado"""
        cache_type = options['cache_type']
        
        try:
            if cache_type == 'all':
                cache.clear()
                caches['vehicles'].clear()
                caches['seasons'].clear()
                self.stdout.write(
                    self.style.SUCCESS('✅ Todo el cache ha sido limpiado')
                )
            elif cache_type == 'vehicles':
                caches['vehicles'].clear()
                self.stdout.write(
                    self.style.SUCCESS('✅ Cache de vehículos limpiado')
                )
            elif cache_type == 'seasons':
                caches['seasons'].clear()
                self.stdout.write(
                    self.style.SUCCESS('✅ Cache de temporadas limpiado')
                )
            elif cache_type == 'default':
                cache.clear()
                self.stdout.write(
                    self.style.SUCCESS('✅ Cache por defecto limpiado')
                )
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error al limpiar cache: {e}')
            )

    def warmup_cache(self):
        """Precarga el cache con consultas comunes"""
        try:
            self.stdout.write('🔄 Precargando cache...')
            warm_up_cache()
            self.stdout.write(
                self.style.SUCCESS('✅ Cache precargado exitosamente')
            )
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error al precargar cache: {e}')
            )

    def show_stats(self):
        """Muestra estadísticas del cache"""
        try:
            stats = get_cache_stats()
            
            self.stdout.write(
                self.style.SUCCESS('📊 Estadísticas de Cache:')
            )
            
            for cache_name, cache_info in stats.items():
                self.stdout.write(f'  {cache_name}:')
                for key, value in cache_info.items():
                    self.stdout.write(f'    {key}: {value}')
                self.stdout.write('')
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error al obtener estadísticas: {e}')
            )

    def invalidate_cache(self, options):
        """Invalida cache específico"""
        vehicle_id = options.get('vehicle_id')
        delegation_id = options.get('delegation_id')
        
        try:
            if vehicle_id or delegation_id:
                invalidate_vehicle_cache(vehicle_id, delegation_id)
                self.stdout.write(
                    self.style.SUCCESS(
                        f'✅ Cache invalidado para vehículo: {vehicle_id}, '
                        f'delegación: {delegation_id}'
                    )
                )
            else:
                # Invalidar todo el cache de vehículos
                invalidate_vehicle_cache()
                self.stdout.write(
                    self.style.SUCCESS('✅ Todo el cache de vehículos invalidado')
                )
                
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error al invalidar cache: {e}')
            )
