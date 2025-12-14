# apps/delegation/urls.py

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import DelegationViewSet, ExtraViewSet

router = DefaultRouter()
router.register(r'', DelegationViewSet, basename='delegation')

# Definir un router separado para los extras
extras_router = DefaultRouter()
extras_router.register(r'', ExtraViewSet, basename='extra')

urlpatterns = [
    # Redirigir a /api/delegation/extras/ para el ExtraViewSet
    path('extras/', include(extras_router.urls)),
    # Incluir las rutas de delegaciones
    path('', include(router.urls)),
]
# ...existing code...