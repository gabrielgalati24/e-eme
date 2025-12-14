from rest_framework import serializers
from django.db import transaction
from decimal import Decimal
from django.utils import timezone
from django.conf import settings

from .models import Invoice, InvoiceItem, DelegationInvoice, DelegationInvoiceItem
from apps.reservations.models import Reservation

class InvoiceItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = ['id', 'description', 'quantity', 'unit_price', 'total']
        read_only_fields = ['total']

class ReservationForInvoiceSerializer(serializers.ModelSerializer):
    """
    Simplified reservation serializer for nesting within invoices.
    """
    vehicle_name = serializers.CharField(source='vehicle.name', read_only=True)
    
    class Meta:
        model = Reservation
        fields = ['id', 'code', 'total_price', 'start_date', 'end_date', 'vehicle_name', 'status']

class ReservationPreviewSerializer(serializers.Serializer):
    reservation_ids = serializers.ListField(
        child=serializers.IntegerField(),
        help_text="A list of reservation IDs to include in the preview."
    )

class CustomerInvoiceSerializer(serializers.Serializer):
    """
    Serializer for creating a direct-to-customer invoice from a single reservation.
    """
    reservation_id = serializers.IntegerField(
        required=True,
        help_text="The ID of the reservation to create an invoice for."
    )

class InvoiceSerializer(serializers.ModelSerializer):
    reservation_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=True
    )
    reservations = ReservationForInvoiceSerializer(many=True, read_only=True)
    items = InvoiceItemSerializer(many=True, read_only=True)
    delegation_name = serializers.CharField(source='delegation.name', read_only=True)
    
    # Nuevos campos calculados
    reservation_count = serializers.SerializerMethodField()
    total_reservations_amount = serializers.SerializerMethodField()
    commission_base = serializers.SerializerMethodField()
    commission_vat = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            'id',
            'status',
            'reservations',
            'reservation_ids',
            'delegation_name',
            'customer_name',
            'customer_email',
            'total_price',
            'reservation_count',
            'total_reservations_amount',
            'commission_base',
            'commission_vat',
            'commission_rate',
            'commission_amount',
            'vat_rate',
            'vat_amount',
            'final_price',
            'invoice_number',
            'issue_date',  # Ahora es editable
            'due_date',
            'pdf_url',
            'items',
            'original_invoice'
        ]
        read_only_fields = [
            'id', 'status', 'created_at', 'customer_name', 'customer_email', 'total_price',
            'commission_rate', 'commission_amount', 'final_price', 'original_invoice',
            'reservation_count', 'total_reservations_amount', 'commission_base', 'commission_vat',
            'invoice_number'  # El número se genera automáticamente
        ]

    def get_reservation_count(self, obj):
        return obj.reservations.count()

    def get_total_reservations_amount(self, obj):
        total = sum(r.total_price for r in obj.reservations.all())
        return str(total)

    def get_commission_base(self, obj):
        # La comisión base es commission_amount (que ya es base)
        return str(obj.commission_amount)

    def get_commission_vat(self, obj):
        # El IVA de la comisión es vat_amount
        return str(obj.vat_amount)
    
    def validate_issue_date(self, value):
        """Valida que la fecha de emisión no sea anterior a la última factura."""
        if not value:
            return value  # Si es None, se validará en validate() como required
        
        from datetime import timedelta
        from apps.settings.models import CompanySetting
        
        settings = CompanySetting.get_solo()
        
        if settings.commission_invoice_last_date:
            # Calcular el día anterior a la última fecha
            day_before_last = settings.commission_invoice_last_date - timedelta(days=1)
            
            if value <= day_before_last:
                raise serializers.ValidationError(
                    f"No se puede crear una factura con fecha anterior al {settings.commission_invoice_last_date}. "
                    f"La última factura fue emitida el {settings.commission_invoice_last_date}."
                )
        
        return value

    def create(self, validated_data):
        reservation_ids = validated_data.pop('reservation_ids', [])
        if not reservation_ids:
            raise serializers.ValidationError({
                'reservation_ids': 'Debes seleccionar al menos una reserva para generar la factura.'
            })

        unique_ids = list(dict.fromkeys(reservation_ids))
        reservations = Reservation.objects.filter(id__in=unique_ids).select_related('vehicle__delegation', 'user')

        if not reservations:
            raise serializers.ValidationError({
                'reservation_ids': 'No se encontraron reservas con los IDs proporcionados.'
            })

        if reservations.count() != len(unique_ids):
            found_ids = set(reservations.values_list('id', flat=True))
            missing_ids = sorted(set(unique_ids) - found_ids)
            raise serializers.ValidationError({
                'reservation_ids': f'Algunas reservas no existen o no tienes acceso: {missing_ids}'
            })

        first_reservation = reservations[0]
        delegation = getattr(first_reservation.vehicle, 'delegation', None)
        if not delegation:
            raise serializers.ValidationError('Las reservas seleccionadas deben pertenecer a una delegación válida.')

        if any(r.vehicle.delegation_id != delegation.id for r in reservations):
            raise serializers.ValidationError('Todas las reservas deben pertenecer a la misma delegación.')

        total_price = sum((r.total_price for r in reservations), Decimal('0.00'))

        customer_name = delegation.razon_social or delegation.name or f'Delegación {delegation.id}'
        fallback_email = getattr(settings, 'DEFAULT_BILLING_EMAIL', None) or getattr(settings, 'DEFAULT_FROM_EMAIL', 'facturacion@e-vans.es')
        customer_email = delegation.email or fallback_email

        commission_rate = validated_data.get('commission_rate') or delegation.comision or Decimal('20.00')
        vat_rate = validated_data.get('vat_rate') or Decimal('21.00')

        commission_amount = total_price * (commission_rate / 100)
        vat_amount = commission_amount * (vat_rate / 100)
        
        # Obtener issue_date del validated_data o usar fecha actual
        issue_date = validated_data.get('issue_date')
        if not issue_date:
            from django.utils import timezone
            issue_date = timezone.now().date()

        validated_data.update({
            'delegation': delegation,
            'customer_name': customer_name,
            'customer_email': customer_email,
            'total_price': total_price,
            'commission_rate': commission_rate,
            'commission_amount': commission_amount,
            'vat_rate': vat_rate,
            'vat_amount': vat_amount,
            'final_price': commission_amount + vat_amount,
            'issue_date': issue_date,
        })

        with transaction.atomic():
            invoice = Invoice.objects.create(**validated_data)
            invoice.reservations.set(reservations)
            
            # Generar número de factura usando CompanySettings
            from apps.settings.models import CompanySetting
            company_settings = CompanySetting.get_solo()
            invoice.invoice_number = company_settings.update_commission_invoice_control(issue_date)
            invoice.save(update_fields=['invoice_number'])

            return invoice



