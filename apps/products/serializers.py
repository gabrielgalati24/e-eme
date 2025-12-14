from rest_framework import serializers
from .models import Vehicle, VehicleImage, VehicleInstructionsFile, VehicleBlockedDate, Feature, Accessory, VehicleFeature
from apps.delegation.models import Delegation, Extra
from rest_framework.exceptions import ValidationError
from apps.users.models import CustomUser


class AccessorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Accessory
        fields = ['id', 'name', 'description', 'category', 'is_optional', 'price_extra']
        
    def validate(self, data):
        # Si es opcional, debe tener un precio extra válido
        if data.get('is_optional', False) and (data.get('price_extra', 0) is None or data.get('price_extra', 0) <= 0):
            raise serializers.ValidationError("Los accesorios opcionales deben tener un precio extra mayor que cero")
        return data


class FeatureSerializer(serializers.ModelSerializer):
    class Meta:
        model = Feature
        fields = ['id', 'name', 'description', 'category', 'is_boolean', 'default_value']

    def validate(self, data):
        # Validar que si is_boolean es True, default_value es un booleano
        if data.get('is_boolean', False) and 'default_value' in data:
            if data['default_value'] not in ['true', 'false', True, False, 'True', 'False', '1', '0', 1, 0, '', None]:
                raise serializers.ValidationError("El valor predeterminado debe ser booleano cuando is_boolean es True")
        return data
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        # Convertir default_value a booleano si is_boolean es True
        if instance.is_boolean:
            if instance.default_value in ['true', 'True', '1', 1, True]:
                rep['default_value'] = True
            else:
                rep['default_value'] = False
        return rep
        
    def to_internal_value(self, data):
        # Convertir valores booleanos a strings para default_value
        if 'is_boolean' in data and data.get('is_boolean') and 'default_value' in data:
            # Convertir explícitamente valores booleanos a strings
            if data['default_value'] is True:
                data = data.copy()
                data['default_value'] = 'true'
            elif data['default_value'] is False:
                data = data.copy()
                data['default_value'] = 'false'
        return super().to_internal_value(data)


class VehicleFeatureSerializer(serializers.ModelSerializer):
    feature_name = serializers.CharField(source='feature.name', read_only=True)
    feature_category = serializers.CharField(source='feature.category', read_only=True)
    feature_is_boolean = serializers.BooleanField(source='feature.is_boolean', read_only=True)
    
    class Meta:
        model = VehicleFeature
        fields = ['id', 'vehicle', 'feature', 'value', 'feature_name', 'feature_category', 'feature_is_boolean']
        
    def to_representation(self, instance):
        rep = super().to_representation(instance)
        if instance.feature.is_boolean:
            raw_value = rep.get('value')
            normalized = str(raw_value).strip().lower() if raw_value is not None else ''
            rep['value_display'] = raw_value
            rep['value'] = normalized in {'si', 'sí', 'true', '1', 'yes'}
        return rep

    def to_internal_value(self, data):
        if 'value' in data:
            incoming = data['value']
            if isinstance(incoming, bool):
                data = data.copy()
                data['value'] = 'Sí' if incoming else 'No'
        return super().to_internal_value(data)

    def validate(self, data):
        vehicle = data.get('vehicle')
        feature = data.get('feature')
        
        # Verificar que no exista ya esta combinación (excepto en actualizaciones)
        existing = VehicleFeature.objects.filter(vehicle=vehicle, feature=feature)
        if self.instance:
            existing = existing.exclude(pk=self.instance.pk)
        
        if existing.exists():
            raise serializers.ValidationError(
                f"Ya existe un valor para la característica '{feature.name}' en este vehículo."
            )
        
        return data


