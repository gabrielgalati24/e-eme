from django.urls import path
from .views import CompanySettingAPIView, CompanySettingPublicAPIView

urlpatterns = [
    path('company/', CompanySettingAPIView.as_view(), name='company-settings'),
    path('company/public/', CompanySettingPublicAPIView.as_view(), name='company-settings-public'),
]
