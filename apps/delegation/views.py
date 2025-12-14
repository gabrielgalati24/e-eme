from rest_framework import viewsets, status, serializers
from django.http import HttpResponse
import pandas as pd
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from django.conf import settings
import boto3
from uuid import uuid4
from .models import Delegation, Extra
from .serializers import DelegationSerializer, ExtraSerializer
from apps.billing.serializers_control import DelegationInvoiceControlSerializer
from rest_framework_simplejwt.authentication import JWTAuthentication


class DelegationViewSet(viewsets.ModelViewSet):
    queryset = Delegation.objects.all()
    serializer_class = DelegationSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    parser_classes = [MultiPartParser, FormParser, JSONParser]  # Para procesar archivos en FormData y datos JSON

    def get_queryset(self):
        """
        Filtra las delegaciones que el usuario puede ver.
        Admite los siguientes parámetros de consulta:
        - `status`: `active` (defecto), `archived`, `all`.
        - `slug`: Filtra por el campo `url_amigable`.
        """
        user = self.request.user
        base_queryset = Delegation.objects.all()

        # Filtrar por slug si se proporciona
        slug = self.request.query_params.get('slug', None)
        if slug:
            base_queryset = base_queryset.filter(url_amigable=slug)

        # Para vistas de detalle, no filtrar por estado para permitir el acceso a delegaciones archivadas.
        if self.action == 'list':
            status_filter = self.request.query_params.get('status', 'active').lower()
            if status_filter == 'active':
                base_queryset = base_queryset.filter(is_archived=False)
            elif status_filter == 'archived':
                base_queryset = base_queryset.filter(is_archived=True)
            # Si es 'all', no se aplica ningún filtro de archivado.

        # Ordenar primero por estado (activas primero) y luego alfabéticamente por nombre
        base_queryset = base_queryset.order_by('is_archived', 'name')

        if user.is_authenticated:
            if user.is_superuser or getattr(user, "role", None) == "admin":
                return base_queryset
            elif getattr(user, "role", None) == "delegation":
                # Limitar a su propia delegación
                if getattr(user, "delegation_id", None):
                    return base_queryset.filter(id=user.delegation_id)
                return Delegation.objects.none()
            else:
                return Delegation.objects.none()
        else:
            return base_queryset

    @action(
        detail=False,
        methods=["get"],
        url_path="me",
        permission_classes=[IsAuthenticated],
        authentication_classes=[JWTAuthentication],
    )
    def my_delegation(self, request):
        """Devuelve la delegación asociada al usuario autenticado."""
        user = request.user

        if getattr(user, "role", None) != "delegation":
            return Response(
                {"detail": "Solo disponible para usuarios con rol delegación."},
                status=status.HTTP_403_FORBIDDEN,
            )

        delegation_id = getattr(user, "delegation_id", None)
        if not delegation_id:
            return Response(
                {"detail": "El usuario no tiene delegación asignada."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            delegation = Delegation.objects.get(pk=delegation_id)
        except Delegation.DoesNotExist:
            return Response(
                {"detail": "La delegación asignada no existe."},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = self.get_serializer(delegation)
        return Response(serializer.data, status=status.HTTP_200_OK)

    @action(
        detail=True,
        methods=["patch"],
        url_path="invoice-control",
        permission_classes=[IsAuthenticated],
        authentication_classes=[JWTAuthentication],
    )
    def update_invoice_control(self, request, pk=None):
        """
        Permite a administradores (o a la delegación dueña) ajustar el control de facturación.
        Campos soportados: last_invoice_number, current_prefix, last_issue_date.
        """
        user = request.user

        user_role = getattr(user, "role", None)
        if not (user.is_superuser or user_role in {"admin", "delegation"}):
            return Response(
                {"detail": "No tienes permisos para editar controles de facturación."},
                status=status.HTTP_403_FORBIDDEN,
            )

        delegation = self.get_object()

        if user_role == "delegation" and getattr(user, "delegation_id", None) != delegation.id:
            return Response(
                {"detail": "Solo puedes editar el control de tu delegación."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from apps.billing.models import DelegationInvoiceControl
        from django.utils import timezone
        from django.utils.dateparse import parse_date

        control, _ = DelegationInvoiceControl.objects.get_or_create(
            delegation=delegation,
            defaults={
                "current_year": timezone.now().year,
                "current_prefix": self._get_delegation_prefix(delegation),
                "last_invoice_number": 0,
            },
        )

        payload_errors = {}

        if "last_invoice_number" in request.data:
            try:
                control.last_invoice_number = int(request.data["last_invoice_number"])
            except (TypeError, ValueError):
                payload_errors["last_invoice_number"] = ["Debe ser un número entero."]

        if "current_prefix" in request.data:
            prefix = str(request.data["current_prefix"]).upper()
            if len(prefix) > 10:
                payload_errors["current_prefix"] = ["El prefijo no puede tener más de 10 caracteres."]
            else:
                control.current_prefix = prefix

        if "last_issue_date" in request.data:
            parsed_date = parse_date(str(request.data["last_issue_date"]))
            if not parsed_date:
                payload_errors["last_issue_date"] = ["Formato de fecha inválido (YYYY-MM-DD)."]
            else:
                control.last_issue_date = parsed_date
                control.current_year = parsed_date.year

        if payload_errors:
            return Response(payload_errors, status=status.HTTP_400_BAD_REQUEST)

        control.save()

        serializer = DelegationInvoiceControlSerializer(control)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def upload_pdf_to_spaces(self, file_obj):
        """
        Sube el archivo PDF a DigitalOcean Spaces y devuelve la URL pública.
        """
        session = boto3.session.Session()
        client = session.client(
            "s3",
            region_name=settings.DO_SPACES_REGION,
            endpoint_url=settings.DO_SPACES_ENDPOINT,
            aws_access_key_id=settings.DO_SPACES_KEY,
            aws_secret_access_key=settings.DO_SPACES_SECRET,
        )
        file_extension = file_obj.name.split(".")[-1]
        file_name = f"{uuid4()}.{file_extension}"

        client.upload_fileobj(
            file_obj,
            settings.DO_SPACES_BUCKET,
            file_name,
            ExtraArgs={"ACL": "public-read", "ContentType": file_obj.content_type},
        )
        return f"{settings.DO_SPACES_ENDPOINT}/{settings.DO_SPACES_BUCKET}/{file_name}"

    def update(self, request, *args, **kwargs):
        """
        Actualiza una delegación, procesando el archivo PDF si se envía.
        """
        partial = kwargs.pop("partial", False)
        instance = self.get_object()

        # Si se envía el archivo de instrucciones, se sube y se asigna la URL a la instancia
        # Buscar el archivo con diferentes nombres posibles
        pdf_file = None
        if "ficheroInstrucciones" in request.FILES:
            pdf_file = request.FILES["ficheroInstrucciones"]
        elif "pdf" in request.FILES:
            pdf_file = request.FILES["pdf"]
        
        if pdf_file:
            file_url = self.upload_pdf_to_spaces(pdf_file)
            instance.pdf_instructions = file_url

        # Procesa los demás datos enviados en request.data
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        # Suponiendo que la delegación tiene relación con vehículos
        if hasattr(instance, "vehicles") and instance.vehicles.exists():
            return Response(
                {
                    "error": "No se puede eliminar la delegación con vehículos asociados."
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["delete"], url_path="force-delete")
    def force_delete(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get", "post"], url_path="extras")
    def extras(self, request, pk=None):
        """
        Maneja operaciones de extras para una delegación específica.
        GET: Obtiene todos los extras
        POST: Crea un nuevo extra
        """
        delegation = self.get_object()
        
        if request.method == 'GET':
            extras_query = Extra.objects.filter(delegation=delegation)
            
            # Por defecto, solo mostrar los visibles, a menos que se indique lo contrario
            show_all = request.query_params.get('show_all', 'false').lower() == 'true'
            if not show_all:
                extras_query = extras_query.filter(visible_en_web=True)

            serializer = ExtraSerializer(extras_query, many=True)
            return Response(serializer.data)
        
        elif request.method == 'POST':
            # Copiar los datos de la solicitud y asociarlos a la delegación actual
            data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
            serializer = ExtraSerializer(data=data)
            
            if serializer.is_valid():
                serializer.save(delegation=delegation)
                return Response(serializer.data, status=status.HTTP_201_CREATED)
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    @action(detail=True, methods=["post"], url_path="archive")
    def archive(self, request, pk=None):
        """
        Archiva una delegación.
        POST /api/delegations/{id}/archive/
        """
        delegation = self.get_object()
        delegation.archive()
        serializer = self.get_serializer(delegation)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    @action(detail=True, methods=["post"], url_path="unarchive")
    def unarchive(self, request, pk=None):
        """
        Desarchiva una delegación.
        POST /api/delegations/{id}/unarchive/
        """
        delegation = self.get_object()
        delegation.unarchive()
        serializer = self.get_serializer(delegation)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    @action(
        detail=False,
        methods=["patch"],
        url_path="me/invoice-control",
        permission_classes=[IsAuthenticated],
        authentication_classes=[JWTAuthentication],
    )
    def update_my_invoice_control(self, request):
        """
        Actualiza el control de facturación de la delegación del usuario autenticado.
        Solo permite modificar: last_invoice_number y current_prefix
        """
        user = request.user

        if getattr(user, "role", None) != "delegation":
            return Response(
                {"detail": "Solo disponible para usuarios con rol delegación."},
                status=status.HTTP_403_FORBIDDEN,
            )

        delegation_id = getattr(user, "delegation_id", None)
        if not delegation_id:
            return Response(
                {"detail": "El usuario no tiene delegación asignada."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            delegation = Delegation.objects.get(pk=delegation_id)
        except Delegation.DoesNotExist:
            return Response(
                {"detail": "La delegación asignada no existe."},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Obtener o crear el control de facturación
        from apps.billing.models import DelegationInvoiceControl
        from django.utils import timezone
        
        control, created = DelegationInvoiceControl.objects.get_or_create(
            delegation=delegation,
            defaults={
                'current_year': timezone.now().year,
                'current_prefix': self._get_delegation_prefix(delegation),
                'last_invoice_number': 0
            }
        )

        # Solo permitir actualizar last_invoice_number y current_prefix
        if 'last_invoice_number' in request.data:
            try:
                control.last_invoice_number = int(request.data['last_invoice_number'])
            except (ValueError, TypeError):
                return Response(
                    {"last_invoice_number": ["Debe ser un número entero."]},
                    status=status.HTTP_400_BAD_REQUEST
                )

        if 'current_prefix' in request.data:
            prefix = str(request.data['current_prefix']).upper()
            if len(prefix) > 10:
                return Response(
                    {"current_prefix": ["El prefijo no puede tener más de 10 caracteres."]},
                    status=status.HTTP_400_BAD_REQUEST
                )
            control.current_prefix = prefix

        control.save()

        # Retornar los datos actualizados de la delegación
        serializer = self.get_serializer(delegation)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    def _get_delegation_prefix(self, delegation):
        """Obtiene el prefijo de la delegación."""
        raw_prefix = delegation.reservation_code_prefix or delegation.name
        
        if raw_prefix:
            prefix = ''.join(filter(str.isalpha, raw_prefix.upper()))[:2]
        else:
            prefix = "XX"
        
        return prefix.ljust(2, 'X')

    
    @action(detail=False, methods=["get"], url_path="archived")
    def archived(self, request):
        """
        Obtiene solo las delegaciones archivadas.
        GET /api/delegations/archived/
        """
        archived_delegations = Delegation.get_archived()
        serializer = self.get_serializer(archived_delegations, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="export-excel")
    def export_delegations_to_excel(self, request):
        """
        Exporta un listado de delegaciones y sus extras a un archivo Excel con dos hojas separadas.
        """
        queryset = self.get_queryset().prefetch_related('extras')

        delegations_data = []
        extras_data = []

        for delegation in queryset:
            delegations_data.append({
                "ID": delegation.id,
                "Nombre": delegation.name,
                "Localización": delegation.location,
                "URL Amigable": delegation.url_amigable,
                "URL Reseñas Google": delegation.url_resenas_google,
                "Razón Social": delegation.razon_social,
                "CIF": delegation.cif,
                "Dirección": delegation.direccion,
                "Localidad": delegation.localidad,
                "Provincia": delegation.provincia,
                "CP": delegation.cp,
                "Dirección Nave": delegation.warehouse_address,
                "URL Google Maps": delegation.google_maps_url,
                "Comisión": delegation.comision,
                "Visible": "Si" if delegation.visible else "No",
                "Mostrar por Defecto": "Si" if delegation.mostrar_por_defecto else "No",
                "Nombre Contacto": delegation.nombre_contacto,
                "Teléfono": delegation.telefono,
                "Email": delegation.email,
                "Emails Formularios": delegation.emails_formularios,
                "URL Visita Modelos": delegation.concertar_visita_modelos,
                "URL Visita Ocasión": delegation.concertar_visita_ocasion,
                "PDF Instrucciones": delegation.pdf_instructions,
                "Términos y Condiciones": delegation.terms_and_conditions,
                "Archivado": "Si" if delegation.is_archived else "No",
                "Fecha Archivado": delegation.archived_at.strftime("%Y-%m-%d %H:%M:%S") if delegation.archived_at else "No"
            })

            for extra in delegation.extras.all():
                extras_data.append({
                    "ID Delegación": delegation.id,
                    "Nombre Delegación": delegation.name,
                    "ID Extra": extra.id,
                    "Nombre Extra": extra.nombre,
                    "Descripción": extra.descripcion,
                    "Precio": extra.precio,
                    "Visible en Web": "Si" if extra.visible_en_web else "No"
                })

        df_delegations = pd.DataFrame(delegations_data)
        df_extras = pd.DataFrame(extras_data)

        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = 'attachment; filename=delegaciones_y_extras.xlsx'

        with pd.ExcelWriter(response, engine='openpyxl') as writer:
            df_delegations.to_excel(writer, sheet_name='Delegaciones', index=False)
            df_extras.to_excel(writer, sheet_name='Extras', index=False)

        return response


class ExtraViewSet(viewsets.ModelViewSet):
    queryset = Extra.objects.all()
    serializer_class = ExtraSerializer
    permission_classes = [AllowAny]
    authentication_classes = []
    parser_classes = [JSONParser]  # Para procesar solicitudes JSON

    def get_queryset(self):
        """
        Filtra los extras. Por defecto, solo muestra los visibles en la web.
        - `show_all=true`: Muestra todos los extras (visibles y no visibles).
        - `delegation_id=<id>`: Filtra por delegación.
        
        Para operaciones de actualización (PUT/PATCH) y eliminación (DELETE),
        se incluyen todos los extras para evitar errores 404.
        """
        queryset = Extra.objects.all()
        show_all = self.request.query_params.get('show_all', 'false').lower() == 'true'
        delegation_id = self.request.query_params.get('delegation_id')

        # Para operaciones de actualización y eliminación, incluir todos los extras
        if self.action in ['update', 'partial_update', 'destroy', 'retrieve']:
            # No filtrar por visible_en_web para estas operaciones
            pass
        elif not show_all:
            queryset = queryset.filter(visible_en_web=True)

        if delegation_id:
            queryset = queryset.filter(delegation_id=delegation_id)
            
        return queryset

    def perform_create(self, serializer):
        """
        Al crear un extra, asegurarse de que esté asociado a una delegación.
        """
        delegation_id = serializer.validated_data.get('delegation_id')
        if delegation_id:
            try:
                delegation = Delegation.objects.get(id=delegation_id)
                serializer.save(delegation=delegation)
            except Delegation.DoesNotExist:
                raise serializers.ValidationError({"delegation_id": "La delegación especificada no existe."})
        else:
            raise serializers.ValidationError({"delegation_id": "Debe especificar una delegación."})