class VehicleImageSerializer(serializers.ModelSerializer):
    image_url_full = serializers.SerializerMethodField()
    image_file = serializers.ImageField(write_only=True, required=False, help_text="Archivo de imagen a subir")

    class Meta:
        model = VehicleImage
        fields = ["id", "vehicle", "image_url", "image_url_full", "is_principal", "order", "image_file"]
        read_only_fields = ('image_url_full', 'image_url')

    def get_image_url_full(self, obj):
        if obj.image_url:
            base_url = "https://evans-images.nyc3.cdn.digitaloceanspaces.com/evans-images/"
            if 'test-rpa/' in obj.image_url:
                return f"{base_url}{obj.image_url.split('test-rpa/')[-1]}"
            return obj.image_url # Asumir que ya es una URL completa si no contiene el patrón
        return None

    def create(self, validated_data):
        """Elimina 'image_file' antes de crear la instancia."""
        validated_data.pop('image_file', None)  # Eliminar el campo que no es del modelo
        return super().create(validated_data)

    def update(self, instance, validated_data):
        """Elimina 'image_file' antes de actualizar la instancia."""
        validated_data.pop('image_file', None)
        return super().update(instance, validated_data)




class VehicleInstructionsFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = VehicleInstructionsFile
        fields = ["id", "instructions_file"]


class VehicleBlockedDateSerializer(serializers.ModelSerializer):
    class Meta:
        model = VehicleBlockedDate
        fields = ['id', 'vehicle', 'start_date', 'end_date', 'reason', 'created_at', 'updated_at']
        read_only_fields = ['created_at', 'updated_at']

    def validate(self, data):
        start_date = data.get('start_date')
        end_date = data.get('end_date')
        vehicle = data.get('vehicle')

        if start_date >= end_date:
            raise serializers.ValidationError("La fecha de inicio debe ser anterior a la fecha de fin.")
        
        # Verificar superposición con otros bloqueos para el mismo vehículo
        overlapping_blockings = VehicleBlockedDate.objects.filter(
            vehicle=vehicle,
            start_date__lt=end_date,
            end_date__gt=start_date
        )
        
        # Si es una actualización, excluir el registro actual de la comprobación de bloqueos
        if self.instance:
            overlapping_blockings = overlapping_blockings.exclude(pk=self.instance.pk)
        
        if overlapping_blockings.exists():
            raise serializers.ValidationError(
                "Las fechas seleccionadas se superponen con otro bloqueo existente para este vehículo."
            )
            
        # Verificar superposición con reservas activas para el mismo vehículo
        # Importar Reservation aquí para evitar dependencia circular a nivel de módulo
        from apps.reservations.models import Reservation
        overlapping_reservations = Reservation.objects.filter(
            vehicle=vehicle,
            start_date__lt=end_date,
            end_date__gt=start_date
        ).exclude(status='anulada') # Excluir reservas anuladas

        # Al actualizar un bloqueo, no necesitamos excluir la reserva asociada (si la hubiera),
        # ya que la lógica es impedir un bloqueo SOBRE una reserva existente.
        
        if overlapping_reservations.exists():
            # Formatear las fechas de las reservas para el mensaje de error
            reservation_details = []
            for res in overlapping_reservations:
                res_dates = f"{res.start_date.strftime('%d/%m/%Y')} al {res.end_date.strftime('%d/%m/%Y')} (Reserva {res.code})"
                reservation_details.append(res_dates)
            
            raise serializers.ValidationError(
                f"No se pueden bloquear estas fechas. Existen reservas activas para este vehículo en el período seleccionado: {'; '.join(reservation_details)}."
            )
            
        return data


