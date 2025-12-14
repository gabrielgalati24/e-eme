from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import InvoiceViewSet, DelegationInvoiceViewSet, DepositInvoiceViewSet

router = DefaultRouter()
router.register(r'invoices', InvoiceViewSet, basename='invoice')
router.register(r'delegation-invoices', DelegationInvoiceViewSet, basename='delegation-invoice')
router.register(r'deposit-invoices', DepositInvoiceViewSet, basename='deposit-invoice')

urlpatterns = [
    path('', include(router.urls)),
]
