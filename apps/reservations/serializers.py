from rest_framework import serializers
from django.utils import timezone
from datetime import datetime, timedelta
from django.contrib.auth import get_user_model
from decimal import Decimal

from .models import Reservation, SeasonPeriod, Fianza, EmailDelegacion, EmailUser, ReservationExtra, ReservationDailyPrice, ReservationPayment, ReservationPdf, NotificationConfig, DiscountCoupon
from apps.products.models import Vehicle, VehicleBlockedDate
from apps.products.serializers import VehicleSerializer, VehicleImageSerializer
from apps.users.serializers import CustomUserSerializer
from apps.delegation.models import Delegation, Extra
from apps.delegation.serializers import ExtraSerializer

User = get_user_model()


class UserEmailOrIdField(serializers.Field):
    def to_internal_value(self, data):
        try:
            # Intenta convertir el valor a entero (caso ID)
            user_id = int(data)
            user = User.objects.get(pk=user_id)
        except ValueError:
            # Si no es número, tratarlo como email
            try:
                user = User.objects.get(email=data)
            except User.DoesNotExist:
                raise serializers.ValidationError(
                    "No se encontró usuario con ese email."
                )
        except User.DoesNotExist:
            raise serializers.ValidationError("No se encontró usuario con ese ID.")
        return user

    def to_representation(self, value):
        # Devuelve el email del usuario
        return value.email


class ReservationExtraSerializer(serializers.ModelSerializer):
    extra_id = serializers.PrimaryKeyRelatedField(
        queryset=Extra.objects.all(), source='extra', write_only=True, required=False
    )
    # Permitir que nombre, descripcion y precio sean editables
    nombre = serializers.CharField(required=False)
    descripcion = serializers.CharField(required=False, allow_blank=True)
    precio = serializers.DecimalField(max_digits=10, decimal_places=2, required=False)
    
    class Meta:
        model = ReservationExtra
        fields = ['id', 'extra', 'extra_id', 'nombre', 'descripcion', 'precio']
        read_only_fields = ['id']
    
    def validate(self, data):
        """
        Validar que si se proporciona extra_id, se copien automáticamente los datos del extra,
        pero permitir que se sobrescriban con valores personalizados.
        """
        # Si se proporciona un extra_id (nuevo extra), copiar sus datos como base
        if 'extra' in data and data['extra']:
            extra = data['extra']
            # Solo establecer los valores si no se proporcionaron explícitamente
            if 'nombre' not in data or not data['nombre']:
                data['nombre'] = extra.nombre
            if 'descripcion' not in data:
                data['descripcion'] = extra.descripcion
            if 'precio' not in data:
                data['precio'] = extra.precio
        
        # Para actualizaciones, asegurar que al menos los campos requeridos estén presentes
        instance = getattr(self, 'instance', None)
        if instance:
            # Si es una actualización, mantener valores existentes si no se proporcionan nuevos
            if 'nombre' not in data:
                data['nombre'] = instance.nombre
            if 'precio' not in data:
                data['precio'] = instance.precio
        
        # Validar que el precio sea positivo
        if 'precio' in data and data['precio'] <= 0:
            raise serializers.ValidationError({"precio": "El precio debe ser mayor que cero."})
        
        return data
    
    def to_representation(self, instance):
        representation = super().to_representation(instance)
        # Agregamos los datos del extra original para referencia
        representation['extra_original'] = {
            'id': instance.extra.id,
            'nombre': instance.extra.nombre,
            'precio': float(instance.extra.precio)
        }
        # Indicar si el precio fue personalizado
        representation['precio_personalizado'] = float(instance.precio) != float(instance.extra.precio)
        return representation


class ReservationDailyPriceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReservationDailyPrice
        fields = ['id', 'date', 'price']
        read_only_fields = ['id']


class ReservationPaymentSerializer(serializers.ModelSerializer):
    """
    Serializer para los pagos asociados a una reserva.
    """
    source_display = serializers.CharField(source='get_source_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)

    class Meta:
        model = ReservationPayment
        fields = [
            'id', 
            'reservation', 
            'amount', 
            'payment_date', 
            'source', 
            'source_display',
            'payment_method',
            'status',
            'status_display',
            'transaction_id',
            'notes', 
            'created_at'
        ]
        read_only_fields = ['id', 'created_at', 'source_display', 'status_display']

    def validate(self, data):
        """
        Validar que el importe sea positivo si no es una cancelación.
        """
        # Permitir importe cero o negativo si el estado es 'cancelled' o el método es de cancelación
        is_cancellation = (data.get('status') == 'cancelled' or 
                           (data.get('payment_method') and 'cancel' in data.get('payment_method')))
        
        if not is_cancellation and data.get('amount', 0) <= 0:
            raise serializers.ValidationError({"amount": "El importe debe ser mayor que cero para este tipo de operación."})
        return data


class DiscountCouponSerializer(serializers.ModelSerializer):
    """
    Serializer para el modelo DiscountCoupon (Cupones de Descuento)
    """
    delegations = serializers.PrimaryKeyRelatedField(
        queryset=Delegation.objects.all(),
        many=True,
        required=False
    )
    delegation_names = serializers.SerializerMethodField(read_only=True)
    
    seasons = serializers.PrimaryKeyRelatedField(
        queryset=SeasonPeriod.objects.all(),
        many=True,
        required=False
    )
    season_names = serializers.SerializerMethodField(read_only=True)
    conditions_of_use = serializers.CharField(
        max_length=50,
        required=False,
        allow_blank=True,
        allow_null=True
    )
    usage_conditions = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = DiscountCoupon
        fields = [
            'id',
            'code',
            'name',
            'description',
            'conditions_of_use',
            'usage_conditions',
            'discount_percentage',
            'coupon_type',
            'max_uses',
            'current_uses',
            'is_active',
            'delegations',
            'delegation_names',
            'seasons',
            'season_names',
            'valid_from',
            'valid_until',
            'booking_valid_from',
            'booking_valid_until',
            'travel_start_date',
            'travel_end_date',
            'applicable_vehicle_seasons',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at', 'delegation_names', 'season_names', 'current_uses']
    
    def get_delegation_names(self, obj):
        """
        Retorna los nombres de las delegaciones asociadas
        """
        return [delegation.name for delegation in obj.delegations.all()]
    
    def get_season_names(self, obj):
        """
        Retorna información de las temporadas asociadas
        """
        return [
            {
                'id': season.id,
                'season_type': season.season_type,
                'season_display': season.get_season_type_display(),
                'start_date': season.start_date,
                'end_date': season.end_date
            }
            for season in obj.seasons.all()
        ]
    
    def get_usage_conditions(self, obj):
        return obj.conditions_of_use

    def to_internal_value(self, data):
        mutable_data = data.copy() if hasattr(data, 'copy') else dict(data)

        if hasattr(mutable_data, 'dict'):
            mutable_data = mutable_data.dict()

        if 'usage_conditions' in mutable_data and 'conditions_of_use' not in mutable_data:
            mutable_data['conditions_of_use'] = mutable_data['usage_conditions']

        if 'usage_conditions' in mutable_data:
            mutable_data.pop('usage_conditions', None)

        return super().to_internal_value(mutable_data)

    def validate_code(self, value):
        """
        Validar que el código tenga 6 caracteres alfanuméricos
        """
        value = value.upper()
        if len(value) != 6:
            raise serializers.ValidationError("El código debe tener exactamente 6 caracteres.")
        if not value.isalnum():
            raise serializers.ValidationError("El código solo puede contener letras y números.")
        return value
    
    def validate(self, data):
        """
        Validaciones adicionales del serializer
        """
        # Validar que el descuento esté en el rango correcto
        discount = data.get('discount_percentage')
        if discount and (discount <= 0 or discount > 100):
            raise serializers.ValidationError({
                "discount_percentage": "El descuento debe estar entre 0.01 y 100."
            })
        
        # Validar coherencia de fechas de validez
        valid_from = data.get('valid_from')
        valid_until = data.get('valid_until')
        
        if valid_from and valid_until:
            if valid_from > valid_until:
                raise serializers.ValidationError({
                    "valid_until": "La fecha de fin debe ser posterior a la fecha de inicio."
                })
        elif (valid_from and not valid_until) or (not valid_from and valid_until):
            raise serializers.ValidationError({
                "valid_from": "Las fechas de validez deben estar ambas rellenas o ambas vacías."
            })
        
        # Validar coherencia de fechas de reserva
        res_start = data.get('reservation_start_date')
        res_end = data.get('reservation_end_date')
        
        if res_start and res_end:
            if res_start > res_end:
                raise serializers.ValidationError({
                    "reservation_end_date": "La fecha de fin debe ser posterior a la fecha de inicio."
                })
        elif (res_start and not res_end) or (not res_start and res_end):
            raise serializers.ValidationError({
                "reservation_start_date": "Las fechas de reserva deben estar ambas rellenas o ambas vacías."
            })
        
        return data


class ValidateCouponSerializer(serializers.Serializer):
    """
    Serializer para validar un cupón de descuento para una reserva específica
    """
    code = serializers.CharField(
        max_length=6,
        required=True,
        help_text="Código del cupón"
    )
    start_date = serializers.DateField(
        required=True,
        help_text="Fecha de inicio de la reserva"
    )
    end_date = serializers.DateField(
        required=True,
        help_text="Fecha de fin de la reserva"
    )
    vehicle_id = serializers.IntegerField(
        required=True,
        help_text="ID del vehículo"
    )
    base_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=True,
        help_text="Precio base de la reserva"
    )
    
    def validate_code(self, value):
        """Convertir a mayúsculas"""
        return value.upper()
    
    def validate(self, data):
        """Validar que las fechas sean coherentes"""
        if data['start_date'] >= data['end_date']:
            raise serializers.ValidationError({
                "end_date": "La fecha de fin debe ser posterior a la fecha de inicio."
            })
        return data


class ApplyCouponResponseSerializer(serializers.Serializer):
    """
    Serializer para la respuesta de aplicación de cupón
    """
    valid = serializers.BooleanField(help_text="Si el cupón es válido")
    message = serializers.CharField(help_text="Mensaje descriptivo")
    discount_amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        help_text="Monto del descuento"
    )
    final_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        help_text="Precio final con descuento"
    )
    coupon_details = DiscountCouponSerializer(required=False, help_text="Detalles del cupón")


