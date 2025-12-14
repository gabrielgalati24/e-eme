from django.urls import path, include
from rest_framework_nested import routers
from .views import (
    VehicleViewSet, 
    VehicleBlockedDateViewSet, 
    FeatureViewSet, 
    AccessoryViewSet, 
    ExtraViewSet, 
    VehicleFeatureViewSet,
    VehicleImageViewSet,
    PublicVehicleListView,
    PublicVehiclesForSaleListView,
    BulkUpdateDaysView
)

# Router principal
router = routers.DefaultRouter()
router.register(r'vehicles', VehicleViewSet, basename='vehicle')
router.register(r'vehicle-blocked-dates', VehicleBlockedDateViewSet, basename='vehicle-blocked-dates')
router.register(r'features', FeatureViewSet, basename='feature')
router.register(r'vehicle-features', VehicleFeatureViewSet, basename='vehicle-feature')
router.register(r'accessories', AccessoryViewSet, basename='accessory')
router.register(r'extras', ExtraViewSet, basename='extra')

# Router anidado para las imágenes de los vehículos
vehicles_router = routers.NestedDefaultRouter(router, r'vehicles', lookup='vehicle')
vehicles_router.register(r'images', VehicleImageViewSet, basename='vehicle-images')

# URL patterns
urlpatterns = [
    path('vehicles/bulk-update-days/', BulkUpdateDaysView.as_view(), name='vehicle-bulk-update-days'),
    path('public-vehicles/', PublicVehicleListView.as_view(), name='public-vehicle-list'),
    path('public-vehicles/for-sale/', PublicVehiclesForSaleListView.as_view(), name='public-vehicle-sale-list'),
    path('', include(router.urls)),
    path('', include(vehicles_router.urls)),
]
