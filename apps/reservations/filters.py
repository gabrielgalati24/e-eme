import django_filters
from django.db.models import Q, Sum, F, OuterRef, Subquery, DecimalField, ExpressionWrapper
from django.db.models.functions import Coalesce
from decimal import Decimal
from django_filters import BaseInFilter

from apps.billing.models import Invoice, DelegationInvoice
from .models import Reservation, ReservationExtra


class NumberInFilter(BaseInFilter):
    """
    Filtro personalizado para permitir múltiples números separados por coma
    """
    def filter(self, qs, value):
        if value:
            try:
                # Manejar tanto strings como listas
                if isinstance(value, str):
                    values = [int(v) for v in value.split(',') if v.strip()]
                else:
                    values = [int(v) for v in value if str(v).strip()]
                
                if values:
                    return qs.filter(**{f"{self.field_name}__{self.lookup_expr}": values})
            except (ValueError, TypeError):
                return qs
        return qs


class CharInFilter(BaseInFilter):
    """
    Filtro personalizado para permitir múltiples strings separados por coma
    """
    def filter(self, qs, value):
        if value:
            # Manejar tanto strings como listas
            if isinstance(value, str):
                values = [v.strip() for v in value.split(',') if v.strip()]
            else:
                values = [v.strip() for v in value if v.strip()]
            
            if values:
                return qs.filter(**{f"{self.field_name}__{self.lookup_expr}": values})
        return qs


class MultipleNumberFilter(django_filters.Filter):
    def __init__(self, *args, **kwargs):
        # This is not standard, but we need the filter's name from the FilterSet
        # to correctly get the query params. We'll set it in FilterSet.get_filters
        self.name = None
        super().__init__(*args, **kwargs)

    def filter(self, qs, value):
        # We fetch all values for the filter's name from the query data.
        # self.field_name is the model field, self.name is the query param name.
        values = self.parent.data.getlist(self.name)
        
        if not values and value:
            values = [v.strip() for v in value.split(',') if v.strip()]

        if values:
            # This handles cases where a parameter itself contains comma-separated values,
            # e.g., ?delegation=106,107&delegation=97
            final_values = []
            for item in values:
                final_values.extend(v.strip() for v in item.split(',') if v.strip())
            
            try:
                numeric_values = [int(v) for v in final_values if v]
                if numeric_values:
                    return qs.filter(**{f"{self.field_name}__in": numeric_values}).distinct()
            except (ValueError, TypeError):
                # Silently ignore invalid values
                return qs
        
        return qs


class MultipleStatusFilter(django_filters.Filter):
    def filter(self, qs, value):
        # 'value' is not directly used because we need to handle multiple query params.
        # We fetch all values for the given field_name from the query data.
        statuses = self.parent.data.getlist(self.field_name)
        
        # If getlist returns an empty list, it might be a single comma-separated value.
        if not statuses and value:
            statuses = [v.strip() for v in value.split(',') if v.strip()]

        if statuses:
            # This handles cases where a parameter itself contains comma-separated values,
            # e.g., ?status=reserva,anulada&status=prerreserva
            final_statuses = []
            for status in statuses:
                final_statuses.extend(s.strip() for s in status.split(',') if s.strip())
            
            if final_statuses:
                # Use distinct() to avoid duplicate results.
                return qs.filter(status__in=final_statuses).distinct()
        
        return qs





