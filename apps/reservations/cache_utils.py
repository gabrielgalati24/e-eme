"""
Utilidades de cache para endpoints optimizados de vehículos y reservas.
Proporciona funciones para invalidar cache de manera inteligente cuando los datos cambian.
"""

from django.core.cache import cache, caches
import hashlib
import json
import logging

logger = logging.getLogger(__name__)

def generate_cache_pattern_keys():
    """
    Genera patrones de claves de cache para invalidación masiva.
    """
    return [
        'vehicle_summary_*',
        'vehicle_pricing_*',
        'delegation_vehicle_*'
    ]

def invalidate_vehicle_cache(vehicle_id=None, delegation_id=None):
    """
    Invalida el cache relacionado con vehículos específicos o delegaciones.
    
    Args:
        vehicle_id: ID del vehículo específico a invalidar
        delegation_id: ID de la delegación a invalidar
    """
    try:
        # Obtener todas las instancias de cache
        default_cache = cache
        vehicles_cache = caches['vehicles']
        seasons_cache = caches['seasons']
        
        # Patrones de invalidación
        patterns_to_clear = []
        
        if vehicle_id:
            # Invalidar cache específico del vehículo
            patterns_to_clear.extend([
                f'vehicle_summary_*vehicle_id*{vehicle_id}*',
                f'vehicle_pricing_*vehicle_id*{vehicle_id}*'
            ])
            logger.info(f"Invalidando cache para vehículo ID: {vehicle_id}")
        
        if delegation_id:
            # Invalidar cache específico de la delegación
            patterns_to_clear.extend([
                f'vehicle_summary_*delegation_id*{delegation_id}*',
                f'vehicle_pricing_*delegation_id*{delegation_id}*',
                f'delegation_vehicle_*{delegation_id}*'
            ])
            logger.info(f"Invalidando cache para delegación ID: {delegation_id}")
        
        # Si no se especifica nada, invalidar todo el cache de vehículos
        if not vehicle_id and not delegation_id:
            vehicles_cache.clear()
            logger.info("Cache de vehículos completamente invalidado")
            return
        
        # Invalidar claves específicas (simulación de patrón ya que locmem no soporta wildcards)
        # En un entorno de producción con Redis, esto sería más eficiente
        _clear_cache_by_patterns(default_cache, patterns_to_clear)
        _clear_cache_by_patterns(vehicles_cache, patterns_to_clear)
        
    except Exception as e:
        logger.error(f"Error al invalidar cache de vehículos: {e}")

def invalidate_season_cache(delegation_id=None):
    """
    Invalida el cache relacionado con temporadas y precios.
    
    Args:
        delegation_id: ID de la delegación específica (opcional)
    """
    try:
        seasons_cache = caches['seasons']
        
        if delegation_id:
            # Invalidar cache específico de la delegación
            patterns = [f'*delegation_id*{delegation_id}*']
            _clear_cache_by_patterns(seasons_cache, patterns)
            logger.info(f"Cache de temporadas invalidado para delegación ID: {delegation_id}")
        else:
            # Invalidar todo el cache de temporadas
            seasons_cache.clear()
            logger.info("Cache de temporadas completamente invalidado")
            
        # También invalidar cache de vehículos ya que los precios pueden haber cambiado
        invalidate_vehicle_cache()
        
    except Exception as e:
        logger.error(f"Error al invalidar cache de temporadas: {e}")

def invalidate_reservation_cache(vehicle_id=None, delegation_id=None):
    """
    Invalida el cache cuando se crean, modifican o eliminan reservas.
    
    Args:
        vehicle_id: ID del vehículo afectado
        delegation_id: ID de la delegación afectada
    """
    try:
        # Las reservas afectan principalmente al cache de resumen de vehículos
        invalidate_vehicle_cache(vehicle_id, delegation_id)
        logger.info(f"Cache de reservas invalidado para vehículo: {vehicle_id}, delegación: {delegation_id}")
        
    except Exception as e:
        logger.error(f"Error al invalidar cache de reservas: {e}")

def _clear_cache_by_patterns(cache_instance, patterns):
    """
    Simula la limpieza de cache por patrones para backends que no lo soportan nativamente.
    En un entorno de producción con Redis, esto se haría de manera más eficiente.
    
    Args:
        cache_instance: Instancia del cache
        patterns: Lista de patrones a limpiar
    """
    # Para locmem cache, no hay manera eficiente de hacer esto
    # En producción con Redis se usaría SCAN con patrones
    # Por ahora, simplemente limpiamos todo el cache
    cache_instance.clear()

def warm_up_cache():
    """
    Precarga el cache con consultas comunes para mejorar el rendimiento inicial.
    """
    try:
        from .views import VehicleReservationSummaryView, VehiclePricingBySeasonView
        from django.test import RequestFactory
        
        factory = RequestFactory()
        
        # Simular requests comunes para precargar cache
        common_requests = [
            {'visible_on_web': 'true'},
            {'visible_on_web': 'true', 'months_lookahead': '18'},
            {}  # Sin filtros
        ]
        
        summary_view = VehicleReservationSummaryView()
        pricing_view = VehiclePricingBySeasonView()
        
        for params in common_requests:
            try:
                # Crear request simulado
                request = factory.get('/api/vehicle-reservation-summary/', params)
                request.query_params = params
                
                # Ejecutar vista para cargar cache
                summary_view.get(request)
                pricing_view.get(request)
                
            except Exception as e:
                logger.warning(f"Error al precargar cache con parámetros {params}: {e}")
        
        logger.info("Cache precargado exitosamente")
        
    except Exception as e:
        logger.error(f"Error al precargar cache: {e}")

def get_cache_stats():
    """
    Obtiene estadísticas básicas del cache para monitoreo.
    """
    try:
        stats = {}
        
        for cache_name in ['default', 'vehicles', 'seasons']:
            cache_instance = caches[cache_name]
            # Para locmem cache, las estadísticas son limitadas
            stats[cache_name] = {
                'backend': cache_instance.__class__.__name__,
                'location': getattr(cache_instance, '_cache', {}).get('_location', 'unknown')
            }
        
        return stats
        
    except Exception as e:
        logger.error(f"Error al obtener estadísticas de cache: {e}")
        return {}
