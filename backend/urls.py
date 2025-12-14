from django.contrib import admin
from django.urls import path, include
from rest_framework import permissions
from drf_yasg.views import get_schema_view
from drf_yasg import openapi
from apps.users.views import CustomTokenObtainPairView, UserRegistrationView
from rest_framework_simplejwt.views import TokenRefreshView

schema_view = get_schema_view(
   openapi.Info(
      title="API del Proyecto",
      default_version='v1',
      description="Documentación de la API",
   ),
   public=True,
   permission_classes=(permissions.AllowAny,),
)

urlpatterns = [
    path("admin/", admin.site.urls),

    # --- API Routes ---
    # Rutas raíz de la API (incluye las de reservations)
    path('api/', include('apps.reservations.root_urls')),
    
    # Rutas de apps con prefijo
    path('api/products/', include('apps.products.urls')),
    path('api/users/', include('apps.users.urls')),
    path('api/delegation/', include('apps.delegation.urls')),  # Ruta original (singular)
    path('api/delegations/', include('apps.delegation.urls')), # Ruta nueva (plural)
    path('api/reservations/', include('apps.reservations.urls')),
    path('api/payments/', include('apps.payments.urls')),
    path('api/billing/', include('apps.billing.urls')),
    path('api/settings/', include('apps.settings.urls')),

    # --- Auth ---
    path('api/auth/register/', UserRegistrationView.as_view(), name='user_registration'),
    path('api/auth/login/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    
    # --- API Docs ---
    path('swagger/', schema_view.with_ui('swagger', cache_timeout=0), name='schema-swagger-ui'),
    path('redoc/', schema_view.with_ui('redoc', cache_timeout=0), name='schema-redoc'),
]