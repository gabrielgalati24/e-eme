from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import permissions, status
from .models import CompanySetting
from .serializers import CompanySettingSerializer

class IsAdminOrReadOnly(permissions.BasePermission):
    """
    Permiso personalizado para permitir solo a los administradores editar.
    """
    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user and request.user.is_staff

class CompanySettingAPIView(APIView):
    """
    Vista para obtener y actualizar la configuración de la empresa.
    """
    permission_classes = [permissions.IsAuthenticated, IsAdminOrReadOnly]

    def get(self, request, *args, **kwargs):
        settings = CompanySetting.get_solo()
        serializer = CompanySettingSerializer(settings)
        return Response(serializer.data)

    def put(self, request, *args, **kwargs):
        settings = CompanySetting.get_solo()
        serializer = CompanySettingSerializer(settings, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class CompanySettingPublicAPIView(APIView):
    """Endpoint público de solo lectura con la configuración de la empresa."""
    permission_classes = [permissions.AllowAny]

    def get(self, request, *args, **kwargs):
        settings = CompanySetting.get_solo()
        serializer = CompanySettingSerializer(settings)
        return Response(serializer.data)
