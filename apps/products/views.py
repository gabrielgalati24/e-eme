import boto3
from django.urls import resolve  # Importa resolve
from rest_framework import viewsets, status, generics
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from django.http import HttpResponse
from rest_framework.exceptions import ValidationError
from django.conf import settings
from uuid import uuid4
import openpyxl
from openpyxl import Workbook
from django.utils import timezone
from datetime import datetime
from django.db import models
import io
from django.core.cache import cache
import hashlib
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver

from .models import Vehicle, VehicleImage, VehicleInstructionsFile, VehicleBlockedDate, Feature, Accessory, VehicleFeature
from .serializers import (
    VehicleSerializer, 
    VehicleBlockedDateSerializer, 
    FeatureSerializer, 
    AccessorySerializer, 
    ExtraSerializer, 
    VehicleFeatureSerializer,
    VehicleImageSerializer,
    PublicVehicleSerializer,
    BulkUpdateDaysSerializer
)
from .filters import VehicleFilter, VehicleBlockedDateFilter
from .pagination import VehiclePagination
from .permissions import (
    CanCreateVehicle,
    CanReadVehicle,
    CanEditVehicle,
    CanDeleteVehicle,
)
from apps.users.models import CustomUser
from apps.delegation.models import Extra
from rest_framework_simplejwt.authentication import JWTAuthentication


class VehicleImageViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gestionar las imágenes de los vehículos.
    Permite crear, actualizar, y eliminar imágenes, así como designar una como principal y reordenarlas.
    """
    queryset = VehicleImage.objects.all()
    serializer_class = VehicleImageSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        """Filtra las imágenes por el vehículo especificado en la URL."""
        vehicle_pk = self.kwargs.get('vehicle_pk')
        if vehicle_pk:
            return VehicleImage.objects.filter(vehicle__pk=vehicle_pk)
        return VehicleImage.objects.all()

    def upload_image_to_spaces(self, image_file):
        """
        Sube una imagen a DigitalOcean Spaces y devuelve la URL.
        """
        session = boto3.session.Session()
        client = session.client(
            "s3",
            region_name=settings.DO_SPACES_REGION,
            endpoint_url=settings.DO_SPACES_ENDPOINT,
            aws_access_key_id=settings.DO_SPACES_KEY,
            aws_secret_access_key=settings.DO_SPACES_SECRET,
        )

        file_extension = image_file.name.split(".")[-1]
        file_name = f"{uuid4()}.{file_extension}"

        client.upload_fileobj(
            image_file,
            settings.DO_SPACES_BUCKET,
            file_name,
            ExtraArgs={"ACL": "public-read", "ContentType": image_file.content_type},
        )
        return f"{settings.DO_SPACES_ENDPOINT}/{settings.DO_SPACES_BUCKET}/{file_name}"

    def perform_create(self, serializer):
        """Maneja la subida de imagen al crear una nueva imagen."""
        image_file = self.request.FILES.get('image_file')
        if image_file:
            # Validar tamaño de archivo (10 MB máximo)
            if image_file.size > 10 * 1024 * 1024:
                raise ValidationError({
                    "image_file": f'El archivo "{image_file.name}" supera el tamaño máximo permitido de 10 MB.'
                })
            
            # Subir imagen a Spaces y obtener URL
            image_url = self.upload_image_to_spaces(image_file)
            serializer.save(image_url=image_url)
        else:
            raise ValidationError({"image_file": "Este campo es requerido."})

    def perform_update(self, serializer):
        """Maneja la subida de imagen al actualizar una imagen existente."""
        image_file = self.request.FILES.get('image_file')
        if image_file:
            # Validar tamaño de archivo (10 MB máximo)
            if image_file.size > 10 * 1024 * 1024:
                raise ValidationError({
                    "image_file": f'El archivo "{image_file.name}" supera el tamaño máximo permitido de 10 MB.'
                })
            
            # Subir nueva imagen a Spaces y obtener URL
            image_url = self.upload_image_to_spaces(image_file)
            serializer.save(image_url=image_url)
        else:
            # Si no hay archivo nuevo, solo actualizar otros campos
            serializer.save()

    @action(detail=False, methods=['patch'], url_path='bulk-update')
    def bulk_update(self, request, *args, **kwargs):
        """
        Actualiza el orden y el estado 'is_principal' de múltiples imágenes en una sola petición.
        Espera una lista de objetos, cada uno con 'id', 'order', y 'is_principal'.
        Ej: [{'id': 1, 'order': 0, 'is_principal': True}, {'id': 2, 'order': 1, 'is_principal': False}]
        """
        image_data = request.data
        if not isinstance(image_data, list):
            return Response({"detail": "Se esperaba una lista de imágenes."}, status=status.HTTP_400_BAD_REQUEST)

        vehicle_pk = self.kwargs.get('vehicle_pk')
        updated_ids = []
        for data in image_data:
            try:
                image = VehicleImage.objects.get(pk=data.get('id'), vehicle__pk=vehicle_pk)
                # Actualizar solo los campos necesarios
                image.order = data.get('order', image.order)
                image.is_principal = data.get('is_principal', image.is_principal)
                image.save() # El método save se encarga de la lógica de 'is_principal'
                updated_ids.append(image.id)
            except VehicleImage.DoesNotExist:
                # Opcional: manejar el caso de IDs de imagen no encontrados
                pass
        
        return Response({"status": "Imágenes actualizadas correctamente", "updated_ids": updated_ids}, status=status.HTTP_200_OK)


class AccessoryViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestionar accesorios de vehículos.
    """
    queryset = Accessory.objects.all()
    serializer_class = AccessorySerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        """
        Opcionalmente filtra el queryset por categoría y si es opcional.
        """
        queryset = super().get_queryset()
        category = self.request.query_params.get('category', None)
        is_optional = self.request.query_params.get('is_optional', None)
        
        if category:
            queryset = queryset.filter(category=category)
        
        if is_optional is not None:
            is_optional = is_optional.lower() == 'true'
            queryset = queryset.filter(is_optional=is_optional)
            
        return queryset


class FeatureViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestionar características de vehículos.
    """
    queryset = Feature.objects.all()
    serializer_class = FeatureSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        """
        Opcionalmente filtra el queryset por una o más categorías.
        Las categorías se pueden pasar como un string separado por comas.
        Ej: ?category=dimensions,equipment
        """
        queryset = super().get_queryset()
        categories_param = self.request.query_params.get('category', None)
        if categories_param:
            # Dividir el string por comas para obtener una lista de categorías
            categories = [cat.strip() for cat in categories_param.split(',')]
            # Filtrar por las categorías proporcionadas
            queryset = queryset.filter(category__in=categories)
        return queryset

    @action(detail=False, methods=['get'], url_path='categories')
    def categories(self, request):
        """
        Devuelve una lista de las categorías de features disponibles.
        """
        category_choices = Feature.CATEGORY_CHOICES
        # Formatear la salida como una lista de diccionarios
        formatted_categories = [{'value': choice[0], 'label': choice[1]} for choice in category_choices]
        return Response(formatted_categories)
    
    def perform_create(self, serializer):
        """
        Después de crear una feature, la asocia automáticamente a todos los vehículos existentes.
        """
        # Crear la feature
        feature = serializer.save()
        
        # Obtener todos los vehículos existentes
        vehicles = Vehicle.objects.all()
        
        if vehicles.exists():
            # Determinar el valor por defecto para la asociación
            if feature.is_boolean:
                # Para features booleanas, usar el default_value o "No"
                if feature.default_value in ['true', 'True', '1', 1, True]:
                    default_value = "Sí"
                else:
                    default_value = "No"
            else:
                # Para features no booleanas, usar default_value o "N/A"
                default_value = feature.default_value if feature.default_value else "N/A"
            
            # Crear asociaciones en lote para mejor rendimiento
            vehicle_features = [
                VehicleFeature(
                    vehicle=vehicle,
                    feature=feature,
                    value=default_value
                )
                for vehicle in vehicles
            ]
            
            # Crear todas las asociaciones de una vez
            VehicleFeature.objects.bulk_create(vehicle_features)
            
            print(f"✅ Feature '{feature.name}' asociada automáticamente a {len(vehicle_features)} vehículos con valor '{default_value}'")


class VehicleViewSet(viewsets.ModelViewSet):
    """
    - Un usuario NO autenticado puede ver (list/retrieve) todos los vehículos sin restricción.
    - Un usuario autenticado con rol DELEGATION necesita permiso 'view_vehicle' para list/retrieve
      y sólo ve vehículos de su delegación.
    - Admin / Superadmin también necesitan 'view_vehicle', pero verán todos (y normalmente sí tendrán ese permiso).
    - Para create/update/delete se necesitan los respectivos permisos 'add_vehicle', 'change_vehicle', 'delete_vehicle'.
    """

    queryset = Vehicle.objects.all().order_by('delegation__name', 'low_season_price', 'vehicle_model')
    serializer_class = VehicleSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = VehicleFilter
    pagination_class = VehiclePagination

    @property
    def paginator(self):
        """
        Desactiva la paginación si se pasa 'no_pagination=true'.
        """
        if self.request.query_params.get('no_pagination') == 'true':
            return None
        return super().paginator

    def _generate_cache_key(self, request):
        """
        Genera una clave de caché única basada en los parámetros de consulta y usuario.
        """
        query_params = request.GET.urlencode()
        user_id = request.user.id if request.user.is_authenticated else 'anonymous'
        user_role = getattr(request.user, 'role', 'anonymous') if request.user.is_authenticated else 'anonymous'
        delegation_id = getattr(request.user, 'delegation_id', 'none') if request.user.is_authenticated else 'none'
        
        # Crear hash de los parámetros para evitar claves muy largas
        params_hash = hashlib.md5(query_params.encode()).hexdigest()
        
        return f'vehicles_list_{user_role}_{delegation_id}_{params_hash}'

    def _invalidate_vehicle_cache(self):
        """
        Invalida todas las claves de caché relacionadas con vehículos.
        """
        # Django LocMemCache no soporta wildcards, así que usamos un enfoque de versionado.
        # Incrementamos un contador de versión para invalidar todas las claves de caché de vehículos de una vez.
        cache_version = cache.get('vehicles_cache_version', 0) + 1
        cache.set('vehicles_cache_version', cache_version, timeout=None) # timeout=None para que no expire
        
        return cache_version

    def list(self, request, *args, **kwargs):
        """
        Lista vehículos con sistema de caché optimizado.
        """
        # Generar clave de caché
        cache_key = self._generate_cache_key(request)
        cache_version = cache.get('vehicles_cache_version', 1)
        
        # Intentar obtener datos del caché
        cached_data = cache.get(cache_key, version=cache_version)
        if cached_data is not None:
            return Response(cached_data)
        
        # Si no está en caché, procesar normalmente
        response = super().list(request, *args, **kwargs)
        
        # Solo cachear respuestas exitosas
        if response.status_code == 200:
            # Configurar timeout basado en si tiene paginación o no
            timeout = 1800 if request.query_params.get('no_pagination') == 'true' else 600  # 30 min vs 10 min
            cache.set(cache_key, response.data, timeout=timeout, version=cache_version)
        
        return response

    @action(detail=False, methods=['get'])
    def all(self, request, *args, **kwargs):
        """
        Devuelve todos los vehículos sin paginación.
        Ahora utiliza la lógica de 'no_pagination=true' del método list.
        """
        request.query_params._mutable = True
        request.query_params['no_pagination'] = 'true'
        return self.list(request, *args, **kwargs)

    def get_authenticators(self):
        """
        Desactiva JWT para acciones públicas (list, retrieve, export_vehicles).
        """
        # Obtiene la acción desde la URL
        resolver_match = resolve(self.request.path_info)
        action = getattr(resolver_match.func, "action", None)

        if action in ["list", "retrieve", "export_vehicles", "all"]:
            return []  # No aplica autenticación
        return [JWTAuthentication()]

    def get_permissions(self):
        """
        Determina las permission classes según la acción (list, retrieve, create, etc.).
        """
        if self.action in ["list", "retrieve", "export_vehicles", "all"]:
            if self.request.user and self.request.user.is_authenticated:
                return [AllowAny()]
            else:
                return [AllowAny()]

        elif self.action == "create":
            return [IsAuthenticated(), CanCreateVehicle()]

        elif self.action in ["update", "partial_update"]:
            return [IsAuthenticated(), CanEditVehicle()]

        elif self.action == "destroy":
            return [IsAuthenticated(), CanDeleteVehicle()]

        else:
            return [IsAuthenticated()]

    def get_queryset(self):
        """
        Filtra vehículos según el rol del usuario y los parámetros de la solicitud.
        - Si se filtra por 'delegation', se usa `all_objects` para incluir vehículos de delegaciones archivadas.
        - De lo contrario, se usa el manager por defecto que excluye vehículos de delegaciones archivadas.
        - Filtra por la delegación del usuario si el rol es 'DELEGATION'.
        """
        user = self.request.user
        
        # Para vistas de detalle (retrieve, update) o si se filtra por delegación,
        # usamos `all_objects` para poder encontrar vehículos en delegaciones archivadas.
        if self.action in ['retrieve', 'update', 'partial_update', 'destroy'] or 'delegation' in self.request.query_params:
            qs = Vehicle.all_objects.all()
        else:
            # Para el listado general, usamos el manager por defecto que excluye archivadas.
            qs = super().get_queryset()

        # Aplicamos el orden después de seleccionar el queryset base
        qs = qs.order_by('delegation__name', 'low_season_price', 'vehicle_model')

        if not user or not user.is_authenticated:
            return qs

        # Super-admins y admins ven todo (respetando el filtro de delegación si existe)
        if user.is_superuser or user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]:
            return qs

        # Usuarios de delegación solo ven sus vehículos
        if user.role == CustomUser.DELEGATION:
            if user.delegation_id:
                # Si ya se filtró por delegación, no se sobreescribe
                if 'delegation' not in self.request.query_params:
                    return qs.filter(delegation_id=user.delegation_id)
            else:
                return qs.none() # No debería tener vehículos si no tiene delegación

        return qs

    def upload_image_to_spaces(self, image_file):
        """
        Sube una imagen a DigitalOcean Spaces y devuelve la URL.
        """
        session = boto3.session.Session()
        client = session.client(
            "s3",
            region_name=settings.DO_SPACES_REGION,
            endpoint_url=settings.DO_SPACES_ENDPOINT,
            aws_access_key_id=settings.DO_SPACES_KEY,
            aws_secret_access_key=settings.DO_SPACES_SECRET,
        )

        file_extension = image_file.name.split(".")[-1]
        file_name = f"{uuid4()}.{file_extension}"

        client.upload_fileobj(
            image_file,
            settings.DO_SPACES_BUCKET,
            file_name,
            ExtraArgs={"ACL": "public-read", "ContentType": image_file.content_type},
        )
        return f"{settings.DO_SPACES_ENDPOINT}/{settings.DO_SPACES_BUCKET}/{file_name}"

    def upload_pdf_instructions_to_spaces(self, pdf_file):
        """
        Sube un archivo PDF a DigitalOcean Spaces y devuelve la URL.
        """
        session = boto3.session.Session()
        client = session.client(
            "s3",
            region_name=settings.DO_SPACES_REGION,
            endpoint_url=settings.DO_SPACES_ENDPOINT,
            aws_access_key_id=settings.DO_SPACES_KEY,
            aws_secret_access_key=settings.DO_SPACES_SECRET,
        )

        # Asegurarse que es un archivo PDF
        file_extension = pdf_file.name.split(".")[-1]
        if file_extension.lower() != "pdf":
            raise ValidationError("El archivo debe ser un PDF.")

        file_name = f"{uuid4()}.{file_extension}"

        client.upload_fileobj(
            pdf_file,
            settings.DO_SPACES_BUCKET,
            file_name,
            ExtraArgs={"ACL": "public-read", "ContentType": pdf_file.content_type},
        )
        return f"{settings.DO_SPACES_ENDPOINT}/{settings.DO_SPACES_BUCKET}/{file_name}"

    def create(self, request, *args, **kwargs):
        """
        Crea un nuevo vehículo (requiere 'add_vehicle').
        """
        images = request.FILES.getlist("images")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        vehicle = serializer.instance
        
        # Invalidar caché después de crear
        self._invalidate_vehicle_cache()

        MAX_IMAGE_SIZE = 10 * 1024 * 1024
        for image_file in images:
            if image_file.size > MAX_IMAGE_SIZE:
                raise ValidationError(
                    {
                        "images": f'El archivo "{image_file.name}" supera el tamaño máximo permitido de 10 MB.'
                    }
                )
            image_url = self.upload_image_to_spaces(image_file)
            VehicleImage.objects.create(vehicle=vehicle, image_url=image_url)

        # Procesar archivo PDF único para instrucciones en el vehículo usando url_pdf_instruction
        pdf_instruction = request.FILES.get("url_pdf_instruction", None)
        if pdf_instruction:
            if pdf_instruction.name.split(".")[-1].lower() != "pdf":
                raise ValidationError(
                    {"url_pdf_instruction": "El archivo debe ser un PDF."}
                )
            url_pdf = self.upload_pdf_instructions_to_spaces(pdf_instruction)
            vehicle.url_pdf_instruction = url_pdf
            vehicle.save()

        headers = self.get_success_headers(serializer.data)
        return Response(
            serializer.data, status=status.HTTP_201_CREATED, headers=headers
        )

    def update(self, request, *args, **kwargs):
        """
        Actualiza un vehículo (requiere 'change_vehicle').
        """
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        images = request.FILES.getlist("images")

        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        
        # Invalidar caché después de actualizar
        self._invalidate_vehicle_cache()

        if images:
            VehicleImage.objects.filter(vehicle=instance).delete()
            for image_file in images:
                image_url = self.upload_image_to_spaces(image_file)
                VehicleImage.objects.create(vehicle=instance, image_url=image_url)

        pdf_instruction = request.FILES.get("url_pdf_instruction", None)
        if pdf_instruction:
            if pdf_instruction.name.split(".")[-1].lower() != "pdf":
                raise ValidationError(
                    {"url_pdf_instruction": "El archivo debe ser un PDF."}
                )
            url_pdf = self.upload_pdf_instructions_to_spaces(pdf_instruction)
            instance.url_pdf_instruction = url_pdf
            instance.save()

        return Response(serializer.data)

    @action(
        detail=False, methods=["get"], url_path="export", url_name="export_vehicles"
    )
    def export_vehicles(self, request):
        """
        Exporta la lista de vehículos a Excel con filtros avanzados y formato profesional.
        
        Parámetros de filtrado disponibles:
        - delegation: ID de delegación
        - for_rental: true/false - Para alquiler
        - for_sale: true/false - Para venta
        - sale_type: Tipo de venta (new/second_hand)
        - is_available: true/false - Disponible
        - visible_on_web: true/false - Visible en web
        - brand: Marca del vehículo
        - capacity_sleep: Capacidad para dormir
        - motor: Tipo de motor (búsqueda parcial)
        - cambio: Tipo de cambio (manual/automatico/semiautomatico)
        - air_conditioning: true/false - Tiene aire acondicionado
        - min_price: Precio mínimo
        - max_price: Precio máximo
        - purchase_date_from: Fecha de compra desde (YYYY-MM-DD)
        - purchase_date_to: Fecha de compra hasta (YYYY-MM-DD)
        - fecha_venta_from: Fecha de venta desde (YYYY-MM-DD)
        - fecha_venta_to: Fecha de venta hasta (YYYY-MM-DD)
        - fecha_compra_from: Fecha de compra (nuevo campo) desde (YYYY-MM-DD)
        - fecha_compra_to: Fecha de compra (nuevo campo) hasta (YYYY-MM-DD)
        - precio_compra_min: Precio de compra mínimo
        - precio_compra_max: Precio de compra máximo
        """
        try:
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
            from django.http import HttpResponse
            import io
            
            # Aplicar filtros usando el mismo sistema que el ViewSet principal
            queryset = self.filter_queryset(self.get_queryset())
            
            # Aplicar filtros adicionales específicos para exportación
            queryset = self._apply_export_filters(request, queryset)
            
            # Optimizar queryset para exportación
            queryset = queryset.select_related('delegation').prefetch_related(
                'features', 'accessories'
            )

            wb = Workbook()
            ws = wb.active
            ws.title = "Vehículos"

            # Configurar encabezados con más información útil
            headers = [
                "ID", "ID Original", "Delegación", "Tipo", "Visible Web", "Disponible",
                "Modelo", "Marca", "Matrícula", "Número Bastidor", "Kilometraje", "Potencia Motor", "Motor", "Cambio", "Tipo Estructura", "Texto Destacado",
                "Fecha Compra", "Fecha Venta", "Precio Compra", "Precio Venta",
                "Fecha Compra (Nuevo)", "Fecha Venta (Nuevo)", "Precio Compra (Nuevo)",
                "Capacidad Dormir", "Capacidad Comer", "Capacidad Viajar", "Capacidad Niños",
                "Días Min Reducida", "Precio Reducida", "Días Min Baja", "Precio Baja",
                "Días Min Media", "Precio Media", "Días Min Media-Alta", "Precio Media-Alta",
                "Días Min Alta", "Precio Alta",
                "Chasis Ensanchado", "Aire Acondicionado", "Ordenador Bordo", "Radio",
                "Espejos Eléctricos", "Control Crucero", "Tamaño Cama Trasera",
                "Tamaño Cama Plegable", "Tamaño Cama Capucina", "Tamaño Cama Dinette",
                "Tamaño Puerta Garaje", "Quemadores Cocina", "Capacidad Nevera",
                "Calentador Agua", "Sistema Calefacción", "Enchufes 12V", "Puertos USB",
                "Enchufes 220V", "Isofix", "Largo", "Ancho", "Alto", "Peso Bruto",
                "Sábanas", "Paños Cocina", "Sartenes", "Ollas", "Platos", "Vasos",
                "Cubiertos", "Cuchillos", "Tabla Cortar", "Químico WC", "Manguera Agua",
                "Cable Eléctrico", "TV", "Cámara Trasera", "Sensor Marcha Atrás",
                "Panel Solar", "Capacidad Agua Limpia", "Capacidad Aguas Grises",
                "Capacidad WC", "Valor Fianza", "URL Instrucciones PDF", "Características", "Accesorios"
            ]
            
            # Escribir encabezados con estilo profesional
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="2E86AB", end_color="2E86AB", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")

            # Escribir datos de vehículos
            for row_num, vehicle in enumerate(queryset, 2):
                # Obtener listas de características y accesorios
                features_list = ", ".join([feature.name for feature in vehicle.features.all()])
                accessories_list = ", ".join([accessory.name for accessory in vehicle.accessories.all()])
                
                # Datos del vehículo
                vehicle_type_display = []
                if vehicle.for_rental:
                    vehicle_type_display.append("Alquiler")
                if vehicle.for_sale:
                    sale_type_display = f"Venta ({vehicle.get_sale_type_display()})"
                    vehicle_type_display.append(sale_type_display)
                
                row_data = [
                    vehicle.id,
                    getattr(vehicle, 'old_id', ''),
                    vehicle.delegation.name if vehicle.delegation else '',
                    " y ".join(vehicle_type_display),
                    'Sí' if vehicle.visible_on_web else 'No',
                    'Sí' if vehicle.is_available else 'No',
                    vehicle.vehicle_model,
                    vehicle.brand or '',
                    vehicle.license_plate,
                    vehicle.numero_bastidor or '',
                    vehicle.mileage,
                    vehicle.engine_power,
                    vehicle.motor or '',
                    vehicle.get_cambio_display() if vehicle.cambio else '',
                    vehicle.get_vehicle_structure_display() if vehicle.vehicle_structure else '',
                    vehicle.texto_destacado or '',
                    vehicle.purchase_date.strftime('%d/%m/%Y') if vehicle.purchase_date else '',
                    vehicle.sale_date.strftime('%d/%m/%Y') if vehicle.sale_date else '',
                    float(vehicle.purchase_price) if vehicle.purchase_price else '',
                    float(vehicle.sale_price) if vehicle.sale_price else '',
                    vehicle.fecha_compra.strftime('%d/%m/%Y') if vehicle.fecha_compra else '',
                    vehicle.fecha_venta.strftime('%d/%m/%Y') if vehicle.fecha_venta else '',
                    float(vehicle.precio_compra) if vehicle.precio_compra else '',
                    vehicle.capacity_sleep,
                    vehicle.capacity_eat,
                    vehicle.capacity_travel,
                    vehicle.capacity_children,
                    vehicle.reduced_season_min_days,
                    float(vehicle.reduced_season_price),
                    vehicle.low_season_min_days,
                    float(vehicle.low_season_price),
                    vehicle.mid_season_min_days,
                    float(vehicle.mid_season_price),
                    vehicle.mid_high_season_min_days,
                    float(vehicle.mid_high_season_price),
                    vehicle.high_season_min_days,
                    float(vehicle.high_season_price),
                    'Sí' if vehicle.chassis_widened else 'No',
                    'Sí' if vehicle.air_conditioning else 'No',
                    'Sí' if vehicle.on_board_computer else 'No',
                    'Sí' if vehicle.radio else 'No',
                    'Sí' if vehicle.electric_mirrors else 'No',
                    'Sí' if vehicle.cruise_control else 'No',
                    vehicle.rear_bed_size or '',
                    vehicle.foldable_bed_size or '',
                    vehicle.overhead_bed_size or '',
                    vehicle.dining_bed_size or '',
                    vehicle.garage_door_size or '',
                    vehicle.kitchen_stove_burners,
                    vehicle.fridge_capacity,
                    vehicle.water_heater,
                    vehicle.heating_system,
                    vehicle.sockets_12v,
                    vehicle.usb_ports,
                    vehicle.sockets_220v,
                    'Sí' if vehicle.isofix else 'No',
                    float(vehicle.length),
                    float(vehicle.width),
                    float(vehicle.height),
                    vehicle.gross_weight,
                    vehicle.bed_sheets,
                    vehicle.kitchen_cloths,
                    vehicle.pans,
                    vehicle.pots,
                    vehicle.plates,
                    vehicle.glasses,
                    vehicle.cutlery,
                    vehicle.knives,
                    'Sí' if vehicle.cutting_board else 'No',
                    'Sí' if vehicle.toilet_chemical else 'No',
                    'Sí' if vehicle.water_hose else 'No',
                    'Sí' if vehicle.electricity_cable else 'No',
                    'Sí' if vehicle.tv else 'No',
                    'Sí' if vehicle.rear_camera else 'No',
                    'Sí' if vehicle.reverse_sensor else 'No',
                    'Sí' if vehicle.solar_panel else 'No',
                    vehicle.fresh_water_capacity,
                    vehicle.grey_water_capacity,
                    vehicle.wc_capacity,
                    float(vehicle.valor_fianza),
                    vehicle.url_pdf_instruction or '',
                    features_list,
                    accessories_list
                ]
                
                # Escribir fila
                for col_num, value in enumerate(row_data, 1):
                    ws.cell(row=row_num, column=col_num, value=value)

            # Ajustar ancho de columnas automáticamente
            for col_num in range(1, len(headers) + 1):
                column_letter = get_column_letter(col_num)
                ws.column_dimensions[column_letter].width = 15

            # Crear respuesta HTTP
            output = io.BytesIO()
            wb.save(output)
            output.seek(0)
            
            # Generar nombre de archivo con timestamp
            from datetime import datetime as dt
            timestamp = dt.now().strftime('%Y%m%d_%H%M%S')
            filename = f'vehiculos_export_{timestamp}.xlsx'

            response = HttpResponse(
                output.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}"'

            return response
            
        except Exception as e:
            return Response({
                'error': f'Error al generar el archivo Excel: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def _apply_export_filters(self, request, queryset):
        """
        Aplica filtros adicionales específicos para la exportación.
        """
        # Filtro por rango de precios
        min_price = request.query_params.get('min_price')
        if min_price:
            try:
                min_price_val = float(min_price)
                queryset = queryset.filter(
                    models.Q(reduced_season_price__gte=min_price_val) |
                    models.Q(low_season_price__gte=min_price_val) |
                    models.Q(mid_season_price__gte=min_price_val) |
                    models.Q(mid_high_season_price__gte=min_price_val) |
                    models.Q(high_season_price__gte=min_price_val)
                )
            except ValueError:
                pass
        
        max_price = request.query_params.get('max_price')
        if max_price:
            try:
                max_price_val = float(max_price)
                queryset = queryset.filter(
                    models.Q(reduced_season_price__lte=max_price_val) |
                    models.Q(low_season_price__lte=max_price_val) |
                    models.Q(mid_season_price__lte=max_price_val) |
                    models.Q(mid_high_season_price__lte=max_price_val) |
                    models.Q(high_season_price__lte=max_price_val)
                )
            except ValueError:
                pass
        
        # Filtro por fechas de compra
        purchase_date_from = request.query_params.get('purchase_date_from')
        if purchase_date_from:
            try:
                purchase_date_from = datetime.strptime(purchase_date_from, '%Y-%m-%d').date()
                queryset = queryset.filter(purchase_date__gte=purchase_date_from)
            except ValueError:
                pass
        
        purchase_date_to = request.query_params.get('purchase_date_to')
        if purchase_date_to:
            try:
                purchase_date_to = datetime.strptime(purchase_date_to, '%Y-%m-%d').date()
                queryset = queryset.filter(purchase_date__lte=purchase_date_to)
            except ValueError:
                pass

        # Nuevos filtros para los campos agregados
        # Filtro por motor
        motor = request.query_params.get('motor')
        if motor:
            queryset = queryset.filter(motor__icontains=motor)
        
        # Filtro por cambio
        cambio = request.query_params.get('cambio')
        if cambio:
            queryset = queryset.filter(cambio=cambio)
        
        # Filtro por aire acondicionado
        air_conditioning = request.query_params.get('air_conditioning')
        if air_conditioning:
            queryset = queryset.filter(air_conditioning=air_conditioning)
        
        # Filtro por tipo de estructura
        vehicle_structure = request.query_params.get('vehicle_structure')
        if vehicle_structure:
            queryset = queryset.filter(vehicle_structure=vehicle_structure)
        
        # Filtro por texto destacado
        texto_destacado = request.query_params.get('texto_destacado')
        if texto_destacado:
            queryset = queryset.filter(texto_destacado__icontains=texto_destacado)
        
        # Filtro por fechas de venta
        fecha_venta_from = request.query_params.get('fecha_venta_from')
        if fecha_venta_from:
            try:
                fecha_venta_from = datetime.strptime(fecha_venta_from, '%Y-%m-%d').date()
                queryset = queryset.filter(fecha_venta__gte=fecha_venta_from)
            except ValueError:
                pass
        
        fecha_venta_to = request.query_params.get('fecha_venta_to')
        if fecha_venta_to:
            try:
                fecha_venta_to = datetime.strptime(fecha_venta_to, '%Y-%m-%d').date()
                queryset = queryset.filter(fecha_venta__lte=fecha_venta_to)
            except ValueError:
                pass
        
        # Filtro por fechas de compra (nuevo campo)
        fecha_compra_from = request.query_params.get('fecha_compra_from')
        if fecha_compra_from:
            try:
                fecha_compra_from = datetime.strptime(fecha_compra_from, '%Y-%m-%d').date()
                queryset = queryset.filter(fecha_compra__gte=fecha_compra_from)
            except ValueError:
                pass
        
        fecha_compra_to = request.query_params.get('fecha_compra_to')
        if fecha_compra_to:
            try:
                fecha_compra_to = datetime.strptime(fecha_compra_to, '%Y-%m-%d').date()
                queryset = queryset.filter(fecha_compra__lte=fecha_compra_to)
            except ValueError:
                pass
        
        # Filtro por precio de compra
        precio_compra_min = request.query_params.get('precio_compra_min')
        if precio_compra_min:
            try:
                precio_compra_min_val = float(precio_compra_min)
                queryset = queryset.filter(precio_compra__gte=precio_compra_min_val)
            except ValueError:
                pass
        
        precio_compra_max = request.query_params.get('precio_compra_max')
        if precio_compra_max:
            try:
                precio_compra_max_val = float(precio_compra_max)
                queryset = queryset.filter(precio_compra__lte=precio_compra_max_val)
            except ValueError:
                pass
        
        return queryset

    @action(detail=True, methods=['post'], url_path='block-dates')
    def block_dates(self, request, pk=None):
        """
        Bloquea un vehículo para un rango de fechas específico.
        """
        vehicle = self.get_object()
        
        serializer = VehicleBlockedDateSerializer(data={
            'vehicle': vehicle.id,
            'start_date': request.data.get('start_date'),
            'end_date': request.data.get('end_date'),
            'reason': request.data.get('reason', '')
        })
        
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
    @action(detail=True, methods=['get'], url_path='blocked-dates')
    def get_blocked_dates(self, request, pk=None):
        """
        Obtiene todas las fechas bloqueadas para un vehículo específico.
        """
        vehicle = self.get_object()
        blocked_dates = VehicleBlockedDate.objects.filter(vehicle=vehicle)
        
        # Opcionalmente filtrar por fechas futuras
        if request.query_params.get('future_only') == 'true':
            today = timezone.now().date()
            blocked_dates = blocked_dates.filter(end_date__gte=today)
            
        serializer = VehicleBlockedDateSerializer(blocked_dates, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'], url_path='check-availability')
    def check_availability(self, request):
        """
        Verifica la disponibilidad de vehículos para un rango de fechas específico.
        """
        start_date_str = request.query_params.get('start_date')
        end_date_str = request.query_params.get('end_date')
        delegation_id = request.query_params.get('delegation_id')
        
        if not start_date_str or not end_date_str:
            return Response(
                {"error": "Debe proporcionar fechas de inicio y fin"},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            return Response(
                {"error": "Formato de fecha inválido. Utilice YYYY-MM-DD"},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        if start_date >= end_date:
            return Response(
                {"error": "La fecha de inicio debe ser anterior a la fecha final"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Base de vehículos disponibles (no bloqueados en las fechas especificadas)
        queryset = self.get_queryset().filter(is_available=True)
        
        # Filtrar por delegación si se proporciona
        if delegation_id:
            queryset = queryset.filter(delegation_id=delegation_id)
            
        # Excluir vehículos con bloqueos en las fechas solicitadas
        unavailable_vehicles = VehicleBlockedDate.objects.filter(
            start_date__lt=end_date,
            end_date__gt=start_date
        ).values_list('vehicle_id', flat=True)
        
        available_vehicles = queryset.exclude(id__in=unavailable_vehicles)
        
        serializer = VehicleSerializer(available_vehicles, many=True)
        return Response(serializer.data)


class VehicleBlockedDateViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gestionar fechas de bloqueo de vehículos.
    """
    queryset = VehicleBlockedDate.objects.all()
    serializer_class = VehicleBlockedDateSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_class = VehicleBlockedDateFilter
    
    def get_queryset(self):
        """
        Filtra los bloqueos según el rol del usuario.
        """
        qs = super().get_queryset()
        user = self.request.user
        
        if user.is_superuser or user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]:
            return qs
            
        if user.role == CustomUser.DELEGATION:
            if user.delegation_id:
                return qs.filter(vehicle__delegation_id=user.delegation_id)
            else:
                return qs.none()
                
        return qs.none()
        
    def perform_create(self, serializer):
        """
        Al crear, verifica que el usuario tenga permiso para bloquear vehículos
        de la delegación especificada.
        """
        vehicle = Vehicle.objects.get(pk=serializer.validated_data['vehicle'].id)
        user = self.request.user
        
        if user.is_superuser or user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]:
            serializer.save()
        elif user.role == CustomUser.DELEGATION and user.delegation_id == vehicle.delegation_id:
            serializer.save()
        else:
            raise ValidationError("No tiene permiso para bloquear vehículos de esta delegación.")


class ExtraViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestionar extras de delegaciones.
    """
    queryset = Extra.objects.all()
    serializer_class = ExtraSerializer
    
    def get_authenticators(self):
        """
        Desactiva JWT para acciones públicas (list, retrieve).
        """
        # Obtiene la acción desde la URL
        resolver_match = resolve(self.request.path_info)
        action = getattr(resolver_match.func, "action", None)
        
        if action in ["list", "retrieve"]:
            return []  # No aplica autenticación
        return [JWTAuthentication()]
        
    def get_permissions(self):
        """
        Determina las permission classes según la acción.
        """
        if self.action in ["list", "retrieve"]:
            return [AllowAny()]
        return [IsAuthenticated()]
    
    def get_queryset(self):
        """
        Filtra extras por delegación.
        """
        queryset = super().get_queryset()
        delegation_id = self.request.query_params.get('delegation', None)
        
        if delegation_id:
            queryset = queryset.filter(delegation_id=delegation_id)
            
        return queryset


class VehicleFeatureViewSet(viewsets.ModelViewSet):
    """
    API endpoint para gestionar características específicas de vehículos.
    Permite crear, leer, actualizar y eliminar valores de características para vehículos específicos.
    """
    queryset = VehicleFeature.objects.all()
    serializer_class = VehicleFeatureSerializer
    permission_classes = [IsAuthenticated]
    
    def get_queryset(self):
        """
        Filtra las características por vehículo si se proporciona el parámetro.
        """
        queryset = super().get_queryset()
        vehicle_id = self.request.query_params.get('vehicle', None)
        feature_id = self.request.query_params.get('feature', None)
        
        if vehicle_id:
            queryset = queryset.filter(vehicle_id=vehicle_id)
        if feature_id:
            queryset = queryset.filter(feature_id=feature_id)
            
        return queryset.select_related('vehicle', 'feature')
    
    @action(detail=False, methods=['post'], url_path='bulk-update')
    def bulk_update(self, request):
        """
        Actualiza múltiples características de un vehículo de una vez.
        Espera un payload con vehicle_id y una lista de features con sus valores.
        
        Ejemplo:
        {
            "vehicle_id": 1,
            "features": [
                {"feature_id": 1, "value": "Sí"},
                {"feature_id": 2, "value": "90L"},
                {"feature_id": 3, "value": "No"}
            ]
        }
        """
        vehicle_id = request.data.get('vehicle_id')
        features_data = request.data.get('features', [])
        
        if not vehicle_id:
            return Response(
                {'error': 'vehicle_id es requerido'}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            vehicle = Vehicle.objects.get(id=vehicle_id)
        except Vehicle.DoesNotExist:
            return Response(
                {'error': 'Vehículo no encontrado'}, 
                status=status.HTTP_404_NOT_FOUND
            )
        
        updated_features = []
        errors = []
        
        for feature_data in features_data:
            feature_id = feature_data.get('feature_id')
            value = feature_data.get('value')
            
            if not feature_id or value is None:
                errors.append(f'feature_id y value son requeridos para cada característica')
                continue
            
            try:
                feature = Feature.objects.get(id=feature_id)
                vehicle_feature, created = VehicleFeature.objects.update_or_create(
                    vehicle=vehicle,
                    feature=feature,
                    defaults={'value': value}
                )
                updated_features.append({
                    'id': vehicle_feature.id,
                    'feature_name': feature.name,
                    'value': value,
                    'created': created
                })
            except Feature.DoesNotExist:
                errors.append(f'Característica con ID {feature_id} no encontrada')
            except Exception as e:
                errors.append(f'Error al procesar característica {feature_id}: {str(e)}')
        
        response_data = {
            'updated_features': updated_features,
            'errors': errors
        }
        
        if errors and not updated_features:
            return Response(response_data, status=status.HTTP_400_BAD_REQUEST)
        
        return Response(response_data, status=status.HTTP_200_OK)
    
    @action(detail=False, methods=['delete'], url_path='bulk-delete')
    def bulk_delete(self, request):
        """
        Elimina múltiples características de un vehículo.
        
        Ejemplo:
        {
            "vehicle_id": 1,
            "feature_ids": [1, 2, 3]
        }
        """
        vehicle_id = request.data.get('vehicle_id')
        feature_ids = request.data.get('feature_ids', [])
        
        if not vehicle_id:
            return Response(
                {'error': 'vehicle_id es requerido'}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        deleted_count = VehicleFeature.objects.filter(
            vehicle_id=vehicle_id,
            feature_id__in=feature_ids
        ).delete()[0]
        
        return Response({
            'deleted_count': deleted_count,
            'message': f'Se eliminaron {deleted_count} características del vehículo'
        }, status=status.HTTP_200_OK)


# Señales para invalidación automática del caché
@receiver([post_save, post_delete], sender=Vehicle)
def invalidate_vehicle_cache_on_vehicle_change(sender, **kwargs):
    """
    Invalida el caché de vehículos cuando se crea, actualiza o elimina un vehículo.
    """
    cache_version = cache.get('vehicles_cache_version', 0) + 1
    cache.set('vehicles_cache_version', cache_version, timeout=None)


@receiver([post_save, post_delete], sender=VehicleImage)
def invalidate_vehicle_cache_on_image_change(sender, **kwargs):
    """
    Invalida el caché de vehículos cuando se modifican las imágenes.
    """
    cache_version = cache.get('vehicles_cache_version', 0) + 1
    cache.set('vehicles_cache_version', cache_version, timeout=None)


@receiver([post_save, post_delete], sender=VehicleFeature)
def invalidate_vehicle_cache_on_feature_change(sender, **kwargs):
    """
    Invalida el caché de vehículos cuando se modifican las características.
    """
    cache_version = cache.get('vehicles_cache_version', 0) + 1
    cache.set('vehicles_cache_version', cache_version, timeout=None)


@receiver([post_save, post_delete], sender=VehicleBlockedDate)
def invalidate_vehicle_cache_on_blocked_date_change(sender, **kwargs):
    """
    Invalida el caché de vehículos cuando se modifican las fechas bloqueadas.
    """
    cache_version = cache.get('vehicles_cache_version', 0) + 1
    cache.set('vehicles_cache_version', cache_version, timeout=None)


class PublicVehicleListView(generics.ListAPIView):
    """
    A read-only endpoint for clients to view a list of all available vehicles.
    This endpoint is public and does not require authentication.
    It allows filtering by delegation and uses a cache system for performance.
    """
    queryset = Vehicle.objects.filter(visible_on_web=True, is_available=True)
    serializer_class = PublicVehicleSerializer
    permission_classes = [AllowAny]
    filter_backends = [DjangoFilterBackend]
    filterset_class = VehicleFilter
    pagination_class = VehiclePagination

    def _generate_cache_key(self, request):
        """
        Generates a unique cache key for the public vehicle list based on query parameters.
        """
        query_params = request.GET.urlencode()
        params_hash = hashlib.md5(query_params.encode()).hexdigest()
        return f'public_vehicles_list_{params_hash}'

    def list(self, request, *args, **kwargs):
        """
        Lists public vehicles, using an optimized cache system.
        The cache is automatically invalidated when vehicle data changes.
        """
        cache_key = self._generate_cache_key(request)
        cache_version = cache.get('vehicles_cache_version', 1)

        cached_data = cache.get(cache_key, version=cache_version)
        if cached_data is not None:
            return Response(cached_data)

        response = super().list(request, *args, **kwargs)

        if response.status_code == 200:
            timeout = 600  # Cache for 10 minutes
            cache.set(cache_key, response.data, timeout=timeout, version=cache_version)
        
        return response


class PublicVehiclesForSaleListView(generics.ListAPIView):
    """Lista únicamente vehículos marcados para venta, sin exigir disponibilidad."""
    queryset = Vehicle.objects.filter(visible_on_web=True, for_sale=True)
    serializer_class = PublicVehicleSerializer
    permission_classes = [AllowAny]
    filter_backends = [DjangoFilterBackend]
    filterset_class = VehicleFilter
    pagination_class = VehiclePagination

    def _generate_cache_key(self, request):
        query_params = request.GET.urlencode()
        params_hash = hashlib.md5(query_params.encode()).hexdigest()
        return f'public_sale_vehicles_list_{params_hash}'

    def list(self, request, *args, **kwargs):
        cache_key = self._generate_cache_key(request)
        cache_version = cache.get('vehicles_cache_version', 1)

        cached_data = cache.get(cache_key, version=cache_version)
        if cached_data is not None:
            return Response(cached_data)

        response = super().list(request, *args, **kwargs)

        if response.status_code == 200:
            cache.set(cache_key, response.data, timeout=600, version=cache_version)

        return response


class BulkUpdateDaysView(generics.GenericAPIView):
    """
    API view for bulk updating minimum rental days for vehicles based on delegations.
    """
    serializer_class = BulkUpdateDaysSerializer
    permission_classes = [IsAuthenticated]

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        data = serializer.validated_data
        delegation_ids = data['delegation_ids']
        days_data = data['days']
        
        update_fields = {}
        field_mapping = {
            'reducida': 'reduced_season_min_days',
            'baja': 'low_season_min_days',
            'media': 'mid_season_min_days',
            'media_alta': 'mid_high_season_min_days',
            'alta': 'high_season_min_days',
        }

        for key, value in days_data.items():
            if key in field_mapping:
                update_fields[field_mapping[key]] = value

        if not update_fields:
            return Response({"detail": "No day values provided to update."}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            vehicles_to_update = Vehicle.objects.filter(delegation_id__in=delegation_ids)
            updated_count = vehicles_to_update.update(**update_fields)
            
            return Response({
                "message": f"Successfully updated {updated_count} vehicles in {len(delegation_ids)} delegations."
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
