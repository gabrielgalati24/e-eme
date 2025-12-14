from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    SeasonPeriodViewSet,
    VehicleReservationSummaryView,
    VehiclePricingBySeasonView,
    FianzaDetailView,
    ReservationPaymentViewSet,
    CaravanAvailabilityView,
    TriggerPaymentReminderView,
    AvailableVehiclesView,
    AvailableVehiclesV2View,
    CaravanReservationDaysView,
    DelegationVehiclePricingAvailabilityView,
    ReservationPaymentInfoView,
    ReservationModificationEmailView,
    ReservationPdfViewSet,
    ReservationViewSet,
    EmailDelegacionViewSet,
    EmailUserViewSet,
    NotificationEmailView,
    NotificationConfigViewSet,
    VehicleAvailabilityView,
    DiscountCouponViewSet,
)

# Importar la vista para manejar notificaciones de Redsys
from apps.payments.views import redsys_notification_view

# Router para las rutas a nivel de API
router = DefaultRouter()
router.register(r'seasons', SeasonPeriodViewSet, basename='seasons')
router.register(r'reservation-pdfs', ReservationPdfViewSet, basename='reservationpdf-root')
router.register(r'discount-coupons', DiscountCouponViewSet, basename='discountcoupon-root')
router.register(r'reservations', ReservationViewSet, basename='reservations-root')
router.register(r'emails-delegacion', EmailDelegacionViewSet, basename='emails-delegacion-root')
router.register(r'emails-user', EmailUserViewSet, basename='emails-user-root')
router.register(r'notification-configs', NotificationConfigViewSet, basename='notification-configs-root')

# Estas son las rutas que estarán en /api/
urlpatterns = [
    # RUTAS ESPECÍFICAS PRIMERO (antes del router para evitar conflictos)
    path('reservations/<int:pk>/send-modification-email/', ReservationModificationEmailView.as_view(), name='send-modification-email-root'),
    path('vehicle-reservation-summary/', VehicleReservationSummaryView.as_view(), name='vehicle-reservation-summary-root'),
    path('vehicle-pricing-by-season/', VehiclePricingBySeasonView.as_view(), name='vehicle-pricing-by-season-root'),
    path('fianza/', FianzaDetailView.as_view(), name='fianza-detail-root'),
    path('caravan-availability/', CaravanAvailabilityView.as_view(), name='caravan-availability-root'),
    path('reservation-payments/', ReservationPaymentViewSet.as_view({'get': 'list', 'post': 'create'}), name='reservation-payments-list-root'),
    path('reservation-payments/<int:pk>/', ReservationPaymentViewSet.as_view({'get': 'retrieve', 'put': 'update', 'patch': 'partial_update', 'delete': 'destroy'}), name='reservation-payments-detail-root'),
    path('trigger-payment-reminder/', TriggerPaymentReminderView.as_view(), name='trigger-payment-reminder-root'),
    path('available-vehicles/', AvailableVehiclesView.as_view(), name='available-vehicles-root'),
    path('caravan-reservation-days/', CaravanReservationDaysView.as_view(), name='caravan-reservation-days-root'),
    path('redsys-notify/', redsys_notification_view, name='redsys-notify-root'),
    path('delegation-vehicle-pricing-availability/', DelegationVehiclePricingAvailabilityView.as_view(), name='delegation-vehicle-pricing-availability-root'),
    path('payment-info/', ReservationPaymentInfoView.as_view(), name='reservation-payment-info-root'),
    path('notification-email/', NotificationEmailView.as_view(), name='notification-email-root'),
    path('api/vehicles/<int:id>/availability/', VehicleAvailabilityView.as_view(), name='vehicle-availability'),
    
    # V2 API ROUTES
    path('v2/available-vehicles/', AvailableVehiclesV2View.as_view(), name='available-vehicles-v2'),
    
    # ROUTER AL FINAL para que no capture las rutas específicas
    path('', include(router.urls)),
] 