class ReservationSerializer(serializers.ModelSerializer):
    user_custom = UserEmailOrIdField(source="user", required=False)
    user_id = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(),
        source="user",
        required=False,
        write_only=True
    )
    vehicle = VehicleSerializer(read_only=True)
    vehicle_id = serializers.PrimaryKeyRelatedField(
        queryset=Vehicle.objects.all(), write_only=True, source="vehicle"
    )
    status = serializers.CharField()
    reservation_extras = ReservationExtraSerializer(many=True, required=False, read_only=True)
    extras = serializers.PrimaryKeyRelatedField(
        queryset=Extra.objects.all(), many=True, write_only=True, required=False
    )
    # Nuevo campo para manejar extras con precios personalizados
    extras_personalizados = ReservationExtraSerializer(many=True, write_only=True, required=False)
    
    # Campos para precios diarios
    daily_prices = ReservationDailyPriceSerializer(many=True, required=False)
    custom_daily_prices = serializers.BooleanField(required=False, default=False)

    # Campos de fianza
    deposit_amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False
    )
    deposit_payment_method = serializers.CharField(required=False)
    deposit_paid = serializers.BooleanField(required=False)
    deposit_paid_date = serializers.DateField(required=False, allow_null=True)
    deposit_returned = serializers.BooleanField(required=False)
    deposit_returned_date = serializers.DateField(required=False, allow_null=True)
    deposit_retained_amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False
    )
    deposit_retention_reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    deposit_invoice_generated = serializers.BooleanField(required=False)
    deposit_invoice_number = serializers.CharField(required=False, allow_blank=True)

    correo_enviado = serializers.BooleanField(required=False)
    datos_cliente_enviados = serializers.BooleanField(required=False)
    comentarios_enviados = serializers.BooleanField(required=False)

    # Campos para controlar el envío de correos
    send_update_email = serializers.BooleanField(required=False)
    send_cancel_email = serializers.BooleanField(required=False)
    send_finish_email = serializers.BooleanField(required=False)
    send_payment_reminder = serializers.BooleanField(required=False)

    # Campos para precios - ahora el daily_price es editable
    daily_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False
    )
    season_type = serializers.CharField(required=False, read_only=True)
    original_total_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, read_only=True
    )
    discount_amount = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, default=0.00
    )
    total_price = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False
    )
    
    # Campo calculado para el total incluyendo extras
    total_with_extras = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, read_only=True
    )

    # Asegurarnos que el serializador puede aceptar el nuevo campo
    second_payment_notification_sent = serializers.BooleanField(required=False)
    payment_pending = serializers.BooleanField(required=False)

    # Cambiar ImageField a FileField para permitir PDFs
    dni_front_image = serializers.FileField(
        write_only=True,
        required=False,
        allow_null=True,
        help_text="Imagen frontal o PDF del DNI.",
    )
    dni_back_image = serializers.FileField(
        write_only=True,
        required=False,
        allow_null=True,
        help_text="Imagen trasera o PDF del DNI.",
    )
    license_front_image = serializers.FileField(
        write_only=True,
        required=False,
        allow_null=True,
        help_text="Imagen frontal o PDF del carnet de conducir.",
    )
    license_back_image = serializers.FileField(
        write_only=True,
        required=False,
        allow_null=True,
        help_text="Imagen trasera o PDF del carnet de conducir.",
    )
    # Campo obsoleto, mantener por si acaso pero debería eliminarse
    license_image = serializers.FileField(
        write_only=True,
        required=False,
        allow_null=True,
        help_text="(Obsoleto) Archivo del carnet de conducir.",
    )

    # Asegurarse que driver_address está en los campos
    driver_last_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    # Campo alternativo para compatibilidad con frontend (mapea a driver_last_name)
    last_name_conductor = serializers.CharField(source='driver_last_name', required=False, allow_blank=True, allow_null=True)
    driver_address = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    driver_city = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    driver_province = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    driver_postal_code = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    driver_phone = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    
    # Campos de facturación
    billing_name = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    billing_dni = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    billing_address = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    billing_province = serializers.CharField(required=False, allow_blank=True, allow_null=True)
    billing_postal_code = serializers.CharField(required=False, allow_blank=True, allow_null=True)

    # Añadimos campo para los pagos
    payments = ReservationPaymentSerializer(many=True, read_only=True)
    
    # Campo calculado para el total pagado (anotado en queryset)
    total_paid = serializers.DecimalField(
        max_digits=10, decimal_places=2, read_only=True, required=False
    )
    
    # Campos para cupones de descuento
    discount_coupon_id = serializers.PrimaryKeyRelatedField(
        queryset=DiscountCoupon.objects.all(),
        source='discount_coupon',
        write_only=True,
        required=False,
        allow_null=True
    )
    discount_coupon_code_input = serializers.CharField(
        write_only=True,
        required=False,
        allow_null=True,
        allow_blank=True,
        help_text="Código del cupón a aplicar"
    )
    discount_coupon_details = DiscountCouponSerializer(source='discount_coupon', read_only=True)
    discount_coupon_code = serializers.CharField(read_only=True)

    class Meta:
        model = Reservation
        fields = [
            "id",
            "user",
            "user_id",
            "vehicle",
            "vehicle_id",
            "start_date",
            "end_date",
            "status",
            "created_at",
            "code",
            "deposit_amount",
            "deposit_payment_method",
            "deposit_paid",
            "deposit_paid_date",
            "deposit_returned",
            "deposit_returned_date",
            "deposit_retained_amount",
            "deposit_retention_reason",
            "deposit_invoice_generated",
            "deposit_invoice_number",
            "second_payment_notification_sent",
            "payment_pending",
            "license_image_url", # URL leída del modelo
            "dni_front_image_url", # URL leída del modelo
            "dni_back_image_url", # URL leída del modelo
            "license_front_image_url", # URL leída del modelo
            "license_back_image_url", # URL leída del modelo
            "license_expiry_date", # Fecha de caducidad de la licencia
            # Campos write_only para subida
            "license_image",
            "dni_front_image",
            "dni_back_image",
            "license_front_image",
            "license_back_image",
            "name_conductor",
            "dni_conductor",
            "driver_last_name",
            "last_name_conductor", # Campo alternativo para compatibilidad con frontend
            "driver_address", # Asegurar que está en fields
            "driver_city",
            "driver_province",
            "driver_postal_code",
            "driver_phone",
            "invoice_holder_name",
            "invoice_holder_dni",
            "billing_name",
            "billing_dni",
            "billing_address",
            "billing_province",
            "billing_postal_code",
            "correo_enviado",
            "datos_cliente_enviados",
            "comentarios_enviados",
            "comments",
            "user_custom",
            "daily_price",
            "season_type",
            "original_total_price",
            "discount_amount",
            "discount_amount_manual",
            "total_price",
            "total_with_extras",
            "custom_daily_prices",
            "daily_prices",
            "reservation_extras",
            "extras",
            "extras_personalizados",
            "payments",
            "total_paid",
            "send_update_email",
            "send_cancel_email",
            "send_finish_email",
            "send_payment_reminder",
            "discount_coupon_id",
            "discount_coupon_code_input",
            "discount_coupon_details",
            "discount_coupon_code",
        ]
        extra_kwargs = {
            "code": {"read_only": True},
        }

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        representation["user"] = CustomUserSerializer(instance.user).data
        
        # Asegurar que total_paid está presente (viene del queryset annotation)
        if 'total_paid' not in representation or representation['total_paid'] is None:
            # Si no está anotado, calcular manualmente
            from django.db.models import Sum, Q
            from decimal import Decimal
            
            total_paid = instance.payments.exclude(
                Q(notes__icontains='fianza') | 
                Q(payment_method__in=['redsys_preauth', 'redsys_confirm'])
            ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
            
            representation["total_paid"] = str(total_paid)
        
        # Calcular saldo pendiente
        from decimal import Decimal
        total_paid_value = Decimal(str(representation.get('total_paid', '0.00')))
        total_price_value = Decimal(str(instance.total_price))
        pending_amount = total_price_value - total_paid_value
        representation["pending_amount"] = str(max(Decimal('0.00'), pending_amount))
        
        return representation

    def to_internal_value(self, data):
        """
        Mapea el campo payment_method del frontend al campo deposit_payment_method del modelo
        """
        # Crear una copia mutable si es necesario
        if hasattr(data, '_mutable') and not data._mutable:
            data = data.copy()
        elif not hasattr(data, 'copy'):
            data = dict(data)
        
        # Si se envía payment_method desde el frontend, mapearlo a deposit_payment_method
        if 'payment_method' in data and 'deposit_payment_method' not in data:
            data['deposit_payment_method'] = data['payment_method']
            print(f"🔄 MAPEO: payment_method '{data['payment_method']}' -> deposit_payment_method")
        
        return super().to_internal_value(data)

    def validate(self, data):
        instance = getattr(self, "instance", None)

        # Si se crea una nueva reserva, se requieren start_date, end_date y vehicle.
        if instance is None:
            start_date = data.get("start_date")
            end_date = data.get("end_date")
            vehicle = data.get("vehicle")

            if start_date is None:
                raise serializers.ValidationError(
                    {"start_date": "La fecha de inicio es requerida."}
                )
            if end_date is None:
                raise serializers.ValidationError(
                    {"end_date": "La fecha de fin es requerida."}
                )
            if vehicle is None:
                raise serializers.ValidationError(
                    {"vehicle": "El vehículo es requerido."}
                )

            if isinstance(start_date, datetime):
                start_date = start_date.date()
            if isinstance(end_date, datetime):
                end_date = end_date.date()

            today = timezone.localdate()
            if start_date < today:
                raise serializers.ValidationError(
                    {"start_date": "La fecha de inicio no puede ser en el pasado."}
                )
            if start_date >= end_date:
                raise serializers.ValidationError(
                    {
                        "start_date": "La fecha de inicio debe ser anterior a la fecha de fin."
                    }
                )
                
            # Verificar superposición con otras reservas activas para nuevas reservas
            overlapping = Reservation.objects.filter(
                vehicle=vehicle, 
                start_date__lt=end_date, 
                end_date__gt=start_date
            ).exclude(status="anulada")
            
            if overlapping.exists():
                raise serializers.ValidationError(
                    {"reservas_solapadas": "Las fechas seleccionadas se superponen con otra reserva activa."}
                )
        else:
            # Verificar si se está actualizando el campo comments
            if 'comments' in data and data['comments'] and data['comments'] != instance.comments:
                # Si se está cambiando el campo comments, establecer comentarios_enviados=True
                data['comentarios_enviados'] = True
                
            # Verificar si han cambiado las fechas
            start_date = data.get("start_date", instance.start_date)
            end_date = data.get("end_date", instance.end_date)
            vehicle = data.get("vehicle", instance.vehicle)
            
            dates_changed = ('start_date' in data or 'end_date' in data) and (
                start_date != instance.start_date or end_date != instance.end_date
            )
            
            # Solo validar las fechas si han cambiado
            if dates_changed:
                if isinstance(start_date, datetime):
                    start_date = start_date.date()
                if isinstance(end_date, datetime):
                    end_date = end_date.date()
                
                today = timezone.localdate()
                if start_date < today:
                    # Comentado para permitir fechas en el pasado en actualizaciones
                    # raise serializers.ValidationError({'start_date': 'La fecha de inicio no puede ser en el pasado.'})
                    pass
                if start_date >= end_date:
                    raise serializers.ValidationError({
                        'start_date': 'La fecha de inicio debe ser anterior a la fecha de fin.'
                    })
                
                # Solo verificar solapamientos si cambian las fechas
                overlapping = Reservation.objects.filter(
                    vehicle=vehicle, start_date__lt=end_date, end_date__gt=start_date
                ).exclude(pk=instance.pk).exclude(status="anulada")
                
                if overlapping.exists():
                    raise serializers.ValidationError(
                        {"reservas_solapadas": "Las fechas seleccionadas se superponen con otra reserva."}
                    )

        if vehicle is None:
            raise serializers.ValidationError({"vehicle": "El vehículo es requerido."})

        # Verificar si hay días bloqueados en el rango de fechas
        blocked_dates = VehicleBlockedDate.objects.filter(
            vehicle=vehicle,
            start_date__lt=end_date,
            end_date__gt=start_date
        )
        
        if blocked_dates.exists():
            blocked_dates_list = [
                f"{block.start_date} - {block.end_date}" 
                for block in blocked_dates
            ]
            raise serializers.ValidationError(
                {"dias_bloqueados": f"Las fechas seleccionadas se superponen con días bloqueados: {', '.join(blocked_dates_list)}"}
            )

        deposit_amount = data.get(
            "deposit_amount", instance.deposit_amount if instance else 0
        )
        deposit_retained_amount = data.get(
            "deposit_retained_amount",
            instance.deposit_retained_amount if instance else 0,
        )
        if deposit_retained_amount > deposit_amount:
            raise serializers.ValidationError(
                {
                    "deposit_retained_amount": "No se puede retener un importe mayor a la fianza."
                }
            )

        # Validar que si se retiene parte de la fianza, se especifique un motivo
        if deposit_retained_amount and float(deposit_retained_amount) > 0:
            deposit_retention_reason = data.get('deposit_retention_reason')
            if not deposit_retention_reason:
                raise serializers.ValidationError({
                    "deposit_retention_reason": "Se requiere un motivo de retención si se retiene parte de la fianza."
                })
        
        # Validar descuentos
        discount_amount = data.get('discount_amount', 0)
        if discount_amount and float(discount_amount) < 0:
            raise serializers.ValidationError({
                "discount_amount": "El descuento no puede ser negativo."
            })
        
        # Validar que el precio final no sea negativo
        total_price = data.get('total_price')
        if total_price is not None and float(total_price) < 0:
            raise serializers.ValidationError({
                "total_price": "El precio total no puede ser negativo."
            })

        return data

    def _calculate_total_price(self, instance, start_date, end_date):
        """
        Calcula el precio total de la reserva según los precios diarios o el precio por defecto.
        """
        if instance.custom_daily_prices:
            # Si tiene precios personalizados, sumamos cada día
            total = 0
            daily_prices = ReservationDailyPrice.objects.filter(reservation=instance)
            
            # Crear un diccionario para acceso rápido
            price_dict = {dp.date: dp.price for dp in daily_prices}
            
            # Para cada día, sumar el precio correspondiente
            current_date = start_date
            while current_date <= end_date:  # Incluir end_date para modelo inclusivo
                # Usar el precio personalizado si existe, o el precio por defecto
                daily_price = price_dict.get(current_date, instance.daily_price)
                total += float(daily_price)
                current_date += timedelta(days=1)
                
            return total
        else:
            # Si no tiene precios personalizados, usamos el cálculo corregido
            # CORREGIDO: Agregamos +1 para incluir el día de inicio
            days = (end_date - start_date).days + 1
            return float(instance.daily_price) * days

    def _calculate_price_and_season_type(self, vehicle, start_date, end_date):
        """
        Calcula el precio diario y el tipo de temporada para las fechas seleccionadas.
        Usa la misma lógica avanzada que VehiclePricingBySeasonView para manejar 
        períodos superpuestos correctamente.
        
        Considera: 
        1. Períodos de temporada específicos de la delegación (prioritarios)
        2. Períodos de temporada globales
        3. Temporada por defecto (reducida) si no hay períodos configurados
        """
        from .models import SeasonPeriod
        from datetime import timedelta
        
        # Obtener la delegación del vehículo
        delegation = vehicle.delegation
        
        # Calcular días totales de la reserva
        total_days = (end_date - start_date).days + 1
        
        # Obtener todos los períodos relevantes
        all_periods = SeasonPeriod.objects.filter(
            start_date__lte=end_date,
            end_date__gte=start_date
        ).order_by('start_date')
        
        # Separar períodos específicos y globales
        delegation_periods = []
        global_periods = []
        
        for period in all_periods:
            if period.delegation_id == (delegation.id if delegation else None):
                delegation_periods.append(period)
            elif period.delegation_id is None:
                global_periods.append(period)

        # Mapear temporada a precio y nombre ANTES del bucle
        season_mapping = {
            SeasonPeriod.SEASON_REDUCIDA: {
                'price': float(vehicle.reduced_season_price),
                'name': 'reducida'
            },
            SeasonPeriod.SEASON_BAJA: {
                'price': float(vehicle.low_season_price),
                'name': 'baja'
            },
            SeasonPeriod.SEASON_MEDIA: {
                'price': float(vehicle.mid_season_price),
                'name': 'media'
            },
            SeasonPeriod.SEASON_MEDIA_ALTA: {
                'price': float(vehicle.mid_high_season_price),
                'name': 'media-alta'
            },
            SeasonPeriod.SEASON_ALTA: {
                'price': float(vehicle.high_season_price),
                'name': 'alta'
            }
        }
        
        # Calcular el período efectivo y el precio para cada día
        season_days = {}  # {season_type: count}
        daily_prices_list = []
        current_date = start_date
        
        while current_date <= end_date:
            effective_period = None
            # Buscar período específico de delegación para esta fecha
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
            
            # Determinar temporada y precio para este día
            if effective_period:
                day_season_type = effective_period.season_type
            else:
                day_season_type = SeasonPeriod.SEASON_REDUCIDA  # Por defecto
            
            # Obtener el precio para la temporada del día
            day_price = season_mapping.get(day_season_type, season_mapping[SeasonPeriod.SEASON_REDUCIDA])['price']
            
            # Guardar el precio del día
            daily_prices_list.append({'date': current_date, 'price': day_price})
            
            # Contar días por temporada
            if day_season_type not in season_days:
                season_days[day_season_type] = 0
            season_days[day_season_type] += 1
            
            current_date += timedelta(days=1)
        
        # Determinar la temporada predominante
        if not season_days:
            # Sin períodos configurados, usar reducida por defecto
            predominant_season = SeasonPeriod.SEASON_REDUCIDA
        else:
            # La temporada con más días
            predominant_season = max(season_days.keys(), key=lambda k: season_days[k])
        
        
        season_info = season_mapping.get(predominant_season, season_mapping[SeasonPeriod.SEASON_REDUCIDA])
        daily_price = season_info['price']
        season_type = season_info['name']
        
        # Calcular el precio total desde la lista de precios diarios
        total_price = sum(item['price'] for item in daily_prices_list)
        
        return {
            'daily_price': daily_price,          # Precio de la temporada predominante
            'season_type': season_type,          # Nombre de la temporada predominante
            'total_price': total_price,            # Precio total calculado
            'season_breakdown': season_days,     # Desglose de días por temporada
            'daily_prices_list': daily_prices_list # Lista detallada de precios por día
        }

    def create(self, validated_data):
        request = self.context.get("request")
        user = validated_data.pop("user", None)
        if not user:
            if request and request.user.is_authenticated:
                user = request.user
            else:
                raise serializers.ValidationError({"user": "User is required."})
        validated_data["user"] = user

        # Evitar que una reserva nueva dispare el correo de actualización.
        # El flag se reactivará explícitamente en actualizaciones cuando corresponda.
        if validated_data.get("send_update_email"):
            validated_data["send_update_email"] = False

        # Extraer extras si existen (modo simple - solo IDs)
        extras = validated_data.pop('extras', [])
        
        # Extraer extras personalizados si existen (modo avanzado - con precios personalizados)
        extras_personalizados = validated_data.pop('extras_personalizados', [])
        
        # Extraer precios diarios si el usuario los envía manualmente (no debería ocurrir en este flujo)
        daily_prices_data = validated_data.pop('daily_prices', [])
        
        # Quitar campos de imagen de validated_data
        license_image = validated_data.pop("license_image", None)
        dni_front_image = validated_data.pop("dni_front_image", None)
        dni_back_image = validated_data.pop("dni_back_image", None)
        license_front_image = validated_data.pop("license_front_image", None)
        license_back_image = validated_data.pop("license_back_image", None)
        
        # Calcular precio y temporada
        vehicle = validated_data.get('vehicle')
        start_date = validated_data.get('start_date')
        end_date = validated_data.get('end_date')
        
        price_data = self._calculate_price_and_season_type(vehicle, start_date, end_date)
        
        # Extraer la lista de precios diarios y actualizar validated_data
        daily_prices_list = price_data.pop('daily_prices_list', [])
        price_data.pop('season_breakdown', None) # No es un campo del modelo
        
        # Guardar el precio original calculado
        calculated_total = Decimal(str(price_data.get('total_price', 0.00)))
        validated_data['original_total_price'] = calculated_total
        
        # Obtener temporada del vehículo (para cupones DATE_RESTRICTED con temporadas)
        vehicle_season = price_data.get('season_type')
        # Mapear a formato corto
        season_map = {
            'reduced_season': 'reduced',
            'low_season': 'low',
            'mid_season': 'mid',
            'mid_high_season': 'mid_high',
            'high_season': 'high'
        }
        vehicle_season_short = season_map.get(vehicle_season, vehicle_season)
        
        # Fecha de creación de la reserva (para cupones DATE_RESTRICTED con fechas de creación)
        booking_date = timezone.now().date()
        
        # Procesar cupón de descuento si se proporcionó
        discount_coupon_code_input = validated_data.pop('discount_coupon_code_input', None)
        discount_coupon = validated_data.get('discount_coupon', None)
        
        # Si se proporcionó un código de cupón, intentar aplicarlo
        if discount_coupon_code_input:
            try:
                coupon = DiscountCoupon.objects.get(code=discount_coupon_code_input.upper())
                
                # Verificar si el cupón está activo y es válido
                if coupon.is_active and coupon.is_valid_for_date():
                    # Obtener delegación del vehículo
                    delegation = vehicle.delegation
                    
                    # Verificar si aplica a esta reserva (con todos los parámetros)
                    applicability = coupon.applies_to_reservation(
                        start_date, 
                        end_date, 
                        delegation=delegation,
                        vehicle_season=vehicle_season_short,
                        booking_date=booking_date
                    )
                    
                    if applicability['applicable']:
                        # Calcular descuento
                        total_days = (end_date - start_date).days + 1
                        applicable_days = applicability.get('days_applicable', total_days)
                        
                        coupon_discount = coupon.calculate_discount(
                            calculated_total,
                            applicable_days=applicable_days,
                            total_days=total_days
                        )
                        
                        # Aplicar el cupón
                        validated_data['discount_coupon'] = coupon
                        validated_data['discount_coupon_code'] = coupon.code
                        validated_data['discount_amount'] = coupon_discount
                        validated_data['total_price'] = calculated_total - coupon_discount
                        
                        # Incrementar contador de usos
                        coupon.increment_uses()
                    else:
                        raise serializers.ValidationError({
                            "discount_coupon_code_input": applicability.get('reason', 'El cupón no aplica a esta reserva')
                        })
                else:
                    raise serializers.ValidationError({
                        "discount_coupon_code_input": "El cupón no está activo o ha expirado"
                    })
            except DiscountCoupon.DoesNotExist:
                raise serializers.ValidationError({
                    "discount_coupon_code_input": "Cupón no encontrado"
                })
        # Si se proporcionó un ID de cupón directamente
        elif discount_coupon:
            # Verificar si el cupón está activo y es válido
            if discount_coupon.is_active and discount_coupon.is_valid_for_date():
                delegation = vehicle.delegation
                applicability = discount_coupon.applies_to_reservation(
                    start_date, 
                    end_date, 
                    delegation=delegation,
                    vehicle_season=vehicle_season_short,
                    booking_date=booking_date
                )
                
                if applicability['applicable']:
                    total_days = (end_date - start_date).days + 1
                    applicable_days = applicability.get('days_applicable', total_days)
                    
                    coupon_discount = discount_coupon.calculate_discount(
                        calculated_total,
                        applicable_days=applicable_days,
                        total_days=total_days
                    )
                    
                    validated_data['discount_coupon_code'] = discount_coupon.code
                    validated_data['discount_amount'] = coupon_discount
                    validated_data['total_price'] = calculated_total - coupon_discount
                    
                    # Incrementar contador de usos
                    discount_coupon.increment_uses()
                else:
                    raise serializers.ValidationError({
                        "discount_coupon_id": applicability.get('reason', 'El cupón no aplica a esta reserva')
                    })
            else:
                raise serializers.ValidationError({
                    "discount_coupon_id": "El cupón no está activo o ha expirado"
                })
        else:
            # Sin cupón, verificar otros descuentos
            discount_amount = Decimal(str(validated_data.get('discount_amount', 0.00)))
            
            # Si se proporcionó un total_price manualmente, calculamos el descuento
            if 'total_price' in validated_data and validated_data['total_price'] is not None:
                manual_total = Decimal(str(validated_data['total_price']))
                # Calcular el descuento como la diferencia
                validated_data['discount_amount'] = calculated_total - manual_total
            # Si se proporcionó discount_amount, calculamos el total_price
            elif discount_amount > 0:
                validated_data['total_price'] = calculated_total - discount_amount
            else:
                # Sin descuento, el total_price es igual al calculado
                validated_data['total_price'] = calculated_total
        
        # Actualizar otros campos de precio
        validated_data['daily_price'] = Decimal(str(price_data.get('daily_price')))
        validated_data['season_type'] = price_data.get('season_type')
        
        # Establecer siempre la fianza desde la configuración global
        fianza_global = Fianza.objects.order_by('-created_at').first()
        if fianza_global:
            validated_data['deposit_amount'] = fianza_global.amount
        else:
            print("ADVERTENCIA: No se encontró una configuración global de Fianza.")
            validated_data['deposit_amount'] = Decimal('0.00')
        
        # Crear la reserva
        reservation = super().create(validated_data)

        # Marcar que estamos en el flujo de creación para evitar notificaciones de "modificación"
        reservation._skip_notification_email = True

        # Guardar los precios diarios generados
        if daily_prices_list:
            reservation.custom_daily_prices = True
            for price_item in daily_prices_list:
                ReservationDailyPrice.objects.create(
                    reservation=reservation,
                    date=price_item['date'],
                    price=price_item['price']
                )
            reservation.save(update_fields=['custom_daily_prices'])

        # Manejo de archivos de imagen
        if license_image:
            reservation.license_image_file = license_image
            reservation.save()

        # Guardar extras (modo simple)
        for extra in extras:
            ReservationExtra.objects.create(
                reservation=reservation,
                extra=extra,
                nombre=extra.nombre,
                descripcion=extra.descripcion,
                precio=extra.precio
            )
        
        # Guardar extras personalizados (modo avanzado)
        for extra_data in extras_personalizados:
            if 'extra' in extra_data:
                extra_obj = extra_data['extra']
                ReservationExtra.objects.create(
                    reservation=reservation,
                    extra=extra_obj,
                    nombre=extra_data.get('nombre', extra_obj.nombre),
                    descripcion=extra_data.get('descripcion', extra_obj.descripcion),
                    precio=extra_data.get('precio', extra_obj.precio)
                )

        # Comprobamos si se han proporcionado los datos del cliente
        has_dni_images = dni_front_image and dni_back_image
        has_license_images = license_front_image and license_back_image
        if (reservation.dni_conductor and reservation.name_conductor and 
            has_dni_images and has_license_images):
            reservation.datos_cliente_enviados = True
            reservation.save()

        return reservation

    def update(self, instance, validated_data):
        print(f"DEBUG SERIALIZER: Updating reservation {instance.id} with data: {validated_data}")

        # Mover pop de campos manejados manualmente al inicio
        # para que no interfieran con la lógica posterior (ej. status='anulada' o super().update)
        extras_input_data = validated_data.pop('extras', None)
        extras_personalizados_input_data = validated_data.pop('extras_personalizados', None)
        daily_prices_input_data = validated_data.pop('daily_prices', None)
        
        # Removemos los campos de imágenes que no son parte del modelo (ya se hizo)
        
        # Quitar campos de imagen de validated_data antes de pasarlo a super().update o .update() del queryset
        license_image = validated_data.pop("license_image", None)
        dni_front_image = validated_data.pop("dni_front_image", None)
        dni_back_image = validated_data.pop("dni_back_image", None)
        license_front_image = validated_data.pop("license_front_image", None)
        license_back_image = validated_data.pop("license_back_image", None)
        
        # Detectar si se está actualizando el campo comments
        if 'comments' in validated_data and validated_data['comments']:
            print(f"DEBUG SERIALIZER: Comments field updated, setting comentarios_enviados=True")
            # Asegurar que se marque como True si hay comentarios y no estaba ya enviado
            # No es necesario si el modelo o una señal lo manejan, pero si es lógica del serializer:
            if not instance.comentarios_enviados:
                 validated_data['comentarios_enviados'] = True
        
        # Si estamos cambiando el estado a anulada, usamos update directo sin validaciones adicionales
        if 'status' in validated_data and validated_data['status'] == 'anulada':
            print(f"DEBUG SERIALIZER: Changing status to anulada for reservation {instance.id}")
            # validated_data aquí ya NO contiene 'extras', 'daily_prices', ni los campos de imagen write_only.

            # Asegurar que se envíe el correo de cancelación a menos que se indique lo contrario todo //revisar
            validated_data.setdefault('send_cancel_email', True)

            # Actualizar todos los campos en la instancia
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            
            # Guardar la instancia para disparar los signals pre_save y post_save
            instance.save()
            return instance
        
        # Extraer extras si existen (ya se hizo con extras_input_data)
        # Extraer precios diarios si existen (ya se hizo con daily_prices_input_data)
        # Removemos los campos de imágenes que no son parte del modelo (ya se hizo)
        
        # Si han cambiado las fechas, recalcular el precio y tipo de temporada
        dates_changed = ('start_date' in validated_data or 'end_date' in validated_data)
        start_date = validated_data.get('start_date', instance.start_date)
        end_date = validated_data.get('end_date', instance.end_date)
        
        if dates_changed:
            vehicle_param = validated_data.get('vehicle', instance.vehicle) # vehicle_param puede ser PK o instancia
            
            # Asegurarse de que vehicle sea una instancia para _calculate_price_and_season_type
            vehicle_instance = vehicle_param
            if not isinstance(vehicle_param, Vehicle):
                try:
                    vehicle_instance = Vehicle.objects.get(pk=vehicle_param.id if hasattr(vehicle_param, 'id') else vehicle_param)
                except Vehicle.DoesNotExist:
                    # Esto debería haber sido atrapado por la validación del serializador si vehicle_id es inválido
                    # Si vehicle no está en validated_data, usamos instance.vehicle que es una instancia
                    vehicle_instance = instance.vehicle

            price_data = self._calculate_price_and_season_type(vehicle_instance, start_date, end_date)
            
            # Guardar el precio original calculado
            calculated_total = Decimal(str(price_data.get('total_price', 0.00)))
            validated_data['original_total_price'] = calculated_total
            
            # Manejar descuentos en la actualización
            discount_amount = Decimal(str(validated_data.get('discount_amount', instance.discount_amount)))
            
            # Si se proporcionó un total_price manualmente, calculamos el descuento
            if 'total_price' in validated_data and validated_data['total_price'] is not None:
                manual_total = Decimal(str(validated_data['total_price']))
                validated_data['discount_amount'] = calculated_total - manual_total
            # Si se proporcionó discount_amount, calculamos el total_price
            elif discount_amount > 0:
                validated_data['total_price'] = calculated_total - discount_amount
            else:
                # Sin descuento, el total_price es igual al calculado
                validated_data['total_price'] = calculated_total
            
            # Actualizar otros campos de precio
            validated_data['daily_price'] = Decimal(str(price_data.get('daily_price')))
            validated_data['season_type'] = price_data.get('season_type')
        # Si no cambiaron las fechas pero se actualizó el descuento o total_price
        elif 'discount_amount' in validated_data or 'total_price' in validated_data:
            # Usar el original_total_price existente o calcularlo si no existe
            original_total = Decimal(str(validated_data.get('original_total_price', instance.original_total_price)))
            if not original_total or original_total == 0:
                original_total = Decimal(str(instance.total_price)) + Decimal(str(instance.discount_amount))
                validated_data['original_total_price'] = original_total
            
            # Si se proporcionó un total_price manualmente, calculamos el descuento
            if 'total_price' in validated_data and validated_data['total_price'] is not None:
                manual_total = Decimal(str(validated_data['total_price']))
                validated_data['discount_amount'] = original_total - manual_total
            # Si se proporcionó discount_amount, calculamos el total_price
            elif 'discount_amount' in validated_data:
                discount = Decimal(str(validated_data['discount_amount']))
                validated_data['total_price'] = original_total - discount
        
        # Procesamiento normal para otros casos
        # validated_data aquí ya no contiene 'extras', 'daily_prices', ni imágenes write_only
        reservation = super().update(instance, validated_data)

        # Manejar extras simples (solo si estaba presente en la solicitud)
        if 'extras' in self.initial_data:
            # extras_input_data ya fue extraído de validated_data con .pop()
            # Si 'extras' estaba en initial_data, extras_input_data contendrá el valor validado (lista de instancias Extra o None/[]).
            
            ReservationExtra.objects.filter(reservation=reservation).delete()
            # Solo intentar crear nuevos si extras_input_data es una lista no vacía de instancias
            if extras_input_data: # extras_input_data es List[Extra] o None. Si es [], este if es false.
                for extra_object_from_input in extras_input_data: # Iterar sobre las instancias de Extra
                    try:
                        ReservationExtra.objects.create(
                            reservation=reservation,
                            extra=extra_object_from_input,
                            nombre=extra_object_from_input.nombre,
                            descripcion=extra_object_from_input.descripcion,
                            precio=extra_object_from_input.precio
                        )
                    except Exception as e:
                        print(f"Error al crear ReservationExtra para el extra {extra_object_from_input.id} en la reserva {reservation.id}: {e}")
                        pass
        
        # Manejar extras personalizados (solo si estaba presente en la solicitud)
        elif 'extras_personalizados' in self.initial_data:
            # Eliminar todos los extras existentes solo si se están actualizando
            ReservationExtra.objects.filter(reservation=reservation).delete()
            
            if extras_personalizados_input_data:
                for extra_data in extras_personalizados_input_data:
                    if 'extra' in extra_data:
                        extra_obj = extra_data['extra']
                        try:
                            ReservationExtra.objects.create(
                                reservation=reservation,
                                extra=extra_obj,
                                nombre=extra_data.get('nombre', extra_obj.nombre),
                                descripcion=extra_data.get('descripcion', extra_obj.descripcion),
                                precio=extra_data.get('precio', extra_obj.precio)
                            )
                        except Exception as e:
                            print(f"Error al crear ReservationExtra personalizado para el extra {extra_obj.id} en la reserva {reservation.id}: {e}")
                            pass 
                
        # Si se proporcionaron precios diarios, actualizar los precios de la reserva
        # Similarmente, solo modificar si 'daily_prices' estaba en la solicitud.
        if 'daily_prices' in self.initial_data:
            ReservationDailyPrice.objects.filter(reservation=reservation).delete()
            
            if daily_prices_input_data: # Si hay nuevos precios diarios, crearlos
                reservation.custom_daily_prices = True
                for price_data_item in daily_prices_input_data:
                    ReservationDailyPrice.objects.create(
                        reservation=reservation,
                        date=price_data_item['date'],
                        price=price_data_item['price']
                    )
            else: # Si la lista está vacía, significa que se quieren quitar los precios personalizados
                reservation.custom_daily_prices = False
            
            # Guardar el cambio en custom_daily_prices. El total_price se recalcula después.
            reservation.save(update_fields=['custom_daily_prices'])
            
        # Recalcular el precio total si las fechas o los precios diarios cambiaron
        if dates_changed or daily_prices_input_data is not None:
            # Usar start_date y end_date que podrían haber sido actualizados
            current_start_date = reservation.start_date 
            current_end_date = reservation.end_date
            total_price = self._calculate_total_price(reservation, current_start_date, current_end_date)
            reservation.total_price = total_price
            reservation.save(update_fields=['total_price'])

        # Manejo de archivos de imagen (asignar al campo _file del modelo)
        # El guardado de la instancia 'reservation' ocurrirá al final si es necesario,
        # o si los setters de los campos de archivo en el modelo lo manejan.
        images_updated = False
        if license_image:
            reservation.license_image_file = license_image
            images_updated = True
        # Para los nuevos campos de imagen (si los modelos los tienen como license_front_image_file etc.)
        if dni_front_image:
            reservation.dni_front_image_file = dni_front_image # Asumiendo que el modelo tiene 'dni_front_image_file'
            images_updated = True
        if dni_back_image:
            reservation.dni_back_image_file = dni_back_image   # Asumiendo que el modelo tiene 'dni_back_image_file'
            images_updated = True
        if license_front_image:
            reservation.license_front_image_file = license_front_image # Asumiendo 'license_front_image_file'
            images_updated = True
        if license_back_image:
            reservation.license_back_image_file = license_back_image # Asumiendo 'license_back_image_file'
            images_updated = True
        
        if images_updated:
            reservation.save() # Guardar si alguna imagen fue asignada para que el modelo procese los archivos

        # Comprobamos si se han proporcionado los datos del cliente y actualizamos 'datos_cliente_enviados'
        # Esta lógica debe usar el estado actual de la instancia 'reservation'
        # después de que las imágenes hayan sido procesadas y las URLs estén (potencialmente) actualizadas.
        # Si el save() anterior afectó las URLs, refresh_from_db() podría ser necesario si no se actualizan en la instancia.
        # Asumimos que reservation.save() actualiza la instancia o que las URLs se leen directamente.

        # Re-evaluar el estado de datos_cliente_enviados
        # Los campos como dni_conductor, name_conductor ya fueron actualizados por super().update()
        # Las URLs de las imágenes deberían estar actualizadas en la instancia 'reservation'
        # si el modelo las genera al guardar los archivos.
        
        # Si 'comentarios_enviados' se puso a True en validated_data, super().update() ya lo guardó.
        # La lógica original para 'comentarios_enviados' tenía un save() extra que podría ser redundante.
        # if 'comments' in validated_data and validated_data['comments'] and not reservation.comentarios_enviados:
        # Este 'not reservation.comentarios_enviados' se refiere al estado ANTES del super().update().
        # Si 'comentarios_enviados' se añade a validated_data, es gestionado por super().update().
        
        # Lógica final para 'datos_cliente_enviados' (basada en la lógica original)
        # Asegurarse de que los campos de la instancia estén actualizados
        instance_dni_conductor = reservation.dni_conductor
        instance_name_conductor = reservation.name_conductor
        
        # Las URLs de las imágenes deberían estar actualizadas en la instancia 'reservation'
        # si el modelo las genera al guardar los archivos.
        has_dni_files_now = bool(reservation.dni_front_image_url and reservation.dni_back_image_url)
        has_license_files_now = bool(reservation.license_front_image_url and reservation.license_back_image_url)
        
        client_data_complete = (instance_dni_conductor and 
                                instance_name_conductor and 
                                (has_dni_files_now or has_license_files_now))
                                
        if client_data_complete and not reservation.datos_cliente_enviados:
            reservation.datos_cliente_enviados = True
            reservation.save(update_fields=['datos_cliente_enviados'])
        elif not client_data_complete and reservation.datos_cliente_enviados: # Opcional: si se quitan datos, marcar como no enviados
            reservation.datos_cliente_enviados = False
            reservation.save(update_fields=['datos_cliente_enviados'])

        return reservation


class SeasonPeriodSerializer(serializers.ModelSerializer):
    delegation_name = serializers.SerializerMethodField(read_only=True)
    delegation_id = serializers.PrimaryKeyRelatedField(
        queryset=Delegation.objects.all(),
        source='delegation',
        required=False
    )
    
    class Meta:
        model = SeasonPeriod
        fields = "__all__"
    
    def get_delegation_name(self, obj):
        return obj.delegation.name if obj.delegation else None


class FianzaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Fianza
        fields = "__all__"


class EmailDelegacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmailDelegacion
        fields = ['id', 'reservation', 'subject', 'body', 'sent_at', 'sent_to', 'status', 'error_message']
        read_only_fields = ['sent_at', 'status', 'error_message']


class EmailUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmailUser
        fields = ['id', 'reservation', 'subject', 'body', 'sent_at', 'sent_to', 'status', 'error_message']
        read_only_fields = ['sent_at', 'status', 'error_message']


class SendEmailSerializer(serializers.Serializer):
    """
    Serializer para enviar correos manualmente.
    """
    reservation_id = serializers.IntegerField()
    subject = serializers.CharField(max_length=200)
    body = serializers.CharField()
    
    def validate_reservation_id(self, value):
        try:
            Reservation.objects.get(id=value)
            return value
        except Reservation.DoesNotExist:
            raise serializers.ValidationError("La reserva no existe.")


class ReservationPdfSerializer(serializers.ModelSerializer):
    """
    Serializer para gestionar los documentos PDF asociados a reservas.
    """
    file = serializers.FileField(write_only=True, required=True)
    delegation_name = serializers.SerializerMethodField(read_only=True)
    
    class Meta:
        model = ReservationPdf
        fields = ['id', 'type', 'file_url', 'filename', 'uploaded_at', 'updated_at', 
                  'delegation', 'delegation_name', 'global_file', 'file']
        read_only_fields = ['id', 'file_url', 'filename', 'uploaded_at', 'updated_at']
        extra_kwargs = {
            'delegation': {'required': False, 'allow_null': True},
            'type': {'required': True},
        }
    
    def get_delegation_name(self, obj):
        return obj.delegation.name if obj.delegation else None
    
    def validate(self, data):
        """
        Validar que:
        1. Si es global, no debe tener delegación asignada
        2. Si no es global, debe tener delegación asignada
        3. El archivo debe ser un PDF
        """
        # Convertir global_file a booleano si viene como string
        if 'global_file' in data and isinstance(data['global_file'], str):
            data['global_file'] = data['global_file'].lower() in ('true', '1', 't', 'y', 'yes')
            
        global_file = data.get('global_file', False)
        
        # Si es global, establecer delegation como None automáticamente
        if global_file:
            data['delegation'] = None
        else:
            # Solo verificar si delegation existe cuando no es global
            delegation = data.get('delegation', None)
            if not delegation:
                raise serializers.ValidationError(
                    {"delegation": "Se requiere una delegación para documentos no globales."}
                )
        
        # Validar que el archivo sea PDF
        file = data.get('file')
        if file and not file.name.lower().endswith('.pdf'):
            raise serializers.ValidationError(
                {"file": "El archivo debe ser un documento PDF."}
            )
        
        return data
    
    def to_internal_value(self, data):
        """
        Procesa los campos antes de validarlos.
        """
        # Crear una copia mutable de los datos
        mutable_data = data.copy() if hasattr(data, 'copy') else dict(data)
        
        # Si se recibe file_type pero no type, usarlo como type
        if 'file_type' in mutable_data and 'type' not in mutable_data:
            mutable_data['type'] = mutable_data['file_type']
        
        # Convertir global_file a booleano
        if 'global_file' in mutable_data and isinstance(mutable_data['global_file'], str):
            is_global = mutable_data['global_file'].lower() in ('true', '1', 't', 'y', 'yes')
            mutable_data['global_file'] = is_global
            
            # Si es global, establecer delegation como None
            if is_global:
                mutable_data['delegation'] = None

        # Convertir el QueryDict o similar a dict normal para evitar errores de inmutabilidad
        if hasattr(data, 'dict'):
            return super().to_internal_value(mutable_data.dict())
        return super().to_internal_value(mutable_data)

    def to_internal_value(self, data):
        data = super().to_internal_value(data)
        if 'delegation' in data and data['delegation'] is None:
            data['global_file'] = True
        return data


class CaravanAvailabilitySerializer(serializers.Serializer):
    """
    Serializer para comprobar la disponibilidad de una autocaravana específica.
    """
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, data):
        if data['start_date'] >= data['end_date']:
            raise serializers.ValidationError("La fecha de fin debe ser posterior a la fecha de inicio.")
        return data