class VehicleListSerializer(serializers.ModelSerializer):
    """
    Serializer optimizado para el listado de vehículos.
    Solo incluye campos esenciales para mejorar el rendimiento.
    """
    delegation_name = serializers.CharField(source="delegation.name", read_only=True)
    main_image = serializers.SerializerMethodField()
    price_range = serializers.SerializerMethodField()

    class Meta:
        model = Vehicle
        fields = [
            "id",
            "delegation_name",
            "for_rental",
            "for_sale",
            "sale_type",
            "visible_on_web",
            "vehicle_model",
            "engine_power",
            "license_plate",
            "numero_bastidor",
            "mileage",
            # Nuevos campos agregados
            "motor",
            "cambio",
            "vehicle_structure",
            "texto_destacado",
            "fecha_venta",
            "fecha_compra",
            "precio_compra",
            "capacity_sleep",
            "capacity_eat",
            "capacity_travel",
            "capacity_children",
            "brand",
            "is_available",
            "main_image",
            "price_range",
        ]

    def get_main_image(self, obj):
        """Obtiene la imagen principal o la primera del listado."""
        # Priorizar la imagen marcada como principal
        main_image = obj.images.filter(is_principal=True).first()
        # Si no hay principal, tomar la primera según el orden
        if not main_image:
            main_image = obj.images.first()

        if main_image:
            serializer = VehicleImageSerializer(main_image)
            return serializer.data
        return None

    def get_price_range(self, obj):
        """Obtiene el rango de precios del vehículo"""
        prices = [
            obj.reduced_season_price,
            obj.low_season_price,
            obj.mid_season_price,
            obj.mid_high_season_price,
            obj.high_season_price,
        ]
        valid_prices = [price for price in prices if price is not None and price > 0]
        if valid_prices:
            return {
                "min_price": min(valid_prices),
                "max_price": max(valid_prices)
            }
        return None

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        # numero_bastidor como cadena vacía si es nulo
        if rep.get('numero_bastidor') in (None, 'null'):
            rep['numero_bastidor'] = ''
        return rep


