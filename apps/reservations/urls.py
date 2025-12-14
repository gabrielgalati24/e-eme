from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    ReservationViewSet,
    AvailableVehiclesView,
    CaravanAvailabilityView,
    CaravanReservationDaysView,
    EmailDelegacionViewSet,
    EmailUserViewSet,
    ReservationPdfViewSet,
    DelegationVehiclePricingAvailabilityView,
    ReservationPaymentInfoView,
    TriggerPaymentReminderView,
    ReservationModificationEmailView,
    DiscountCouponViewSet,
    # ReservationExportExcelView - Movida a root_urls.py
)

# Importar la vista para manejar notificaciones de Redsys
from apps.payments.views import redsys_notification_view

router = DefaultRouter()
router.register(r"discount-coupons", DiscountCouponViewSet, basename="discountcoupon")
router.register(r"emails-delegacion", EmailDelegacionViewSet)
router.register(r"emails-user", EmailUserViewSet)
router.register(r"reservation-pdfs", ReservationPdfViewSet, basename="reservationpdf")
router.register(r"", ReservationViewSet, basename="reservations")

urlpatterns = [
    # Rutas específicas ANTES del router para evitar conflictos
    # NOTA: export-excel está definida en root_urls.py para evitar duplicación
    path(
        "available-vehicles/",
        AvailableVehiclesView.as_view(),
        name="available-vehicles",
    ),
    path(
        "caravan-availability/",
        CaravanAvailabilityView.as_view(),
        name="caravan-availability",
    ),
    path(
        "caravan-reservation-days/",
        CaravanReservationDaysView.as_view(),
        name="caravan-reservation-days",
    ),
    path(
        "redsys-notify/",
        redsys_notification_view,
        name="redsys-notify",
    ),
    path(
        'delegation-vehicle-pricing-availability/',
        DelegationVehiclePricingAvailabilityView.as_view(),
        name='delegation-vehicle-pricing-availability'
    ),
    path(
        'payment-info/',
        ReservationPaymentInfoView.as_view(),
        name='reservation-payment-info'
    ),
    path('trigger-payment-reminder/', TriggerPaymentReminderView.as_view(), name='trigger-payment-reminder'),
    path('<int:pk>/send-modification-email/', ReservationModificationEmailView.as_view(), name='send-modification-email'),
    
    # Router al final para que no capture las rutas específicas
    path("", include(router.urls)),
]