class CaravanReservationDaysSerializer(serializers.Serializer):
    """
    Serializer para obtener los días de reserva de una autocaravana específica.
    """
    vehicle_id = serializers.IntegerField()
    year = serializers.IntegerField()
    month = serializers.IntegerField()


class VehicleReservationSummarySerializer(serializers.Serializer):
    """
    Serializer para mostrar un resumen de reservas por vehículo.
    """
    images = VehicleImageSerializer(many=True, read_only=True)
    vehicle_id = serializers.IntegerField()
    vehicle_model = serializers.CharField()
    vehicle_plate = serializers.CharField()
    total_reservations = serializers.IntegerField()
    confirmed_reservations = serializers.IntegerField()
    pending_reservations = serializers.IntegerField()
    cancelled_reservations = serializers.IntegerField()
    total_revenue = serializers.DecimalField(max_digits=10, decimal_places=2)


class ReservationPaymentInfoSerializer(serializers.Serializer):
    """
    Serializer para información de pagos de reservas.
    """
    reservation_id = serializers.IntegerField()
    reservation_code = serializers.CharField()
    total_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    paid_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    pending_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    deposit_amount = serializers.DecimalField(max_digits=10, decimal_places=2)
    deposit_paid = serializers.BooleanField()


class VehiclePricingBySeasonSerializer(serializers.Serializer):
    """
    Serializer para precios de vehículos por temporada.
    """
    vehicle_id = serializers.IntegerField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    season_type = serializers.CharField()
    daily_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    total_price = serializers.DecimalField(max_digits=10, decimal_places=2)