class VehicleSerializer(serializers.ModelSerializer):
    images = VehicleImageSerializer(many=True, read_only=True)
    instruction_files = VehicleInstructionsFileSerializer(many=True, read_only=True)
    delegation_name = serializers.CharField(source="delegation.name", read_only=True)
    url_pdf_instruction = serializers.URLField(
        read_only=True
    )  # Marking pdf instruction URL as read-only so that binary file upload is handled in the view
    delegation = serializers.PrimaryKeyRelatedField(
        queryset=Delegation.objects.all(), required=False, allow_null=False
    )
    is_available = serializers.BooleanField(required=False)
    blocked_dates = VehicleBlockedDateSerializer(many=True, read_only=True)
    features = FeatureSerializer(many=True, read_only=True)
    feature_ids = serializers.PrimaryKeyRelatedField(
        queryset=Feature.objects.all(),
        many=True,
        write_only=True,
        required=False,
        source='features'
    )
    accessories = AccessorySerializer(many=True, read_only=True)
    accessory_ids = serializers.PrimaryKeyRelatedField(
        queryset=Accessory.objects.all(),
        many=True,
        write_only=True,
        required=False,
        source='accessories'
    )

    class Meta:
        model = Vehicle
        fields = [
            "id",
            "delegation",
            "delegation_name",
            "for_rental",
            "for_sale",
            "sale_type",
            "visible_on_web",
            "vehicle_model",
            "engine_power",
            "license_plate",
            "numero_bastidor",
            "mileage",
            "purchase_date",
            "sale_date",
            "purchase_price",
            "sale_price",
            # Nuevos campos agregados
            "motor",
            "cambio",
            "vehicle_structure",
            "texto_destacado",
            "fecha_venta",
            "fecha_compra",
            "precio_compra",
            "capacity_sleep",
            "capacity_eat",
            "capacity_travel",
            "capacity_children",
            "reduced_season_min_days",
            "reduced_season_price",
            "low_season_min_days",
            "low_season_price",
            "mid_season_min_days",
            "mid_season_price",
            "mid_high_season_min_days",
            "mid_high_season_price",
            "high_season_min_days",
            "high_season_price",
            "chassis_widened",
            "air_conditioning",
            "on_board_computer",
            "radio",
            "electric_mirrors",
            "cruise_control",
            "rear_bed_size",
            "foldable_bed_size",
            "overhead_bed_size",
            "dining_bed_size",
            "garage_door_size",
            "kitchen_stove_burners",
            "fridge_capacity",
            "water_heater",
            "heating_system",
            "sockets_12v",
            "usb_ports",
            "sockets_220v",
            "isofix",
            "length",
            "width",
            "height",
            "gross_weight",
            "bed_sheets",
            "kitchen_cloths",
            "pans",
            "pots",
            "plates",
            "glasses",
            "cutlery",
            "knives",
            "valor_fianza",
            "cutting_board",
            "toilet_chemical",
            "water_hose",
            "electricity_cable",
            "tv",
            "rear_camera",
            "reverse_sensor",
            "solar_panel",
            "fresh_water_capacity",
            "grey_water_capacity",
            "wc_capacity",
            "images",
            "brand",
            "instruction_files",
            "url_pdf_instruction",
            "is_available",
            "blocked_dates",
            "features",
            "feature_ids",
            "accessories",
            "accessory_ids",
        ]

    def __init__(self, *args, **kwargs):
        super(VehicleSerializer, self).__init__(*args, **kwargs)
        request = self.context.get("request", None)

        if request and hasattr(request, "user") and request.user.is_authenticated:
            user = request.user

            if hasattr(user, "role") and user.role in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]:
                self.fields["delegation"].required = True
                self.fields["delegation"].read_only = False
            else:
                self.fields["delegation"].required = False
                self.fields["delegation"].read_only = True
        else:
            # Para usuarios anónimos, ajusta los campos según tus necesidades
            self.fields["delegation"].required = False
            self.fields["delegation"].read_only = True

        if self.instance and self.partial:
            for field_name in self.fields:
                if self.fields[field_name].required:
                    self.fields[field_name].required = False

    def create(self, validated_data):
        request = self.context.get("request", None)
        if not request or not hasattr(request, "user"):
            raise ValidationError("El contexto no contiene el usuario autenticado.")

        user = request.user

        if user.role not in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]:
            delegation = user.delegation
            if not delegation:
                raise ValidationError("El usuario no tiene una delegación asignada.")
            validated_data["delegation"] = delegation
        else:
            if "delegation" not in validated_data or not validated_data["delegation"]:
                raise ValidationError(
                    "Los administradores deben asignar una delegación."
                )

        return super(VehicleSerializer, self).create(validated_data)

    def to_internal_value(self, data):
        """
        Convierte valores 'null' como string a None para campos de fecha y decimales.
        """
        # Campos que pueden recibir 'null' como string
        nullable_fields = [
            'purchase_date', 'sale_date', 'fecha_venta', 'fecha_compra',
            'sale_price', 'purchase_price', 'precio_compra'
        ]
        
        # Crear una copia de los datos para evitar modificar el original
        if hasattr(data, 'copy'):
            data = data.copy()
        else:
            data = dict(data)
        
        for field in nullable_fields:
            if field in data and (data[field] == 'null' or data[field] == '' or data[field] is None):
                data[field] = None
        
        return super().to_internal_value(data)

    def update(self, instance, validated_data):
        request = self.context.get("request", None)
        if not request or not hasattr(request, "user"):
            raise ValidationError("El contexto no contiene el usuario autenticado.")

        user = request.user

        if user.role not in [CustomUser.ADMIN, CustomUser.SUPER_ADMIN]:
            validated_data.pop("delegation", None)
        else:
            if "delegation" not in validated_data or not validated_data["delegation"]:
                raise ValidationError(
                    "Los administradores deben asignar una delegación."
                )

        if validated_data.get('for_sale') and not validated_data.get('sale_type'):
            raise serializers.ValidationError({"sale_type": "This field is required when the vehicle is for sale."})

        return super(VehicleSerializer, self).update(instance, validated_data)

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        # Convertir campos nulos a cadena vacía para el frontend
        for field in ['numero_bastidor', 'purchase_date']:
            if rep.get(field) in (None, 'null'):
                rep[field] = ''
        return rep


