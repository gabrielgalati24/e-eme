from rest_framework import viewsets, permissions, status, filters
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework.pagination import PageNumberPagination
from django_filters.rest_framework import DjangoFilterBackend
from datetime import date, datetime, timedelta
import boto3
from django.db.models import Prefetch, Q, Sum, Case, When, DecimalField, F, ExpressionWrapper, OuterRef, Subquery, Value, fields
from django.db.models.functions import Coalesce, TruncDate
from django.db import models, transaction
from collections import defaultdict
import uuid
from django.conf import settings
from dateutil.relativedelta import relativedelta
import os
import base64
import requests
from django.utils import timezone
import logging
import threading
import time
from decimal import Decimal
from django.core.cache import cache
from django.views.decorators.cache import cache_page
from django.utils.decorators import method_decorator
import hashlib
import json
import calendar

from utils.email import get_email_template, send_reservation_modified_email
from apps.reservations.email_service import EmailService

from .models import Reservation, EmailDelegacion, EmailUser, ReservationExtra, ReservationPayment, ReservationPdf, NotificationConfig, DiscountCoupon
from .serializers import (
    ReservationSerializer,
    EmailDelegacionSerializer,
    EmailUserSerializer,
    ReservationExtraSerializer,
    ReservationPaymentSerializer,
    ReservationPdfSerializer,
    CaravanAvailabilitySerializer,
    CaravanReservationDaysSerializer,
    SeasonPeriodSerializer,
    FianzaSerializer,
    VehicleReservationSummarySerializer,
    ReservationPaymentInfoSerializer,
    VehiclePricingBySeasonSerializer,
    DelegationVehiclePricingAvailabilitySerializer,
    NotificationConfigSerializer,
    NotificationEmailSerializer,
    ReservationExportSerializer,
    AvailableVehicleV2Serializer,
    DiscountCouponSerializer,
    ValidateCouponSerializer,
    ApplyCouponResponseSerializer,
    SeasonPricingSerializer,
)
from .filters import ReservationFilter
from .permissions import IsOwnerOrAdmin
from .utils import export_reservations_to_excel

from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated

from apps.users.models import CustomUser
from apps.products.models import Vehicle, VehicleBlockedDate
from apps.products.serializers import VehicleSerializer, VehicleImageSerializer
from apps.delegation.models import Delegation, Extra
from apps.billing.models import Invoice, DelegationInvoice
from .models import SeasonPeriod
from apps.settings.models import CompanySetting
from django.contrib.admin.models import LogEntry, DELETION
from django.contrib.contenttypes.models import ContentType

from rest_framework import generics, permissions
from .models import Fianza
from .serializers import FianzaSerializer

from rest_framework.decorators import action

from apps.payments.redsys_utils import build_payment, build_preauth_payment, ENDPOINT as REDSYS_ENDPOINT, generate_gateway_order_code
from django.urls import reverse

from .scheduler import send_payment_reminders_job

logger = logging.getLogger(__name__)

class ReservationPagination(PageNumberPagination):
    """
    Paginación personalizada para las reservas
    """
    page_size = 20  # Número de elementos por página por defecto
    page_size_query_param = 'page_size'  # Permitir al cliente especificar el tamaño de página
    max_page_size = 100  # Máximo número de elementos por página
    page_query_param = 'page'  # Parámetro para especificar la página


class CanAddReservation(permissions.BasePermission):
    """
    Verifica si el usuario puede crear reservas:
    - admin/super_admin: requieren permiso Django
    - delegation: pueden crear reservas para su delegación
    - customer: pueden crear sus propias reservas
    """

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False
        
        # Super admin y admin requieren permiso Django
        if user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN] or user.is_superuser:
            return user.has_perm("reservations.add_reservation")
        
        # Usuarios de delegación pueden crear reservas
        if user.role == CustomUser.DELEGATION:
            return user.delegation is not None
        
        # Clientes pueden crear sus propias reservas
        if user.role == CustomUser.CUSTOMER:
            return True
            
        return False


class CanViewReservation(permissions.BasePermission):
    """
    Verifica si el usuario puede ver reservas según su rol:
    - admin/super_admin: pueden ver cualquier reserva
    - delegation: solo reservas de su delegación
    - customer: solo sus propias reservas
    """

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False

        # Super admin y admin requieren permiso Django
        if user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN] or user.is_superuser:
            return user.has_perm("reservations.view_reservation")

        # Usuarios de delegación solo necesitan tener delegación asignada
        # El filtrado por delegación se maneja en get_queryset()
        if user.role == CustomUser.DELEGATION:
            return user.delegation is not None

        # Clientes pueden ver (se filtra en queryset y object_permission)
        if user.role == CustomUser.CUSTOMER:
            return True

        return False

    def has_object_permission(self, request, view, obj):
        user = request.user

        # Super admin y admin pueden ver todo
        if user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            return True

        # Delegación solo puede ver reservas de su delegación
        if user.role == CustomUser.DELEGATION:
            if not user.delegation:
                return False
            return obj.vehicle.delegation == user.delegation

        # Customer solo puede ver sus propias reservas
        if user.role == CustomUser.CUSTOMER:
            return obj.user == user

        return False


class CanChangeReservation(permissions.BasePermission):
    """
    Verifica si el usuario puede modificar reservas según su rol:
    - admin/super_admin: pueden modificar cualquier reserva
    - delegation: solo reservas de su delegación
    - customer: solo sus propias reservas
    """

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated:
            return False

        # Super admin y admin requieren permiso Django
        if user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN] or user.is_superuser:
            return user.has_perm("reservations.change_reservation")

        # Usuarios de delegación solo necesitan tener delegación asignada
        # El filtrado por delegación se maneja en get_queryset() y has_object_permission()
        if user.role == CustomUser.DELEGATION:
            return user.delegation is not None

        # Los clientes pueden modificar sus propias reservas
        if user.role == CustomUser.CUSTOMER:
            return True

        return False

    def has_object_permission(self, request, view, obj):
        user = request.user

        # Super admin y admin pueden todo
        if user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            return True

        # Delegación solo puede modificar reservas de su delegación
        if user.role == CustomUser.DELEGATION:
            # Asegurarse de que el usuario de delegación tiene una delegación asignada
            if not user.delegation:
                return False
            return obj.vehicle.delegation == user.delegation

        # Customer solo puede modificar sus propias reservas
        if user.role == CustomUser.CUSTOMER:
            return obj.user == user

        return False


# send_email_with_resend ahora se importa desde utils.resend_email