class ReservationFilter(django_filters.FilterSet):
    @classmethod
    def get_filters(cls):
        """
        Override get_filters to inject the filter name into our custom filter.
        """
        filters = super().get_filters()
        for name, filter_obj in filters.items():
            if isinstance(filter_obj, MultipleNumberFilter):
                filter_obj.name = name
        return filters

    start_date = django_filters.DateFilter(field_name="start_date", lookup_expr="gte")
    end_date = django_filters.DateFilter(field_name="end_date", lookup_expr="lte")
    
    start_date_from = django_filters.DateFilter(field_name="start_date", lookup_expr="gte")
    start_date_to = django_filters.DateFilter(field_name="start_date", lookup_expr="lte")
    end_date_from = django_filters.DateFilter(field_name="end_date", lookup_expr="gte")
    end_date_to = django_filters.DateFilter(field_name="end_date", lookup_expr="lte")
    
    # Nuevos filtros para fechas de creación
    created_from = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    created_to = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")
    
    vehicle = django_filters.NumberFilter(field_name="vehicle__id")
    
    # MODIFICADO: Permitir múltiples estados
    status = MultipleStatusFilter(field_name="status")
    
    user = django_filters.CharFilter(method="filter_user")
    code = django_filters.CharFilter(field_name="code", lookup_expr="icontains")
    
    # MODIFICADO: Permitir múltiples delegaciones
    delegation = MultipleNumberFilter(field_name="vehicle__delegation__id")
    
    # Filtros para fianza
    deposit_paid = django_filters.BooleanFilter(field_name="deposit_paid")
    deposit_returned = django_filters.BooleanFilter(field_name="deposit_returned")
    deposit_status = django_filters.CharFilter(field_name="deposit_status")
    deposit_status = django_filters.CharFilter(field_name="deposit_status")
    
    # Filtro para temporada
    season_type = django_filters.CharFilter(field_name="season_type", lookup_expr="icontains")
    
    # NUEVOS FILTROS BOOLEANOS PARA GESTIÓN DE CORREOS Y DATOS
    datos_cliente_enviados = django_filters.BooleanFilter(method="filter_datos_cliente_enviados")
    correo_enviado = django_filters.BooleanFilter(field_name="correo_enviado")
    comentarios_enviados = django_filters.BooleanFilter(field_name="comentarios_enviados")
    
    # Filtros para flags de envío de correos
    send_update_email = django_filters.BooleanFilter(field_name="send_update_email")
    send_cancel_email = django_filters.BooleanFilter(field_name="send_cancel_email")
    send_finish_email = django_filters.BooleanFilter(field_name="send_finish_email")
    send_payment_reminder = django_filters.BooleanFilter(field_name="send_payment_reminder")
    
    # Filtro especial para recordatorios de pago pendientes
    payment_reminder_due = django_filters.BooleanFilter(method="filter_payment_reminder_due")
    
    # Filtro para notificación de segundo pago
    second_payment_notification_sent = django_filters.BooleanFilter(field_name="second_payment_notification_sent")
    
    # Filtros adicionales para documentos
    has_dni_documents = django_filters.BooleanFilter(method="filter_has_dni_documents")
    has_license_documents = django_filters.BooleanFilter(method="filter_has_license_documents")
    
    # Filtro para reservas con precios personalizados
    custom_daily_prices = django_filters.BooleanFilter(field_name="custom_daily_prices")
    
    # Filtros por rango de precios
    total_price_min = django_filters.NumberFilter(field_name="total_price", lookup_expr="gte")
    total_price_max = django_filters.NumberFilter(field_name="total_price", lookup_expr="lte")
    
    # Filtros por total pagado
    total_paid_min = django_filters.NumberFilter(field_name="total_paid", lookup_expr="gte")
    total_paid_max = django_filters.NumberFilter(field_name="total_paid", lookup_expr="lte")
    
    # Filtro por método de pago de fianza
    deposit_payment_method = django_filters.CharFilter(field_name="deposit_payment_method")
    has_invoice = django_filters.BooleanFilter(method="filter_has_invoice")
    invoice_status = django_filters.CharFilter(method="filter_invoice_status")

    def filter_has_invoice(self, queryset, name, value):
        """Filtra reservas según la existencia de facturas activas (centrales o de delegación)."""
        if value is None:
            return queryset

        active_delegation_statuses = [
            DelegationInvoice.STATUS_DRAFT,
            DelegationInvoice.STATUS_ISSUED,
            DelegationInvoice.STATUS_PAID,
        ]
        active_central_statuses = [
            Invoice.STATUS_UNPAID,
            Invoice.STATUS_PAID,
            Invoice.STATUS_CREDIT_NOTE,
        ]

        has_active_invoice_q = Q(delegation_invoices__status__in=active_delegation_statuses) | Q(
            invoices__status__in=active_central_statuses
        )

        if value:
            return queryset.filter(has_active_invoice_q).distinct()

        return queryset.exclude(has_active_invoice_q).distinct()

    def filter_invoice_status(self, queryset, name, value):
        """
        Filtra reservas por el estado de sus facturas de delegación.
        """
        if not value:
            return queryset

        if value == "not_invoiced":
            # Reservas sin facturas O solo con facturas canceladas
            return queryset.filter(
                Q(delegation_invoices__isnull=True) |
                ~Q(delegation_invoices__status__in=['draft', 'issued', 'paid'])
            ).distinct()

        valid_statuses = {choice[0] for choice in DelegationInvoice.STATUS_CHOICES}
        if value not in valid_statuses:
            return queryset.none()

        return queryset.filter(delegation_invoices__status=value).distinct()

    def filter_user(self, queryset, name, value):
        # Si es un número, también buscar por ID y old_id
        if value.isdigit():
            return queryset.filter(
                Q(user__id=value) |
                Q(user__old_id=value) |
                Q(user__email__icontains=value) |
                Q(user__first_name__icontains=value) |
                Q(user__last_name__icontains=value) |
                Q(user__telefono__icontains=value) |
                Q(driver_name__icontains=value) |
                Q(name_conductor__icontains=value)
            )
        else:
            return queryset.filter(
                Q(user__email__icontains=value) |
                Q(user__first_name__icontains=value) |
                Q(user__last_name__icontains=value) |
                Q(user__telefono__icontains=value) |
                Q(driver_name__icontains=value) |
                Q(name_conductor__icontains=value)
            )

    def filter_payment_reminder_due(self, queryset, name, value):
        """
        Filtro para reservas que necesitan recordatorio de segundo pago.
        """
        if value:
            completed_reservation_payments_q = (
                Q(payments__status='completed')
                & ~Q(payments__notes__icontains='fianza')
                & ~Q(payments__payment_method__in=['redsys_preauth', 'redsys_confirm'])
            )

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
                total_paid_completed=Coalesce(
                    Sum('payments__amount', filter=completed_reservation_payments_q),
                    Decimal('0.00')
                ),
                total_extras=Coalesce(
                    Subquery(extras_total_subquery),
                    Decimal('0.00')
                ),
            ).annotate(
                total_with_extras_value=ExpressionWrapper(
                    F('total_price') + F('total_extras'),
                    output_field=DecimalField(max_digits=10, decimal_places=2)
                )
            )

            return queryset.filter(
                # Solo reservas donde el total pagado es menor que el precio total con extras
                total_paid_completed__lt=F('total_with_extras_value'),
                total_paid__lt=F('total_with_extras_value'),
                # Debe tener usuario con email
                user__isnull=False
            ).exclude(user__email__exact='')
        return queryset

    def filter_has_dni_documents(self, queryset, name, value):
        """
        Filtro para reservas que tienen documentos de DNI subidos.
        """
        if value:
            return queryset.filter(
                Q(dni_front_image_url__isnull=False, dni_front_image_url__gt='') |
                Q(dni_back_image_url__isnull=False, dni_back_image_url__gt='')
            )
        else:
            return queryset.filter(
                Q(dni_front_image_url__isnull=True) | Q(dni_front_image_url='')
            ).filter(
                Q(dni_back_image_url__isnull=True) | Q(dni_back_image_url='')
            )

    def filter_has_license_documents(self, queryset, name, value):
        """
        Filtro para reservas que tienen documentos de carnet de conducir subidos.
        """
        if value:
            return queryset.filter(
                Q(license_front_image_url__isnull=False, license_front_image_url__gt='') |
                Q(license_back_image_url__isnull=False, license_back_image_url__gt='') |
                Q(license_image_url__isnull=False, license_image_url__gt='')
            )
        else:
            return queryset.filter(
                Q(license_front_image_url__isnull=True) | Q(license_front_image_url='')
            ).filter(
                Q(license_back_image_url__isnull=True) | Q(license_back_image_url='')
            ).filter(
                Q(license_image_url__isnull=True) | Q(license_image_url='')
            )

    def filter_datos_cliente_enviados(self, queryset, name, value):
        """
        Filtro personalizado para datos_cliente_enviados.
        Cuando value=True, devuelve reservas que tienen datos completos del conductor
        (nombre, DNI y dirección). Cuando value=False, devuelve las que no cumplen
        con la información mínima.
        """
        driver_name_q = (
            Q(driver_name__isnull=False, driver_name__gt='') |
            Q(name_conductor__isnull=False, name_conductor__gt='')
        )
        dni_q = Q(dni_conductor__isnull=False, dni_conductor__gt='')
        address_q = (
            Q(driver_address__isnull=False, driver_address__gt='') |
            (
                Q(driver_city__isnull=False, driver_city__gt='') &
                Q(driver_province__isnull=False, driver_province__gt='') &
                Q(driver_postal_code__isnull=False, driver_postal_code__gt='')
            )
        )

        client_data_q = driver_name_q & dni_q & address_q

        if value:
            return queryset.exclude(client_data_q)
        return queryset.filter(client_data_q)

    class Meta:
        model = Reservation
        fields = [
            'start_date', 'end_date', 'start_date_from', 'start_date_to',
            'end_date_from', 'end_date_to', 'created_from', 'created_to',
            'vehicle', 'status', 'user', 'code', 'delegation',
            'deposit_paid', 'deposit_returned', 'deposit_status', 'season_type',
            'datos_cliente_enviados', 'correo_enviado', 'comentarios_enviados',
            'send_update_email', 'send_cancel_email', 'send_finish_email', 'send_payment_reminder',
            'payment_reminder_due', 'second_payment_notification_sent',
            'has_dni_documents', 'has_license_documents', 'custom_daily_prices',
            'total_price_min', 'total_price_max', 'total_paid_min', 'total_paid_max',
            'deposit_payment_method', 'has_invoice', 'invoice_status'
        ]