class ExtraSerializer(serializers.ModelSerializer):
    class Meta:
        model = Extra
        fields = '__all__'


class VehicleExportSerializer(serializers.Serializer):
    """
    Serializer para los filtros de exportación de vehículos a Excel.
    """
    delegation = serializers.IntegerField(required=False, help_text="ID de delegación")
    for_rental = serializers.BooleanField(required=False, help_text="Disponible para alquiler")
    for_sale = serializers.BooleanField(required=False, help_text="Disponible para venta")
    sale_type = serializers.ChoiceField(
        choices=Vehicle.SALE_TYPE_CHOICES,
        required=False,
        help_text="Tipo de venta"
    )
    is_available = serializers.BooleanField(required=False, help_text="Disponible (true/false)")
    visible_on_web = serializers.BooleanField(required=False, help_text="Visible en web (true/false)")
    brand = serializers.CharField(required=False, help_text="Marca del vehículo")
    capacity_sleep = serializers.IntegerField(required=False, help_text="Capacidad para dormir")
    numero_bastidor = serializers.RegexField(
        regex=r'^[A-Za-z0-9]+$',
        required=False,
        allow_blank=True,
        max_length=17,
        help_text="Número de bastidor (VIN) alfanumérico"
    )
    # Nuevos filtros para los campos agregados
    motor = serializers.CharField(required=False, help_text="Tipo de motor")
    cambio = serializers.ChoiceField(
        choices=Vehicle.CAMBIO_CHOICES,
        required=False,
        help_text="Tipo de cambio"
    )
    min_price = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, help_text="Precio mínimo"
    )
    max_price = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, help_text="Precio máximo"
    )
    purchase_date_from = serializers.DateField(required=False, help_text="Fecha de compra desde (YYYY-MM-DD)")
    purchase_date_to = serializers.DateField(required=False, help_text="Fecha de compra hasta (YYYY-MM-DD)")
    fecha_venta_from = serializers.DateField(required=False, help_text="Fecha de venta desde (YYYY-MM-DD)")
    fecha_venta_to = serializers.DateField(required=False, help_text="Fecha de venta hasta (YYYY-MM-DD)")
    precio_compra_min = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, help_text="Precio de compra mínimo"
    )
    precio_compra_max = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, help_text="Precio de compra máximo"
    )
    
    def validate(self, data):
        """
        Validaciones cruzadas para los filtros.
        """
        # Validar que min_price sea menor que max_price
        if data.get('min_price') and data.get('max_price'):
            if data['min_price'] > data['max_price']:
                raise serializers.ValidationError({
                    'min_price': 'El precio mínimo debe ser menor que el precio máximo.'
                })
        
        # Validar que purchase_date_from sea anterior a purchase_date_to
        if data.get('purchase_date_from') and data.get('purchase_date_to'):
            if data['purchase_date_from'] > data['purchase_date_to']:
                raise serializers.ValidationError({
                    'purchase_date_from': 'La fecha de compra desde debe ser anterior a la fecha de compra hasta.'
                })
        
        # Validar que fecha_venta_from sea anterior a fecha_venta_to
        if data.get('fecha_venta_from') and data.get('fecha_venta_to'):
            if data['fecha_venta_from'] > data['fecha_venta_to']:
                raise serializers.ValidationError({
                    'fecha_venta_from': 'La fecha de venta desde debe ser anterior a la fecha de venta hasta.'
                })
        
        # Validar que precio_compra_min sea menor que precio_compra_max
        if data.get('precio_compra_min') and data.get('precio_compra_max'):
            if data['precio_compra_min'] > data['precio_compra_max']:
                raise serializers.ValidationError({
                    'precio_compra_min': 'El precio de compra mínimo debe ser menor que el precio de compra máximo.'
                })
        
        # Validar capacidad para dormir
        if data.get('capacity_sleep') and data['capacity_sleep'] < 1:
            raise serializers.ValidationError({
                'capacity_sleep': 'La capacidad para dormir debe ser al menos 1.'
            })
        
        return data