class DelegationVehiclePricingAvailabilitySerializer(serializers.Serializer):
    """
    Serializer para precios y disponibilidad de vehículos por delegación.
    """
    delegation_id = serializers.IntegerField()
    vehicle_id = serializers.IntegerField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    is_available = serializers.BooleanField()
    daily_price = serializers.DecimalField(max_digits=10, decimal_places=2)
    total_price = serializers.DecimalField(max_digits=10, decimal_places=2)


class ReservationExportSerializer(serializers.Serializer):
    """
    Serializer para los filtros de exportación de reservas a Excel.
    """
    # FILTROS DE FECHA
    start_date_from = serializers.DateField(required=False, help_text="Fecha de inicio desde (YYYY-MM-DD)")
    start_date_to = serializers.DateField(required=False, help_text="Fecha de inicio hasta (YYYY-MM-DD)")
    end_date_from = serializers.DateField(required=False, help_text="Fecha de fin desde (YYYY-MM-DD)")
    end_date_to = serializers.DateField(required=False, help_text="Fecha de fin hasta (YYYY-MM-DD)")
    created_from = serializers.DateField(required=False, help_text="Reservas creadas desde (YYYY-MM-DD)")
    created_to = serializers.DateField(required=False, help_text="Reservas creadas hasta (YYYY-MM-DD)")
    
    # FILTROS BÁSICOS
    status = serializers.ChoiceField(
        choices=Reservation.STATUS_CHOICES,
        required=False,
        help_text="Estado de la reserva"
    )
    delegation = serializers.IntegerField(required=False, help_text="ID de delegación")
    vehicle = serializers.IntegerField(required=False, help_text="ID de vehículo")
    user = serializers.CharField(required=False, help_text="Email o nombre de usuario")
    code = serializers.CharField(required=False, help_text="Código de reserva (búsqueda parcial)")
    
    # FILTROS DE FIANZA
    deposit_paid = serializers.BooleanField(required=False, help_text="Fianza pagada (true/false)")
    deposit_returned = serializers.BooleanField(required=False, help_text="Fianza devuelta (true/false)")
    deposit_payment_method = serializers.ChoiceField(
        choices=Reservation.DEPOSIT_PAYMENT_CHOICES,
        required=False,
        help_text="Método de pago de fianza"
    )
    
    # FILTROS DE GESTIÓN DE CORREOS Y DATOS
    datos_cliente_enviados = serializers.BooleanField(required=False, help_text="Datos del cliente enviados (true/false)")
    correo_enviado = serializers.BooleanField(required=False, help_text="Correo enviado (true/false)")
    comentarios_enviados = serializers.BooleanField(required=False, help_text="Comentarios enviados (true/false)")
    send_update_email = serializers.BooleanField(required=False, help_text="Enviar email de actualización (true/false)")
    send_cancel_email = serializers.BooleanField(required=False, help_text="Enviar email de cancelación (true/false)")
    send_finish_email = serializers.BooleanField(required=False, help_text="Enviar email de finalización (true/false)")
    send_payment_reminder = serializers.BooleanField(required=False, help_text="Enviar recordatorio de pago (true/false)")
    second_payment_notification_sent = serializers.BooleanField(required=False, help_text="Notificación de segundo pago enviada (true/false)")
    payment_reminder_due = serializers.BooleanField(required=False, help_text="Recordatorios de pago pendientes (true/false)")
    
    # FILTROS DE DOCUMENTOS
    has_dni_documents = serializers.BooleanField(required=False, help_text="Tiene documentos de DNI subidos (true/false)")
    has_license_documents = serializers.BooleanField(required=False, help_text="Tiene documentos de carnet subidos (true/false)")
    
    # FILTROS DE PRECIOS
    custom_daily_prices = serializers.BooleanField(required=False, help_text="Usa precios personalizados por día (true/false)")
    total_price_min = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, help_text="Precio total mínimo")
    total_price_max = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, help_text="Precio total máximo")
    total_paid_min = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, help_text="Total pagado mínimo")
    total_paid_max = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, help_text="Total pagado máximo")
    
    # FILTRO DE TEMPORADA
    season_type = serializers.CharField(required=False, help_text="Tipo de temporada")
    
    def validate(self, data):
        """
        Validaciones cruzadas para las fechas y precios.
        """
        # Validar que start_date_from sea anterior a start_date_to
        if data.get('start_date_from') and data.get('start_date_to'):
            if data['start_date_from'] > data['start_date_to']:
                raise serializers.ValidationError({
                    'start_date_from': 'La fecha de inicio desde debe ser anterior a la fecha de inicio hasta.'
                })
        
        # Validar que end_date_from sea anterior a end_date_to
        if data.get('end_date_from') and data.get('end_date_to'):
            if data['end_date_from'] > data['end_date_to']:
                raise serializers.ValidationError({
                    'end_date_from': 'La fecha de fin desde debe ser anterior a la fecha de fin hasta.'
                })
        
        # Validar que created_from sea anterior a created_to
        if data.get('created_from') and data.get('created_to'):
            if data['created_from'] > data['created_to']:
                raise serializers.ValidationError({
                    'created_from': 'La fecha de creación desde debe ser anterior a la fecha de creación hasta.'
                })
        
        # Validar que total_price_min sea menor que total_price_max
        if data.get('total_price_min') and data.get('total_price_max'):
            if data['total_price_min'] > data['total_price_max']:
                raise serializers.ValidationError({
                    'total_price_min': 'El precio mínimo debe ser menor que el precio máximo.'
                })
        
        # Validar que los precios sean positivos
        if data.get('total_price_min') and data['total_price_min'] < 0:
            raise serializers.ValidationError({
                'total_price_min': 'El precio mínimo debe ser positivo.'
            })
        
        if data.get('total_price_max') and data['total_price_max'] < 0:
            raise serializers.ValidationError({
                'total_price_max': 'El precio máximo debe ser positivo.'
            })
        
        # Validar que total_paid_min sea menor que total_paid_max
        if data.get('total_paid_min') and data.get('total_paid_max'):
            if data['total_paid_min'] > data['total_paid_max']:
                raise serializers.ValidationError({
                    'total_paid_min': 'El total pagado mínimo debe ser menor que el total pagado máximo.'
                })
        
        # Validar que los totales pagados sean positivos
        if data.get('total_paid_min') and data['total_paid_min'] < 0:
            raise serializers.ValidationError({
                'total_paid_min': 'El total pagado mínimo debe ser positivo.'
            })
        
        if data.get('total_paid_max') and data['total_paid_max'] < 0:
            raise serializers.ValidationError({
                'total_paid_max': 'El total pagado máximo debe ser positivo.'
            })
        
        return data


