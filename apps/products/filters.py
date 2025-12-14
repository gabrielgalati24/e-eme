from datetime import datetime
import django_filters as filters
from .models import Vehicle, VehicleBlockedDate
from django.db.models import Q, F


class NumberInFilter(filters.BaseInFilter, filters.NumberFilter):
    pass


class VehicleFilter(filters.FilterSet):
    vehicle_model = filters.CharFilter(field_name='vehicle_model', lookup_expr='icontains')
    sale_year = filters.NumberFilter(field_name='sale_date', lookup_expr='year')
    purchase_year_from = filters.NumberFilter(method='filter_purchase_year_from')
    license_plate = filters.CharFilter(field_name='license_plate', lookup_expr='icontains')
    numero_bastidor = filters.CharFilter(field_name='numero_bastidor', lookup_expr='icontains')
    min_mileage = filters.NumberFilter(field_name='mileage', lookup_expr='gte')
    max_mileage = filters.NumberFilter(field_name='mileage', lookup_expr='lte')
    delegation = NumberInFilter(field_name='delegation', lookup_expr='in')
    for_rental = filters.BooleanFilter(field_name='for_rental')
    for_sale = filters.BooleanFilter(field_name='for_sale')
    sale_type = filters.CharFilter(field_name='sale_type')
    
    # Filtro para disponibilidad de vehículos (filtrando por is_available)
    available = filters.BooleanFilter(field_name='is_available')
    is_available = filters.BooleanFilter(field_name='is_available')
    
    # Nuevo filtro para capacidad de personas (que duerme)
    min_capacity_sleep = filters.NumberFilter(field_name='capacity_sleep', lookup_expr='gte')
    max_capacity_sleep = filters.NumberFilter(field_name='capacity_sleep', lookup_expr='lte')
    capacity_children = filters.NumberFilter(field_name='capacity_children', lookup_expr='exact')
    total_capacity = filters.NumberFilter(method='filter_total_capacity', label='Capacidad Total (adultos + niños)')
    
    # Filtros optimizados para precios
    min_price = filters.NumberFilter(method='filter_min_price')
    max_price = filters.NumberFilter(method='filter_max_price')
    
    # Filtro para marca
    brand = filters.CharFilter(field_name='brand', lookup_expr='icontains')
    
    # Nuevos filtros para los campos agregados
    motor = filters.CharFilter(field_name='motor', lookup_expr='icontains')
    cambio = filters.CharFilter(field_name='cambio')
    air_conditioning = filters.CharFilter(field_name='air_conditioning')
    vehicle_structure = filters.CharFilter(field_name='vehicle_structure')
    texto_destacado = filters.CharFilter(field_name='texto_destacado', lookup_expr='icontains')
    fecha_venta_from = filters.DateFilter(field_name='fecha_venta', lookup_expr='gte')
    fecha_venta_to = filters.DateFilter(field_name='fecha_venta', lookup_expr='lte')
    fecha_compra_from = filters.DateFilter(field_name='fecha_compra', lookup_expr='gte')
    fecha_compra_to = filters.DateFilter(field_name='fecha_compra', lookup_expr='lte')
    precio_compra_min = filters.NumberFilter(field_name='precio_compra', lookup_expr='gte')
    precio_compra_max = filters.NumberFilter(field_name='precio_compra', lookup_expr='lte')
    
    # Filtro para características específicas
    has_features = filters.CharFilter(method='filter_has_features')

    class Meta:
        model = Vehicle
        fields = [
            'for_rental',
            'for_sale',
            'sale_type',
            'delegation',
            'capacity_sleep',
            'visible_on_web',
            'sale_date',
            'purchase_date',
            'license_plate',
            'numero_bastidor',
            'available',
            'is_available',
            'min_capacity_sleep',
            'max_capacity_sleep',
            'brand',
            # Nuevos campos agregados
            'motor',
            'cambio',
            'air_conditioning',
            'vehicle_structure',
            'texto_destacado',
            'fecha_venta',
            'fecha_compra',
            'precio_compra',
        ]

    def filter_purchase_year_from(self, queryset, name, value):
        try:
            year = int(value)
            start_date = datetime(year=year, month=1, day=1)
            return queryset.filter(purchase_date__gte=start_date)
        except (ValueError, TypeError) as e:
            print(f"Error al filtrar por año de compra: {e}")
            return queryset

    def filter_min_price(self, queryset, name, value):
        """Filtra vehículos con precio mínimo en cualquier temporada >= value"""
        try:
            min_price = float(value)
            return queryset.filter(
                Q(reduced_season_price__gte=min_price) |
                Q(low_season_price__gte=min_price) |
                Q(mid_season_price__gte=min_price) |
                Q(mid_high_season_price__gte=min_price) |
                Q(high_season_price__gte=min_price)
            )
        except (ValueError, TypeError):
            return queryset

    def filter_max_price(self, queryset, name, value):
        """Filtra vehículos con precio máximo en todas las temporadas <= value"""
        try:
            max_price = float(value)
            return queryset.filter(
                reduced_season_price__lte=max_price,
                low_season_price__lte=max_price,
                mid_season_price__lte=max_price,
                mid_high_season_price__lte=max_price,
                high_season_price__lte=max_price
            )
        except (ValueError, TypeError):
            return queryset

    def filter_has_features(self, queryset, name, value):
        """Filtra vehículos que tienen características específicas (separadas por comas)"""
        if not value:
            return queryset
        
        feature_names = [name.strip() for name in value.split(',')]
        return queryset.filter(features__name__in=feature_names).distinct()

    def filter_total_capacity(self, queryset, name, value):
        """Filtra vehículos cuya capacidad total (travel + children) es >= value"""
        try:
            capacity = int(value)
            return queryset.annotate(
                total_capacity=F('capacity_travel') + F('capacity_children')
            ).filter(total_capacity__gte=capacity)
        except (ValueError, TypeError):
            return queryset

class VehicleBlockedDateFilter(filters.FilterSet):
    vehicle = filters.NumberFilter(field_name='vehicle')
    start_date_after = filters.DateFilter(field_name='start_date', lookup_expr='gte')
    end_date_before = filters.DateFilter(field_name='end_date', lookup_expr='lte')
    
    # Filtro para encontrar bloqueos activos en una fecha específica
    active_on = filters.DateFilter(method='filter_active_on')
    
    # Filtro para encontrar bloqueos por delegación
    delegation = filters.NumberFilter(field_name='vehicle__delegation')
    
    # Filtro para bloqueos futuros
    future_only = filters.BooleanFilter(method='filter_future_only')
    
    def filter_active_on(self, queryset, name, value):
        """
        Filtra bloqueos que están activos en una fecha específica.
        """
        return queryset.filter(
            Q(start_date__lte=value) & Q(end_date__gte=value)
        )
    
    def filter_future_only(self, queryset, name, value):
        """
        Filtra solo bloqueos futuros (que terminan después de hoy).
        """
        if value:
            from django.utils import timezone
            today = timezone.now().date()
            return queryset.filter(end_date__gte=today)
        return queryset
    
    class Meta:
        model = VehicleBlockedDate
        fields = ['vehicle', 'start_date_after', 'end_date_before', 'active_on', 'delegation', 'future_only']