class DaysSerializer(serializers.Serializer):
    reducida = serializers.IntegerField(required=False, min_value=1)
    baja = serializers.IntegerField(required=False, min_value=1)
    media = serializers.IntegerField(required=False, min_value=1)
    media_alta = serializers.IntegerField(required=False, min_value=1)
    alta = serializers.IntegerField(required=False, min_value=1)

    def to_internal_value(self, data):
        if 'media-alta' in data:
            data['media_alta'] = data.pop('media-alta')
        return super().to_internal_value(data)


class BulkUpdateDaysSerializer(serializers.Serializer):
    delegation_ids = serializers.ListField(
        child=serializers.IntegerField(),
        allow_empty=False
    )
    days = DaysSerializer(required=True)

    def validate_delegation_ids(self, value):
        """
        Check that all delegation IDs exist.
        """
        if not Delegation.objects.filter(id__in=value).count() == len(set(value)):
            raise serializers.ValidationError("One or more delegation IDs are invalid.")
        return value

    def validate(self, data):
        """
        Check that at least one day value is provided in the 'days' object.
        """
        if not data.get('days'):
            raise serializers.ValidationError({"days": "The 'days' object cannot be empty."})
        return data


class PublicVehicleSerializer(serializers.ModelSerializer):
    """
    Serializer for the public client view of vehicles.
    Provides all necessary details for display, excluding sensitive data.
    """
    images = VehicleImageSerializer(many=True, read_only=True)
    delegation_name = serializers.CharField(source="delegation.name", read_only=True)
    features = VehicleFeatureSerializer(many=True, source='vehiclefeature_set', read_only=True)
    accessories = AccessorySerializer(many=True, read_only=True)
    blocked_dates = VehicleBlockedDateSerializer(many=True, read_only=True)

    class Meta:
        model = Vehicle
        fields = [
            "id",
            "delegation",
            "delegation_name",
            "for_rental",
            "for_sale",
            "sale_type",
            "visible_on_web",
            "vehicle_model",
            "engine_power",
            "license_plate",
            "numero_bastidor",
            "mileage",
            "motor",
            "cambio",
            "vehicle_structure",
            "texto_destacado",
            "capacity_sleep",
            "capacity_eat",
            "capacity_travel",
            "capacity_children",
            "reduced_season_min_days",
            "reduced_season_price",
            "low_season_min_days",
            "low_season_price",
            "mid_season_min_days",
            "mid_season_price",
            "mid_high_season_min_days",
            "mid_high_season_price",
            "high_season_min_days",
            "high_season_price",
            "chassis_widened",
            "air_conditioning",
            "on_board_computer",
            "radio",
            "electric_mirrors",
            "cruise_control",
            "rear_bed_size",
            "foldable_bed_size",
            "overhead_bed_size",
            "dining_bed_size",
            "garage_door_size",
            "kitchen_stove_burners",
            "fridge_capacity",
            "water_heater",
            "heating_system",
            "sockets_12v",
            "usb_ports",
            "sockets_220v",
            "isofix",
            "length",
            "width",
            "height",
            "gross_weight",
            "bed_sheets",
            "kitchen_cloths",
            "pans",
            "pots",
            "plates",
            "glasses",
            "cutlery",
            "knives",
            "valor_fianza",
            "cutting_board",
            "toilet_chemical",
            "water_hose",
            "electricity_cable",
            "tv",
            "rear_camera",
            "reverse_sensor",
            "solar_panel",
            "fresh_water_capacity",
            "grey_water_capacity",
            "wc_capacity",
            "images",
            "brand",
            "url_pdf_instruction",
            "is_available",
            "blocked_dates",
            "features",
            "accessories",
        ]

    def to_representation(self, instance):
        rep = super().to_representation(instance)
        # numero_bastidor como cadena vacía si es nulo
        if rep.get('numero_bastidor') in (None, 'null'):
            rep['numero_bastidor'] = ''
        return rep