class ReservationExportSerializer(serializers.Serializer):
    reservation_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=True,
        allow_empty=False,
        help_text="A list of reservation IDs to export."
    )


class NotificationConfigSerializer(serializers.ModelSerializer):
    """
    Serializer para la configuración de notificaciones.
    """
    class Meta:
        model = NotificationConfig
        fields = ['id', 'key', 'value', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class ReservationExportSerializer(serializers.Serializer):
    reservation_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=True,
        allow_empty=False,
        help_text="A list of reservation IDs to export."
    )

class NotificationEmailSerializer(serializers.Serializer):
    """Serializer para manejar uno o varios emails de notificación."""

    emails = serializers.ListField(
        child=serializers.EmailField(max_length=255),
        required=False,
        allow_empty=True,
        help_text="Lista de emails de notificación",
    )
    email = serializers.EmailField(
        required=False,
        help_text="Compatibilidad: email único de notificación",
    )

    def validate(self, attrs):
        emails = attrs.get("emails")
        single_email = attrs.get("email")

        if emails is None and single_email is None:
            raise serializers.ValidationError(
                "Debes proporcionar al menos un email en 'emails' o 'email'."
            )

        if emails is None:
            emails = [single_email]

        cleaned = []
        seen = set()
        for value in emails:
            if not value:
                continue
            email_normalized = value.strip()
            if len(email_normalized) > 255:
                raise serializers.ValidationError(
                    {"emails": "Cada email debe tener como máximo 255 caracteres."}
                )
            key = email_normalized.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(email_normalized)

        attrs["emails"] = cleaned
        attrs.pop("email", None)
        return attrs