class DelegationInvoiceItemSerializer(serializers.ModelSerializer):
    """Serializer para los items de una factura de delegación."""
    total = serializers.DecimalField(max_digits=10, decimal_places=2, read_only=True)
    
    class Meta:
        model = DelegationInvoiceItem
        fields = ['id', 'description', 'quantity', 'unit_price', 'total', 'extra']
        read_only_fields = ['id', 'total']


class DelegationInvoiceSerializer(serializers.ModelSerializer):
    """Serializer completo para las facturas de delegación."""
    items = DelegationInvoiceItemSerializer(many=True, read_only=True)
    delegation_name = serializers.CharField(source='delegation.name', read_only=True)
    reservation_code = serializers.CharField(source='reservation.code', read_only=True)
    vehicle_model = serializers.CharField(source='reservation.vehicle.vehicle_model', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    
    class Meta:
        model = DelegationInvoice
        fields = [
            'id',
            'invoice_number',
            'reservation',
            'reservation_code',
            'vehicle_model',
            'delegation',
            'delegation_name',
            'status',
            'customer_name',
            'customer_dni',
            'customer_email',
            'customer_address',
            'issue_date',
            'due_date',
            'payment_date',
            'subtotal',
            'vat_percentage',
            'vat_amount',
            'total',
            'notes',
            'payment_method',
            'pdf_url',
            'created_at',
            'updated_at',
            'created_by',
            'created_by_name',
            'items'
        ]
        read_only_fields = [
            'id',
            'invoice_number',
            'subtotal',
            'vat_amount',
            'total',
            'created_at',
            'updated_at',
            'pdf_url'
        ]
    
    def get_created_by_name(self, obj):
        """Obtiene el nombre del usuario que creó la factura."""
        if obj.created_by:
            return f"{obj.created_by.first_name} {obj.created_by.last_name}".strip() or obj.created_by.email
        return None


class CreateDelegationInvoiceSerializer(serializers.Serializer):
    """Serializer para crear una factura de delegación desde una reserva."""
    reservation_id = serializers.IntegerField(required=True)
    issue_date = serializers.DateField(required=True)  # AHORA ES OBLIGATORIO
    due_date = serializers.DateField(required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    payment_method = serializers.CharField(required=False, allow_blank=True)
    vat_percentage = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        required=False,
        help_text="Porcentaje de IVA (por defecto 21%)"
    )
    
    def validate_reservation_id(self, value):
        """Valida que la reserva existe y pertenece a una delegación."""
        try:
            reservation = Reservation.objects.select_related(
                'user', 'vehicle__delegation'
            ).get(id=value)
        except Reservation.DoesNotExist:
            raise serializers.ValidationError(f"La reserva con ID {value} no existe.")
        
        if not reservation.vehicle or not reservation.vehicle.delegation:
            raise serializers.ValidationError(
                "La reserva no tiene un vehículo o delegación asociada."
            )
        
        return value
    
    def validate_issue_date(self, value):
        """Valida que la fecha de emisión no sea anterior a la última factura."""
        from datetime import timedelta
        
        # Obtener la reserva para acceder a la delegación
        reservation_id = self.initial_data.get('reservation_id')
        if not reservation_id:
            return value
        
        try:
            reservation = Reservation.objects.select_related('vehicle__delegation').get(id=reservation_id)
            delegation = reservation.vehicle.delegation
        except Reservation.DoesNotExist:
            return value
        
        # Obtener el control de facturación de la delegación
        from .models import DelegationInvoiceControl
        try:
            control = DelegationInvoiceControl.objects.get(delegation=delegation)
            
            # Validar: no permitir fechas anteriores al día previo
            # Si es el mismo día, está permitido
            if control.last_issue_date:
                # Calcular el día anterior a la última fecha
                day_before_last = control.last_issue_date - timedelta(days=1)
                
                if value <= day_before_last:
                    raise serializers.ValidationError(
                        f"No se puede crear una factura con fecha anterior al {control.last_issue_date}. "
                        f"La última factura fue emitida el {control.last_issue_date}."
                    )
        except DelegationInvoiceControl.DoesNotExist:
            # Si no existe control, es la primera factura, permitir cualquier fecha
            pass
        
        return value

    
    def create(self, validated_data):
        """Crea una factura de delegación basada en los datos de la reserva."""
        reservation_id = validated_data['reservation_id']
        user = self.context['request'].user
        
        # Obtener la reserva con sus relaciones
        reservation = Reservation.objects.select_related(
            'user', 'vehicle__delegation'
        ).prefetch_related('reservation_extras').get(id=reservation_id)
        
        delegation = reservation.vehicle.delegation
        
        # Verificar que el usuario tiene permisos sobre esta delegación
        if user.role == 'delegation' and user.delegation != delegation:
            raise serializers.ValidationError(
                "No tienes permisos para crear facturas de esta delegación."
            )
        
        # Obtener datos del cliente de la reserva
        customer_name = reservation.billing_name or (
            f"{reservation.user.first_name} {reservation.user.last_name}".strip()
            if reservation.user else "Cliente"
        )
        customer_dni = reservation.billing_dni or reservation.invoice_holder_dni
        customer_email = reservation.user.email if reservation.user else ""
        customer_address = reservation.billing_address or reservation.driver_address
        
        # Fechas
        issue_date = validated_data['issue_date']  # Ya no tiene default, es obligatorio
        due_date = validated_data.get('due_date')

        
        # IVA - Siempre usar el de la delegación
        vat_percentage = delegation.client_vat_percentage
        if vat_percentage is None:
            vat_percentage = Decimal('21.00')
        
        with transaction.atomic():
            # Crear la factura
            invoice = DelegationInvoice.objects.create(
                reservation=reservation,
                delegation=delegation,
                status=DelegationInvoice.STATUS_DRAFT,
                customer_name=customer_name,
                customer_dni=customer_dni,
                customer_email=customer_email,
                customer_address=customer_address,
                issue_date=issue_date,
                due_date=due_date,
                vat_percentage=vat_percentage,
                notes=validated_data.get('notes', ''),
                payment_method=validated_data.get('payment_method', ''),
                created_by=user
            )
            
            # Crear item para el alquiler base
            start = reservation.start_date
            end = reservation.end_date
            days = (end - start).days + 1  # +1 to include both start and end dates
            
            DelegationInvoiceItem.objects.create(
                invoice=invoice,
                description=f"Alquiler {reservation.vehicle.vehicle_model} ({start} al {end}) - {days} días",
                quantity=days,
                unit_price=reservation.daily_price if reservation.daily_price > 0 else (reservation.total_price / days if days > 0 else reservation.total_price)
            )
            
            # Crear items para los extras
            for extra in reservation.reservation_extras.all():
                DelegationInvoiceItem.objects.create(
                    invoice=invoice,
                    description=extra.nombre,
                    quantity=1,
                    unit_price=extra.precio,
                    extra=extra
                )
            
            # Aplicar descuentos si existen
            if reservation.discount_amount > 0:
                DelegationInvoiceItem.objects.create(
                    invoice=invoice,
                    description=f"Descuento cupón: {reservation.discount_coupon_code}",
                    quantity=1,
                    unit_price=-reservation.discount_amount
                )
            
            if reservation.discount_amount_manual > 0:
                DelegationInvoiceItem.objects.create(
                    invoice=invoice,
                    description="Descuento manual",
                    quantity=1,
                    unit_price=-reservation.discount_amount_manual
                )
            
            # Calcular totales
            invoice.calculate_totals()
            invoice.save()
        
        return invoice


class UpdateDelegationInvoiceSerializer(serializers.ModelSerializer):
    """Serializer para actualizar una factura de delegación."""
    
    class Meta:
        model = DelegationInvoice
        fields = [
            'status',
            'customer_name',
            'customer_dni',
            'customer_email',
            'customer_address',
            'invoice_number',  # Ahora es editable
            'issue_date',  # Ahora es editable
            'due_date',
            'payment_date',
            'vat_percentage',
            'notes',
            'payment_method'
        ]
    
    def validate_issue_date(self, value):
        """Valida que la nueva fecha de emisión sea válida."""
        from datetime import timedelta
        from .models import DelegationInvoiceControl
        
        instance = self.instance
        delegation = instance.delegation
        
        # Si la fecha no cambió, permitir
        if instance.issue_date == value:
            return value
        
        # Obtener el control de facturación
        try:
            control = DelegationInvoiceControl.objects.get(delegation=delegation)
            
            if control.last_issue_date:
                day_before_last = control.last_issue_date - timedelta(days=1)
                
                if value <= day_before_last:
                    raise serializers.ValidationError(
                        f"No se puede cambiar a una fecha anterior al {control.last_issue_date}. "
                        f"La última factura fue emitida el {control.last_issue_date}."
                    )
        except DelegationInvoiceControl.DoesNotExist:
            pass
        
        return value

    
    def update(self, instance, validated_data):
        """Actualiza la factura y recalcula los totales si cambia el IVA."""
        old_vat = instance.vat_percentage
        
        # Actualizar campos
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        
        # Recalcular si cambió el IVA
        if 'vat_percentage' in validated_data and old_vat != validated_data['vat_percentage']:
            instance.calculate_totals()
        
        instance.save()
        return instance


# ==================== DEPOSIT INVOICE SERIALIZERS ====================

class DepositInvoiceSerializer(serializers.ModelSerializer):
    """Serializer completo para recibos de fianza."""
    delegation_name = serializers.CharField(source='delegation.name', read_only=True)
    reservation_code = serializers.CharField(source='reservation.code', read_only=True)
    vehicle_model = serializers.CharField(source='reservation.vehicle.vehicle_model', read_only=True)
    created_by_name = serializers.SerializerMethodField()
    
    class Meta:
        from .models import DepositInvoice
        model = DepositInvoice
        fields = [
            'id',
            'invoice_number',
            'reservation',
            'reservation_code',
            'vehicle_model',
            'delegation',
            'delegation_name',
            'payment',
            'status',
            'customer_name',
            'customer_dni',
            'customer_email',
            'customer_address',
            'issue_date',
            'payment_date',
            'deposit_amount',
            'retained_amount',
            'returned_amount',
            'retention_reason',
            'notes',
            'pdf_url',
            'created_at',
            'updated_at',
            'created_by',
            'created_by_name'
        ]
        read_only_fields = [
            'id',
            'invoice_number',
            'returned_amount',
            'created_at',
            'updated_at',
            'pdf_url'
        ]
    
    def get_created_by_name(self, obj):
        """Obtiene el nombre del usuario que creó el recibo."""
        if obj.created_by:
            return f"{obj.created_by.first_name} {obj.created_by.last_name}".strip() or obj.created_by.email
        return None


class CreateDepositInvoiceSerializer(serializers.Serializer):
    """Serializer para crear un recibo de fianza desde una reserva."""
    reservation_id = serializers.IntegerField(required=True)
    issue_date = serializers.DateField(required=False)
    notes = serializers.CharField(required=False, allow_blank=True)
    
    def validate_reservation_id(self, value):
        """Valida que la reserva existe y tiene fianza retenida."""
        try:
            reservation = Reservation.objects.select_related(
                'user', 'vehicle__delegation'
            ).get(id=value)
        except Reservation.DoesNotExist:
            raise serializers.ValidationError(f"La reserva con ID {value} no existe.")
        
        # Validar que la reserva tiene fianza retenida
        if not reservation.deposit_returned:
            raise serializers.ValidationError(
                "La fianza de esta reserva aún no ha sido procesada (devuelta o retenida)."
            )
        
        if reservation.deposit_retained_amount <= 0:
            raise serializers.ValidationError(
                "Esta reserva no tiene importe retenido de fianza."
            )
        
        # Validar que no existe ya un recibo para esta reserva
        from .models import DepositInvoice
        if DepositInvoice.objects.filter(reservation_id=value).exists():
            raise serializers.ValidationError(
                "Ya existe un recibo de fianza para esta reserva."
            )
        
        if not reservation.vehicle or not reservation.vehicle.delegation:
            raise serializers.ValidationError(
                "La reserva no tiene un vehículo o delegación asociada."
            )
        
        return value
    
    def create(self, validated_data):
        """Crea un recibo de fianza basado en los datos de la reserva."""
        from .models import DepositInvoice
        from apps.reservations.models import ReservationPayment
        
        reservation_id = validated_data['reservation_id']
        user = self.context['request'].user
        
        # Obtener la reserva con sus relaciones
        reservation = Reservation.objects.select_related(
            'user', 'vehicle__delegation'
        ).get(id=reservation_id)
        
        delegation = reservation.vehicle.delegation
        
        # Verificar que el usuario tiene permisos sobre esta delegación
        if user.role == 'delegation' and user.delegation != delegation:
            raise serializers.ValidationError(
                "No tienes permisos para crear recibos de esta delegación."
            )
        
        # Buscar el pago de confirmación de fianza
        confirm_payment = ReservationPayment.objects.filter(
            reservation=reservation,
            payment_method='redsys_confirm',
            status='completed'
        ).first()
        
        # Obtener datos del cliente de la reserva
        customer_name = reservation.billing_name or (
            f"{reservation.user.first_name} {reservation.user.last_name}".strip()
            if reservation.user else "Cliente"
        )
        customer_dni = reservation.billing_dni or reservation.invoice_holder_dni
        customer_email = reservation.user.email if reservation.user else ""
        customer_address = reservation.billing_address or reservation.driver_address
        
        # Fechas
        issue_date = validated_data.get('issue_date', timezone.now().date())
        payment_date = confirm_payment.payment_date if confirm_payment else reservation.deposit_returned_date
        
        # Crear el recibo
        invoice = DepositInvoice.objects.create(
            reservation=reservation,
            delegation=delegation,
            payment=confirm_payment,
            status=DepositInvoice.STATUS_DRAFT,
            customer_name=customer_name,
            customer_dni=customer_dni,
            customer_email=customer_email,
            customer_address=customer_address,
            issue_date=issue_date,
            payment_date=payment_date,
            deposit_amount=reservation.deposit_amount,
            retained_amount=reservation.deposit_retained_amount,
            retention_reason=reservation.deposit_retention_reason or "Retención de fianza",
            notes=validated_data.get('notes', ''),
            created_by=user
        )
        
        return invoice


class UpdateDepositInvoiceSerializer(serializers.ModelSerializer):
    """Serializer para actualizar un recibo de fianza."""
    
    class Meta:
        from .models import DepositInvoice
        model = DepositInvoice
        fields = [
            'status',
            'customer_name',
            'customer_dni',
            'customer_email',
            'customer_address',
            'issue_date',
            'payment_date',
            'retention_reason',
            'notes'
        ]
    
    def update(self, instance, validated_data):
        """Actualiza el recibo."""
        # Actualizar campos
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        
        instance.save()
        return instance

