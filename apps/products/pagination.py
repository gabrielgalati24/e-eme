from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response


class VehiclePagination(PageNumberPagination):
    """
    Paginación personalizada para vehículos con información adicional y optimizada para rendimiento.
    """
    page_size = 8  # Reducido de 10 a 8 para mejorar rendimiento
    page_size_query_param = 'page_size'
    max_page_size = 50  # Reducido de 100 a 50 para evitar consultas muy pesadas
    
    def get_paginated_response(self, data):
        return Response({
            'count': self.page.paginator.count,
            'next': self.get_next_link(),
            'previous': self.get_previous_link(),
            'total_pages': self.page.paginator.num_pages,
            'current_page': self.page.number,
            'page_size': self.get_page_size(self.request),
            'results': data
        }) 