class SeasonPricingSerializer(serializers.Serializer):
    """
    Serializer para información de precios por temporada
    """
    season_type = serializers.CharField(help_text="Tipo de temporada")
    season_name = serializers.CharField(help_text="Nombre de la temporada")
    price = serializers.DecimalField(max_digits=10, decimal_places=2, help_text="Precio por día para esta temporada")
    min_days = serializers.IntegerField(help_text="Número mínimo de días para esta temporada")


class AvailableVehicleV2Serializer(serializers.Serializer):
    """
    Serializer para la nueva versión v2 del endpoint de vehículos disponibles
    """
    id = serializers.IntegerField(help_text="ID del vehículo")
    vehicle_model = serializers.CharField(help_text="Modelo del vehículo")
    capacity_sleep = serializers.IntegerField(help_text="Capacidad para dormir")
    capacity_children = serializers.IntegerField(help_text="Capacidad de niños")
    delegation_name = serializers.CharField(help_text="Nombre de la delegación")
    
    # Información de precios
    pricing_info = serializers.DictField(help_text="Información de precios básica")
    
    # Imágenes del vehículo
    images = serializers.ListField(help_text="Lista de imágenes del vehículo")
    
    # NUEVOS CAMPOS PARA V2:
    # Array de fechas no disponibles
    unavailable_dates = serializers.ListField(
        child=serializers.DateField(),
        help_text="Lista de fechas no disponibles (ocupadas o bloqueadas)"
    )
    
    # Información detallada de precios por temporada
    season_pricing = SeasonPricingSerializer(many=True, help_text="Lista de precios por temporada")