class ReservationViewSet(viewsets.ModelViewSet):
    """
    Vista para gestionar las reservas, con envío de correo automático al crearse una reserva.
    """

    serializer_class = ReservationSerializer
    parser_classes = [MultiPartParser, FormParser, JSONParser]
    filter_backends = [DjangoFilterBackend, filters.OrderingFilter]
    filterset_class = ReservationFilter
    pagination_class = ReservationPagination
    permission_classes = [IsAuthenticated]  # Añadir control de permisos básico
    
    # Campos disponibles para ordenamiento
    ordering_fields = [
        'id', 'created_at', 'start_date', 'end_date', 'status', 
        'total_price', 'daily_price', 'deposit_amount', 'code',
        'user__email', 'user__first_name', 'user__last_name',
        'vehicle__vehicle_model', 'vehicle__license_plate',
        'vehicle__delegation__name',
        'datos_cliente_enviados', 'correo_enviado', 'comentarios_enviados',
        'deposit_paid', 'deposit_returned', 'send_payment_reminder',
        'second_payment_notification_sent', 'total_paid', # NUEVO: Total pagado
        'created_at_date'
    ]
    ordering = ['-created_at']  # Ordenamiento por defecto

    # Mapeo de campos de ordenamiento para la API
    ordering_fields_map = {
        'created_at_date': 'created_at_date',
        # Puedes añadir otros mapeos si es necesario
    }

    def create(self, request, *args, **kwargs):
        # Extraer 'selected_dates' de la solicitud
        selected_dates_str = request.data.getlist('selected_dates')
        
        if not selected_dates_str:
            # Comportamiento original si 'selected_dates' no está presente
            return super().create(request, *args, **kwargs)

        # Convertir las fechas de string a objeto date
        try:
            selected_dates = sorted([datetime.strptime(date_str, '%Y-%m-%d').date() for date_str in selected_dates_str])
        except ValueError:
            return Response({"error": "Formato de fecha inválido en 'selected_dates'. Use YYYY-MM-DD."},
                            status=status.HTTP_400_BAD_REQUEST)

        # Modificar request.data para establecer start_date y end_date
        mutable_data = request.data.copy()
        mutable_data['start_date'] = selected_dates[0].strftime('%Y-%m-%d')
        mutable_data['end_date'] = selected_dates[-1].strftime('%Y-%m-%d')
        
        # Reemplazar request.data con la versión modificada para el serializador
        serializer = self.get_serializer(data=mutable_data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)

    def get_permissions(self):
        """
        Determina los permisos según la acción:
        - create: requiere 'add_reservation' (excepto si origin="client")
        - update/partial_update: requiere 'change_reservation' (excepto si origin="client")
        - destroy: requiere 'delete_reservation'
        - list: requiere autenticación + filtrado por queryset
        - retrieve: requiere 'view_reservation'
        
        Si origin="client" viene en los datos, se omiten los permisos para create/update
        """
        # Verificar si la petición viene de un cliente (origin="client")
        origin = None
        if hasattr(self.request, 'data') and self.request.data:
            origin = self.request.data.get('origin')
        
        # Si es una petición de cliente, solo requiere autenticación básica para create/update
        if origin == "client":
            if self.action in ['create', 'update', 'partial_update']:
                permission_classes = [IsAuthenticated]
            elif self.action == 'destroy':
                permission_classes = [IsAuthenticated, permissions.DjangoModelPermissions]
            elif self.action in ['retrieve', 'list']:
                permission_classes = [IsAuthenticated, CanViewReservation]
            else:
                permission_classes = [IsAuthenticated]
        else:
            # Comportamiento normal con verificación de permisos
            if self.action == 'create':
                permission_classes = [IsAuthenticated, CanAddReservation]
            elif self.action in ['update', 'partial_update']:
                permission_classes = [IsAuthenticated, CanChangeReservation]
            elif self.action == 'destroy':
                permission_classes = [IsAuthenticated, permissions.DjangoModelPermissions]
            elif self.action in ['retrieve', 'list']:
                permission_classes = [IsAuthenticated, CanViewReservation]
            else:
                permission_classes = [IsAuthenticated]
        
        return [permission() for permission in permission_classes]

    def get_queryset(self):
        """
        Ajusta el queryset para optimizar y controlar permisos:
        - Control de visibilidad según rol de usuario (admin, staff, user)
        """
        user = self.request.user
        queryset = Reservation.objects.all().order_by("-created_at").prefetch_related(
            'vehicle__delegation',
            'user',
            'payments',
            'reservation_extras',
            'daily_prices'
        )

        # Filtro para excluir fianzas y preautorizaciones del total_paid
        reservation_payments_q = (
            ~Q(payments__notes__icontains='fianza')
            & ~Q(payments__payment_method__in=['redsys_preauth', 'redsys_confirm'])
        )

        extras_total_subquery = ReservationExtra.objects.filter(
            reservation=OuterRef('pk')
        ).values('reservation').annotate(
            extras_sum=Sum('precio')
        ).values('extras_sum')

        queryset = queryset.annotate(
            total_paid=Coalesce(
                Sum('payments__amount', filter=reservation_payments_q),
                Decimal('0.00')
            ),
            total_extras=Coalesce(
                Subquery(extras_total_subquery),
                Decimal('0.00')
            ),
            total_with_extras_value=ExpressionWrapper(
                F('total_price') + F('total_extras'),
                output_field=DecimalField(max_digits=10, decimal_places=2)
            ),
            created_at_date=TruncDate('created_at')
        )

        # Por defecto, excluir delegaciones archivadas a menos que se filtre explícitamente
        if 'delegation' not in self.request.query_params:
            queryset = queryset.filter(vehicle__delegation__is_archived=False)
        
        # Filtrar por permisos de usuario SIEMPRE (no solo en 'list')
        if not (user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]):
            # Si es usuario de delegación, mostrar solo reservas de su delegación
            if user.role == CustomUser.DELEGATION:
                if not user.delegation:
                    return queryset.none()  # Sin delegación = sin acceso
                return queryset.filter(vehicle__delegation=user.delegation)
            # Para usuarios normales, mostrar solo sus reservas
            elif user.role == CustomUser.CUSTOMER:
                return queryset.filter(user=user)
            else:
                # Roles no reconocidos no tienen acceso
                return queryset.none()
        
        # Filtro por defecto removido - ahora se muestran todas las reservas independientemente del status

        # Filtro para 'future_only'
        future_only = self.request.query_params.get("future_only", None)
        if future_only and future_only.lower() == "true":
            today = timezone.now().date()
            queryset = queryset.filter(start_date__gte=today)

        # Filtros relacionados con pagos pendientes
        payment_reminder_due = self.request.query_params.get("payment_reminder_due", None)
        payment_pending_filter = self.request.query_params.get("payment_pending", None)

        needs_payment_annotation = (
            payment_reminder_due and payment_reminder_due.lower() == "true"
        ) or (
            payment_pending_filter and payment_pending_filter.lower() == "true"
        )

        if needs_payment_annotation:
            # Para payment_reminder_due, usar solo pagos completed
            completed_reservation_payments_q = (
                Q(payments__status='completed')
                & ~Q(payments__notes__icontains='fianza')
                & ~Q(payments__payment_method__in=['redsys_preauth', 'redsys_confirm'])
            )
            queryset = queryset.annotate(
                total_paid_completed=Coalesce(
                    Sum(
                        'payments__amount',
                        filter=completed_reservation_payments_q
                    ),
                    Decimal('0.00')
                )
            )

        if payment_reminder_due and payment_reminder_due.lower() == "true":
            queryset = queryset.filter(
                # Solo reservas donde el total pagado es menor que el precio total
                total_paid_completed__lt=F('total_with_extras_value'),
                total_paid__lt=F('total_with_extras_value'),
                # Estados válidos para recordatorios
                status__in=[Reservation.PRERESERVA, Reservation.RESERVA],
                # Debe tener usuario con email
                user__isnull=False
            ).exclude(user__email__exact='')

        if payment_pending_filter and payment_pending_filter.lower() == "true":
            queryset = queryset.filter(
                Q(payment_pending=True)
                | (
                    Q(status__in=[Reservation.PRERESERVA, Reservation.RESERVA])
                    & Q(total_paid_completed__lt=F('total_price'))
                )
            )

        if not user or not user.is_authenticated:
            return queryset

        user_param = self.request.query_params.get("user")
        if user_param:
            queryset = queryset.filter(
                Q(user__email__icontains=user_param)
                | Q(user__first_name__icontains=user_param)
                | Q(user__last_name__icontains=user_param)
                | Q(user__telefono__icontains=user_param)
            )

        # El filtrado por permisos ya se aplicó arriba para todos los casos
        
        return queryset

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()

        # Procesar la subida de imágenes si existen
        image_data = {}
        files_to_process = {
            "dni_front_image": "dni_front_image_url",
            "dni_back_image": "dni_back_image_url",
            "license_front_image": "license_front_image_url",
            "license_back_image": "license_back_image_url",
            "license_image": "license_image_url",  # Mantener por compatibilidad
        }

        for file_key, url_key in files_to_process.items():
            if file_key in request.FILES:
                image_file = request.FILES[file_key]
                image_url = self.upload_image_to_spaces(image_file)
                image_data[url_key] = image_url

        # Combinar datos de texto y URLs de imágenes
        updated_data = request.data.copy()
        if image_data:
            updated_data.update(image_data)

        serializer = self.get_serializer(instance, data=updated_data, partial=partial)
        serializer.is_valid(raise_exception=True)

        # Comprobar si la solicitud es para enviar el correo de modificación.
        is_email_sending_request = serializer.validated_data.get("correo_enviado", False)

        # `perform_update` se encarga de guardar y enviar el correo si es necesario.
        self.perform_update(serializer)

        # Refrescar el serializador para obtener los datos más recientes.
        if getattr(instance, '_prefetched_objects_cache', None):
            # Eagerly fetch the instance again to get the updated state
            instance = self.get_object()

        serializer = self.get_serializer(instance)
        response_data = serializer.data

        # Indicar al frontend que muestre el modal solo si no se trata de una
        # solicitud para enviar el correo.
        response_data['show_send_email_modal'] = not is_email_sending_request

        return Response(response_data)

    def perform_destroy(self, instance):
        """
        Sobrescribe el borrado para registrar la acción en el log de auditoría.
        """
        user = self.request.user
        reservation_repr = f"Reserva {instance.code} ({instance.id})"
        
        # Registrar en LogEntry antes de borrar
        try:
            LogEntry.objects.log_action(
                user_id=user.id,
                content_type_id=ContentType.objects.get_for_model(instance).pk,
                object_id=instance.pk,
                object_repr=reservation_repr,
                action_flag=DELETION,
                change_message=f"Borrado vía API por {user.email} desde IP {self.request.META.get('REMOTE_ADDR')}"
            )
            print(f"🔒 AUDITORÍA: Reserva {instance.code} borrada por {user.email}")
        except Exception as e:
            print(f"⚠️ Error al registrar auditoría de borrado: {e}")

        # Soft-delete: marcar la reserva como anulada en lugar de eliminarla
        previous_status = instance.status
        instance.status = Reservation.ANULADA
        instance.payment_pending = False
        instance.comments = (instance.comments or "") + f"\n[API DELETE] Reserva marcada como anulada por {user.email}."
        instance.save(update_fields=["status", "payment_pending", "comments"])

        print(
            f"🔐 SOFT DELETE: Reserva {instance.code} "
            f"pasó de {previous_status} a {instance.status} por {user.email}"
        )

    @action(detail=False, methods=['get', 'post'], url_path='export-excel')
    def export_excel(self, request, *args, **kwargs):
        """
        Exports reservations to an Excel file.
        
        Supports two methods:
        1. POST request with a list of `reservation_ids` in the body
        2. GET request with query parameters (same filters as list endpoint)
        """
        if request.method == 'POST':
            # POST method: export specific reservation IDs
            serializer = ReservationExportSerializer(data=request.data)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

            reservation_ids = serializer.validated_data['reservation_ids']
            
            # Use the view's queryset to respect permissions
            queryset = self.get_queryset().filter(id__in=reservation_ids)
            
            if not queryset.exists():
                return Response({'detail': 'No matching reservations found for the given IDs.'}, status=status.HTTP_404_NOT_FOUND)

        else:
            # GET method: use query parameters (same as list view)
            # Get base queryset and apply filters
            base_queryset = self.get_queryset()
            print(f"DEBUG Export - User: {request.user.email}, Role: {request.user.role}")
            print(f"DEBUG Export - Base queryset count: {base_queryset.count()}")
            
            # Apply filters from query parameters
            queryset = self.filter_queryset(base_queryset)
            print(f"DEBUG Export - Filtered queryset count: {queryset.count()}")
            
            if not queryset.exists():
                return Response({'detail': 'No reservations found matching the specified filters.'}, status=status.HTTP_404_NOT_FOUND)

        return export_reservations_to_excel(queryset)

    def upload_image_to_spaces(self, image_file):
        """
        Sube una imagen a DigitalOcean Spaces y devuelve la URL.
        """
        try:
            # Asegurarse de que el archivo esté abierto y posicionado al inicio
            if hasattr(image_file, 'seek'):
                image_file.seek(0)
            
            session = boto3.session.Session()
            client = session.client(
                "s3",
                region_name=settings.DO_SPACES_REGION,
                endpoint_url=settings.DO_SPACES_ENDPOINT,
                aws_access_key_id=settings.DO_SPACES_KEY,
                aws_secret_access_key=settings.DO_SPACES_SECRET,
            )

            extension = image_file.name.split(".")[-1]
            file_name = f"{uuid.uuid4()}.{extension}"

            # Leer el contenido del archivo en memoria antes de subirlo
            file_content = image_file.read()
            
            # Resetear el puntero del archivo para futuras operaciones
            if hasattr(image_file, 'seek'):
                image_file.seek(0)

            # Usar put_object en lugar de upload_fileobj para mayor control
            client.put_object(
                Bucket=settings.DO_SPACES_BUCKET,
                Key=file_name,
                Body=file_content,
                ACL="public-read",
                ContentType=image_file.content_type,
            )

            return f"{settings.DO_SPACES_ENDPOINT}/{settings.DO_SPACES_BUCKET}/{file_name}"
            
        except Exception as e:
            print(f"Error al subir imagen a Spaces: {e}")
            raise ValidationError(f"Error al subir la imagen: {str(e)}")

    def perform_create(self, serializer):
        # Datos de la instancia inicial para procesar las imágenes
        image_data = {}
        
        # Comprobar y subir la imagen del DNI (anverso)
        dni_front_image = self.request.FILES.get("dni_front_image")
        if dni_front_image:
            image_data["dni_front_image_url"] = self.upload_image_to_spaces(dni_front_image)
            
        # Comprobar y subir la imagen del DNI (reverso)
        dni_back_image = self.request.FILES.get("dni_back_image")
        if dni_back_image:
            image_data["dni_back_image_url"] = self.upload_image_to_spaces(dni_back_image)
            
        # Comprobar y subir la imagen del carnet de conducir (anverso)
        license_front_image = self.request.FILES.get("license_front_image")
        if license_front_image:
            image_data["license_front_image_url"] = self.upload_image_to_spaces(license_front_image)
            
        # Comprobar y subir la imagen del carnet de conducir (reverso)
        license_back_image = self.request.FILES.get("license_back_image")
        if license_back_image:
            image_data["license_back_image_url"] = self.upload_image_to_spaces(license_back_image)
        
        # Para compatibilidad con versiones anteriores (se eliminará en el futuro)
        license_image = self.request.FILES.get("license_image")
        if license_image:
            image_data["license_image_url"] = self.upload_image_to_spaces(license_image)
        
        # Crear la reserva. La lógica de extras y fianza se maneja en el serializador.
        instance = serializer.save(**image_data)

        # Enviar correos de confirmación al crear la reserva
        try:
            # Configuración corporativa (cuenta bancaria, etc.)
            company_settings = CompanySetting.get_solo()
            bank_account_value = company_settings.bank_account if company_settings and company_settings.bank_account else None

            # Datos para la plantilla de email
            vehicle = instance.vehicle
            delegation = vehicle.delegation if vehicle else None
            user = instance.user  # Usuario asociado a la reserva

            # Calcular subtotal, IVA y total (esto podría necesitar ajustes si total_price ya tiene IVA)
            # Por ahora, asumimos que instance.total_price es la base sin extras.
            subtotal = instance.total_price 
            vat_amount = 0  # Si el IVA ya está en total_price, o si se calcula de otra forma.
            
            # Calcular el total de los extras
            total_extras_amount = sum(extra.precio for extra in instance.reservation_extras.all())
            
            # El precio total final debe incluir los extras
            final_total_price = instance.total_price + total_extras_amount

            # Obtener el valor de la fianza global directamente para el correo
            # Ya no es necesario volver a buscarlo, podemos usar el valor de la instancia
            current_deposit_amount_for_email = instance.deposit_amount 

            # Obtener PDF de consejos globales
            consejos_pdf_url = None
            try:
                consejos_pdf = ReservationPdf.objects.filter(type='consejos', global_file=True).first()
                if consejos_pdf:
                    consejos_pdf_url = consejos_pdf.file_url
            except Exception as e:
                print(f"ERROR al obtener PDF de consejos globales: {e}")

            # Construir el nombre completo del cliente para el correo
            client_full_name_for_email = "Cliente" # Fallback por defecto
            if instance.driver_name:
                client_full_name_for_email = instance.driver_name
            elif user:
                user_first_name = user.first_name or ""
                user_last_name = user.last_name or ""
                full_name = f"{user_first_name} {user_last_name}".strip()
                if full_name:
                    client_full_name_for_email = full_name
                elif user.email:
                    client_full_name_for_email = user.email
            
            # Obtener DNI del cliente
            client_dni = ""
            if instance.dni_conductor:
                client_dni = instance.dni_conductor
            elif instance.invoice_holder_dni:
                client_dni = instance.invoice_holder_dni
            else:
                client_dni = "DNI/CIF no proporcionado"

            email_data = {
                "driver_name": client_full_name_for_email, # Usar la lógica mejorada aquí también
                "start_date": instance.start_date.strftime('%d/%m/%Y') if instance.start_date else '',
                "end_date": instance.end_date.strftime('%d/%m/%Y') if instance.end_date else '',
                "deposit_amount": f"{current_deposit_amount_for_email:.2f}", # Usar el valor obtenido directamente
                "reservation_code": instance.code if instance.code else 'N/A',
                
                "vehicle_model_plate": f"{vehicle.vehicle_model} ({vehicle.license_plate})" if vehicle else "Autocaravana Ejemplo",
                
                "delegation_name": delegation.name if delegation else "Tu Delegación E-vans",
                "delegation_address_line1": delegation.direccion if delegation and delegation.direccion else "Ctra. Vieja de Santander, 83",
                "delegation_address_line2": delegation.localidad if delegation and delegation.localidad else "47155 Santovenia de Pisuerga, Valladolid",
                
                "subtotal": f"{subtotal:.2f}", # Precio base de la reserva
                "extras_amount": f"{total_extras_amount:.2f}", # Nuevo: Total de extras
                "vat_amount": f"{vat_amount:.2f}",
                "total_price_with_vat": f"{final_total_price:.2f}", # Nuevo: Precio total incluyendo extras
                # La línea original de deposit_amount ahora se maneja con current_deposit_amount_for_email arriba
                
                # DESCUENTOS: Agregar para mostrar en el correo
                "original_total_price": f"{instance.original_total_price:.2f}",
                "manual_discount": f"{instance.discount_amount_manual:.2f}",
                "coupon_discount": f"{instance.discount_amount:.2f}",
                "coupon_code": instance.discount_coupon.code if instance.discount_coupon else "",

                # NUEVOS CAMPOS: Datos reales del cliente
                "client_full_name": client_full_name_for_email, # Usar la variable mejorada
                "client_address": instance.driver_address or (user.direccion if user and user.direccion else "Dirección no proporcionada"),
                "client_city": instance.driver_city or "",
                "client_province": instance.driver_province or "",
                "client_postal_code": instance.driver_postal_code or "",
                "client_dni": client_dni,
                "client_phone": user.telefono if user and user.telefono else "",
                "client_email": user.email if user else "",
                
                # NUEVA FUNCIONALIDAD: Fecha de factura (fecha de creación)
                "invoice_date": instance.created_at,

                # NUEVOS CAMPOS: Información detallada de la reserva
                "daily_price": f"{instance.daily_price:.2f}",
                "total_days": str((instance.end_date - instance.start_date).days + 1) if instance.start_date and instance.end_date else "0",
                "season_type": instance.season_type if instance.season_type else "No especificada",

                # CAMPO AGREGADO: Método de pago de la fianza
                "deposit_payment_method": instance.deposit_payment_method,
                
                # Opcionales, ya que get_email_template tiene defaults, pero se pueden pasar si se tienen específicos de la reserva
                "delegation_pdf_instructions": delegation.pdf_instructions if delegation and delegation.pdf_instructions else None,
                "vehicle_pdf_instruction": vehicle.url_pdf_instruction if vehicle and vehicle.url_pdf_instruction else None,
                "pdf_consejos_alquiler_url": consejos_pdf_url, # Añadir URL de consejos globales
                "bank_account": bank_account_value,
            }
            # Eliminar claves None para que se usen los defaults de get_email_template
            email_data = {k: v for k, v in email_data.items() if v is not None}

            # Correo para el usuario (se encola para siguiente procesamiento)
            user_email = instance.user.email if instance.user else None
            if user_email:
                email_queue = EmailService.enqueue_email(
                    template_name='confirm',
                    to_email=user_email,
                    template_data=email_data,
                    user_id=instance.user.id if instance.user else None,
                    reservation_id=instance.id,
                    delegation_id=instance.vehicle.delegation.id if instance.vehicle and instance.vehicle.delegation else None,
                    priority=2
                )

                EmailUser.objects.create(
                    reservation=instance,
                    subject=email_queue.subject,
                    body=email_queue.html_content,
                    sent_to=user_email,
                    status='encolado',
                    error_message=None
                )
            else:
                print(f"ADVERTENCIA: No se pudo enviar correo de confirmación porque el usuario no tiene email")

            # Correo para la delegación
            if instance.vehicle and instance.vehicle.delegation:
                # Crear una copia de email_data para la delegación para no afectar la del usuario si hay cambios específicos
                delegation_email_data = email_data.copy()
                # Podrías añadir o modificar datos específicos para la notificación a la delegación aquí si es necesario
                # Por ejemplo, si el total_price para la delegación debe ser diferente o añadir más detalles internos.
                
                # Aseguramos que los datos correctos estén en delegation_email_data para la plantilla
                # La plantilla "delegation_notification" usará:
                # "extras_str" -> que tomará de "extras_amount"
                # "deposit_amount_str" -> que tomará de "deposit_amount"
                # "total_price_str" -> que tomará de "total_price_with_vat"
                                
                delegation_email = instance.vehicle.delegation.email

                # Solo encolar el correo si la delegación tiene un email configurado
                if delegation_email:
                    delegation_email_queue = EmailService.enqueue_email(
                        template_name='delegation_notification',
                        to_email=delegation_email,
                        template_data=delegation_email_data,
                        reservation_id=instance.id,
                        delegation_id=instance.vehicle.delegation.id,
                        priority=5
                    )

                    EmailDelegacion.objects.create(
                        reservation=instance,
                        subject=delegation_email_queue.subject,
                        body=delegation_email_queue.html_content,
                        sent_to=delegation_email,
                        status='encolado',
                        error_message=None
                    )
                else:
                    print(f"ADVERTENCIA: No se pudo enviar correo a la delegación porque no tiene email configurado")

            # Correo para la central (sede principal)
            # Permite múltiples destinatarios configurados vía NotificationConfig
            central_emails = []
            try:
                central_emails = NotificationConfig.get_notification_emails()
            except Exception as e:
                print(f"No se pudo obtener emails de central desde NotificationConfig: {e}")

            if not central_emails:
                central_emails = ["reservas@e-vans.es"]

            unique_central_emails = {email.strip() for email in central_emails if email}
            if not unique_central_emails:
                print("ADVERTENCIA: No se pudo enviar correo a la central porque no hay emails configurados")
            else:
                for central_email in unique_central_emails:
                    try:
                        central_email_data = email_data.copy()

                        central_email_queue = EmailService.enqueue_email(
                            template_name='delegation_notification',  # Usar la misma plantilla que la delegación
                            to_email=central_email,
                            template_data=central_email_data,
                            reservation_id=instance.id,
                            delegation_id=instance.vehicle.delegation.id if instance.vehicle and instance.vehicle.delegation else None,
                            priority=5
                        )

                        EmailDelegacion.objects.create(
                            reservation=instance,
                            subject=central_email_queue.subject,
                            body=central_email_queue.html_content,
                            sent_to=central_email,
                            status='encolado',
                            error_message=None
                        )
                    except Exception as e:
                        print(f"Error al encolar correo para la central ({central_email}): {e}")

        except Exception as e:
            print("[ERROR] Error al enviar los correos:", e)

        return instance

    def perform_update(self, serializer):
        """
        Gestiona la lógica de actualización.
        
        NOTA: El envío de correos de modificación ha sido DESACTIVADO.
        Ahora los correos de modificación SOLO se envían manualmente mediante:
        POST /api/reservations/{id}/send-modification-email/
        """
        # Realizar la actualización
        updated_instance = serializer.save()
        
        # [DESACTIVADO] Envío de correos de modificación
        # El flag 'correo_enviado' ya no dispara correos automáticamente.
        # Para enviar correos de modificación, usar el endpoint:
        # POST /api/reservations/{id}/send-modification-email/
        
        # Si el frontend sigue enviando 'correo_enviado=True', simplemente lo ignoramos
        # y reseteamos el flag para evitar confusión
        if serializer.validated_data.get("correo_enviado", False):
            updated_instance.correo_enviado = False
            updated_instance.save(update_fields=["correo_enviado"])

        # ... (resto de la lógica para 'datos_cliente_enviados') ...
        # Esta parte se mantiene igual
        if serializer.validated_data.get("datos_cliente_enviados", False):
            try:
                instance = updated_instance 
                delegation = instance.vehicle.delegation
                user = instance.user

                if not delegation or not delegation.email:
                    print(f"ADVERTENCIA: No se envió correo a delegación para reserva {instance.id} porque la delegación o su email no están configurados.")
                    return

                driver_name = "No especificado"
                if instance.driver_name:
                    driver_name = instance.driver_name
                elif instance.user:
                    user_first_name = instance.user.first_name or ""
                    user_last_name = instance.user.last_name or ""
                    full_name = f"{user_first_name} {user_last_name}".strip()
                    if full_name:
                        driver_name = full_name
                    elif instance.user.email:
                        driver_name = instance.user.email

                extras_list = instance.extras.all()
                extras_str = ", ".join([extra.nombre for extra in extras_list]) if extras_list else "Ninguno"
                
                email_data = {
                    "driver_name": driver_name,
                    "telefono": user.telefono if user else "N/A",
                    "email": user.email if user else "N/A",
                    "start_date": instance.start_date.strftime('%d-%m-%Y'),
                    "end_date": instance.end_date.strftime('%d-%m-%Y'),
                    "vehicle_model": instance.vehicle.vehicle_model,
                    "license_plate": instance.vehicle.license_plate,
                    "reservation_code": instance.code,
                    "extras": extras_str
                }
                
                delegation_email_queue = EmailService.enqueue_email(
                    template_name='delegation_notification',
                    to_email=delegation.email,
                    template_data=email_data,
                    reservation_id=instance.id,
                    delegation_id=delegation.id,
                    priority=5
                )

                EmailDelegacion.objects.create(
                    reservation=instance,
                    subject=delegation_email_queue.subject,
                    body=delegation_email_queue.html_content,
                    sent_to=delegation.email,
                    status='encolado',
                    error_message=None
                )

                instance.datos_cliente_enviados = False
                instance.save(update_fields=["datos_cliente_enviados"])

            except Exception as e:
                print(f"Error al enviar correo a delegación: {e}")

    def destroy(self, request, *args, **kwargs):
        """
        Permite borrar la reserva sin permisos adicionales.
        """
        instance = self.get_object()
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get', 'post', 'put', 'patch'])
    def extras(self, request, pk=None):
        """
        Gestiona los extras asociados a una reserva específica.
        
        GET: Obtiene todos los extras de la reserva
        POST: Añade un nuevo extra a la reserva (con precio personalizable)
        PUT/PATCH: Actualiza todos los extras de la reserva
        """
        reservation = self.get_object()
        
        if request.method == 'GET':
            extras = ReservationExtra.objects.filter(reservation=reservation)
            serializer = ReservationExtraSerializer(extras, many=True)
            return Response(serializer.data)
        
        elif request.method == 'POST':
            # Añadir un nuevo extra a la reserva
            serializer = ReservationExtraSerializer(data=request.data)
            if serializer.is_valid():
                # Verificar que se proporcione un extra_id
                if 'extra_id' not in request.data:
                    return Response(
                        {"error": "Se requiere 'extra_id' para añadir un extra a la reserva."}, 
                        status=status.HTTP_400_BAD_REQUEST
                    )
                
                # Crear el ReservationExtra
                validated_data = serializer.validated_data
                extra_obj = validated_data['extra']
                
                reservation_extra = ReservationExtra.objects.create(
                    reservation=reservation,
                    extra=extra_obj,
                    nombre=validated_data.get('nombre', extra_obj.nombre),
                    descripcion=validated_data.get('descripcion', extra_obj.descripcion),
                    precio=validated_data.get('precio', extra_obj.precio)
                )
                
                response_serializer = ReservationExtraSerializer(reservation_extra)
                return Response(response_serializer.data, status=status.HTTP_201_CREATED)
            else:
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        elif request.method in ['PUT', 'PATCH']:
            # Actualizar todos los extras de la reserva
            if not isinstance(request.data, list):
                return Response(
                    {"error": "Se espera una lista de extras para actualizar."}, 
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            # Eliminar todos los extras existentes
            ReservationExtra.objects.filter(reservation=reservation).delete()
            
            # Crear los nuevos extras
            created_extras = []
            for extra_data in request.data:
                serializer = ReservationExtraSerializer(data=extra_data)
                if serializer.is_valid():
                    validated_data = serializer.validated_data
                    
                    # Verificar que se proporcione un extra_id
                    if 'extra' not in validated_data:
                        return Response(
                            {"error": f"Se requiere 'extra_id' para cada extra. Falta en: {extra_data}"}, 
                            status=status.HTTP_400_BAD_REQUEST
                        )
                    
                    extra_obj = validated_data['extra']
                    reservation_extra = ReservationExtra.objects.create(
                        reservation=reservation,
                        extra=extra_obj,
                        nombre=validated_data.get('nombre', extra_obj.nombre),
                        descripcion=validated_data.get('descripcion', extra_obj.descripcion),
                        precio=validated_data.get('precio', extra_obj.precio)
                    )
                    created_extras.append(reservation_extra)
                else:
                    # Si hay errores, devolver la lista completa para reintentarlo
                    return Response(
                        {"error": f"Error en extra: {extra_data}", "details": serializer.errors}, 
                        status=status.HTTP_400_BAD_REQUEST
                    )
            
            response_serializer = ReservationExtraSerializer(created_extras, many=True)
            return Response(response_serializer.data, status=status.HTTP_200_OK)
    
    @action(detail=True, methods=['get', 'put', 'patch', 'delete'], url_path='extras/(?P<extra_id>[^/.]+)')
    def manage_individual_extra(self, request, pk=None, extra_id=None):
        """
        Gestiona un extra individual de una reserva específica.
        
        GET: Obtiene un extra específico de la reserva
        PUT/PATCH: Actualiza un extra específico (permite cambiar precio, nombre, etc.)
        DELETE: Elimina un extra específico de la reserva
        """
        reservation = self.get_object()
        
        try:
            reservation_extra = ReservationExtra.objects.get(
                id=extra_id, 
                reservation=reservation
            )
        except ReservationExtra.DoesNotExist:
            return Response(
                {"error": "Extra no encontrado en esta reserva."}, 
                status=status.HTTP_404_NOT_FOUND
            )
        
        if request.method == 'GET':
            serializer = ReservationExtraSerializer(reservation_extra)
            return Response(serializer.data)
        
        elif request.method in ['PUT', 'PATCH']:
            # Actualizar el extra específico
            serializer = ReservationExtraSerializer(
                reservation_extra, 
                data=request.data, 
                partial=(request.method == 'PATCH')
            )
            if serializer.is_valid():
                serializer.save()
                return Response(serializer.data)
            else:
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        elif request.method == 'DELETE':
            # Eliminar el extra específico
            reservation_extra.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
    
    
    @action(detail=True, methods=['get'])
    def payments(self, request, pk=None):
        """
        Endpoint para obtener los pagos de una reserva específica
        """
        reservation = self.get_object()
        payments = ReservationPayment.objects.filter(reservation=reservation)
        serializer = ReservationPaymentSerializer(payments, many=True)
        return Response(serializer.data)
        
    @action(detail=True, methods=['get', 'post'])
    def daily_prices(self, request, pk=None):
        """
        Endpoint para obtener o actualizar los precios diarios de una reserva.
        GET: Obtiene los precios diarios actuales
        POST: Actualiza los precios diarios
        """
        reservation = self.get_object()
        
        if request.method == 'GET':
            # Devolver precios diarios actuales
            from .models import ReservationDailyPrice
            from .serializers import ReservationDailyPriceSerializer
            
            daily_prices = ReservationDailyPrice.objects.filter(reservation=reservation)
            serializer = ReservationDailyPriceSerializer(daily_prices, many=True)
            
            # También incluimos información de días totales para ayudar al frontend
            total_days = (reservation.end_date - reservation.start_date).days + 1
            dates = []
            price_map = {}
            
            # Crear array de todas las fechas de la reserva con sus precios actuales
            current_date = reservation.start_date
            for _ in range(total_days):
                date_str = current_date.isoformat()
                dates.append(date_str)
                # Por defecto usar el precio estándar de la reserva
                price_map[date_str] = float(reservation.daily_price)
                current_date += timedelta(days=1)
            
            # Sobrescribir con precios personalizados si existen
            for price in daily_prices:
                price_map[price.date.isoformat()] = float(price.price)
            
            return Response({
                'daily_prices': serializer.data,
                'default_price': float(reservation.daily_price),
                'total_days': total_days,
                'dates': dates,
                'price_map': price_map,
                'custom_daily_prices': reservation.custom_daily_prices,
                'start_date': reservation.start_date.isoformat(),
                'end_date': reservation.end_date.isoformat(),
                'total_price': float(reservation.total_price)
            })
        
        elif request.method == 'POST':
            # Actualizar precios diarios
            from .models import ReservationDailyPrice
            from .serializers import ReservationDailyPriceSerializer
            
            # Obtener los datos de precios diarios del request
            try:
                # Intentar obtener daily_prices como lista
                daily_prices_data = request.data.get('daily_prices', [])
                
                # Si es una cadena, intentar deserializarla como JSON
                if isinstance(daily_prices_data, str):
                    import json
                    try:
                        daily_prices_data = json.loads(daily_prices_data)
                    except json.JSONDecodeError:
                        return Response({
                            'error': 'El formato de daily_prices no es válido. Debe ser un array JSON.'
                        }, status=400)
                
                # Intentar obtener enable_custom_prices como booleano
                enable_custom_prices_value = request.data.get('enable_custom_prices', 'true')
                if isinstance(enable_custom_prices_value, str):
                    enable_custom_prices = enable_custom_prices_value.lower() in ('true', '1', 't', 'y', 'yes')
                else:
                    enable_custom_prices = bool(enable_custom_prices_value)
                
            except Exception as e:
                return Response({
                    'error': f'Error al procesar los datos: {str(e)}'
                }, status=400)
            
            # Determinar si se envió un nuevo rango de fechas
            target_start = reservation.start_date
            target_end = reservation.end_date
            start_input = request.data.get('new_start_date') or request.data.get('start_date')
            end_input = request.data.get('new_end_date') or request.data.get('end_date')

            try:
                if start_input:
                    target_start = self._parse_date_input(start_input, 'start_date')
                if end_input:
                    target_end = self._parse_date_input(end_input, 'end_date')
            except ValidationError as exc:
                return Response(exc.detail, status=400)

            try:
                self._validate_reservation_range(reservation, target_start, target_end)
            except ValidationError as exc:
                return Response(exc.detail, status=400)

            if not enable_custom_prices:
                # Si se desactivan los precios personalizados, eliminar todos
                ReservationDailyPrice.objects.filter(reservation=reservation).delete()
                reservation.custom_daily_prices = False
                
                # Recalcular precio base con el precio estándar
                days = (target_end - target_start).days + 1
                base_price = float(reservation.daily_price) * days
                
                # Actualizar el original_total_price (precio base sin descuentos)
                reservation.original_total_price = base_price
                
                # Mantener total_price igual al precio base; los descuentos se aplican en la UI
                reservation.total_price = reservation.original_total_price
                reservation.start_date = target_start
                reservation.end_date = target_end
                
                reservation.save(update_fields=['custom_daily_prices', 'original_total_price', 'total_price', 'start_date', 'end_date'])
                
                return Response({
                    'message': 'Precios personalizados desactivados',
                    'daily_price': float(reservation.daily_price),
                    'total_price': float(reservation.total_price),
                    'custom_daily_prices': False,
                    'start_date': reservation.start_date.isoformat(),
                    'end_date': reservation.end_date.isoformat()
                })
            
            # Validar que los datos tengan el formato correcto
            valid_dates = []
            start_date = target_start
            end_date = target_end
            date_range = set()
            
            # Crear conjunto de fechas válidas para esta reserva
            current_date = start_date
            while current_date <= end_date:  # Incluir end_date para modelo inclusivo
                date_range.add(current_date.isoformat())
                current_date += timedelta(days=1)
            
            # Validar que cada precio corresponda a una fecha dentro del rango de la reserva
            for price_data in daily_prices_data:
                # Verificar que price_data sea un diccionario
                if not isinstance(price_data, dict):
                    continue
                
                date_str = price_data.get('date')
                price = price_data.get('price')
                
                if not date_str or not isinstance(price, (int, float, str)):
                    continue
                    
                try:
                    # Convertir a fecha si es string
                    if isinstance(date_str, str):
                        date_obj = datetime.strptime(date_str, '%Y-%m-%d').date()
                    else:
                        date_obj = date_str
                        
                    # Verificar que la fecha está dentro del rango de la reserva
                    if date_obj.isoformat() in date_range:
                        valid_dates.append({
                            'date': date_obj,
                            'price': float(price)
                        })
                except (ValueError, TypeError):
                    continue
            
            # Eliminar precios anteriores
            ReservationDailyPrice.objects.filter(reservation=reservation).delete()
            
            # Crear nuevos precios diarios
            created_prices = []
            for price_data in valid_dates:
                daily_price = ReservationDailyPrice.objects.create(
                    reservation=reservation,
                    date=price_data['date'],
                    price=price_data['price']
                )
                created_prices.append(daily_price)
            
            # Marcar la reserva como con precios personalizados
            reservation.custom_daily_prices = True if created_prices else False
            
            # Recalcular el precio total (suma de precios diarios)
            total_price = 0
            price_dict = {dp.date: dp.price for dp in created_prices}
            
            current_date = start_date
            while current_date <= end_date:  # Incluir end_date para modelo inclusivo
                # Usar el precio personalizado o el precio por defecto
                daily_price = price_dict.get(current_date, reservation.daily_price)
                total_price += float(daily_price)
                current_date += timedelta(days=1)
            
            # Actualizar el original_total_price (precio base sin descuentos)
            reservation.original_total_price = total_price
            
            # Mantener total_price igual al precio base; los descuentos se aplican en la UI
            reservation.total_price = reservation.original_total_price
            reservation.start_date = start_date
            reservation.end_date = end_date
            
            reservation.save(update_fields=['custom_daily_prices', 'original_total_price', 'total_price', 'start_date', 'end_date'])
            
            # Devolver los precios creados
            serializer = ReservationDailyPriceSerializer(created_prices, many=True)
            
            # Preparar mapa de precios por fecha para la respuesta
            price_map = {}
            current_date = start_date
            while current_date <= end_date:  # Incluir end_date para modelo inclusivo
                date_str = current_date.isoformat()
                # Por defecto usar el precio estándar de la reserva
                price_map[date_str] = float(reservation.daily_price)
                current_date += timedelta(days=1)
            
            # Sobrescribir con precios personalizados
            for price in created_prices:
                price_map[price.date.isoformat()] = float(price.price)
            
            return Response({
                'message': 'Precios diarios actualizados',
                'daily_prices': serializer.data,
                'total_price': float(reservation.total_price),
                'price_map': price_map,
                'custom_daily_prices': reservation.custom_daily_prices,
                'start_date': reservation.start_date.isoformat(),
                'end_date': reservation.end_date.isoformat()
            })

    def _parse_date_input(self, value, field_name):
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return datetime.strptime(value, '%Y-%m-%d').date()
            except ValueError:
                raise ValidationError({field_name: "Formato de fecha inválido. Usa 'YYYY-MM-DD'."})
        raise ValidationError({field_name: "Formato de fecha inválido."})

    def _validate_reservation_range(self, reservation, new_start, new_end):
        if new_start >= new_end:
            raise ValidationError({'date_range': 'La fecha de inicio debe ser anterior a la fecha de fin.'})

        overlapping = (
            Reservation.objects.filter(
                vehicle=reservation.vehicle,
                start_date__lt=new_end,
                end_date__gt=new_start,
            )
            .exclude(pk=reservation.pk)
            .exclude(status=Reservation.ANULADA)
        )

        if overlapping.exists():
            raise ValidationError({'reservas_solapadas': 'Las nuevas fechas se superponen con otra reserva activa.'})

        blocked_dates = VehicleBlockedDate.objects.filter(
            vehicle=reservation.vehicle,
            start_date__lt=new_end,
            end_date__gt=new_start,
        )

        if blocked_dates.exists():
            blocked_ranges = [f"{block.start_date} - {block.end_date}" for block in blocked_dates]
            raise ValidationError({
                'dias_bloqueados': 'Las nuevas fechas se solapan con días bloqueados: ' + ', '.join(blocked_ranges)
            })

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def initiate_payment(self, request, pk=None):
        """
        Inicia un proceso de pago para una reserva.
        Calcula automáticamente el importe pendiente basado en los pagos anteriores y la política de la empresa.
        - 100% del total si la reserva es para dentro de 15 días o menos.
        - 25% del total si la reserva es para dentro de más de 15 días.
        """
        reservation = self.get_object()
        today = timezone.now().date()
        
        # --- Cálculo del importe pendiente ---
        
        # IMPORTANTE: Usar final_total_with_extras en lugar de total_with_extras
        # para que incluya los descuentos (cupones y manuales) además de los extras
        total_reservation_price = reservation.final_total_with_extras or Decimal('0.00')

        # Calcular el total ya pagado (excluyendo pagos de fianza y pagos fallidos)
        # Solo contar pagos completados y preautorizados
        total_paid = reservation.payments.filter(
            status__in=['completed', 'preauthorized']
        ).exclude(
            notes__icontains='fianza'
        ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        
        # Calcular días hasta el inicio de la reserva
        days_until_start = (reservation.start_date - today).days
        
        # DEBUG: Información detallada del cálculo
        print(f"DEBUG: Reserva {reservation.id} - Total precio (con descuentos y extras): {total_reservation_price}")
        print(f"DEBUG: Total ya pagado (sin fianza): {total_paid}")
        print(f"DEBUG: Días hasta inicio: {days_until_start}")
        print(f"DEBUG: Descuento cupón: {reservation.discount_amount}")
        print(f"DEBUG: Descuento manual: {reservation.discount_amount_manual}")
        
        # Mostrar todos los pagos para debugging
        all_payments = reservation.payments.all()
        for payment in all_payments:
            print(f"DEBUG: Pago ID {payment.id}: {payment.amount} EUR, Status: {payment.status}, Notes: {payment.notes}")

        # Calcular cuánto falta por pagar para completar el 100%
        amount_pending = total_reservation_price - total_paid
        
        if amount_pending <= 0:
            return Response({"message": "La reserva ya está completamente pagada.", "amount_due": 0}, status=status.HTTP_200_OK)

        # --- Determinar el importe a pagar ---
        # Priorizar el 'amount' enviado desde el frontend si existe.
        frontend_amount_str = request.data.get('amount')
        
        if frontend_amount_str:
            try:
                amount_to_pay = Decimal(frontend_amount_str)
                if amount_to_pay > amount_pending:
                    return Response({
                        "error": f"El importe solicitado ({amount_to_pay} EUR) supera el pendiente ({amount_pending} EUR)."},
                        status=status.HTTP_400_BAD_REQUEST
                    )
                payment_note = f"Pago de reserva: {amount_to_pay} EUR"
                print(f"DEBUG: Usando importe del frontend: {amount_to_pay}")
            except (ValueError, TypeError):
                return Response({"error": "El 'amount' proporcionado no es un número válido."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            # Lógica original si no se envía 'amount' desde el frontend
            if days_until_start > 15:
                minimum_required = total_reservation_price * Decimal('0.25')
                print(f"DEBUG: Mínimo requerido (25%): {minimum_required}")
                
                if total_paid >= minimum_required:
                    amount_to_pay = amount_pending
                    payment_note = f"Segundo pago de reserva (75% restante: {amount_pending} EUR)"
                    print(f"DEBUG: Ya se pagó el mínimo. Segundo pago (75%): {amount_to_pay}")

                    # Validación adicional para el segundo pago
                    expected_second_payment = total_reservation_price * Decimal('0.75')
                    print(f"DEBUG: Segundo pago esperado (75% del total): {expected_second_payment}")
                    print(f"DEBUG: Diferencia con amount_pending: {abs(expected_second_payment - amount_pending)}")
                    
                    # Si la diferencia es mínima (por redondeos), usar el 75% exacto
                    if abs(expected_second_payment - amount_pending) < Decimal('0.01'):
                        amount_to_pay = round(expected_second_payment, 2)
                        payment_note = f"Segundo pago de reserva (75% exacto: {amount_to_pay} EUR)"
                        print(f"DEBUG: Ajustado a 75% exacto: {amount_to_pay}")
                else:
                    amount_to_pay = minimum_required - total_paid
                    payment_note = f"Primer pago de reserva (25%: {amount_to_pay} EUR)"
                    print(f"DEBUG: Primer pago (25%): {amount_to_pay}")
            else:
                amount_to_pay = amount_pending
                payment_note = f"Pago restante de reserva (100%: {amount_pending} EUR)"
                print(f"DEBUG: Dentro de 15 días, pago completo: {amount_to_pay}")

        # Redondear a 2 decimales
        amount_to_pay = round(amount_to_pay, 2)
        
        print(f"DEBUG: Importe final a pagar: {amount_to_pay}")
        print(f"DEBUG: Importe pendiente total: {amount_pending}")

        if amount_to_pay <= 0:
            return Response({"message": "La reserva ya está pagada según la política actual.", "amount_due": 0}, status=status.HTTP_200_OK)

        # --- Creación del pago en Redsys ---
        
        # 1. Crear el registro de pago primero (sin gateway_order_id)
        payment = ReservationPayment.objects.create(
            reservation=reservation,
            amount=amount_to_pay,
            status='draft',  # Iniciar como borrador
            payment_method='redsys',
            source='online',
            notes=payment_note
        )

        # 2. Generar el código de la pasarela usando el ID del pago y el código de reserva
        gateway_order_id = generate_gateway_order_code(
            payment_id=payment.id,
            reservation_code=reservation.code
        )
        
        # 3. Actualizar el pago con el código de la pasarela
        payment.gateway_order_id = gateway_order_id
        # Ahora que tenemos todo listo para Redsys, cambiamos el estado a 'pendiente'
        payment.status = 'pending'
        payment.save(update_fields=['gateway_order_id', 'status'])
        
        print(f"DEBUG: ✅ Pago {payment.id} guardado con gateway_order_id='{gateway_order_id}' y status='pending'")
        
        # VERIFICACIÓN CRÍTICA: Confirmar que el pago existe en la DB inmediatamente después de guardarlo
        verification_payment = ReservationPayment.objects.filter(id=payment.id).first()
        if verification_payment:
            print(f"DEBUG: ✅ VERIFICACIÓN OK - Pago {payment.id} encontrado en DB con gateway_order_id='{verification_payment.gateway_order_id}'")
        else:
            print(f"DEBUG: ❌ ERROR CRÍTICO - Pago {payment.id} NO encontrado en DB inmediatamente después de save()")
            raise Exception(f"Payment {payment.id} was not persisted to database")
        
        # Verificar también por gateway_order_id
        gateway_verification = ReservationPayment.objects.filter(gateway_order_id=gateway_order_id).first()
        if gateway_verification:
            print(f"DEBUG: ✅ VERIFICACIÓN OK - Pago encontrado por gateway_order_id='{gateway_order_id}'")
        else:
            print(f"DEBUG: ❌ ERROR CRÍTICO - Pago NO encontrado por gateway_order_id='{gateway_order_id}'")
        
        # 4. Marcar la reserva como pendiente de pago
        reservation.payment_pending = True
        reservation.save(update_fields=['payment_pending'])
        print(f"DEBUG: Reserva {reservation.id} marcada como payment_pending=True")
        
        # FORZAR COMMIT DE LA TRANSACCIÓN ANTES DE DEVOLVER LA RESPUESTA
        # Esto asegura que el pago esté en la DB antes de que Redsys pueda enviar la notificación
        from django.db import connection
        if connection.in_atomic_block:
            print(f"DEBUG: ⚠️ Estamos dentro de un bloque atómico - no podemos forzar commit aquí")
        else:
            # Forzar commit de cualquier transacción pendiente
            transaction.commit()
            print(f"DEBUG: ✅ Transacción commiteada explícitamente")
            
            # Verificar nuevamente después del commit
            post_commit_check = ReservationPayment.objects.filter(gateway_order_id=gateway_order_id).first()
            if post_commit_check:
                print(f"DEBUG: ✅ POST-COMMIT - Pago encontrado con gateway_order_id='{gateway_order_id}'")
            else:
                print(f"DEBUG: ❌ POST-COMMIT - Pago NO encontrado después de commit explícito")

        try:
            notify_url = request.build_absolute_uri(reverse('redsys-notify'))
            
            # DEBUG: Verificar configuración de Redsys
            print(f"DEBUG: notify_url = {notify_url}")
            print(f"DEBUG: REDSYS_ENDPOINT = {REDSYS_ENDPOINT}")
            print(f"DEBUG: gateway_order_id = {gateway_order_id}")
            print(f"DEBUG: amount_to_pay = {amount_to_pay}")
            
            # NOTA: La librería solo acepta una URL de notificación. Las URLs de éxito/error
            # deben gestionarse en el frontend tras la redirección desde Redsys.
            
            payment_params = build_payment(
                order_code=gateway_order_id,
                amount_eur=str(amount_to_pay),
                callback_url=notify_url,
                product_description=payment_note
            )
            
            # DEBUG: Verificar que payment_params no está vacío
            print(f"DEBUG: payment_params = {payment_params}")
            
            if not payment_params:
                raise Exception("build_payment devolvió parámetros vacíos")
            
            # DEBUG: Log de la respuesta
            response_data = {
                "redsys_url": REDSYS_ENDPOINT, # Consistente con initiate_preauth
                "redsys_params": payment_params,
                "payment_id": payment.id,
                "gateway_order_id": gateway_order_id,
                "amount_paid": float(amount_to_pay)  # Convertir Decimal a float para JSON
            }
            print(f"DEBUG: Enviando respuesta de initiate_payment: {response_data}")
            print(f"DEBUG: REDSYS_ENDPOINT value: {REDSYS_ENDPOINT}")
            
            return Response(response_data)

        except Exception as e:
            # DEBUG: Más información sobre el error
            print(f"ERROR en initiate_payment: {str(e)}")
            print(f"ERROR tipo: {type(e).__name__}")
            import traceback
            print(f"ERROR traceback: {traceback.format_exc()}")
            
            payment.status = 'failed'
            payment.notes = f"Error al construir la petición de Redsys: {str(e)}"
            payment.save()
            
            return Response({"error": f"Error al iniciar el pago: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def initiate_preauth(self, request, pk=None):
        """
        Inicia el proceso de pre-autorización para la fianza de una reserva.
        """
        print("\n" + "="*80)
        print("[INITIATE_PREAUTH] Iniciando proceso de preautorización de fianza")
        print("="*80)
        
        try:
            reservation = self.get_object()
            print(f"[INITIATE_PREAUTH] Reserva ID: {reservation.id}, Código: {reservation.code}")
            print(f"[INITIATE_PREAUTH] deposit_paid actual: {reservation.deposit_paid}")
            print(f"[INITIATE_PREAUTH] deposit_amount: {reservation.deposit_amount}€")

            if reservation.deposit_paid:
                print(f"[INITIATE_PREAUTH] ERROR: Fianza ya pagada")
                return Response({"error": "La fianza para esta reserva ya ha sido pagada."}, status=status.HTTP_400_BAD_REQUEST)
            
            amount = reservation.deposit_amount
            if not amount or amount <= 0:
                print(f"[INITIATE_PREAUTH] ERROR: Importe inválido: {amount}")
                return Response({"error": "El importe de la fianza no es válido."}, status=status.HTTP_400_BAD_REQUEST)

            # 1. Crear un registro de pago pendiente para la pre-autorización
            print(f"[INITIATE_PREAUTH] Creando registro de pago por {amount}€")
            payment = ReservationPayment.objects.create(
                reservation=reservation,
                amount=amount,
                status='draft', # Iniciar como borrador
                payment_method='redsys_preauth',
                notes=f"Inicio de pre-autorización de fianza para reserva {reservation.code}"
            )

            # 2. Generar el código para la pasarela usando el ID del pago y el código de reserva
            gateway_order = generate_gateway_order_code(
                payment_id=payment.id,
                reservation_code=reservation.code
            )
            print(f"[INITIATE_PREAUTH] Gateway Order ID generado: {gateway_order}")
            
            # 3. Guardar el código en el registro de pago
            payment.gateway_order_id = gateway_order
            # Ahora que tenemos todo listo para Redsys, cambiamos el estado a 'pendiente'
            payment.status = 'pending'
            payment.save(update_fields=['gateway_order_id', 'status'])
            print(f"[INITIATE_PREAUTH] Pago actualizado: ID={payment.id}, status=pending")
            
            # 4. Construir la URL de callback
            callback_url = request.build_absolute_uri(reverse('redsys-notify'))
            print(f"[INITIATE_PREAUTH] Callback URL: {callback_url}")
            
            # 5. Generar los parámetros para Redsys
            print(f"[INITIATE_PREAUTH] Generando parámetros para Redsys...")
            preauth_params = build_preauth_payment(
                order_code=gateway_order,
                amount_eur=float(amount),
                callback_url=callback_url,
                product_description=f"Fianza para reserva {reservation.code}"
            )
            
            # 6. Devolver la URL del TPV y los parámetros
            response_data = {
                "redsys_url": REDSYS_ENDPOINT,
                "redsys_params": preauth_params,
            }
            print(f"[INITIATE_PREAUTH] ✅ Respuesta generada exitosamente")
            print(f"[INITIATE_PREAUTH] Redsys URL: {REDSYS_ENDPOINT}")
            print(f"[INITIATE_PREAUTH] Parámetros generados: Ds_SignatureVersion={preauth_params.get('Ds_SignatureVersion')}")
            print("="*80 + "\n")
            
            return Response(response_data)
            
        except Reservation.DoesNotExist:
            print(f"[INITIATE_PREAUTH] ERROR: Reserva no encontrada")
            return Response({"error": "Reserva no encontrada."}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            print(f"[INITIATE_PREAUTH] ❌ ERROR CRÍTICO: {str(e)}")
            import traceback
            print(traceback.format_exc())
            return Response({"error": f"Error inesperado: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def confirm_preauth(self, request, pk=None):
        """
        Confirma una preautorización existente para realizar el cargo definitivo.
        Realiza una llamada directa a la API REST de Redsys.
        
        Si no se proporciona preauth_id, se busca automáticamente el último pago
        preautorizado de la reserva.
        """
        print("\n" + "="*80)
        print("[CONFIRM_PREAUTH] Iniciando confirmación de preautorización")
        print("="*80)
        
        try:
            reservation = self.get_object()
            print(f"[CONFIRM_PREAUTH] Reserva ID: {reservation.id}, Código: {reservation.code}")
            
            # preauth_id es el 'transaction_id' (Ds_AuthorisationCode) de la preautorización original
            preauth_auth_code = request.data.get('preauth_id')
            print(f"[CONFIRM_PREAUTH] preauth_id proporcionado: {preauth_auth_code}")
            
            # Si no se proporciona, buscar automáticamente el último pago preautorizado
            if not preauth_auth_code:
                print(f"[CONFIRM_PREAUTH] Buscando preautorización automáticamente...")
                preauth_payment = ReservationPayment.objects.filter(
                    reservation=reservation,
                    payment_method='redsys_preauth',
                    status='preauthorized'
                ).order_by('-created_at').first()
                
                if not preauth_payment or not preauth_payment.transaction_id:
                    print(f"[CONFIRM_PREAUTH] ERROR: No se encontró preautorización válida")
                    return Response({
                        "error": "No se encontró una preautorización válida para esta reserva. Proporciona el preauth_id manualmente."
                    }, status=status.HTTP_400_BAD_REQUEST)
                
                preauth_auth_code = preauth_payment.transaction_id
                print(f"[CONFIRM_PREAUTH] ✅ Código de autorización encontrado: {preauth_auth_code}")
                print(f"[CONFIRM_PREAUTH] Pago ID: {preauth_payment.id}, Importe: {preauth_payment.amount}€")
            
            amount = request.data.get('amount')
            if amount:
                try:
                    amount = float(amount)
                    print(f"[CONFIRM_PREAUTH] Importe a confirmar (proporcionado): {amount}€")
                except ValueError:
                    print(f"[CONFIRM_PREAUTH] ERROR: Importe inválido: {amount}")
                    return Response({"error": "El importe debe ser un número válido."}, status=status.HTTP_400_BAD_REQUEST)
            else:
                amount = float(reservation.deposit_amount)
                print(f"[CONFIRM_PREAUTH] Importe a confirmar (deposit_amount): {amount}€")

            from apps.payments.redsys_utils import confirm_preauth_rest
            
            # Llamada síncrona a la API REST de Redsys
            print(f"[CONFIRM_PREAUTH] Llamando a Redsys REST API...")
            print(f"[CONFIRM_PREAUTH] order_id: {reservation.id}, auth_code: {preauth_auth_code}, amount: {amount}€")
            redsys_response_data = confirm_preauth_rest(
                order_id=str(reservation.id),
                preauth_auth_code=preauth_auth_code,
                amount_eur=amount
            )

            # Procesar la respuesta de Redsys
            # Un código de respuesta '0' a '99' es éxito en operaciones síncronas
            response_code = int(redsys_response_data.get('Ds_Response') or redsys_response_data.get('DS_RESPONSE'))
            print(f"[CONFIRM_PREAUTH] Respuesta de Redsys - Código: {response_code}")
            print(f"[CONFIRM_PREAUTH] Respuesta completa: {redsys_response_data}")
            
            if 0 <= response_code <= 99:
                # Confirmación exitosa
                print(f"[CONFIRM_PREAUTH] ✅ Confirmación EXITOSA (código {response_code})")
                print(f"[CONFIRM_PREAUTH] Creando registro de pago confirmado...")
                ReservationPayment.objects.create(
                    reservation=reservation,
                    amount=amount,
                    payment_method="redsys_confirm",
                    status="completed",
                    notes=f"Confirmación REST de pre-auth. Auth: {redsys_response_data.get('Ds_AuthorisationCode')}. Pedido original (auth_code): {preauth_auth_code}.",
                    transaction_id=redsys_response_data.get('Ds_AuthorisationCode'),
                    source="online_rest"
                )
                print(f"[CONFIRM_PREAUTH] Pago de confirmación registrado exitosamente")
                
                # Actualizar campos de fianza en la reserva
                print(f"[CONFIRM_PREAUTH] Actualizando campos de fianza en la reserva...")
                reservation.deposit_retained_amount = amount
                reservation.deposit_returned = True
                reservation.deposit_returned_date = timezone.now().date()
                reservation.deposit_retention_reason = request.data.get('reason', f"Cobro de fianza por importe de {amount}€")
                reservation.save(update_fields=['deposit_retained_amount', 'deposit_returned', 'deposit_returned_date', 'deposit_retention_reason'])
                print(f"[CONFIRM_PREAUTH] Fianza actualizada: retenido={amount}€, devuelto=True")
                
                print("="*80 + "\n")
                return Response({
                    "success": True, 
                    "message": "Preautorización confirmada con éxito.",
                    "response": redsys_response_data
                }, status=status.HTTP_200_OK)
            else:
                # Confirmación fallida
                print(f"[CONFIRM_PREAUTH] ❌ Confirmación FALLIDA (código {response_code})")
                print("="*80 + "\n")
                return Response({
                    "success": False,
                    "message": f"La confirmación de la preautorización ha fallado. Código: {response_code}",
                    "response": redsys_response_data
                }, status=status.HTTP_400_BAD_REQUEST)
            
        except Reservation.DoesNotExist:
            print(f"[CONFIRM_PREAUTH] ERROR: Reserva no encontrada")
            return Response({"error": "Reserva no encontrada."}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            print(f"[CONFIRM_PREAUTH] ❌ ERROR CRÍTICO: {str(e)}")
            import traceback
            print(traceback.format_exc())
            print("="*80 + "\n")
            return Response({"error": f"Error al confirmar la preautorización: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
            
    @action(detail=True, methods=['post'], permission_classes=[IsAuthenticated])
    def cancel_preauth(self, request, pk=None):
        """
        Cancela una preautorización existente, liberando los fondos bloqueados.
        Realiza una llamada directa a la API REST de Redsys.
        
        Si no se proporciona preauth_id, se busca automáticamente el último pago
        preautorizado de la reserva.
        """
        print("\n" + "="*80)
        print("[CANCEL_PREAUTH] Iniciando cancelación de preautorización")
        print("="*80)
        
        try:
            reservation = self.get_object()
            print(f"[CANCEL_PREAUTH] Reserva ID: {reservation.id}, Código: {reservation.code}")
            
            # preauth_id es el 'transaction_id' (Ds_AuthorisationCode) de la preautorización original
            preauth_auth_code = request.data.get('preauth_id')
            print(f"[CANCEL_PREAUTH] preauth_id proporcionado: {preauth_auth_code}")
            
            # Si no se proporciona, buscar automáticamente el último pago preautorizado
            if not preauth_auth_code:
                print(f"[CANCEL_PREAUTH] Buscando preautorización automáticamente...")
                preauth_payment = ReservationPayment.objects.filter(
                    reservation=reservation,
                    payment_method='redsys_preauth',
                    status='preauthorized'
                ).order_by('-created_at').first()
                
                if not preauth_payment or not preauth_payment.transaction_id:
                    print(f"[CANCEL_PREAUTH] ERROR: No se encontró preautorización válida")
                    return Response({
                        "error": "No se encontró una preautorización válida para esta reserva. Proporciona el preauth_id manualmente."
                    }, status=status.HTTP_400_BAD_REQUEST)
                
                preauth_auth_code = preauth_payment.transaction_id
                print(f"[CANCEL_PREAUTH] ✅ Código de autorización encontrado: {preauth_auth_code}")
                print(f"[CANCEL_PREAUTH] Pago ID: {preauth_payment.id}, Importe: {preauth_payment.amount}€")
            
            from apps.payments.redsys_utils import cancel_preauth_rest
            
            # Llamada síncrona a la API REST de Redsys
            print(f"[CANCEL_PREAUTH] Llamando a Redsys REST API...")
            print(f"[CANCEL_PREAUTH] order_id: {reservation.id}, auth_code: {preauth_auth_code}")
            redsys_response_data = cancel_preauth_rest(
                order_id=str(reservation.id),
                preauth_auth_code=preauth_auth_code
            )
            
            # Procesar la respuesta de Redsys
            response_code = int(redsys_response_data.get('Ds_Response') or redsys_response_data.get('DS_RESPONSE'))
            print(f"[CANCEL_PREAUTH] Respuesta de Redsys - Código: {response_code}")
            print(f"[CANCEL_PREAUTH] Respuesta completa: {redsys_response_data}")
            
            if 0 <= response_code <= 99:
                # Cancelación exitosa
                print(f"[CANCEL_PREAUTH] ✅ Cancelación EXITOSA (código {response_code})")
                print(f"[CANCEL_PREAUTH] Creando registro de cancelación...")
                ReservationPayment.objects.create(
                    reservation=reservation,
                    amount=0,
                    payment_method="redsys_cancel",
                    status="cancelled",
                    notes=f"Cancelación REST de pre-auth. Auth: {redsys_response_data.get('Ds_AuthorisationCode')}. Pedido original (auth_code): {preauth_auth_code}.",
                    transaction_id=redsys_response_data.get('Ds_AuthorisationCode'),
                    source="online_rest"
                )
                print(f"[CANCEL_PREAUTH] Registro de cancelación creado exitosamente")
                
                # Actualizar campos de fianza en la reserva
                print(f"[CANCEL_PREAUTH] Actualizando campos de fianza en la reserva...")
                reservation.deposit_returned = True
                reservation.deposit_returned_date = timezone.now().date()
                reservation.deposit_retained_amount = 0.00
                reservation.deposit_retention_reason = "Fianza devuelta completa - sin daños"
                reservation.save(update_fields=['deposit_returned', 'deposit_returned_date', 'deposit_retained_amount', 'deposit_retention_reason'])
                print(f"[CANCEL_PREAUTH] Fianza liberada completamente: retenido=0€, devuelto=True")
                
                print("="*80 + "\n")
                return Response({
                    "success": True, 
                    "message": "Preautorización cancelada con éxito.",
                    "response": redsys_response_data
                }, status=status.HTTP_200_OK)
            else:
                # Cancelación fallida
                print(f"[CANCEL_PREAUTH] ❌ Cancelación FALLIDA (código {response_code})")
                print("="*80 + "\n")
                return Response({
                    "success": False,
                    "message": f"La cancelación de la preautorización ha fallado. Código: {response_code}",
                    "response": redsys_response_data
                }, status=status.HTTP_400_BAD_REQUEST)

        except Reservation.DoesNotExist:
            print(f"[CANCEL_PREAUTH] ERROR: Reserva no encontrada")
            return Response({"error": "Reserva no encontrada."}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            print(f"[CANCEL_PREAUTH] ❌ ERROR CRÍTICO: {str(e)}")
            import traceback
            print(traceback.format_exc())
            print("="*80 + "\n")
            return Response({"error": f"Error al cancelar la preautorización: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    @action(detail=True, methods=['post'], url_path='apply-manual-discount')
    def apply_manual_discount(self, request, pk=None):
        """
        Aplica un descuento manual adicional al cupón (si existe).
        Solo admin/super_admin pueden aplicar descuentos manuales.
        
        POST /api/reservations/{id}/apply-manual-discount/
        Body: {
            "discount_amount_manual": 50.00
        }
        
        El descuento manual es INDEPENDIENTE del cupón.
        Total = original_total_price - discount_amount (cupón) - discount_amount_manual
        """
        reservation = self.get_object()
        
        # Solo admin puede aplicar descuentos manuales
        if request.user.role not in ['admin', 'super_admin']:
            return Response(
                {"error": "No tienes permisos para aplicar descuentos manuales"},
                status=status.HTTP_403_FORBIDDEN
            )
        
        discount_manual = request.data.get('discount_amount_manual')
        
        if discount_manual is None:
            return Response(
                {"error": "Se requiere el campo 'discount_amount_manual'"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        try:
            discount_manual = Decimal(str(discount_manual))
            if discount_manual < 0:
                return Response(
                    {"error": "El descuento manual no puede ser negativo"},
                    status=status.HTTP_400_BAD_REQUEST
                )
        except (ValueError, InvalidOperation):
            return Response(
                {"error": "El descuento manual debe ser un número válido"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Aplicar el descuento manual
        reservation.discount_amount_manual = discount_manual
        
        # Mantener total_price igual al precio base; los descuentos se reflejan solo en breakdown/UI
        reservation.total_price = reservation.original_total_price
        reservation.save(update_fields=['discount_amount_manual', 'total_price'])
        
        # Serializar y devolver
        serializer = self.get_serializer(reservation)
        return Response({
            "message": "Descuento manual aplicado correctamente",
            "reservation": serializer.data,
            "breakdown": {
                "original_price": str(reservation.original_total_price),
                "coupon_discount": str(reservation.discount_amount),
                "manual_discount": str(reservation.discount_amount_manual),
                "final_price": str(reservation.total_price)
            }
        })
    
    @action(detail=True, methods=['post'], url_path='remove-manual-discount')
    def remove_manual_discount(self, request, pk=None):
        """
        Elimina el descuento manual de una reserva.
        Solo admin/super_admin pueden eliminar descuentos manuales.
        
        POST /api/reservations/{id}/remove-manual-discount/
        """
        reservation = self.get_object()
        
        # Solo admin puede eliminar descuentos manuales
        if request.user.role not in ['admin', 'super_admin']:
            return Response(
                {"error": "No tienes permisos para eliminar descuentos manuales"},
                status=status.HTTP_403_FORBIDDEN
            )
        
        reservation.discount_amount_manual = Decimal('0.00')
        reservation.total_price = reservation.original_total_price
        reservation.save(update_fields=['discount_amount_manual', 'total_price'])
        
        serializer = self.get_serializer(reservation)
        return Response({
            "message": "Descuento manual eliminado correctamente",
            "reservation": serializer.data
        })
    
    @action(detail=True, methods=['post'], url_path='apply-coupon')
    def apply_coupon(self, request, pk=None):
        """
        Aplica un cupón de descuento a una reserva existente.
        Solo admin/super_admin pueden aplicar cupones a reservas existentes.
        
        POST /api/reservations/{id}/apply-coupon/
        Body: {
            "coupon_code": "VERANO2024"
        }
        """
        reservation = self.get_object()
        
        # Solo admin puede aplicar cupones
        if request.user.role not in ['admin', 'super_admin']:
            return Response(
                {"error": "No tienes permisos para aplicar cupones"},
                status=status.HTTP_403_FORBIDDEN
            )
        
        coupon_code = request.data.get('coupon_code')
        if not coupon_code:
            return Response(
                {"error": "Se requiere el campo 'coupon_code'"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Buscar el cupón
        try:
            coupon = DiscountCoupon.objects.get(code=coupon_code.upper())
        except DiscountCoupon.DoesNotExist:
            return Response(
                {"error": f"Cupón '{coupon_code}' no encontrado"},
                status=status.HTTP_404_NOT_FOUND
            )
        
        # Verificar si está activo
        if not coupon.is_active:
            return Response(
                {"error": "Este cupón no está activo"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Verificar validez temporal
        if not coupon.is_valid_for_date():
            return Response(
                {"error": "Este cupón ha expirado o aún no es válido"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Obtener la delegación y temporada del vehículo
        delegation = reservation.vehicle.delegation
        
        # Determinar la temporada
        vehicle_season = None
        season_map = {
            'reducida': 'reduced',
            'baja': 'low',
            'media': 'mid',
            'media-alta': 'mid_high',
            'alta': 'high'
        }
        vehicle_season = season_map.get(reservation.season_type)
        
        # Fecha de creación de la reserva
        booking_date = reservation.created_at.date() if reservation.created_at else timezone.now().date()
        
        # Verificar si aplica a esta reserva
        applicability = coupon.applies_to_reservation(
            reservation.start_date,
            reservation.end_date,
            delegation=delegation,
            vehicle_season=vehicle_season,
            booking_date=booking_date
        )
        
        if not applicability['applicable']:
            return Response(
                {"error": applicability.get('reason', 'El cupón no aplica a esta reserva')},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Calcular descuento
        total_days = (reservation.end_date - reservation.start_date).days + 1
        applicable_days = applicability.get('days_applicable', total_days)
        
        # Usar el precio original para calcular el descuento
        base_price = reservation.original_total_price
        
        discount_amount = coupon.calculate_discount(
            base_price,
            applicable_days=applicable_days,
            total_days=total_days
        )
        
        # Aplicar el cupón
        reservation.discount_coupon = coupon
        reservation.discount_coupon_code = coupon.code
        reservation.discount_amount = discount_amount
        
        # Mantener total_price igual al precio base; los descuentos se aplican en la UI
        reservation.total_price = reservation.original_total_price
        reservation.save(update_fields=['discount_coupon', 'discount_coupon_code', 'discount_amount', 'total_price'])
        
        # Incrementar el contador de usos del cupón
        coupon.increment_uses()
        
        serializer = self.get_serializer(reservation)
        return Response({
            "message": f"Cupón '{coupon.code}' aplicado correctamente",
            "reservation": serializer.data,
            "breakdown": {
                "original_price": str(reservation.original_total_price),
                "coupon_discount": str(reservation.discount_amount),
                "manual_discount": str(reservation.discount_amount_manual),
                "final_price": str(reservation.total_price)
            }
        })
    
    @action(detail=True, methods=['post'], url_path='remove-coupon')
    def remove_coupon(self, request, pk=None):
        """
        Elimina el cupón de descuento de una reserva.
        Solo admin/super_admin pueden eliminar cupones ya aplicados.
        
        POST /api/reservations/{id}/remove-coupon/
        """
        reservation = self.get_object()
        
        # Solo admin puede eliminar cupones
        if request.user.role not in ['admin', 'super_admin']:
            return Response(
                {"error": "No tienes permisos para eliminar cupones"},
                status=status.HTTP_403_FORBIDDEN
            )
        
        if not reservation.discount_coupon:
            return Response(
                {"error": "Esta reserva no tiene un cupón aplicado"},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Guardar info del cupón antes de eliminarlo
        coupon_code = reservation.discount_coupon_code
        
        # Eliminar cupón
        reservation.discount_coupon = None
        reservation.discount_coupon_code = None
        reservation.discount_amount = Decimal('0.00')
        
        # Mantener total_price igual al precio base
        reservation.total_price = reservation.original_total_price
        reservation.save(update_fields=['discount_coupon', 'discount_coupon_code', 'discount_amount', 'total_price'])
        
        serializer = self.get_serializer(reservation)
        return Response({
            "message": f"Cupón '{coupon_code}' eliminado correctamente",
            "reservation": serializer.data
        })
    
    @action(detail=True, methods=['get'], url_path='discount-breakdown')
    def discount_breakdown(self, request, pk=None):
        """
        Obtiene un desglose detallado de los descuentos aplicados.
        
        GET /api/reservations/{id}/discount-breakdown/
        """
        reservation = self.get_object()
        
        breakdown = {
            "original_total_price": str(reservation.original_total_price),
            "coupon": {
                "applied": bool(reservation.discount_coupon),
                "code": reservation.discount_coupon_code,
                "discount_amount": str(reservation.discount_amount),
                "details": DiscountCouponSerializer(reservation.discount_coupon).data if reservation.discount_coupon else None
            },
            "manual_discount": {
                "applied": reservation.discount_amount_manual > 0,
                "discount_amount": str(reservation.discount_amount_manual)
            },
            "total_discounts": str(reservation.discount_amount + reservation.discount_amount_manual),
            "final_price": str(reservation.total_price),
            "savings": str(reservation.original_total_price - reservation.total_price)
        }
        
        return Response(breakdown)


class AvailableVehiclesView(APIView):
    """
    Vista para encontrar vehículos disponibles y devolver un calendario de disponibilidad
    para un rango de +/- 7 días desde la fecha de inicio.
    """
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        start_date_str = request.query_params.get('start_date')
        end_date_str = request.query_params.get('end_date')
        pickup_delegation_id = request.query_params.get('pickup_delegation_id')
        total_capacity_str = request.query_params.get('total_capacity')
        num_passengers_str = request.query_params.get('num_passengers')

        if not start_date_str:
            return Response({"error": "Se requiere start_date."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        except ValueError:
            return Response({"error": "Formato de fecha inválido. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

        # 2. Obtener todos los vehículos activos y visibles
        available_vehicles = Vehicle.objects.filter(
            is_available=True, visible_on_web=True, for_rental=True
        )

        # Filtrar por delegación de recogida si se proporciona
        if pickup_delegation_id:
            try:
                delegation_id_int = int(pickup_delegation_id)
                available_vehicles = available_vehicles.filter(delegation_id=delegation_id_int)
            except (ValueError, TypeError):
                # Ignorar si el ID no es un número válido
                pass

        # Filtrar por capacidad total si se proporciona
        if total_capacity_str:
            try:
                capacity = int(total_capacity_str)
                available_vehicles = available_vehicles.annotate(
                    total_capacity=F('capacity_travel') + F('capacity_children')
                ).filter(total_capacity__gte=capacity)
            except (ValueError, TypeError):
                pass

        # 3. Definir el rango del calendario (+/- 7 días)
        calendar_start_date = start_date - timedelta(days=7)
        calendar_end_date = start_date + timedelta(days=7)
        date_range = [calendar_start_date + timedelta(days=x) for x in range(15)]

        # 4. Obtener todas las reservas y bloqueos en el rango de una vez
        reservations_in_range = Reservation.objects.filter(
            vehicle__in=available_vehicles,
            start_date__lt=calendar_end_date + timedelta(days=1),
            end_date__gt=calendar_start_date,
            status__in=[Reservation.RESERVA, Reservation.ALQUILER, Reservation.PRERESERVA]
        ).values('vehicle_id', 'start_date', 'end_date')

        blocked_dates_in_range = VehicleBlockedDate.objects.filter(
            vehicle__in=available_vehicles,
            start_date__lt=calendar_end_date + timedelta(days=1),
            end_date__gt=calendar_start_date
        ).values('vehicle_id', 'start_date', 'end_date')

        # 5. Estructurar los datos de no disponibilidad para una búsqueda rápida
        unavailable_dates_by_vehicle = defaultdict(set)
        for r in reservations_in_range:
            current_date = r['start_date']
            while current_date < r['end_date']:
                unavailable_dates_by_vehicle[r['vehicle_id']].add(current_date)
                current_date += timedelta(days=1)
        
        for b in blocked_dates_in_range:
            current_date = b['start_date']
            while current_date < b['end_date']:
                unavailable_dates_by_vehicle[b['vehicle_id']].add(current_date)
                current_date += timedelta(days=1)

        # 6. Construir la respuesta final
        response_vehicles = []
        for vehicle in available_vehicles:
            # Serializar datos básicos del vehículo
            vehicle_data = {
                'id': vehicle.id,
                'vehicle_model': vehicle.vehicle_model,
                'capacity_sleep': vehicle.capacity_sleep,
                'capacity_children': vehicle.capacity_children,
                'delegation_name': vehicle.delegation.name if vehicle.delegation else None,
                'pricing_info': {
                    'total_price': vehicle.low_season_price # Usar un precio base por ahora
                },
                'images': VehicleImageSerializer(vehicle.images.all(), many=True).data
            }
            
            # Construir el calendario de disponibilidad
            availability_calendar = {}
            vehicle_unavailable_dates = unavailable_dates_by_vehicle.get(vehicle.id, set())
            for day in date_range:
                availability_calendar[day.strftime('%Y-%m-%d')] = day not in vehicle_unavailable_dates
            
            vehicle_data['availability_calendar'] = availability_calendar
            response_vehicles.append(vehicle_data)

        return Response({'vehicles': response_vehicles}, status=status.HTTP_200_OK)


class AvailableVehiclesV2View(APIView):
    """
    Vista V2 para encontrar vehículos disponibles con formato de respuesta mejorado.
    Devuelve fechas no disponibles como array y información detallada de temporadas.
    URL: /api/v2/available-vehicles/
    
    Mejoras sobre V1:
    - unavailable_dates: Array limpio de fechas no disponibles
    - season_pricing: Información completa de todas las temporadas
    - Sin availability_calendar: Formato más limpio sin calendario
    """
    permission_classes = [AllowAny]

    def get_season_pricing_info(self, vehicle):
        """
        Obtiene información detallada de precios por todas las temporadas
        """
        season_pricing = [
            {
                'season_type': SeasonPeriod.SEASON_REDUCIDA,
                'season_name': 'Temporada Reducida',
                'price': float(vehicle.reduced_season_price),
                'min_days': vehicle.reduced_season_min_days
            },
            {
                'season_type': SeasonPeriod.SEASON_BAJA,
                'season_name': 'Temporada Baja',
                'price': float(vehicle.low_season_price),
                'min_days': vehicle.low_season_min_days
            },
            {
                'season_type': SeasonPeriod.SEASON_MEDIA,
                'season_name': 'Temporada Media',
                'price': float(vehicle.mid_season_price),
                'min_days': vehicle.mid_season_min_days
            },
            {
                'season_type': SeasonPeriod.SEASON_MEDIA_ALTA,
                'season_name': 'Temporada Media-Alta',
                'price': float(vehicle.mid_high_season_price),
                'min_days': vehicle.mid_high_season_min_days
            },
            {
                'season_type': SeasonPeriod.SEASON_ALTA,
                'season_name': 'Temporada Alta',
                'price': float(vehicle.high_season_price),
                'min_days': vehicle.high_season_min_days
            }
        ]
        return season_pricing

    def get(self, request, *args, **kwargs):
        start_date_str = request.query_params.get('start_date')
        end_date_str = request.query_params.get('end_date')
        pickup_delegation_id = request.query_params.get('pickup_delegation_id')
        dropoff_delegation_id = request.query_params.get('dropoff_delegation_id')
        total_capacity_str = request.query_params.get('total_capacity')

        if not start_date_str:
            return Response({"error": "Se requiere start_date."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        except ValueError:
            return Response({"error": "Formato de fecha inválido. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)

        # Si end_date no se proporciona, usar start_date
        if end_date_str:
            try:
                end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
            except ValueError:
                return Response({"error": "Formato de end_date inválido. Use YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        else:
            end_date = start_date

        # Obtener todos los vehículos activos y visibles
        available_vehicles = Vehicle.objects.filter(
            is_available=True, visible_on_web=True, for_rental=True
        )

        # Filtrar por delegación de recogida si se proporciona
        if pickup_delegation_id:
            try:
                delegation_id_int = int(pickup_delegation_id)
                available_vehicles = available_vehicles.filter(delegation_id=delegation_id_int)
            except (ValueError, TypeError):
                pass

        # Filtrar por capacidad total si se proporciona
        if total_capacity_str:
            try:
                capacity = int(total_capacity_str)
                available_vehicles = available_vehicles.annotate(
                    total_capacity=F('capacity_travel') + F('capacity_children')
                ).filter(total_capacity__gte=capacity)
            except (ValueError, TypeError):
                pass

        # Definir un rango más amplio para obtener fechas no disponibles
        calendar_start_date = start_date - timedelta(days=30)
        calendar_end_date = end_date + timedelta(days=30)

        # Obtener todas las reservas y bloqueos en el rango ampliado
        reservations_in_range = Reservation.objects.filter(
            vehicle__in=available_vehicles,
            start_date__lt=calendar_end_date + timedelta(days=1),
            end_date__gt=calendar_start_date,
            status__in=[Reservation.RESERVA, Reservation.ALQUILER, Reservation.PRERESERVA]
        ).values('vehicle_id', 'start_date', 'end_date')

        blocked_dates_in_range = VehicleBlockedDate.objects.filter(
            vehicle__in=available_vehicles,
            start_date__lt=calendar_end_date + timedelta(days=1),
            end_date__gt=calendar_start_date
        ).values('vehicle_id', 'start_date', 'end_date')

        # Estructurar los datos de no disponibilidad para una búsqueda rápida
        unavailable_dates_by_vehicle = defaultdict(set)
        for r in reservations_in_range:
            current_date = r['start_date']
            while current_date < r['end_date']:
                unavailable_dates_by_vehicle[r['vehicle_id']].add(current_date)
                current_date += timedelta(days=1)
        
        for b in blocked_dates_in_range:
            current_date = b['start_date']
            while current_date < b['end_date']:
                unavailable_dates_by_vehicle[b['vehicle_id']].add(current_date)
                current_date += timedelta(days=1)

        # Construir la respuesta final con el nuevo formato V2
        response_vehicles = []
        for vehicle in available_vehicles:
            # Obtener fechas no disponibles como lista ordenada
            vehicle_unavailable_dates = unavailable_dates_by_vehicle.get(vehicle.id, set())
            unavailable_dates_list = sorted(list(vehicle_unavailable_dates))
            
            # Serializar datos básicos del vehículo
            vehicle_data = {
                'id': vehicle.id,
                'vehicle_model': vehicle.vehicle_model,
                'capacity_sleep': vehicle.capacity_sleep,
                'capacity_children': vehicle.capacity_children,
                'delegation_name': vehicle.delegation.name if vehicle.delegation else None,
                'pricing_info': {
                    'total_price': float(vehicle.low_season_price)  # Precio base por defecto
                },
                'images': VehicleImageSerializer(vehicle.images.all(), many=True).data,
                
                # NUEVOS CAMPOS PARA V2:
                'unavailable_dates': unavailable_dates_list,
                'season_pricing': self.get_season_pricing_info(vehicle)
            }
            
            response_vehicles.append(vehicle_data)

        return Response(response_vehicles, status=status.HTTP_200_OK)


class VehicleAvailabilityView(APIView):
    """
    Vista para obtener la disponibilidad detallada de un vehículo específico por mes.
    """
    permission_classes = [AllowAny]

    def get_season_for_date(self, date, delegation=None):
        """
        Determina la temporada para una fecha específica.
        """
        # Busca un período de temporada que contenga la fecha, priorizando la delegación
        period = SeasonPeriod.objects.filter(
            Q(delegation=delegation) | Q(delegation__isnull=True),
            start_date__lte=date,
            end_date__gte=date
        ).order_by('-delegation_id').first() # La delegación específica tiene prioridad
        
        return period.season_type if period else SeasonPeriod.SEASON_REDUCIDA

    def get_price_for_season(self, vehicle, season_type):
        """
        Obtiene el precio del vehículo para una temporada dada.
        """
        price_mapping = {
            SeasonPeriod.SEASON_ALTA: vehicle.high_season_price,
            SeasonPeriod.SEASON_MEDIA_ALTA: vehicle.mid_high_season_price,
            SeasonPeriod.SEASON_MEDIA: vehicle.mid_season_price,
            SeasonPeriod.SEASON_BAJA: vehicle.low_season_price,
            SeasonPeriod.SEASON_REDUCIDA: vehicle.reduced_season_price,
        }
        return price_mapping.get(season_type, vehicle.reduced_season_price)

    def get(self, request, id, *args, **kwargs):
        month_str = request.query_params.get('month')
        year_str = request.query_params.get('year')

        if not month_str or not year_str:
            return Response(
                {"error": "Se requieren los parámetros 'month' y 'year'."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            month = int(month_str)
            year = int(year_str)
            if not (1 <= month <= 12):
                raise ValueError("Mes inválido.")
        except (ValueError, TypeError):
            return Response(
                {"error": "Parámetros 'month' y 'year' inválidos."},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            vehicle = Vehicle.objects.get(pk=id)
        except Vehicle.DoesNotExist:
            return Response(
                {"error": "Vehículo no encontrado."},
                status=status.HTTP_404_NOT_FOUND
            )

        # Determinar el rango de fechas para el mes
        _, num_days_in_month = calendar.monthrange(year, month)
        start_of_month = datetime(year, month, 1).date()
        end_of_month = datetime(year, month, num_days_in_month).date()

        # Obtener todas las reservas y bloqueos para el mes de una vez
        reservations = Reservation.objects.filter(
            vehicle=vehicle,
            start_date__lt=end_of_month + timedelta(days=1),
            end_date__gt=start_of_month,
            status__in=[Reservation.RESERVA, Reservation.ALQUILER, Reservation.PRERESERVA]
        )

        blocked_dates = VehicleBlockedDate.objects.filter(
            vehicle=vehicle,
            start_date__lt=end_of_month + timedelta(days=1),
            end_date__gt=start_of_month
        )

        # Crear un set con todas las fechas no disponibles
        unavailable_days = set()
        for r in reservations:
            current_date = r.start_date
            while current_date < r.end_date:
                if start_of_month <= current_date <= end_of_month:
                    unavailable_days.add(current_date)
                current_date += timedelta(days=1)

        for b in blocked_dates:
            current_date = b.start_date
            while current_date < b.end_date:
                if start_of_month <= current_date <= end_of_month:
                    unavailable_days.add(current_date)
                current_date += timedelta(days=1)

        # Construir la respuesta
        availability_data = {}
        for day_num in range(1, num_days_in_month + 1):
            current_date = datetime(year, month, day_num).date()
            date_str = current_date.strftime('%Y-%m-%d')
            
            if current_date in unavailable_days:
                availability_data[date_str] = {"available": False, "reason": "booked"} # Simplificado
            else:
                season = self.get_season_for_date(current_date, vehicle.delegation)
                price = self.get_price_for_season(vehicle, season)
                availability_data[date_str] = {"available": True, "price": price}

        return Response({
            'vehicle_id': vehicle.id,
            'availability': availability_data
        }, status=status.HTTP_200_OK)
    
    def get_season_for_period(self, start_date, end_date, delegation=None):
        """
        Determina la temporada aplicable para un período de fechas.
        Usa la misma lógica avanzada que el ReservationSerializer para manejar
        períodos superpuestos correctamente.
        
        Primero busca temporadas específicas de la delegación,
        luego busca temporadas globales, y si no encuentra ninguna,
        devuelve "reduced" como temporada por defecto.
        """
        from .models import SeasonPeriod
        from datetime import timedelta
        
        # Mapeo corregido de tipos de temporada
        season_mapping = {
            SeasonPeriod.SEASON_REDUCIDA: "reduced",
            SeasonPeriod.SEASON_BAJA: "low",
            SeasonPeriod.SEASON_MEDIA: "mid", 
            SeasonPeriod.SEASON_MEDIA_ALTA: "mid_high",
            SeasonPeriod.SEASON_ALTA: "high"
        }
        
        # Obtener todos los períodos relevantes
        all_periods = SeasonPeriod.objects.filter(
            start_date__lte=end_date,
            end_date__gte=start_date,
            block_days=False
        ).order_by('start_date')
        
        # Separar períodos específicos y globales
        delegation_periods = []
        global_periods = []
        
        for period in all_periods:
            if period.delegation_id == (delegation.id if delegation else None):
                delegation_periods.append(period)
            elif period.delegation_id is None:
                global_periods.append(period)
        
        # Calcular el período efectivo día por día (lógica avanzada)
        season_days = {}  # {season_type: días_count}
        current_date = start_date
        
        while current_date <= end_date:
            # Buscar período específico de delegación para esta fecha
            effective_period = None
            
            for period in delegation_periods:
                if period.start_date <= current_date <= period.end_date:
                    effective_period = period
                    break
            
            # Si no hay específico, buscar global
            if not effective_period:
                for period in global_periods:
                    if period.start_date <= current_date <= period.end_date:
                        effective_period = period
                        break
            
            # Determinar temporada para este día
            if effective_period:
                season_type = effective_period.season_type
            else:
                season_type = SeasonPeriod.SEASON_REDUCIDA  # Por defecto
            
            # Contar días por temporada
            if season_type not in season_days:
                season_days[season_type] = 0
            season_days[season_type] += 1
            
            current_date += timedelta(days=1)
        
        # Determinar la temporada predominante
        if not season_days:
            return "reduced"
        else:
            # La temporada con más días
            predominant_season = max(season_days.keys(), key=lambda k: season_days[k])
            return season_mapping.get(predominant_season, "reduced")
    
    def calculate_price_for_vehicle(self, vehicle, season_type, total_days):
        """
        Calcula el precio diario y total para un vehículo según la temporada.
        
        Args:
            vehicle: Objeto Vehicle
            season_type: Tipo de temporada ("reduced", "low", "mid", "high")
            total_days: Número total de días
            
        Returns:
            Diccionario con precio diario, total, días mínimos y si cumple los días mínimos
        """
        # Mapeo de tipos de temporada a atributos del vehículo
        price_fields = {
            "reduced": ("reduced_season_price", "reduced_season_min_days"),
            "low": ("low_season_price", "low_season_min_days"),
            "mid": ("mid_season_price", "mid_season_min_days"),
            "mid_high": ("mid_high_season_price", "mid_high_season_min_days"),
            "high": ("high_season_price", "high_season_min_days")
        }
        
        # Obtener el campo de precio y días mínimos según la temporada
        price_field, min_days_field = price_fields.get(season_type, price_fields["reduced"])
        
        # Obtener el precio diario y días mínimos
        daily_price = float(getattr(vehicle, price_field))
        min_days = getattr(vehicle, min_days_field)
        
        # Verificar si cumple con los días mínimos
        min_days_met = total_days >= min_days
        
        # Calcular precio total
        total_price = daily_price * total_days
        
        return {
            "daily_price": daily_price,
            "total_price": total_price,
            "min_days": min_days,
            "min_days_met": min_days_met
        }


class CaravanAvailabilityView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        today = datetime.today().date()
        six_months_later = today + relativedelta(months=6)

        # Filtrar delegaciones si se provee el parámetro 'delegation'
        delegation_param = request.query_params.get("delegation")
        delegations_qs = Delegation.objects.prefetch_related(
            Prefetch("vehicles", queryset=Vehicle.objects.all())
        )
        if delegation_param:
            delegations = delegations_qs.filter(name__icontains=delegation_param)
        else:
            delegations = delegations_qs.all()

        vehicle_ids = [
            v.id for delegation in delegations for v in delegation.vehicles.all()
        ]
        reservations = (
            Reservation.objects.filter(
                vehicle_id__in=vehicle_ids,
                start_date__lt=six_months_later,
                end_date__gte=today,
            )
            .exclude(status="anulada")
            .select_related("vehicle")
        )

        reservations_by_vehicle = defaultdict(list)
        for res in reservations:
            reservations_by_vehicle[res.vehicle_id].append(res)

        from .models import SeasonPeriod

        response_data = []
        for delegation in delegations:
            # Obtener temporadas bloqueadas para esta delegación
            blocked_seasons = SeasonPeriod.objects.filter(
                delegation=delegation,
                block_days=True,
                start_date__lte=six_months_later,
                end_date__gte=today
            )
            blocked_dates_for_delegation = set()
            for season in blocked_seasons:
                season_start = max(season.start_date, today)
                season_end = min(season.end_date, six_months_later - timedelta(days=1))
                if season_start <= season_end:
                    for j in range((season_end - season_start).days + 1):
                        blocked_dates_for_delegation.add((season_start + timedelta(days=j)).isoformat())

            vehicles_data = []
            for vehicle in delegation.vehicles.all():
                vehicle_reservations = reservations_by_vehicle.get(vehicle.id, [])
                booked_dates = set()
                for res in vehicle_reservations:
                    start = max(res.start_date, today)
                    end = min(res.end_date, six_months_later - timedelta(days=1))
                    if start <= end:
                        days = (end - start).days + 1
                        booked_dates.update(
                            {
                                (start + timedelta(days=i)).isoformat()
                                for i in range(days)
                            }
                        )

                # Combinar fechas reservadas con fechas bloqueadas para esta delegación
                booked_dates = booked_dates | blocked_dates_for_delegation

                image = vehicle.images.first()
                image_url = image.image_url if image else None

                pricing = {
                    "reduced_season": {
                        "min_days": vehicle.reduced_season_min_days,
                        "price": float(vehicle.reduced_season_price),
                    },
                    "low_season": {
                        "min_days": vehicle.low_season_min_days,
                        "price": float(vehicle.low_season_price),
                    },
                    "mid_season": {
                        "min_days": vehicle.mid_season_min_days,
                        "price": float(vehicle.mid_season_price),
                    },
                    "high_season": {
                        "min_days": vehicle.high_season_min_days,
                        "price": float(vehicle.high_season_price),
                    },
                }

                date_list = [
                    today + timedelta(days=i) for i in range((six_months_later - today).days)
                ]
                date_strings = [d.isoformat() for d in date_list]

                days_availability = [
                    {"date": date_str, "available": (date_str not in booked_dates)}
                    for date_str in date_strings
                ]

                vehicles_data.append(
                    {
                        "vehicle_model": vehicle.vehicle_model,
                        "vehicleID": vehicle.id,
                        "license_plate": vehicle.license_plate,
                        "pricing": pricing,
                        "days_availability": days_availability,
                        "image_url": image_url,
                        "reduced_season_min_days": vehicle.reduced_season_min_days,
                        "reduced_season_price": float(vehicle.reduced_season_price),
                        "low_season_min_days": vehicle.low_season_min_days,
                        "low_season_price": float(vehicle.low_season_price),
                        "mid_season_min_days": vehicle.mid_season_min_days,
                        "mid_season_price": float(vehicle.mid_season_price),
                        "high_season_min_days": vehicle.high_season_min_days,
                        "high_season_price": float(vehicle.high_season_price),
                    }
                )
            response_data.append(
                {"delegation": delegation.name, "vehicles": vehicles_data}
            )

        return Response(response_data, status=200)


class FianzaDetailView(generics.RetrieveUpdateAPIView):
    """Endpoint para obtener y actualizar el valor de Fianza a nivel de sistema."""

    serializer_class = FianzaSerializer
    permission_classes = [AllowAny]

    def get_object(self):
        fianza = Fianza.objects.first()
        if not fianza:
            fianza = Fianza.objects.create(amount=0.00)
        return fianza


from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from .models import SeasonPeriod
from .serializers import SeasonPeriodSerializer


class SeasonPeriodViewSet(viewsets.ModelViewSet):
    queryset = SeasonPeriod.objects.all()
    serializer_class = SeasonPeriodSerializer
    permission_classes = [AllowAny]  # Allow any user to access this view

    def get_queryset(self):
        """
        Filtrar periodos de temporada:
        /api/seasons/?year=2025
        /api/seasons/?delegation_id=X  # Para obtener solo periodos específicos de una delegación
        /api/seasons/?global=true      # Para obtener solo periodos globales
        """
        qs = super().get_queryset()
        
        # Filtrar por año
        year = self.request.query_params.get("year")
        if year:
            qs = qs.filter(start_date__year=year) | qs.filter(end_date__year=year)
        
        # Filtrar por delegación, slug de vehículo o global
        delegation_id = self.request.query_params.get("delegation_id")
        global_filter = self.request.query_params.get("global")
        slug_wordpress = self.request.query_params.get("slug_wordpress")

        if slug_wordpress:
            try:
                vehicle = Vehicle.objects.get(slug_wordpress=slug_wordpress)
                if vehicle.delegation:
                    # Mostrar períodos de la delegación del vehículo y los globales
                    qs = qs.filter(Q(delegation=vehicle.delegation) | Q(delegation__isnull=True))
                else:
                    # Si el vehículo no tiene delegación, mostrar solo los globales
                    qs = qs.filter(delegation__isnull=True)
            except Vehicle.DoesNotExist:
                # Si el slug no es válido, no devolver ningún período
                return qs.none()
        elif global_filter and global_filter.lower() in ('true', '1', 't', 'y', 'yes'):
            # Filtrar solo por períodos globales
            qs = qs.filter(delegation__isnull=True)
        elif delegation_id:
            try:
                delegation_id = int(delegation_id)
                # Mostrar períodos de la delegación específica y los globales
                qs = qs.filter(Q(delegation_id=delegation_id) | Q(delegation__isnull=True))
            except (ValueError, TypeError):
                pass
                
        return qs

    def resolve_season_overlaps(self, new_season_data):
        """
        Resuelve automáticamente los solapamientos cuando se crea una nueva temporada.
        
        Args:
            new_season_data: Diccionario con los datos de la nueva temporada
                {
                    'start_date': date,
                    'end_date': date,
                    'season_type': str,
                    'delegation': Delegation or None,
                    'block_days': bool
                }
        
        Returns:
            List de objetos SeasonPeriod que fueron modificados (para logging)
        """
        from datetime import timedelta
        from .models import SeasonPeriod
        
        start_date = new_season_data['start_date']
        end_date = new_season_data['end_date']
        season_type = new_season_data['season_type']
        delegation = new_season_data.get('delegation')
        
        modified_periods = []
        
        # Buscar períodos existentes que se solapen (CUALQUIER tipo de temporada)
        # Solo importa que sean del mismo ámbito (global o delegación específica)
        overlapping_periods = SeasonPeriod.objects.filter(
            delegation=delegation,
            start_date__lte=end_date,
            end_date__gte=start_date
        )
        
        for period in overlapping_periods:
            # Caso 1: El período existente está completamente dentro del nuevo
            if period.start_date >= start_date and period.end_date <= end_date:
                print(f"DEBUG: Eliminando período completamente solapado: {period}")
                period_info = f"Eliminado: {period.get_season_type_display()} del {period.start_date} al {period.end_date}"
                period.delete()
                modified_periods.append(period_info)
                continue
            
            # Caso 2: El nuevo período está completamente dentro del existente
            elif period.start_date < start_date and period.end_date > end_date:
                print(f"DEBUG: Dividiendo período existente: {period}")
                # Crear el segundo fragmento (después del nuevo período)
                second_fragment = SeasonPeriod.objects.create(
                    delegation=period.delegation,
                    start_date=end_date + timedelta(days=1),
                    end_date=period.end_date,
                    season_type=period.season_type,
                    color=period.color,
                    block_days=period.block_days
                )
                
                # Modificar el período original (antes del nuevo período)
                original_end_date = period.end_date
                period.end_date = start_date - timedelta(days=1)
                period.save()
                
                period_info = f"Dividido: {period.get_season_type_display()} (era del {period.start_date} al {original_end_date}, ahora dividido en {period.start_date}-{period.end_date} y {second_fragment.start_date}-{second_fragment.end_date})"
                modified_periods.append(period_info)
                continue
            
            # Caso 3: Solapamiento parcial por el inicio
            elif period.start_date < start_date and period.end_date >= start_date:
                print(f"DEBUG: Recortando final del período existente: {period}")
                original_end_date = period.end_date
                period.end_date = start_date - timedelta(days=1)
                period.save()
                period_info = f"Recortado final: {period.get_season_type_display()} (era del {period.start_date} al {original_end_date}, ahora del {period.start_date} al {period.end_date})"
                modified_periods.append(period_info)
                continue
            
            # Caso 4: Solapamiento parcial por el final  
            elif period.start_date <= end_date and period.end_date > end_date:
                print(f"DEBUG: Recortando inicio del período existente: {period}")
                original_start_date = period.start_date
                period.start_date = end_date + timedelta(days=1)
                period.save()
                period_info = f"Recortado inicio: {period.get_season_type_display()} (era del {original_start_date} al {period.end_date}, ahora del {period.start_date} al {period.end_date})"
                modified_periods.append(period_info)
                continue
        
        return modified_periods

    def create(self, request, *args, **kwargs):
        """
        Sobrescribe el método create para resolver automáticamente los solapamientos
        de temporadas del mismo tipo antes de crear la nueva temporada.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        # Extraer datos validados para la resolución de solapamientos
        validated_data = serializer.validated_data
        new_season_data = {
            'start_date': validated_data['start_date'],
            'end_date': validated_data['end_date'],
            'season_type': validated_data['season_type'],
            'delegation': validated_data.get('delegation'),
            'block_days': validated_data.get('block_days', False)
        }
        
        # Resolver solapamientos automáticamente
        try:
            modified_periods = self.resolve_season_overlaps(new_season_data)
            
            # Log de cambios realizados
            if modified_periods:
                print(f"DEBUG: Se resolvieron {len(modified_periods)} conflictos al crear la temporada:")
                for change in modified_periods:
                    print(f"  - {change}")
            else:
                print("DEBUG: No se encontraron conflictos al crear la temporada.")
                
        except Exception as e:
            print(f"ERROR: Error al resolver solapamientos: {e}")
            return Response(
                {"error": f"Error al resolver solapamientos de temporadas: {str(e)}"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
        
        # Crear la nueva temporada
        self.perform_create(serializer)
        headers = self.get_success_headers(serializer.data)
        
        # Preparar respuesta con información de los cambios realizados
        response_data = serializer.data.copy()
        response_data['conflicts_resolved'] = len(modified_periods)
        response_data['modifications'] = modified_periods
        
        return Response(
            response_data, 
            status=status.HTTP_201_CREATED, 
            headers=headers
        )

    def update(self, request, *args, **kwargs):
        """
        Sobrescribe el método update para resolver automáticamente los solapamientos
        cuando se modifica una temporada existente.
        """
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        
        # Verificar si se están modificando fechas o tipo de temporada
        validated_data = serializer.validated_data
        dates_or_type_changed = (
            'start_date' in validated_data or 
            'end_date' in validated_data or 
            'season_type' in validated_data or
            'delegation' in validated_data
        )
        
        modified_periods = []
        
        if dates_or_type_changed:
            # Preparar datos para la resolución de solapamientos
            new_season_data = {
                'start_date': validated_data.get('start_date', instance.start_date),
                'end_date': validated_data.get('end_date', instance.end_date),
                'season_type': validated_data.get('season_type', instance.season_type),
                'delegation': validated_data.get('delegation', instance.delegation),
                'block_days': validated_data.get('block_days', instance.block_days)
            }
            
            # Excluir la instancia actual de la búsqueda de conflictos
            try:
                from .models import SeasonPeriod
                
                # Temporalmente eliminar la instancia actual para evitar auto-conflictos
                instance_data = {
                    'start_date': instance.start_date,
                    'end_date': instance.end_date,
                    'season_type': instance.season_type,
                    'delegation': instance.delegation,
                    'block_days': instance.block_days,
                    'color': instance.color
                }
                instance.delete()
                
                # Resolver solapamientos
                modified_periods = self.resolve_season_overlaps(new_season_data)
                
                # Recrear la instancia con los nuevos datos
                instance = SeasonPeriod.objects.create(**{**instance_data, **validated_data})
                
                # Log de cambios realizados
                if modified_periods:
                    print(f"DEBUG: Se resolvieron {len(modified_periods)} conflictos al actualizar la temporada:")
                    for change in modified_periods:
                        print(f"  - {change}")
                        
            except Exception as e:
                print(f"ERROR: Error al resolver solapamientos en actualización: {e}")
                return Response(
                    {"error": f"Error al resolver solapamientos de temporadas: {str(e)}"},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
        else:
            # Si no se modifican fechas ni tipo, hacer update normal
            self.perform_update(serializer)
            instance = serializer.instance
        
        # Preparar respuesta
        serializer = self.get_serializer(instance)
        response_data = serializer.data.copy()
        response_data['conflicts_resolved'] = len(modified_periods)
        response_data['modifications'] = modified_periods
        
        return Response(response_data)

    @action(detail=False, methods=['post'], permission_classes=[AllowAny])
    def clean_overlaps(self, request):
        """
        Endpoint para limpiar temporadas solapadas existentes.
        Útil para arreglar datos que quedaron mal de pruebas anteriores.
        
        Parámetros opcionales:
        - delegation_id: Limpiar solo una delegación específica
        - global_only: true/false - Limpiar solo temporadas globales
        """
        from .models import SeasonPeriod
        from datetime import timedelta
        
        delegation_id = request.data.get('delegation_id')
        global_only = request.data.get('global_only', False)
        
        # Filtrar temporadas según parámetros
        if global_only:
            seasons_qs = SeasonPeriod.objects.filter(delegation__isnull=True)
            scope = "temporadas globales"
        elif delegation_id:
            seasons_qs = SeasonPeriod.objects.filter(delegation_id=delegation_id)
            scope = f"temporadas de delegación {delegation_id}"
        else:
            seasons_qs = SeasonPeriod.objects.all()
            scope = "todas las temporadas"
        
        # Obtener todas las temporadas ordenadas por fecha de inicio
        all_seasons = list(seasons_qs.order_by('start_date'))
        cleaned_seasons = []
        conflicts_resolved = 0
        
        print(f"DEBUG: Limpiando solapamientos en {scope}")
        print(f"DEBUG: Se encontraron {len(all_seasons)} temporadas para procesar")
        
        for current_season in all_seasons:
            try:
                # Verificar si esta temporada aún existe (no fue eliminada en iteraciones anteriores)
                if not SeasonPeriod.objects.filter(id=current_season.id).exists():
                    continue
                    
                # Buscar temporadas que se solapen con la actual
                overlapping = SeasonPeriod.objects.filter(
                    delegation=current_season.delegation,
                    start_date__lte=current_season.end_date,
                    end_date__gte=current_season.start_date
                ).exclude(id=current_season.id)
                
                if overlapping.exists():
                    print(f"DEBUG: Procesando temporada {current_season.get_season_type_display()} del {current_season.start_date} al {current_season.end_date}")
                    
                    # Simular la creación de esta temporada para resolver solapamientos
                    season_data = {
                        'start_date': current_season.start_date,
                        'end_date': current_season.end_date,
                        'season_type': current_season.season_type,
                        'delegation': current_season.delegation,
                        'block_days': current_season.block_days
                    }
                    
                    # Temporalmente eliminar la temporada actual
                    current_season.delete()
                    
                    # Resolver solapamientos
                    modifications = self.resolve_season_overlaps(season_data)
                    conflicts_resolved += len(modifications)
                    
                    # Recrear la temporada actual
                    new_season = SeasonPeriod.objects.create(
                        delegation=season_data['delegation'],
                        start_date=season_data['start_date'],
                        end_date=season_data['end_date'],
                        season_type=season_data['season_type'],
                        color=current_season.color,
                        block_days=season_data['block_days']
                    )
                    
                    cleaned_seasons.append({
                        'id': new_season.id,
                        'type': new_season.get_season_type_display(),
                        'period': f"{new_season.start_date} al {new_season.end_date}",
                        'modifications': modifications
                    })
                    
            except Exception as e:
                print(f"ERROR: Error procesando temporada {current_season.id}: {e}")
                continue
        
        return Response({
            'message': f'Limpieza completada para {scope}',
            'conflicts_resolved': conflicts_resolved,
            'seasons_processed': len(cleaned_seasons),
            'cleaned_seasons': cleaned_seasons
        })


class CaravanReservationDaysView(APIView):
    """
    Endpoint que recibe un 'caravan_id' y devuelve solo los días en los que la caravana tiene reservas en los próximos 6 meses.
    """

    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        caravan_id = request.query_params.get("caravan_id")
        if not caravan_id:
            return Response(
                {"error": "Parámetro 'caravan_id' es requerido."}, status=400
            )

        try:
            # Se asume que 'Vehicle' representa la caravana
            vehicle = Vehicle.objects.get(id=caravan_id)
        except Vehicle.DoesNotExist:
            return Response({"error": "Caravana no encontrada."}, status=404)

        today = datetime.today().date()
        six_months_later = today + relativedelta(months=6)

        reservations = Reservation.objects.filter(
            vehicle=vehicle, start_date__lt=six_months_later, end_date__gte=today
        ).exclude(status="anulada")

        reserved_dates = set()
        for res in reservations:
            start = max(res.start_date, today)
            end = min(res.end_date, six_months_later - timedelta(days=1))
            if start <= end:
                for i in range((end - start).days + 1):
                    reserved_dates.add((start + timedelta(days=i)).isoformat())

        # Exclude dates that are blocked by a SeasonPeriod with block_days=True
        from .models import SeasonPeriod

        # Obtener la delegación del vehículo
        delegation = getattr(vehicle, 'delegation', None)
        
        # Si el vehículo tiene una delegación asociada, verificar temporadas bloqueadas
        if delegation:
            blocked_seasons = SeasonPeriod.objects.filter(
                delegation=delegation,
                block_days=True, 
                start_date__lte=six_months_later, 
                end_date__gte=today
            )
            blocked_dates = set()
            for season in blocked_seasons:
                season_start = max(season.start_date, today)
                season_end = min(season.end_date, six_months_later - timedelta(days=1))
                if season_start <= season_end:
                    for j in range((season_end - season_start).days + 1):
                        blocked_dates.add((season_start + timedelta(days=j)).isoformat())

            # Combine reservation days and blocked days so that reserved_dates represent all unavailable days
            reserved_dates = reserved_dates | blocked_dates

        reserved_dates = sorted(list(reserved_dates))
        return Response(
            {
                "caravan": vehicle.vehicle_model,
                "caravan_id": vehicle.id,
                "reserved_dates": reserved_dates,
            },
            status=200,
        )


class EmailDelegacionViewSet(viewsets.ModelViewSet):
    queryset = EmailDelegacion.objects.all()
    serializer_class = EmailDelegacionSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['reservation', 'status']

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        
        if user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            return qs
            
        if user.role == CustomUser.DELEGATION:
            return qs.filter(reservation__vehicle__delegation=user.delegation)
            
        return qs.filter(reservation__user=user)
    
    @action(detail=False, methods=['post'])
    def send(self, request):
        """
        Endpoint para enviar un correo a una delegación manualmente.
        Requiere: reservation_id, subject, body
        """
        reservation_id = request.data.get('reservation_id')
        subject = request.data.get('subject')
        body = request.data.get('body')
        
        if not reservation_id or not subject or not body:
            return Response(
                {"error": "Debe proporcionar reservation_id, subject y body"},
                status=400
            )
            
        try:
            reservation = Reservation.objects.get(id=reservation_id)
        except Reservation.DoesNotExist:
            return Response(
                {"error": "Reserva no encontrada"},
                status=404
            )
            
        # Comprobar permisos
        if not request.user.is_superuser and request.user.role not in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            if request.user.role == CustomUser.DELEGATION:
                if reservation.vehicle.delegation != request.user.delegation:
                    return Response(
                        {"error": "No tiene permisos para enviar correos a esta delegación"},
                        status=403
                    )
            elif reservation.user != request.user:
                return Response(
                    {"error": "No tiene permisos para enviar correos para esta reserva"},
                    status=403
                )
                
        # Si la reserva no tiene delegación asociada
        if not reservation.vehicle or not reservation.vehicle.delegation:
            return Response(
                {"error": "La reserva no tiene una delegación asociada"},
                status=400
            )
            
        delegation_email = reservation.vehicle.delegation.email
        if not delegation_email:
            return Response(
                {"error": "La delegación no tiene un correo electrónico configurado"},
                status=400
            )
            
        email_queue = EmailService.send_delegation_notification(
            reservation=reservation,
            delegation_email=delegation_email,
            subject=subject,
            html_content=body
        )

        # Guardar registro del correo
        email = EmailDelegacion.objects.create(
            reservation=reservation,
            subject=subject,
            body=body,
            sent_to=delegation_email,
            status='encolado',
            error_message=None
        )
        
        return Response({
            "success": True,
            "message": "Correo encolado correctamente",
            "email_id": email.id,
            "queue_id": email_queue.id
        })


class EmailUserViewSet(viewsets.ModelViewSet):
    queryset = EmailUser.objects.all()
    serializer_class = EmailUserSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['reservation', 'status']

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        
        if user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            return qs
            
        if user.role == CustomUser.DELEGATION:
            return qs.filter(reservation__vehicle__delegation=user.delegation)
            
        return qs.filter(reservation__user=user)
        
    @action(detail=False, methods=['post'])
    def send(self, request):
        """
        Endpoint para enviar un correo a un usuario manualmente.
        Requiere: reservation_id, subject, body
        """
        reservation_id = request.data.get('reservation_id')
        subject = request.data.get('subject')
        body = request.data.get('body')
        
        if not reservation_id or not subject or not body:
            return Response(
                {"error": "Debe proporcionar reservation_id, subject y body"},
                status=400
            )
            
        try:
            reservation = Reservation.objects.get(id=reservation_id)
        except Reservation.DoesNotExist:
            return Response(
                {"error": "Reserva no encontrada"},
                status=404
            )
            
        # Comprobar permisos
        if not request.user.is_superuser and request.user.role not in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            if request.user.role == CustomUser.DELEGATION:
                if reservation.vehicle.delegation != request.user.delegation:
                    return Response(
                        {"error": "No tiene permisos para enviar correos para esta reserva"},
                        status=403
                    )
            elif reservation.user != request.user:
                return Response(
                    {"error": "No tiene permisos para enviar correos para esta reserva"},
                    status=403
                )
                
        # Si la reserva no tiene usuario asociado
        if not reservation.user:
            return Response(
                {"error": "La reserva no tiene un usuario asociado"},
                status=400
            )
            
        user_email = reservation.user.email
        if not user_email:
            return Response(
                {"error": "El usuario no tiene un correo electrónico configurado"},
                status=400
            )
            
        email_queue = EmailService.send_custom_email(
            to_email=user_email,
            subject=subject,
            html_content=body,
            user_id=reservation.user.id,
            reservation_id=reservation.id,
            priority=5
        )

        # Guardar registro del correo
        email = EmailUser.objects.create(
            reservation=reservation,
            subject=subject,
            body=body,
            sent_to=user_email,
            status='encolado',
            error_message=None
        )
        
        return Response({
            "success": True,
            "message": "Correo encolado correctamente",
            "email_id": email.id,
            "queue_id": email_queue.id
        })


class VehicleReservationSummaryView(APIView):
    """
    Endpoint optimizado que devuelve un resumen de las reservas para vehículos específicos,
    mostrando las fechas reservadas para los próximos 18 meses.
    Si no se especifica vehicle_id o delegation_id, devuelve información de todos los vehículos.
    
    Parámetros disponibles:
    - vehicle_id: ID específico del vehículo
    - delegation_id: ID de la delegación para filtrar vehículos
    - visible_on_web: true/false - Filtrar por vehículos visibles en la web
    
    Optimizaciones implementadas:
    - Cache inteligente con invalidación automática
    - Consultas optimizadas con select_related y prefetch_related
    - Reducción de consultas N+1
    - Cache por parámetros específicos
    """
    
    permission_classes = [AllowAny]
    
    def _generate_cache_key(self, vehicle_id=None, delegation_id=None, visible_on_web=None, slug_wordpress=None):
        """Genera una clave de cache única basada en los parámetros de consulta"""
        params = {
            'vehicle_id': vehicle_id,
            'delegation_id': delegation_id,
            'visible_on_web': visible_on_web,
            'slug_wordpress': slug_wordpress,
            'endpoint': 'vehicle_reservation_summary'
        }
        # Crear hash de los parámetros para una clave única y consistente
        params_str = json.dumps(params, sort_keys=True)
        cache_key = f"vehicle_summary_{hashlib.md5(params_str.encode()).hexdigest()}"
        return cache_key
    
    def _get_optimized_vehicles_queryset(self, vehicle_id=None, delegation_id=None, visible_on_web=None, slug_wordpress=None):
        """Obtiene el queryset optimizado de vehículos con todas las relaciones necesarias"""
        vehicles_queryset = Vehicle.objects.filter(
            is_available=True
        ).select_related(
            'delegation'  # Evitar consultas adicionales para delegación
        ).prefetch_related(
            'images',  # Precargar imágenes
            Prefetch(
                'reservations',
                queryset=Reservation.objects.exclude(status="anulada").select_related('user').only('id', 'start_date', 'end_date', 'vehicle_id', 'user__id', 'user__email')
            )
        )
        
        # Aplicar filtros
        if visible_on_web is not None:
            try:
                visible_on_web_bool = visible_on_web.lower() == 'true'
                vehicles_queryset = vehicles_queryset.filter(visible_on_web=visible_on_web_bool)
            except (ValueError, AttributeError):
                raise ValidationError("El parámetro visible_on_web debe ser 'true' o 'false'.")
        
        if vehicle_id:
            try:
                vehicles_queryset = vehicles_queryset.filter(id=vehicle_id)
            except ValueError:
                raise ValidationError("ID de vehículo inválido.")
        
        if delegation_id:
            try:
                delegation_id_int = int(delegation_id)
                vehicles_queryset = vehicles_queryset.filter(delegation_id=delegation_id_int)
            except ValueError:
                raise ValidationError("ID de delegación inválido.")

        if slug_wordpress:
            vehicles_queryset = vehicles_queryset.filter(slug_wordpress=slug_wordpress)
        
        return vehicles_queryset
    
    def get(self, request, *args, **kwargs):
        # Parámetros: vehicle_id, delegation_id, visible_on_web (opcionales)
        vehicle_id = request.query_params.get('vehicle_id')
        delegation_id = request.query_params.get('delegation_id')
        visible_on_web = request.query_params.get('visible_on_web')
        slug_wordpress = request.query_params.get('slug_wordpress')
        
        # Generar clave de cache
        cache_key = self._generate_cache_key(vehicle_id, delegation_id, visible_on_web, slug_wordpress)
        
        # Intentar obtener datos del cache
        cached_data = cache.get(cache_key)
        if cached_data:
            return Response(cached_data, status=200)
        
        try:
            # Fechas para el período de 18 meses
            today = datetime.today().date()
            period_end_inclusive = today + relativedelta(months=18)

            # Obtener queryset optimizado
            vehicles_queryset = self._get_optimized_vehicles_queryset(
                vehicle_id, delegation_id, visible_on_web, slug_wordpress
            )
            
            # Verificar que existan vehículos
            if not vehicles_queryset.exists():
                error_msg = "Vehículo no encontrado." if vehicle_id else "No hay vehículos disponibles en esta delegación."
                return Response({"error": error_msg}, status=404)
        
            vehicle_ids_list = list(vehicles_queryset.values_list('id', flat=True))
            
            # Consultas optimizadas en lotes
            reservations = (
                Reservation.objects.filter(
                    vehicle_id__in=vehicle_ids_list,
                    start_date__lt=(period_end_inclusive + timedelta(days=1)), 
                    end_date__gte=today 
                )
                .exclude(status="anulada")
                .select_related('vehicle')
                .only('id', 'vehicle_id', 'start_date', 'end_date', 'status')
            )
            
            # Obtener VehicleBlockedDate optimizado
            vehicle_direct_blockings = VehicleBlockedDate.objects.filter(
                vehicle_id__in=vehicle_ids_list,
                start_date__lt=(period_end_inclusive + timedelta(days=1)),
                end_date__gte=today
            ).select_related('vehicle').only('id', 'vehicle_id', 'start_date', 'end_date')
            
            # Obtener SeasonPeriod en una sola consulta
            season_periods_blocking = SeasonPeriod.objects.filter(
                Q(delegation_id__in=[v.delegation_id for v in vehicles_queryset if v.delegation_id]) | Q(delegation_id__isnull=True),
                block_days=True,
                start_date__lt=(period_end_inclusive + timedelta(days=1)),
                end_date__gte=today
            ).select_related('delegation').only('id', 'delegation_id', 'start_date', 'end_date', 'block_days')

            result = []
            
            # Optimizar seasons_legend - calcular una sola vez
            seasons_legend = []
            from apps.delegation.models import SeasonPrice
            season_types = SeasonPrice.SEASON_CHOICES
            season_colors = SeasonPrice.SEASON_COLORS
            
            for season_code, season_name in season_types:
                seasons_legend.append({
                    'type': season_code,
                    'name': season_name,
                    'color': season_colors.get(season_code, '#FFFFFF')
                })
            
            # Crear diccionarios para acceso rápido O(1)
            reservations_by_vehicle = defaultdict(list)
            for res in reservations:
                reservations_by_vehicle[res.vehicle_id].append(res)
            
            blockings_by_vehicle = defaultdict(list)
            for block in vehicle_direct_blockings:
                blockings_by_vehicle[block.vehicle_id].append(block)
            
            # Agrupar season periods por delegación para acceso rápido
            season_periods_by_delegation = defaultdict(list)
            global_season_periods = []
            for period in season_periods_blocking:
                if period.delegation_id:
                    season_periods_by_delegation[period.delegation_id].append(period)
                else:
                    global_season_periods.append(period)
        
            for vehicle in vehicles_queryset:
                # 1. Fechas reservadas por Reservations - usar diccionario precalculado
                vehicle_reservations_list = reservations_by_vehicle.get(vehicle.id, [])
                reserved_dates_from_reservations_set = set()
                for res in vehicle_reservations_list:
                    loop_start_date = max(res.start_date, today)
                    loop_end_date = min(res.end_date, period_end_inclusive)
                    
                    if loop_start_date <= loop_end_date:
                        # Optimización: usar range para generar fechas más eficientemente
                        days_diff = (loop_end_date - loop_start_date).days + 1
                        for i in range(days_diff):
                            reserved_dates_from_reservations_set.add(loop_start_date + timedelta(days=i))
            
                # 2. Fechas bloqueadas por SeasonPeriod - usar datos precalculados
                blocked_dates_from_season_set = set()
                vehicle_delegation = vehicle.delegation
                if vehicle_delegation:
                    # Usar períodos específicos de delegación + globales
                    relevant_periods = (
                        season_periods_by_delegation.get(vehicle_delegation.id, []) + 
                        global_season_periods
                    )
                    
                    for season in relevant_periods:
                        loop_start_date = max(season.start_date, today)
                        loop_end_date = min(season.end_date, period_end_inclusive)
                        
                        if loop_start_date <= loop_end_date:
                            days_diff = (loop_end_date - loop_start_date).days + 1
                            for i in range(days_diff):
                                blocked_dates_from_season_set.add(loop_start_date + timedelta(days=i))

                # 3. Fechas bloqueadas directamente por VehicleBlockedDate - usar diccionario
                blocked_dates_from_model_set = set()
                vehicle_specific_blockings = blockings_by_vehicle.get(vehicle.id, [])
                for block in vehicle_specific_blockings:
                    loop_start_date = max(block.start_date, today)
                    loop_end_date = min(block.end_date, period_end_inclusive)
                    
                    if loop_start_date <= loop_end_date:
                        days_diff = (loop_end_date - loop_start_date).days + 1
                        for i in range(days_diff):
                            blocked_dates_from_model_set.add(loop_start_date + timedelta(days=i))
            
                # Combinar todas las fechas bloqueadas (sin incluir las reservas de clientes)
                all_blocked_dates_set = blocked_dates_from_season_set.union(blocked_dates_from_model_set)
                
                # Fechas no disponibles (reservas + bloqueos)
                all_unavailable_dates_set = reserved_dates_from_reservations_set.union(all_blocked_dates_set)
                
                # Formatear listas para la respuesta de manera optimizada
                client_reservation_dates_formatted = sorted([date.strftime('%Y-%m-%d') for date in reserved_dates_from_reservations_set])
                blocked_dates_formatted = sorted([date.strftime('%Y-%m-%d') for date in all_blocked_dates_set])
                unavailable_dates_formatted = sorted([date.strftime('%Y-%m-%d') for date in all_unavailable_dates_set])
                
                # Obtener la URL de la imagen principal
                main_image = vehicle.images.filter(is_principal=True).first()
                if not main_image:
                    main_image = vehicle.images.first()
                image_url = main_image.image_url if main_image else None

                # Serializar todas las imágenes del vehículo
                images_serializer = VehicleImageSerializer(vehicle.images.all(), many=True)
                images_data = images_serializer.data

                vehicle_data = {
                    'vehicle_id': vehicle.id,
                    'vehicle_model': vehicle.vehicle_model,
                    'license_plate': vehicle.license_plate,
                    'image_url': image_url,
                    'images': images_data,
                    'delegation': vehicle_delegation.name if vehicle_delegation else None,
                    'visible_on_web': vehicle.visible_on_web,
                    'passengers': vehicle.capacity_travel,
                    'capacity_travel': vehicle.capacity_travel,
                    'capacity_sleep': vehicle.capacity_sleep,
                    'capacity_children': vehicle.capacity_children,
                    'sleep_capacity': getattr(vehicle, 'sleep_capacity', vehicle.capacity_sleep),
                    'child_seats': getattr(vehicle, 'child_seats', vehicle.capacity_children),
                    'unavailable_dates': unavailable_dates_formatted, 
                    'reserved_dates': client_reservation_dates_formatted,
                    'blocked_dates': blocked_dates_formatted,
                    'pricing': {
                        "reduced_season": {
                            "min_days": vehicle.reduced_season_min_days,
                            "price": float(vehicle.reduced_season_price) if vehicle.reduced_season_price is not None else None,
                        },
                        "low_season": {
                            "min_days": vehicle.low_season_min_days,
                            "price": float(vehicle.low_season_price) if vehicle.low_season_price is not None else None,
                        },
                        "mid_season": {
                            "min_days": vehicle.mid_season_min_days,
                            "price": float(vehicle.mid_season_price) if vehicle.mid_season_price is not None else None,
                        },
                        "mid_high_season": {
                            "min_days": vehicle.mid_high_season_min_days,
                            "price": float(vehicle.mid_high_season_price) if vehicle.mid_high_season_price is not None else None,
                        },
                        "high_season": {
                            "min_days": vehicle.high_season_min_days,
                            "price": float(vehicle.high_season_price) if vehicle.high_season_price is not None else None,
                        }
                    }
                }
                
                result.append(vehicle_data)
        
            response_data = {
                'vehicles': result,
                'seasons_legend': seasons_legend
            }
            
            # Guardar en cache por 10 minutos
            cache.set(cache_key, response_data, 600)
            
            return Response(response_data, status=200)
            
        except ValidationError as e:
            logger.warning("Validation error in VehicleReservationSummaryView.get: %s", str(e))
            return Response({"error": str(e)}, status=400)
        except Exception as e:
            logger.exception("Unhandled error in VehicleReservationSummaryView.get")
            return Response({"error": "Error interno del servidor"}, status=500)


class ReservationPaymentViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gestionar los pagos de las reservas.
    """
    serializer_class = ReservationPaymentSerializer
    queryset = ReservationPayment.objects.all().order_by('-payment_date')
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['reservation', 'source']
    
    def get_queryset(self):
        """
        Filtra pagos según rol:
        - admin/super_admin => todos los pagos
        - delegation => solo pagos de su delegación
        - customer => solo pagos de sus reservas
        """
        qs = super().get_queryset()
        user = self.request.user
        
        if not user or not user.is_authenticated:
            return ReservationPayment.objects.none()
        
        if user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            return qs
        
        if user.role == CustomUser.DELEGATION:
            return qs.filter(reservation__vehicle__delegation=user.delegation)
        
        # Usuario normal, solo ve sus propios pagos
        return qs.filter(reservation__user=user)
    
    def perform_create(self, serializer):
        """
        Al crear un pago, verificamos permisos adicionales
        """
        reservation_id = self.request.data.get('reservation')
        if reservation_id:
            try:
                reservation = Reservation.objects.get(id=reservation_id)
                
                # Verificar permisos
                user = self.request.user
                if not user.is_superuser and user.role not in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
                    if user.role == CustomUser.DELEGATION:
                        if reservation.vehicle.delegation != user.delegation:
                            raise ValidationError("No tiene permisos para añadir pagos a esta reserva")
                    elif reservation.user != user:
                        raise ValidationError("No tiene permisos para añadir pagos a esta reserva")
                
                serializer.save()
            except Reservation.DoesNotExist:
                raise ValidationError("La reserva especificada no existe")
        else:
            raise ValidationError("Debe especificar una reserva")
    
    def perform_update(self, serializer):
        """
        Al actualizar un pago, verificamos permisos adicionales
        """
        instance = serializer.instance
        
        # Verificar permisos
        user = self.request.user
        if not user.is_superuser and user.role not in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            if user.role == CustomUser.DELEGATION:
                if instance.reservation.vehicle.delegation != user.delegation:
                    raise ValidationError("No tiene permisos para modificar este pago")
            elif instance.reservation.user != user:
                raise ValidationError("No tiene permisos para modificar este pago")
        
        serializer.save()
    
    def perform_destroy(self, instance):
        """
        Al eliminar un pago, verificamos permisos adicionales
        """
        user = self.request.user
        if not user.is_superuser and user.role not in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            if user.role == CustomUser.DELEGATION:
                if instance.reservation.vehicle.delegation != user.delegation:
                    raise ValidationError("No tiene permisos para eliminar este pago")
            elif instance.reservation.user != user:
                raise ValidationError("No tiene permisos para eliminar este pago")
        
        instance.delete()


class ReservationPdfViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gestionar los documentos PDF asociados a reservas.
    """
    serializer_class = ReservationPdfSerializer
    queryset = ReservationPdf.objects.all().order_by('-updated_at')
    parser_classes = [MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['type', 'delegation', 'global_file']
    
    def get_queryset(self):
        """
        Filtra documentos PDF según rol:
        - admin/super_admin => todos los documentos
        - delegation => solo documentos de su delegación y globales
        - customer => todos los documentos (porque son de consulta pública)
        """
        qs = super().get_queryset()
        user = self.request.user
        
        if not user or not user.is_authenticated:
            # Para usuarios no autenticados, solo mostrar documentos globales
            return qs.filter(global_file=True)
        
        if user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]:
            return qs
        
        if user.role == CustomUser.DELEGATION:
            # Mostrar documentos de su delegación y globales
            return qs.filter(Q(delegation=user.delegation) | Q(global_file=True))
        
        # Para clientes, mostrar todos los documentos (globales y de delegaciones)
        return qs
    
    def upload_pdf_to_spaces(self, pdf_file):
        """
        Sube un PDF a DigitalOcean Spaces y devuelve la URL.
        """
        session = boto3.session.Session()
        client = session.client(
            "s3",
            region_name=settings.DO_SPACES_REGION,
            endpoint_url=settings.DO_SPACES_ENDPOINT,
            aws_access_key_id=settings.DO_SPACES_KEY,
            aws_secret_access_key=settings.DO_SPACES_SECRET,
        )

        file_name = f"pdfs/{uuid.uuid4()}.pdf"

        client.upload_fileobj(
            pdf_file,
            settings.DO_SPACES_BUCKET,
            file_name,
            ExtraArgs={"ACL": "public-read", "ContentType": "application/pdf"},
        )

        return f"{settings.DO_SPACES_ENDPOINT}/{settings.DO_SPACES_BUCKET}/{file_name}"
    
    def create(self, request, *args, **kwargs):
        """
        Personalización del método create para manejar correctamente
        los datos de FormData y la subida de archivos.
        """
        # Debugging
        print("DEBUG - Datos recibidos en create:")
        for key, value in request.data.items():
            print(f"  {key}: {value}")
            
        # Archivo PDF
        pdf_file = request.FILES.get('file')
        if not pdf_file:
            return Response(
                {"file": "Se requiere un archivo PDF."},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        # Validar que sea un PDF
        if not pdf_file.name.lower().endswith('.pdf'):
            return Response(
                {"file": "El archivo debe ser un documento PDF."},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        # Obtener tipo de documento
        doc_type = request.data.get('type') or request.data.get('file_type')
        if not doc_type:
            return Response(
                {"type": "El tipo de documento es requerido."},
                status=status.HTTP_400_BAD_REQUEST
            )
            
        # Determinar si es global
        global_file_str = request.data.get('global_file', 'false')
        if isinstance(global_file_str, str):
            global_file = global_file_str.lower() in ('true', '1', 't', 'y', 'yes')
        else:
            global_file = bool(global_file_str)
            
        # Delegación (solo para documentos no globales)
        delegation = None
        if not global_file:
            delegation_id = request.data.get('delegation')
            if not delegation_id:
                return Response(
                    {"delegation": "Se requiere una delegación para documentos no globales."},
                    status=status.HTTP_400_BAD_REQUEST
                )
            try:
                delegation = Delegation.objects.get(id=delegation_id)
            except (Delegation.DoesNotExist, ValueError):
                return Response(
                    {"delegation": "La delegación especificada no existe."},
                    status=status.HTTP_400_BAD_REQUEST
                )
        
        # Subir el archivo a DigitalOcean Spaces
        file_url = self.upload_pdf_to_spaces(pdf_file)
        
        # Verificar que no exista otro documento del mismo tipo (global o para la misma delegación)
        if global_file:
            exists = ReservationPdf.objects.filter(
                type=doc_type, 
                global_file=True
            ).exists()
            if exists:
                return Response(
                    {"error": f"Ya existe un documento global de tipo '{doc_type}'."},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            exists = ReservationPdf.objects.filter(
                type=doc_type,
                delegation=delegation
            ).exists()
            if exists:
                return Response(
                    {"error": f"Ya existe un documento de tipo '{doc_type}' para esta delegación."},
                    status=status.HTTP_400_BAD_REQUEST
                )
        
        # Crear el nuevo documento
        pdf = ReservationPdf.objects.create(
            type=doc_type,
            file_url=file_url,
            filename=pdf_file.name,
            delegation=delegation,
            global_file=global_file
        )
        
        # Serializar para la respuesta
        serializer = self.get_serializer(pdf)
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    
    def perform_update(self, serializer):
        """
        Al actualizar un documento PDF, si se proporciona un nuevo archivo,
        subimos el nuevo PDF y actualizamos la URL.
        """
        pdf_file = self.request.FILES.get('file')
        
        # Obtener global_file del serializer y convertirlo a booleano si es necesario
        global_file = serializer.validated_data.get('global_file', False)
        if isinstance(global_file, str):
            global_file = global_file.lower() in ('true', '1', 't', 'y', 'yes')
            
        # Forzar delegation=None si es un archivo global
        if global_file:
            serializer.validated_data['delegation'] = None
            
        if pdf_file:
            # Subir el nuevo PDF a DigitalOcean Spaces
            file_url = self.upload_pdf_to_spaces(pdf_file)
            
            # Actualizar el documento con la nueva URL y nombre
            serializer.save(
                file_url=file_url,
                filename=pdf_file.name
            )
        else:
            # Si no hay nuevo archivo, simplemente guardar los otros cambios
            serializer.save()


from django.db.models import Q
from datetime import datetime as dt_datetime # Renombrado para evitar conflicto

class VehiclePricingBySeasonView(APIView):
    """
    Endpoint optimizado para obtener información de precios por temporada de vehículos.
    
    Parámetros disponibles:
    - vehicle_id: ID específico del vehículo
    - delegation_id: ID de la delegación para filtrar vehículos
    - visible_on_web: true/false - Filtrar por vehículos visibles en la web
    - months_lookahead: Número de meses hacia adelante (default: 18)
    
    Optimizaciones implementadas:
    - Cache inteligente con claves específicas por parámetros
    - Consultas optimizadas con select_related y prefetch_related
    - Reducción de consultas N+1
    - Procesamiento eficiente de períodos de temporada
    """
    permission_classes = [AllowAny]

    SEASON_TYPE_MAP = {
        SeasonPeriod.SEASON_REDUCIDA: {"name": "Temporada Reducida", "price_field": "reduced_season_price", "days_field": "reduced_season_min_days", "frontend_key": "reduced_season"},
        SeasonPeriod.SEASON_BAJA: {"name": "Temporada Baja", "price_field": "low_season_price", "days_field": "low_season_min_days", "frontend_key": "low_season"},
        SeasonPeriod.SEASON_MEDIA: {"name": "Temporada Media", "price_field": "mid_season_price", "days_field": "mid_season_min_days", "frontend_key": "mid_season"},
        SeasonPeriod.SEASON_MEDIA_ALTA: {"name": "Temporada Media-Alta", "price_field": "mid_high_season_price", "days_field": "mid_high_season_min_days", "frontend_key": "mid_high_season"},
        SeasonPeriod.SEASON_ALTA: {"name": "Temporada Alta", "price_field": "high_season_price", "days_field": "high_season_min_days", "frontend_key": "high_season"},
    }
    
    def _generate_cache_key(self, vehicle_id=None, delegation_id=None, visible_on_web=None, months_lookahead=18, slug_wordpress=None):
        """Genera una clave de cache única basada en los parámetros de consulta"""
        params = {
            'vehicle_id': vehicle_id,
            'delegation_id': delegation_id,
            'visible_on_web': visible_on_web,
            'months_lookahead': months_lookahead,
            'slug_wordpress': slug_wordpress,
            'endpoint': 'vehicle_pricing_by_season'
        }
        params_str = json.dumps(params, sort_keys=True)
        cache_key = f"vehicle_pricing_{hashlib.md5(params_str.encode()).hexdigest()}"
        return cache_key

    def get_effective_periods_for_vehicle(self, all_season_periods, vehicle_delegation_id, today, end_date):
        """
        Calcula los períodos efectivos para un vehículo, respetando la jerarquía:
        1. Períodos específicos de delegación (prioridad máxima)
        2. Períodos globales (solo donde no hay específicos)
        """
        # Obtener períodos específicos de la delegación
        delegation_periods = [p for p in all_season_periods if p.delegation_id == vehicle_delegation_id]
        global_periods = [p for p in all_season_periods if p.delegation_id is None]
        
        # Crear una lista de rangos de fechas efectivos
        effective_periods = []
        
        # Generar todos los días en el rango consultado
        current_date = today
        
        while current_date <= end_date:
            # Buscar si hay un período específico de delegación que cubra esta fecha
            specific_period = None
            for period in delegation_periods:
                if period.start_date <= current_date <= period.end_date:
                    specific_period = period
                    break
            
            if specific_period:
                # Usar el período específico
                effective_period = specific_period
            else:
                # Buscar período global que cubra esta fecha
                global_period = None
                for period in global_periods:
                    if period.start_date <= current_date <= period.end_date:
                        global_period = period
                        break
                
                if global_period:
                    effective_period = global_period
                else:
                    # No hay cobertura para esta fecha, usar temporada reducida por defecto
                    effective_period = None
            
            # Agregar el período efectivo si no es None
            if effective_period:
                # Verificar si ya existe en la lista o si podemos extender uno existente
                added = False
                for i, existing in enumerate(effective_periods):
                    if (existing['period'].season_type == effective_period.season_type and 
                        existing['end_date'] == current_date - timedelta(days=1)):
                        # Extender el período existente
                        effective_periods[i]['end_date'] = current_date
                        added = True
                        break
                
                if not added:
                    effective_periods.append({
                        'period': effective_period,
                        'start_date': current_date,
                        'end_date': current_date
                    })
            
            current_date += timedelta(days=1)
        
        return effective_periods

    def get(self, request, *args, **kwargs):
        vehicle_id = request.query_params.get('vehicle_id')
        delegation_id = request.query_params.get('delegation_id')
        visible_on_web = request.query_params.get('visible_on_web')
        slug_wordpress = request.query_params.get('slug_wordpress')

        try:
            months_lookahead = int(request.query_params.get('months_lookahead', '18'))
        except ValueError:
            return Response({"error": "El parámetro 'months_lookahead' debe ser un número válido."}, status=status.HTTP_400_BAD_REQUEST)
        
        # Generar clave de cache
        cache_key = self._generate_cache_key(vehicle_id, delegation_id, visible_on_web, months_lookahead, slug_wordpress)
        
        # Intentar obtener datos del cache
        cached_data = cache.get(cache_key)
        if cached_data:
            return Response(cached_data)
        
        try:
            # Calcular rango de fechas desde hoy hasta +N meses
            today = dt_datetime.now().date()
            end_date = today + relativedelta(months=months_lookahead)

            # Queryset optimizado con filtros
            vehicles_queryset = Vehicle.objects.select_related('delegation').order_by('id')
            
            # Aplicar filtros
            if visible_on_web is not None:
                try:
                    visible_on_web_bool = visible_on_web.lower() == 'true'
                    vehicles_queryset = vehicles_queryset.filter(visible_on_web=visible_on_web_bool)
                except (ValueError, AttributeError):
                    return Response({"error": "El parámetro visible_on_web debe ser 'true' o 'false'."}, status=400)
            
            if vehicle_id:
                vehicles_queryset = vehicles_queryset.filter(id=vehicle_id)
            elif delegation_id:
                vehicles_queryset = vehicles_queryset.filter(delegation_id=delegation_id)

            if slug_wordpress:
                vehicles_queryset = vehicles_queryset.filter(slug_wordpress=slug_wordpress)

            # Consulta optimizada de períodos de temporada
            all_season_periods_in_range = SeasonPeriod.objects.filter(
                Q(start_date__lte=end_date, end_date__gte=today)
            ).select_related('delegation').order_by('start_date')

            # Procesar temporadas de manera optimizada
            global_seasons = {}
            delegations_seasons = {}
            
            # Separar períodos globales y de delegación en una sola iteración
            global_periods = []
            delegation_periods = []
            
            for period in all_season_periods_in_range:
                if period.delegation_id is None:
                    global_periods.append(period)
                else:
                    delegation_periods.append(period)
            
            # Procesar temporadas globales
            for period in global_periods:
                if period.season_type not in global_seasons:
                    global_seasons[period.season_type] = []
                
                effective_start = max(period.start_date, today)
                effective_end = min(period.end_date, end_date)
                
                if effective_start <= effective_end:
                    global_seasons[period.season_type].append({
                        "start_date": effective_start.isoformat(),
                        "end_date": effective_end.isoformat()
                    })
            
            # Procesar temporadas por delegación
            for period in delegation_periods:
                delegation_id = period.delegation_id
                delegation_name = period.delegation.name if period.delegation else str(delegation_id)
                
                if delegation_id not in delegations_seasons:
                    delegations_seasons[delegation_id] = {
                        "name": delegation_name,
                        "seasons": {}
                    }
                
                if period.season_type not in delegations_seasons[delegation_id]["seasons"]:
                    delegations_seasons[delegation_id]["seasons"][period.season_type] = []
                
                effective_start = max(period.start_date, today)
                effective_end = min(period.end_date, end_date)
                
                if effective_start <= effective_end:
                    delegations_seasons[delegation_id]["seasons"][period.season_type].append({
                        "start_date": effective_start.isoformat(),
                        "end_date": effective_end.isoformat()
                    })

            response_data = []
            for vehicle in vehicles_queryset:
                vehicle_delegation_id = vehicle.delegation_id
                
                # Usar la lógica optimizada para calcular períodos efectivos
                effective_periods = self.get_effective_periods_for_vehicle(
                    all_season_periods_in_range, vehicle_delegation_id, today, end_date
                )
                
                # Agrupar períodos por tipo de temporada
                season_periods_map = {}
                for eff_period in effective_periods:
                    season_type = eff_period['period'].season_type
                    if season_type not in season_periods_map:
                        season_periods_map[season_type] = []
                    
                    season_periods_map[season_type].append({
                        "start_date": eff_period['start_date'].isoformat(),
                        "end_date": eff_period['end_date'].isoformat()
                    })
                
                vehicle_pricing_info = []
                has_any_season_periods = len(effective_periods) > 0
                
                # Crear información de precios para cada tipo de temporada que tiene períodos
                for season_key, season_config in self.SEASON_TYPE_MAP.items():
                    if season_key in season_periods_map:
                        price = getattr(vehicle, season_config["price_field"], None)
                        min_days = getattr(vehicle, season_config["days_field"], None)
                        
                        vehicle_pricing_info.append({
                            "season_type_key": season_config["frontend_key"],
                            "season_type_name": season_config["name"],
                            "periods": season_periods_map[season_key],
                            "price_per_day": float(price) if price is not None else None,
                            "min_rental_days": min_days
                        })

                # Si el vehículo no tiene ningún período de temporada definido, crear temporada reducida por defecto
                if not has_any_season_periods:
                    # Usar la temporada reducida como precio base para todo el período
                    reduced_config = self.SEASON_TYPE_MAP[SeasonPeriod.SEASON_REDUCIDA]
                    price = getattr(vehicle, reduced_config["price_field"], None)
                    min_days = getattr(vehicle, reduced_config["days_field"], None)
                    
                    vehicle_pricing_info.append({
                        "season_type_key": reduced_config["frontend_key"],
                        "season_type_name": f"{reduced_config['name']} (Por defecto)",
                        "periods": [{
                            "start_date": today.isoformat(),
                            "end_date": end_date.isoformat()
                        }],
                        "price_per_day": float(price) if price is not None else 0.0,
                        "min_rental_days": min_days if min_days is not None else 1
                    })

                response_data.append({
                    "vehicle_id": vehicle.id,
                    "vehicle_model": vehicle.vehicle_model,
                    "license_plate": vehicle.license_plate,
                    "delegation_name": vehicle.delegation.name if vehicle.delegation else "General",
                    "visible_on_web": vehicle.visible_on_web,  # Añadir información de visibilidad
                    "pricing_by_season": vehicle_pricing_info
                })
            
            # Construir el objeto de respuesta final
            final_response = {
                "vehicles": response_data,
                "seasons_info": {
                    "global_seasons": global_seasons,
                    "delegations_seasons": list(delegations_seasons.values())
                }
            }
            
            # Guardar en cache por 15 minutos
            cache.set(cache_key, final_response, 900)
            
            return Response(final_response)
            
        except Exception as e:
            return Response({"error": "Error interno del servidor"}, status=500)


from dateutil.relativedelta import relativedelta # Asegúrate de que esta importación esté presente
from datetime import timedelta

class DelegationVehiclePricingAvailabilityView(APIView):
    """
    Endpoint para obtener información detallada de vehículos por delegación,
    incluyendo precios por temporada y disponibilidad (fechas reservadas).

    Calcula automáticamente un rango de fechas desde hoy hasta los meses especificados hacia adelante.
    Esto asegura que se devuelvan precios para todo el período que mostrará el calendario del frontend.

    Parámetros de Query:
    - `delegation_id` (opcional): Filtra la información para una delegación específica.
    - `months_lookahead` (opcional): Número de meses hacia adelante desde hoy para calcular temporadas y disponibilidad. Default: 18.
    
    Ejemplo: Con months_lookahead=18, si hoy es enero 2025, devolverá precios desde enero 2025 hasta junio 2026.
    """
    permission_classes = [AllowAny]

    # Mapeo de claves de temporada del modelo SeasonPeriod a información legible y campos del modelo Vehicle
    SEASON_TYPE_MAP = {
        SeasonPeriod.SEASON_REDUCIDA: {"name": "Temporada Reducida", "price_field": "reduced_season_price", "days_field": "reduced_season_min_days", "frontend_key": "reduced_season"},
        SeasonPeriod.SEASON_BAJA: {"name": "Temporada Baja", "price_field": "low_season_price", "days_field": "low_season_min_days", "frontend_key": "low_season"},
        SeasonPeriod.SEASON_MEDIA: {"name": "Temporada Media", "price_field": "mid_season_price", "days_field": "mid_season_min_days", "frontend_key": "mid_season"},
        SeasonPeriod.SEASON_MEDIA_ALTA: {"name": "Temporada Media-Alta", "price_field": "mid_high_season_price", "days_field": "mid_high_season_min_days", "frontend_key": "mid_high_season"},
        SeasonPeriod.SEASON_ALTA: {"name": "Temporada Alta", "price_field": "high_season_price", "days_field": "high_season_min_days", "frontend_key": "high_season"},
    }

    def get(self, request, *args, **kwargs):
        try:
            delegation_id_filter = request.query_params.get('delegation_id')
            months_lookahead_str = request.query_params.get('months_lookahead', '18')  # Aumentado a 18 meses por defecto
            months_lookahead = int(months_lookahead_str)

        except ValueError:
            return Response({"error": "Parámetro 'months_lookahead' inválido. Debe ser un número."}, status=status.HTTP_400_BAD_REQUEST)

        # Fechas para consulta de temporadas y disponibilidad
        today = dt_datetime.now().date()
        availability_end_date = today + relativedelta(months=months_lookahead)
        # Para temporadas, usamos el mismo rango que para disponibilidad
        seasons_start_date = today
        seasons_end_date = availability_end_date

        # Obtener todas las delegaciones y precargar vehículos
        delegations_queryset = Delegation.objects.all().prefetch_related(
            Prefetch('vehicles', queryset=Vehicle.objects.select_related('delegation').order_by('vehicle_model'))
        )
        if delegation_id_filter:
            delegations_queryset = delegations_queryset.filter(id=delegation_id_filter)

        # Obtener todos los periodos de temporada relevantes para el rango consultado
        all_season_periods_in_range = SeasonPeriod.objects.filter(
            Q(start_date__lte=seasons_end_date, end_date__gte=seasons_start_date)
        ).select_related('delegation').order_by('start_date')

        response_data = []

        for delegation in delegations_queryset:
            delegation_data = {
                "delegation_id": delegation.id,
                "delegation_name": delegation.name,
                "vehicles": []
            }

            for vehicle in delegation.vehicles.all():
                # 1. Calcular precios por temporada para el vehículo
                vehicle_seasonal_pricing = []
                has_any_season_periods = False  # Flag para verificar si el vehículo tiene algún período de temporada
                
                for season_key, season_config in self.SEASON_TYPE_MAP.items():
                    # Periodos de la delegación
                    current_season_periods_specific = list(all_season_periods_in_range.filter(
                        delegation_id=delegation.id, season_type=season_key
                    ))

                    # Periodos globales si no hay específicos de la delegación
                    if not current_season_periods_specific:
                         current_season_periods_global = list(all_season_periods_in_range.filter(
                            delegation_id__isnull=True, season_type=season_key
                        ))
                         active_periods_for_this_season = current_season_periods_global
                    else:
                        active_periods_for_this_season = current_season_periods_specific
                    
                    date_ranges = []
                    if active_periods_for_this_season:
                        has_any_season_periods = True  # Marcamos que este vehículo tiene períodos de temporada
                        for p in active_periods_for_this_season:
                            effective_start = max(p.start_date, seasons_start_date)
                            effective_end = min(p.end_date, seasons_end_date)
                            if effective_start <= effective_end:
                                date_ranges.append({
                                    "start_date": effective_start.isoformat(),
                                    "end_date": effective_end.isoformat()
                                })
                    
                    if date_ranges: # Solo añadir la temporada si tiene periodos definidos en el año
                        price = getattr(vehicle, season_config["price_field"], None)
                        min_days = getattr(vehicle, season_config["days_field"], None)
                        vehicle_seasonal_pricing.append({
                            "season_type_key": season_config["frontend_key"],
                            "season_type_name": season_config["name"],
                            "periods": date_ranges,
                            "price_per_day": float(price) if price is not None else None,
                            "min_rental_days": min_days
                        })
                
                # Si el vehículo no tiene ningún período de temporada definido, crear temporada reducida por defecto
                if not has_any_season_periods:
                    # Usar la temporada reducida como precio base para todo el período
                    reduced_config = self.SEASON_TYPE_MAP[SeasonPeriod.SEASON_REDUCIDA]
                    price = getattr(vehicle, reduced_config["price_field"], None)
                    min_days = getattr(vehicle, reduced_config["days_field"], None)
                    
                    vehicle_seasonal_pricing.append({
                        "season_type_key": reduced_config["frontend_key"],
                        "season_type_name": f"{reduced_config['name']} (Por defecto)",
                        "periods": [{
                            "start_date": seasons_start_date.isoformat(),
                            "end_date": seasons_end_date.isoformat()
                        }],
                        "price_per_day": float(price) if price is not None else 0.0,
                        "min_rental_days": min_days if min_days is not None else 1
                    })
                
                # 2. Calcular fechas reservadas para el vehículo
                booked_dates = set()
                reservations = Reservation.objects.filter(
                    vehicle=vehicle,
                    start_date__lt=availability_end_date, # Reservas que comienzan antes de que termine el rango de búsqueda
                    end_date__gt=today,      # Reservas que terminan después de hoy
                ).exclude(status=Reservation.ANULADA)

                for res in reservations:
                    # Determinar el rango de fechas efectivas de la reserva dentro del período de visualización
                    current_day = max(res.start_date, today)
                    while current_day < min(res.end_date, availability_end_date) : # Excluye el end_date
                        booked_dates.add(current_day.isoformat())
                        current_day += timedelta(days=1)
                
                delegation_data["vehicles"].append({
                    "vehicle_id": vehicle.id,
                    "vehicle_model": vehicle.vehicle_model,
                    "license_plate": vehicle.license_plate,
                    "pricing_by_season": vehicle_seasonal_pricing,
                    "booked_dates": sorted(list(booked_dates)) # Convertir a lista ordenada
                })
            
            if delegation_data["vehicles"]: # Solo añadir delegación si tiene vehículos procesados
                response_data.append(delegation_data)

        return Response(response_data)


class ReservationPaymentInfoView(APIView):
    """
    Endpoint específico para obtener todas las reservas con información clara 
    de fianza y delegación para facilitar los pagos.
    
    Incluye:
    - Información básica de la reserva
    - Datos completos de fianza (importe, estado, retenida, etc.)
    - Información de la delegación
    - Datos del usuario
    - Estado actual de pagos
    - Paginación
    
    Filtros disponibles:
    - status: Estado de la reserva
    - delegation_id: ID de delegación específica
    - deposit_paid: true/false - Fianza pagada o no
    - deposit_returned: true/false - Fianza devuelta o no
    - pending_deposits_only: true/false - Solo fianzas pendientes
    - page: Número de página
    - page_size: Tamaño de página (default: 20, max: 100)
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request, *args, **kwargs):
        # Filtros opcionales
        status_filter = request.query_params.get('status')
        delegation_id = request.query_params.get('delegation_id')
        pending_deposits_only = request.query_params.get('pending_deposits_only', 'false').lower() == 'true'
        deposit_paid_filter = request.query_params.get('deposit_paid')
        deposit_returned_filter = request.query_params.get('deposit_returned')
        invoice_status_filter = request.query_params.get('invoice_status')
        active_delegation_invoice_statuses = [
            DelegationInvoice.STATUS_DRAFT,
            DelegationInvoice.STATUS_ISSUED,
            DelegationInvoice.STATUS_PAID,
        ]
        active_central_invoice_statuses = [
            Invoice.STATUS_UNPAID,
            Invoice.STATUS_PAID,
            Invoice.STATUS_CREDIT_NOTE,
        ]
        
        # Parámetros de paginación
        page = int(request.query_params.get('page', 1))
        page_size = min(int(request.query_params.get('page_size', 20)), 100)  # Max 100 elementos por página
        
        # Queryset base con relaciones optimizadas
        queryset = Reservation.objects.select_related(
            'user', 
            'vehicle__delegation'
        ).prefetch_related(
            'payments',
            'invoices'
        ).order_by('-created_at')

        # Excluir las que ya tienen una factura activa (no cancelada)
        # queryset = queryset.exclude(invoices__status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PAID])
        
        # Aplicar filtros de permisos según el rol del usuario
        user = request.user
        if not (user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]):
            if user.role == CustomUser.DELEGATION:
                queryset = queryset.filter(vehicle__delegation=user.delegation)
            else:
                queryset = queryset.filter(user=user)
        
        # Aplicar filtros opcionales
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        if delegation_id:
            queryset = queryset.filter(vehicle__delegation_id=delegation_id)
            
        if invoice_status_filter:
            if invoice_status_filter == 'not_invoiced':
                queryset = queryset.exclude(
                    Q(delegation_invoices__status__in=active_delegation_invoice_statuses) |
                    Q(invoices__status__in=active_central_invoice_statuses)
                )
            else:
                queryset = queryset.filter(
                    Q(delegation_invoices__status=invoice_status_filter) |
                    Q(invoices__status=invoice_status_filter)
                )

            queryset = queryset.distinct()
        
        # Filtrar por estado de fianza pagada
        if deposit_paid_filter is not None:
            deposit_paid_bool = deposit_paid_filter.lower() == 'true'
            queryset = queryset.filter(deposit_paid=deposit_paid_bool)
        
        # Filtrar por estado de fianza devuelta
        if deposit_returned_filter is not None:
            deposit_returned_bool = deposit_returned_filter.lower() == 'true'
            queryset = queryset.filter(deposit_returned=deposit_returned_bool)
        
        # Filtrar solo reservas con fianzas pendientes si se solicita (mantener compatibilidad)
        if pending_deposits_only:
            queryset = queryset.filter(
                deposit_paid=False
            ).exclude(status='anulada')
        
        # Contar total antes de paginar
        total_count = queryset.count()
        
        # Aplicar paginación
        start_index = (page - 1) * page_size
        end_index = start_index + page_size
        queryset = queryset[start_index:end_index]
        
        # Serializar los datos
        reservations_data = []
        for reservation in queryset:
            # Calcular información de pagos
            total_paid = sum(
                payment.amount for payment in reservation.payments.all()
            )
            
            # Obtener estado de factura
            invoice_status = 'not_invoiced'
            invoice_number = None
            last_invoice = reservation.invoices.filter(status__in=['paid', 'issued']).last()
            if last_invoice:
                invoice_status = last_invoice.status
                invoice_number = last_invoice.invoice_number
            
            # Información de fianza
            deposit_info = {
                'amount': float(reservation.deposit_amount),
                'payment_method': reservation.deposit_payment_method,
                'payment_method_display': reservation.get_deposit_payment_method_display(),
                'paid': reservation.deposit_paid,
                'paid_date': reservation.deposit_paid_date,
                'returned': reservation.deposit_returned,
                'returned_date': reservation.deposit_returned_date,
                'retained_amount': float(reservation.deposit_retained_amount),
                'retention_reason': reservation.deposit_retention_reason,
                'invoice_generated': reservation.deposit_invoice_generated,
                'invoice_number': reservation.deposit_invoice_number,
                'status': reservation.deposit_status,
                'status_display': reservation.get_deposit_status_display(),
                'pending_amount': float(reservation.deposit_amount - reservation.deposit_retained_amount) if reservation.deposit_returned else float(reservation.deposit_amount)
            }
            
            # Información de la delegación
            delegation_info = None
            if reservation.vehicle.delegation:
                delegation_info = {
                    'id': reservation.vehicle.delegation.id,
                    'name': reservation.vehicle.delegation.name,
                    'address': getattr(reservation.vehicle.delegation, 'direccion', ''),
                    'city': getattr(reservation.vehicle.delegation, 'localidad', ''),
                    'phone': getattr(reservation.vehicle.delegation, 'telefono', ''),
                    'email': getattr(reservation.vehicle.delegation, 'email', '')
                }
            
            # Información del usuario
            user_info = {
                'id': reservation.user.id if reservation.user else None,
                'email': reservation.user.email if reservation.user else reservation.billing_email,
                'first_name': reservation.user.first_name if reservation.user else reservation.billing_name,
                'last_name': reservation.user.last_name if reservation.user else '',
                'full_name': f"{reservation.user.first_name} {reservation.user.last_name}".strip() if reservation.user else '',
                'phone': getattr(reservation.user, 'telefono', '') if reservation.user else ''
            }
            
            # Información de pagos
            payments_info = [
                {
                    'id': payment.id,
                    'amount': float(payment.amount),
                    'payment_date': payment.payment_date,
                    'source': payment.source,
                    'source_display': payment.get_source_display(),
                    'payment_method': payment.payment_method,
                    'status': payment.status,
                    'status_display': payment.get_status_display(),
                    'transaction_id': payment.transaction_id,
                    'notes': payment.notes
                }
                for payment in reservation.payments.all()
            ]
            
            reservation_data = {
                'id': reservation.id,
                'code': reservation.code,
                'status': reservation.status,
                'status_display': reservation.get_status_display(),
                'start_date': reservation.start_date,
                'end_date': reservation.end_date,
                'created_at': reservation.created_at,
                'total_price': float(reservation.total_price),
                'invoice_status': invoice_status,
                'invoice_number': invoice_number,
                'daily_price': float(reservation.daily_price),
                'season_type': reservation.season_type,
                
                # Información del vehículo
                'vehicle': {
                    'id': reservation.vehicle.id,
                    'model': reservation.vehicle.vehicle_model,
                    'brand': reservation.vehicle.brand,
                    'plate': reservation.vehicle.license_plate,
                    'license_plate': reservation.vehicle.license_plate
                },
                
                # Información específica para pagos
                'user': user_info,
                'delegation': delegation_info,
                'deposit': deposit_info,
                'payments': payments_info,
                'total_paid': float(total_paid),
                'pending_amount': float(reservation.total_price) - float(total_paid),
                'is_fully_paid': total_paid >= reservation.total_price,
                
                # Campos adicionales útiles para pagos
                'driver_name': reservation.name_conductor,
                'driver_dni': reservation.dni_conductor,
                'driver_address': reservation.driver_address,
                'driver_city': reservation.driver_city,
                'driver_province': reservation.driver_province,
                'driver_postal_code': reservation.driver_postal_code,
                'comments': reservation.comments,
                'correo_enviado': reservation.correo_enviado,
                'datos_cliente_enviados': reservation.datos_cliente_enviados
            }
            
            reservations_data.append(reservation_data)
        
        # Calcular estadísticas resumidas para la página actual
        summary = {
            'total_reservations': total_count,
            'current_page_reservations': len(reservations_data),
            'total_deposit_amount': sum(r['deposit']['amount'] for r in reservations_data),
            'total_deposit_retained': sum(r['deposit']['retained_amount'] for r in reservations_data),
            'pending_deposits': len([r for r in reservations_data if not r['deposit']['paid']]),
            'returned_deposits': len([r for r in reservations_data if r['deposit']['returned']])
        }
        
        # Información de paginación
        total_pages = (total_count + page_size - 1) // page_size
        pagination_info = {
            'page': page,
            'page_size': page_size,
            'total_count': total_count,
            'total_pages': total_pages,
            'has_next': page < total_pages,
            'has_previous': page > 1,
            'next_page': page + 1 if page < total_pages else None,
            'previous_page': page - 1 if page > 1 else None
        }
        
        return Response({
            'reservations': reservations_data,
            'summary': summary,
            'pagination': pagination_info
        })


class TriggerPaymentReminderView(APIView):
    """
    Endpoint para disparar manualmente el job de envío de recordatorios de pago.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        try:
            send_payment_reminders_job()
            return Response({"status": "success", "message": "El job de recordatorio de pagos ha sido ejecutado."}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({"status": "error", "message": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class ReservationModificationEmailView(APIView):
    """
    Envía correos de notificación de modificación de reserva al cliente, delegación y central.
    """
    def post(self, request, pk, format=None):
        try:
            reservation = Reservation.objects.get(pk=pk)
            
            # Enviar correos de modificación a cliente, delegación y central
            success = send_reservation_modified_email(reservation)
            
            if success:
                return Response({
                    'status': 'success', 
                    'message': f'Correos de modificación enviados para la reserva {pk} (cliente, delegación y central).'
                }, status=status.HTTP_200_OK)
            else:
                return Response({
                    'status': 'warning', 
                    'message': f'No se pudieron enviar todos los correos de modificación para la reserva {pk}. Revise los logs.'
                }, status=status.HTTP_200_OK)
                
        except Reservation.DoesNotExist:
            return Response({
                'status': 'error', 
                'message': 'La reserva no existe.'
            }, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({
                'status': 'error', 
                'message': str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class ReservationExportExcelView(APIView):
    """
    Endpoint para exportar reservas a Excel con filtros opcionales.
    
    Parámetros de filtrado disponibles:
    
    FILTROS DE FECHA:
    - start_date_from: Fecha de inicio desde (YYYY-MM-DD)
    - start_date_to: Fecha de inicio hasta (YYYY-MM-DD)
    - end_date_from: Fecha de fin desde (YYYY-MM-DD)
    - end_date_to: Fecha de fin hasta (YYYY-MM-DD)
    - created_from: Reservas creadas desde (YYYY-MM-DD)
    - created_to: Reservas creadas hasta (YYYY-MM-DD)
    
    FILTROS BÁSICOS:
    - status: Estado de la reserva (prerreserva, reserva, alquiler, devolucion_fianza, anulada)
    - delegation: ID de delegación
    - vehicle: ID de vehículo
    - user: Email o nombre de usuario
    - code: Código de reserva (búsqueda parcial)
    
    FILTROS DE FIANZA:
    - deposit_paid: true/false - Fianza pagada
    - deposit_returned: true/false - Fianza devuelta
    - deposit_payment_method: Método de pago de fianza (tpv, transferencia, online, delegation)
    
    FILTROS DE GESTIÓN DE CORREOS Y DATOS:
    - datos_cliente_enviados: true/false - Datos del cliente enviados
    - correo_enviado: true/false - Correo enviado
    - comentarios_enviados: true/false - Comentarios enviados
    - send_update_email: true/false - Enviar email de actualización
    - send_cancel_email: true/false - Enviar email de cancelación
    - send_finish_email: true/false - Enviar email de finalización
    - send_payment_reminder: true/false - Enviar recordatorio de pago
    - second_payment_notification_sent: true/false - Notificación de segundo pago enviada
    - payment_reminder_due: true/false - Recordatorios de pago pendientes
    
    FILTROS DE DOCUMENTOS:
    - has_dni_documents: true/false - Tiene documentos de DNI subidos
    - has_license_documents: true/false - Tiene documentos de carnet subidos
    
    FILTROS DE PRECIOS:
    - custom_daily_prices: true/false - Usa precios personalizados por día
    - total_price_min: Precio total mínimo (decimal)
    - total_price_max: Precio total máximo (decimal)
    - total_paid_min: Total pagado mínimo (decimal)
    - total_paid_max: Total pagado máximo (decimal)
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request, *args, **kwargs):
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
            from openpyxl.utils import get_column_letter
            from django.http import HttpResponse
            import io
            
            # Aplicar filtros usando el mismo sistema que el ViewSet principal
            queryset = self.get_filtered_queryset(request)
            
            # Crear el libro de Excel
            wb = Workbook()
            ws = wb.active
            ws.title = "Reservas"
            
            # Configurar encabezados
            headers = [
                'ID', 'Código', 'Estado', 'Usuario Email', 'Nombre Conductor', 'DNI Conductor',
                'Vehículo', 'Matrícula', 'Delegación', 'Fecha Inicio', 'Fecha Fin',
                'Precio Diario', 'Precio Total', 'Total con Extras', 'Total Pagado', 'Temporada', 'Fianza', 'Método Pago Fianza',
                'Fianza Pagada', 'Fianza Devuelta', 'Importe Retenido', 'Motivo Retención',
                'Fecha Creación', 'Comentarios', 'Dirección Conductor', 'Teléfono Usuario'
            ]
            
            # Escribir encabezados con estilo
            for col_num, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_num, value=header)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Escribir datos
            for row_num, reservation in enumerate(queryset, 2):
                # Información básica
                ws.cell(row=row_num, column=1, value=reservation.id)
                ws.cell(row=row_num, column=2, value=reservation.code or '')
                ws.cell(row=row_num, column=3, value=reservation.get_status_display())
                ws.cell(row=row_num, column=4, value=reservation.user.email if reservation.user else '')
                ws.cell(row=row_num, column=5, value=reservation.driver_name or reservation.name_conductor or '')
                ws.cell(row=row_num, column=6, value=reservation.dni_conductor or '')
                
                # Información del vehículo
                ws.cell(row=row_num, column=7, value=reservation.vehicle.vehicle_model if reservation.vehicle else '')
                ws.cell(row=row_num, column=8, value=reservation.vehicle.license_plate if reservation.vehicle else '')
                ws.cell(row=row_num, column=9, value=reservation.vehicle.delegation.name if reservation.vehicle and reservation.vehicle.delegation else '')
                
                # Fechas
                ws.cell(row=row_num, column=10, value=reservation.start_date.strftime('%d/%m/%Y') if reservation.start_date else '')
                ws.cell(row=row_num, column=11, value=reservation.end_date.strftime('%d/%m/%Y') if reservation.end_date else '')
                
                # Precios
                ws.cell(row=row_num, column=12, value=float(reservation.daily_price) if reservation.daily_price else 0)
                ws.cell(row=row_num, column=13, value=float(reservation.total_price) if reservation.total_price else 0)
                ws.cell(row=row_num, column=14, value=float(reservation.total_with_extras) if hasattr(reservation, 'total_with_extras') else float(reservation.total_price) if reservation.total_price else 0)
                ws.cell(row=row_num, column=15, value=float(reservation.total_paid) if hasattr(reservation, 'total_paid') else 0)
                ws.cell(row=row_num, column=16, value=reservation.season_type or '')
                
                # Información de fianza
                ws.cell(row=row_num, column=17, value=float(reservation.deposit_amount) if reservation.deposit_amount else 0)
                ws.cell(row=row_num, column=18, value=reservation.get_deposit_payment_method_display())
                ws.cell(row=row_num, column=19, value='Sí' if reservation.deposit_paid else 'No')
                ws.cell(row=row_num, column=20, value='Sí' if reservation.deposit_returned else 'No')
                ws.cell(row=row_num, column=21, value=float(reservation.deposit_retained_amount) if reservation.deposit_retained_amount else 0)
                ws.cell(row=row_num, column=22, value=reservation.deposit_retention_reason or '')
                
                # Información adicional
                ws.cell(row=row_num, column=23, value=reservation.created_at.strftime('%d/%m/%Y %H:%M') if reservation.created_at else '')
                ws.cell(row=row_num, column=24, value=reservation.comments or '')
                ws.cell(row=row_num, column=25, value=reservation.driver_address or '')
                ws.cell(row=row_num, column=26, value=getattr(reservation.user, 'telefono', '') if reservation.user else '')
            
            # Ajustar ancho de columnas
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
            filename = f'reservas_export_{timestamp}.xlsx'
            
            response = HttpResponse(
                output.getvalue(),
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            
            return response
            
        except Exception as e:
            return Response({
                'error': f'Error al generar el archivo Excel: {str(e)}'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    
    def get_filtered_queryset(self, request):
        """
        Aplica los mismos filtros que el ViewSet principal de reservas.
        """
        # Queryset base con relaciones optimizadas y anotación para total pagado
        queryset = Reservation.objects.select_related(
            'user', 
            'vehicle__delegation'
        ).annotate(
            total_paid=Sum(
                'payments__amount',
                default=0
            )
        ).order_by('-created_at')
        
        # Aplicar filtros de permisos según el rol del usuario
        user = request.user
        if not (user.is_superuser or user.role in [CustomUser.SUPER_ADMIN, CustomUser.ADMIN]):
            if user.role == CustomUser.DELEGATION:
                queryset = queryset.filter(vehicle__delegation=user.delegation)
            else:
                queryset = queryset.filter(user=user)
        
        # Aplicar filtros de fecha de inicio
        start_date_from = request.query_params.get('start_date_from')
        if start_date_from:
            try:
                start_date_from = datetime.strptime(start_date_from, '%Y-%m-%d').date()
                queryset = queryset.filter(start_date__gte=start_date_from)
            except ValueError:
                pass
        
        start_date_to = request.query_params.get('start_date_to')
        if start_date_to:
            try:
                start_date_to = datetime.strptime(start_date_to, '%Y-%m-%d').date()
                queryset = queryset.filter(start_date__lte=start_date_to)
            except ValueError:
                pass
        
        # Aplicar filtros de fecha de fin
        end_date_from = request.query_params.get('end_date_from')
        if end_date_from:
            try:
                end_date_from = datetime.strptime(end_date_from, '%Y-%m-%d').date()
                queryset = queryset.filter(end_date__gte=end_date_from)
            except ValueError:
                pass
        
        end_date_to = request.query_params.get('end_date_to')
        if end_date_to:
            try:
                end_date_to = datetime.strptime(end_date_to, '%Y-%m-%d').date()
                queryset = queryset.filter(end_date__lte=end_date_to)
            except ValueError:
                pass
        
        # Aplicar filtros de fecha de creación
        created_from = request.query_params.get('created_from')
        if created_from:
            try:
                created_from = datetime.strptime(created_from, '%Y-%m-%d').date()
                queryset = queryset.filter(created_at__date__gte=created_from)
            except ValueError:
                pass
        
        created_to = request.query_params.get('created_to')
        if created_to:
            try:
                created_to = datetime.strptime(created_to, '%Y-%m-%d').date()
                queryset = queryset.filter(created_at__date__lte=created_to)
            except ValueError:
                pass
        
        # Filtros básicos
        status_filter = request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        delegation_id = request.query_params.get('delegation')
        if delegation_id:
            try:
                queryset = queryset.filter(vehicle__delegation_id=int(delegation_id))
            except ValueError:
                pass
        
        vehicle_id = request.query_params.get('vehicle')
        if vehicle_id:
            try:
                queryset = queryset.filter(vehicle_id=int(vehicle_id))
            except ValueError:
                pass
        
        # Filtro de usuario por email o nombre
        user_filter = request.query_params.get('user')
        if user_filter:
            queryset = queryset.filter(
                Q(user__email__icontains=user_filter) |
                Q(user__first_name__icontains=user_filter) |
                Q(user__last_name__icontains=user_filter) |
                Q(driver_name__icontains=user_filter) |
                Q(name_conductor__icontains=user_filter)
            )
        
        # Filtro por código de reserva
        code_filter = request.query_params.get('code')
        if code_filter:
            queryset = queryset.filter(code__icontains=code_filter)
        
        # Filtros de fianza
        deposit_paid_filter = request.query_params.get('deposit_paid')
        if deposit_paid_filter is not None:
            deposit_paid_bool = deposit_paid_filter.lower() == 'true'
            queryset = queryset.filter(deposit_paid=deposit_paid_bool)
        
        deposit_returned_filter = request.query_params.get('deposit_returned')
        if deposit_returned_filter is not None:
            deposit_returned_bool = deposit_returned_filter.lower() == 'true'
            queryset = queryset.filter(deposit_returned=deposit_returned_bool)
        
        # NUEVOS FILTROS BOOLEANOS PARA GESTIÓN DE CORREOS Y DATOS
        datos_cliente_enviados_filter = request.query_params.get('datos_cliente_enviados')
        if datos_cliente_enviados_filter is not None:
            datos_cliente_enviados_bool = datos_cliente_enviados_filter.lower() == 'true'
            queryset = queryset.filter(datos_cliente_enviados=datos_cliente_enviados_bool)
        
        correo_enviado_filter = request.query_params.get('correo_enviado')
        if correo_enviado_filter is not None:
            correo_enviado_bool = correo_enviado_filter.lower() == 'true'
            queryset = queryset.filter(correo_enviado=correo_enviado_bool)
        
        comentarios_enviados_filter = request.query_params.get('comentarios_enviados')
        if comentarios_enviados_filter is not None:
            comentarios_enviados_bool = comentarios_enviados_filter.lower() == 'true'
            queryset = queryset.filter(comentarios_enviados=comentarios_enviados_bool)
        
        # Filtros para flags de envío de correos
        send_update_email_filter = request.query_params.get('send_update_email')
        if send_update_email_filter is not None:
            send_update_email_bool = send_update_email_filter.lower() == 'true'
            queryset = queryset.filter(send_update_email=send_update_email_bool)
        
        send_cancel_email_filter = request.query_params.get('send_cancel_email')
        if send_cancel_email_filter is not None:
            send_cancel_email_bool = send_cancel_email_filter.lower() == 'true'
            queryset = queryset.filter(send_cancel_email=send_cancel_email_bool)
        
        send_finish_email_filter = request.query_params.get('send_finish_email')
        if send_finish_email_filter is not None:
            send_finish_email_bool = send_finish_email_filter.lower() == 'true'
            queryset = queryset.filter(send_finish_email=send_finish_email_bool)
        
        send_payment_reminder_filter = request.query_params.get('send_payment_reminder')
        if send_payment_reminder_filter is not None:
            send_payment_reminder_bool = send_payment_reminder_filter.lower() == 'true'
            queryset = queryset.filter(send_payment_reminder=send_payment_reminder_bool)
        
        # Filtro especial para recordatorios de pago pendientes
        payment_reminder_due_filter = request.query_params.get('payment_reminder_due')
        if payment_reminder_due_filter is not None and payment_reminder_due_filter.lower() == 'true':
            queryset = queryset.annotate(
                total_paid_completed_export=Coalesce(
                    Sum(
                        'payments__amount',
                        filter=Q(payments__status='completed')
                    ),
                    Decimal('0.00')
                )
            ).filter(
                # Solo reservas donde el total pagado es menor que el precio total
                total_paid_completed_export__lt=F('total_price'),
                # Estados válidos para recordatorios
                status__in=[Reservation.PRERESERVA, Reservation.RESERVA],
                # Debe tener usuario con email
                user__isnull=False
            ).exclude(user__email__exact='')
        
        # Filtro para notificación de segundo pago
        second_payment_notification_sent_filter = request.query_params.get('second_payment_notification_sent')
        if second_payment_notification_sent_filter is not None:
            second_payment_notification_sent_bool = second_payment_notification_sent_filter.lower() == 'true'
            queryset = queryset.filter(second_payment_notification_sent=second_payment_notification_sent_bool)
        
        # Filtros adicionales para documentos
        has_dni_documents_filter = request.query_params.get('has_dni_documents')
        if has_dni_documents_filter is not None:
            has_dni_documents_bool = has_dni_documents_filter.lower() == 'true'
            if has_dni_documents_bool:
                queryset = queryset.filter(
                    Q(dni_front_image_url__isnull=False) & Q(dni_front_image_url__gt='') |
                    Q(dni_back_image_url__isnull=False) & Q(dni_back_image_url__gt='')
                )
            else:
                queryset = queryset.filter(
                    Q(dni_front_image_url__isnull=True) | Q(dni_front_image_url=''),
                    Q(dni_back_image_url__isnull=True) | Q(dni_back_image_url='')
                )
        
        has_license_documents_filter = request.query_params.get('has_license_documents')
        if has_license_documents_filter is not None:
            has_license_documents_bool = has_license_documents_filter.lower() == 'true'
            if has_license_documents_bool:
                queryset = queryset.filter(
                    Q(license_front_image_url__isnull=False) & Q(license_front_image_url__gt='') |
                    Q(license_back_image_url__isnull=False) & Q(license_back_image_url__gt='') |
                    Q(license_image_url__isnull=False) & Q(license_image_url__gt='')
                )
            else:
                queryset = queryset.filter(
                    Q(license_front_image_url__isnull=True) | Q(license_front_image_url=''),
                    Q(license_back_image_url__isnull=True) | Q(license_back_image_url=''),
                    Q(license_image_url__isnull=True) | Q(license_image_url='')
                )
        
        # Filtro para reservas con precios personalizados
        custom_daily_prices_filter = request.query_params.get('custom_daily_prices')
        if custom_daily_prices_filter is not None:
            custom_daily_prices_bool = custom_daily_prices_filter.lower() == 'true'
            queryset = queryset.filter(custom_daily_prices=custom_daily_prices_bool)
        
        # Filtros por rango de precios
        total_price_min = request.query_params.get('total_price_min')
        if total_price_min:
            try:
                total_price_min_decimal = Decimal(total_price_min)
                queryset = queryset.filter(total_price__gte=total_price_min_decimal)
            except (ValueError, TypeError):
                pass
        
        total_price_max = request.query_params.get('total_price_max')
        if total_price_max:
            try:
                total_price_max_decimal = Decimal(total_price_max)
                queryset = queryset.filter(total_price__lte=total_price_max_decimal)
            except (ValueError, TypeError):
                pass
        
        # Filtro por método de pago de fianza
        deposit_payment_method_filter = request.query_params.get('deposit_payment_method')
        if deposit_payment_method_filter:
            queryset = queryset.filter(deposit_payment_method=deposit_payment_method_filter)
        
        # Filtros por total pagado
        total_paid_min = request.query_params.get('total_paid_min')
        if total_paid_min:
            try:
                total_paid_min_decimal = Decimal(total_paid_min)
                queryset = queryset.filter(total_paid__gte=total_paid_min_decimal)
            except (ValueError, TypeError):
                pass
        
        total_paid_max = request.query_params.get('total_paid_max')
        if total_paid_max:
            try:
                total_paid_max_decimal = Decimal(total_paid_max)
                queryset = queryset.filter(total_paid__lte=total_paid_max_decimal)
            except (ValueError, TypeError):
                pass
        
        return queryset


class NotificationEmailView(APIView):
    """
    Vista para gestionar el email de notificación del sistema.
    
    GET: Obtiene el email de notificación configurado
    PUT: Actualiza el email de notificación
    """
    permission_classes = [AllowAny]  # Cambiar según tus necesidades de seguridad
    
    def get(self, request, *args, **kwargs):
        """
        Obtiene el email de notificación configurado.
        """
        try:
            emails = NotificationConfig.get_notification_emails()
            data = {'emails': emails}
            if not emails:
                data['email'] = ''
            return Response(data)
        except Exception as e:
            return Response(
                {'error': f'Error al obtener el email de notificación: {str(e)}'}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
    
    def put(self, request, *args, **kwargs):
        """
        Actualiza el email de notificación.
        """
        try:
            serializer = NotificationEmailSerializer(data=request.data)
            
            if not serializer.is_valid():
                return Response(
                    {'error': 'Datos inválidos', 'details': serializer.errors}, 
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            emails = serializer.validated_data['emails']
            
            # Guardar usando el método del modelo
            NotificationConfig.set_notification_emails(emails)
            
            return Response({
                'message': 'Emails de notificación actualizados correctamente',
                'emails': emails
            })
            
        except Exception as e:
            return Response(
                {'error': f'Error interno del servidor: {str(e)}'}, 
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )


class NotificationConfigViewSet(viewsets.ModelViewSet):
    """
    ViewSet completo para gestionar todas las configuraciones de notificación.
    Útil para administración avanzada.
    """
    queryset = NotificationConfig.objects.all()
    serializer_class = NotificationConfigSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['key']
    
    def get_permissions(self):
        """
        Solo administradores pueden acceder a este ViewSet.
        """
        if self.request.user.is_superuser or (
            hasattr(self.request.user, 'role') and 
            self.request.user.role in ['super_admin', 'admin']
        ):
            return [permissions.IsAuthenticated()]
        return [permissions.IsAdminUser()]
    
    @action(detail=False, methods=['get', 'put'], url_path='notification-email')
    def notification_email(self, request):
        """
        Endpoint específico para gestionar el email de notificación del sistema.
        
        GET: Obtiene el email de notificación configurado
        PUT: Actualiza el email de notificación
        """
        if request.method == 'GET':
            try:
                emails = NotificationConfig.get_notification_emails()
                data = {'emails': emails}
                if not emails:
                    data['email'] = ''
                return Response(data)
            except Exception as e:
                return Response(
                    {'error': f'Error al obtener el email de notificación: {str(e)}'}, 
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )
        
        elif request.method == 'PUT':
            try:
                serializer = NotificationEmailSerializer(data=request.data)
                
                if not serializer.is_valid():
                    return Response(
                        {'error': 'Datos inválidos', 'details': serializer.errors}, 
                        status=status.HTTP_400_BAD_REQUEST
                    )
                
                emails = serializer.validated_data['emails']
                
                # Guardar usando el método del modelo
                NotificationConfig.set_notification_emails(emails)
                
                return Response({
                    'message': 'Emails de notificación actualizados correctamente',
                    'emails': emails
                })
                
            except Exception as e:
                return Response(
                    {'error': f'Error interno del servidor: {str(e)}'}, 
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR
                )


class DiscountCouponViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gestionar cupones de descuento.
    
    Endpoints:
    - GET /api/discount-coupons/ - Listar todos los cupones
    - GET /api/discount-coupons/visible/ - Listar cupones visibles para clientes
    - POST /api/discount-coupons/ - Crear nuevo cupón
    - GET /api/discount-coupons/{id}/ - Obtener cupón específico
    - PUT/PATCH /api/discount-coupons/{id}/ - Actualizar cupón
    - DELETE /api/discount-coupons/{id}/ - Eliminar cupón
    - POST /api/discount-coupons/validate/ - Validar cupón para una reserva
    """
    queryset = DiscountCoupon.objects.all()
    serializer_class = DiscountCouponSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['code', 'name', 'description']
    ordering_fields = ['created_at', 'name', 'discount_percentage']
    ordering = ['-created_at']
    
    def get_permissions(self):
        """
        Permitir acceso público a cupones visibles.
        """
        if self.action in ['visible', 'validate']:
            return [AllowAny()]
        return super().get_permissions()
    
    def get_queryset(self):
        """
        Filtrar cupones según el usuario.
        - Admins/super_admins: ven todos los cupones
        - Delegation users: ven cupones de sus delegaciones o globales
        - Public: solo cupones activos (en action 'visible')
        """
        queryset = super().get_queryset()
        user = self.request.user
        
        # Si es acción pública, solo cupones activos
        if self.action == 'visible':
            return queryset.filter(is_active=True)
        
        # Si no está autenticado, no devolver nada (excepto en 'visible')
        if not user.is_authenticated:
            return queryset.none()
        
        # Admins y super_admins ven todo
        if user.role in ['admin', 'super_admin']:
            return queryset
        
        # Delegation users ven cupones de su delegación o globales
        if user.role == 'delegation' and user.delegation:
            return queryset.filter(
                Q(delegations__isnull=True) | Q(delegations=user.delegation)
            ).distinct()
        
        # Por defecto, no mostrar nada
        return queryset.none()
    
    @action(detail=False, methods=['get'], url_path='visible')
    def visible(self, request):
        """
        Endpoint público para obtener cupones visibles para clientes.
        GET /api/discount-coupons/visible/
        """
        queryset = self.get_queryset()
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['post'], url_path='validate')
    def validate(self, request):
        """
        Valida un cupón para una reserva específica.
        
        POST /api/discount-coupons/validate/
        Body: {
            "code": "ABC123",
            "start_date": "2025-06-01",
            "end_date": "2025-06-10",
            "vehicle_id": 1,
            "base_price": 500.00
        }
        
        Response: {
            "valid": true/false,
            "message": "...",
            "discount_amount": 50.00,
            "final_price": 450.00,
            "coupon_details": {...}
        }
        """
        # Validar datos de entrada
        input_serializer = ValidateCouponSerializer(data=request.data)
        if not input_serializer.is_valid():
            return Response(
                {'error': 'Datos inválidos', 'details': input_serializer.errors},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        data = input_serializer.validated_data
        code = data['code']
        start_date = data['start_date']
        end_date = data['end_date']
        vehicle_id = data['vehicle_id']
        base_price = data['base_price']
        
        try:
            # Buscar el cupón
            coupon = DiscountCoupon.objects.get(code=code)
        except DiscountCoupon.DoesNotExist:
            return Response({
                'valid': False,
                'message': 'Cupón no encontrado'
            }, status=status.HTTP_404_NOT_FOUND)
        
        # Verificar si está activo
        if not coupon.is_active:
            return Response({
                'valid': False,
                'message': 'Este cupón no está activo'
            })
        
        # Verificar validez temporal
        if not coupon.is_valid_for_date():
            return Response({
                'valid': False,
                'message': 'Este cupón ha expirado o aún no es válido'
            })
        
        # Obtener el vehículo y su delegación
        from apps.products.models import Vehicle
        from apps.reservations.models import SeasonPeriod
        try:
            vehicle = Vehicle.objects.get(id=vehicle_id)
            delegation = vehicle.delegation
        except Vehicle.DoesNotExist:
            return Response({
                'valid': False,
                'message': 'Vehículo no encontrado'
            }, status=status.HTTP_404_NOT_FOUND)
        
        # Determinar la temporada del vehículo
        seasons = SeasonPeriod.objects.filter(
            start_date__lte=end_date,
            end_date__gte=start_date
        ).order_by('-season_type')
        
        vehicle_season = None
        if seasons.exists():
            # Mapear SeasonPeriod.season_type a vehicle seasons
            season_map = {
                SeasonPeriod.SEASON_REDUCIDA: 'reduced',
                SeasonPeriod.SEASON_BAJA: 'low',
                SeasonPeriod.SEASON_MEDIA: 'mid',
                SeasonPeriod.SEASON_MEDIA_ALTA: 'mid_high',
                SeasonPeriod.SEASON_ALTA: 'high'
            }
            vehicle_season = season_map.get(seasons.first().season_type)
        
        # Fecha de creación de la reserva (ahora)
        booking_date = timezone.now().date()
        
        # Verificar si aplica a esta reserva
        applicability = coupon.applies_to_reservation(
            start_date, 
            end_date, 
            delegation=delegation,
            vehicle_season=vehicle_season,
            booking_date=booking_date
        )
        
        if not applicability['applicable']:
            return Response({
                'valid': False,
                'message': applicability.get('reason', 'El cupón no aplica a esta reserva')
            })
        
        # Calcular descuento
        total_days = (end_date - start_date).days + 1
        applicable_days = applicability.get('days_applicable', total_days)
        
        discount_amount = coupon.calculate_discount(
            base_price,
            applicable_days=applicable_days,
            total_days=total_days
        )
        final_price = Decimal(str(base_price)) - discount_amount
        
        # Construir respuesta
        response_data = {
            'valid': True,
            'message': f'Cupón aplicado: {coupon.discount_percentage}% de descuento',
            'discount_amount': str(discount_amount),
            'final_price': str(final_price),
            'applicable_days': applicable_days,
            'total_days': total_days,
            'coupon_details': DiscountCouponSerializer(coupon).data
        }
        
        return Response(response_data)
    
    def perform_create(self, serializer):
        """
        Guardar el cupón y asignar las delegaciones y temporadas si se proporcionan.
        """
        coupon = serializer.save()
        
        # Las relaciones M2M ya se manejan automáticamente por el serializer
        # gracias a los campos PrimaryKeyRelatedField
        
        return coupon
    
    def perform_update(self, serializer):
        """
        Actualizar el cupón.
        """
        coupon = serializer.save()
        return coupon
