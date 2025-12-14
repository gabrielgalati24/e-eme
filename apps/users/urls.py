# apps/users/urls.py

from django.urls import path, include
from rest_framework import routers
from .views import (
    UserRegistrationView,
    CustomTokenObtainPairView,
    UserViewSet,
    UserMeView,
    CurrentUserView,
    PasswordSetupRequestView,
    PasswordSetupConfirmView,
    PasswordSetupStatusView,
    ExistingUserRegistrationView,
    PasswordResetRequestView,
    PasswordResetConfirmView,
    PasswordResetStatusView,
)

router = routers.DefaultRouter()
router.register(r'', UserViewSet, basename='user')  # Registrar sin prefijo adicional

urlpatterns = [
    path('register/', UserRegistrationView.as_view(), name='user_registration'),  # Ruta para registro de usuarios
    path('register/existing/', ExistingUserRegistrationView.as_view(), name='existing_user_registration'),  # Ruta para usuario existente que intenta registrarse
    path('me/', UserMeView.as_view(), name='user_me'), # Ruta optimizada para obtener datos del usuario actual
    path('current-user/', CurrentUserView.as_view(), name='current_user'),  # Ruta para obtener datos del usuario actual
    path('password-setup/request/', PasswordSetupRequestView.as_view(), name='password_setup_request'),  # Solicitar configuración de contraseña
    path('password-setup/confirm/', PasswordSetupConfirmView.as_view(), name='password_setup_confirm'),  # Confirmar nueva contraseña
    path('password-setup/status/<str:uid>/<str:token>/', PasswordSetupStatusView.as_view(), name='password_setup_status'),  # Verificar estado del token
    path('password-reset/request/', PasswordResetRequestView.as_view(), name='password_reset_request'),  # Solicitar restablecimiento de contraseña
    path('password-reset/confirm/', PasswordResetConfirmView.as_view(), name='password_reset_confirm'),  # Confirmar nueva contraseña con token
    path('password-reset/status/<str:token>/', PasswordResetStatusView.as_view(), name='password_reset_status'),  # Verificar estado del token
    path('', include(router.urls)),  # Incluir las rutas del ViewSet
]