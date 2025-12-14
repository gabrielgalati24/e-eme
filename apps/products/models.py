# apps/products/models.py
from django.db import models
from django.core.exceptions import ValidationError
from apps.delegation.models import Delegation


class VehicleManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(delegation__is_archived=False)


class Vehicle(models.Model):
    # Campo para mantener el ID original del sistema anterior
    old_id = models.IntegerField(null=True, blank=True, unique=True, help_text="ID original del vehículo en el sistema anterior")
    
    # Tipos de venta
    NEW = "new"
    SECOND_HAND = "second_hand"
    SALE_TYPE_CHOICES = [
        (NEW, "Nuevo"),
        (SECOND_HAND, "Segunda mano"),
    ]

    for_rental = models.BooleanField(default=False, db_index=True, help_text="Disponible para alquiler")
    for_sale = models.BooleanField(default=False, db_index=True, help_text="Disponible para venta")
    sale_type = models.CharField(
        max_length=20,
        choices=SALE_TYPE_CHOICES,
        null=True,
        blank=True,
        help_text="Tipo de venta (nuevo o segunda mano)"
    )
    delegation = models.ForeignKey(
        Delegation, on_delete=models.CASCADE, related_name="vehicles", db_index=True
    )
    visible_on_web = models.BooleanField(default=True, db_index=True)
    vehicle_model = models.CharField(max_length=100, db_index=True)
    engine_power = models.CharField(max_length=10)
    license_plate = models.CharField(max_length=20, unique=True, db_index=True)
    numero_bastidor = models.CharField(max_length=17, null=True, blank=True, db_index=True, help_text="Número de bastidor (VIN)")
    mileage = models.PositiveIntegerField(default=0, help_text="Kilometraje actual del vehículo")
    purchase_date = models.DateField(null=True, blank=True, db_index=True)
    sale_date = models.DateField(null=True, blank=True)
    purchase_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    sale_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )
    
    # Nuevos campos agregados
    motor = models.CharField(max_length=100, null=True, blank=True, help_text="Tipo de motor del vehículo")
    
    MANUAL = "manual"
    AUTOMATICO = "automatico"
    SEMIAUTOMATICO = "semiautomatico"
    CAMBIO_CHOICES = [
        (MANUAL, "Manual"),
        (AUTOMATICO, "Automático"),
        (SEMIAUTOMATICO, "Semiautomático"),
    ]
    cambio = models.CharField(max_length=20, choices=CAMBIO_CHOICES, default=MANUAL, help_text="Tipo de cambio")
    
    fecha_venta = models.DateField(null=True, blank=True, help_text="Fecha de venta del vehículo")
    fecha_compra = models.DateField(null=True, blank=True, help_text="Fecha de compra del vehículo")
    precio_compra = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True, help_text="Precio de compra del vehículo"
    )
    capacity_sleep = models.PositiveIntegerField(db_index=True)
    capacity_eat = models.PositiveIntegerField()
    capacity_travel = models.PositiveIntegerField()
    capacity_children = models.PositiveIntegerField(default=0, help_text="Número de pasajeros niños")

    reduced_season_min_days = models.PositiveIntegerField()
    reduced_season_price = models.DecimalField(max_digits=6, decimal_places=2)
    low_season_min_days = models.PositiveIntegerField()
    low_season_price = models.DecimalField(max_digits=6, decimal_places=2)
    mid_season_min_days = models.PositiveIntegerField()
    mid_season_price = models.DecimalField(max_digits=6, decimal_places=2)
    mid_high_season_min_days = models.PositiveIntegerField(default=3, help_text="Días mínimos para temporada Media-Alta")
    mid_high_season_price = models.DecimalField(max_digits=6, decimal_places=2, default=0.00, help_text="Precio para temporada Media-Alta")
    high_season_min_days = models.PositiveIntegerField()
    high_season_price = models.DecimalField(max_digits=6, decimal_places=2)

    chassis_widened = models.BooleanField(default=False)
    
    # Aire acondicionado con opciones
    SIN_AC = "sin_ac"
    AC_CABINA = "ac_cabina"
    AC_HABITACULO = "ac_habitaculo"
    AC_CHOICES = [
        (SIN_AC, "Sin aire acondicionado"),
        (AC_CABINA, "Aire acondicionado cabina"),
        (AC_HABITACULO, "Aire acondicionado habitáculo"),
    ]
    # Antes era CharField con choices (sin_ac / ac_cabina / ac_habitaculo).
    # Ahora se convierte a BooleanField: True = tiene AC, False = sin AC.
    air_conditioning = models.BooleanField(default=False, db_index=True, help_text="Indica si el vehículo tiene aire acondicionado")
    
    # Tipo de estructura del vehículo (AC o camper)
    PERFILADA = "perfilada"
    CAPUCHINA = "capuchina"
    CAMPER = "camper"
    GRAN_CAMPER = "gran_camper"
    DESCONOCIDO = "desconocido"
    VEHICLE_STRUCTURE_CHOICES = [
        (PERFILADA, "Perfilada"),
        (CAPUCHINA, "Capuchina"),
        (CAMPER, "Camper"),
        (GRAN_CAMPER, "Gran Camper"),
        (DESCONOCIDO, "Desconocido"),
    ]
    vehicle_structure = models.CharField(max_length=20, choices=VEHICLE_STRUCTURE_CHOICES, default=DESCONOCIDO, help_text="Tipo de estructura del vehículo")
    
    # Texto destacado del vehículo
    texto_destacado = models.CharField(max_length=200, null=True, blank=True, help_text="Texto destacado o descripción especial del vehículo")
    
    on_board_computer = models.BooleanField(default=False)
    radio = models.BooleanField(default=False)
    electric_mirrors = models.BooleanField(default=False)
    cruise_control = models.BooleanField(default=False)

    rear_bed_size = models.CharField(max_length=20, null=True, blank=True)
    foldable_bed_size = models.CharField(max_length=20, null=True, blank=True)
    overhead_bed_size = models.CharField(max_length=20, null=True, blank=True)
    dining_bed_size = models.CharField(max_length=20, null=True, blank=True)
    garage_door_size = models.CharField(max_length=20, null=True, blank=True)
    kitchen_stove_burners = models.PositiveIntegerField()
    fridge_capacity = models.PositiveIntegerField()
    water_heater = models.CharField(max_length=50)
    heating_system = models.CharField(max_length=50)
    sockets_12v = models.PositiveIntegerField()
    usb_ports = models.PositiveIntegerField()
    sockets_220v = models.PositiveIntegerField()
    isofix = models.BooleanField(default=False)

    length = models.DecimalField(max_digits=5, decimal_places=2)
    width = models.DecimalField(max_digits=5, decimal_places=2)
    height = models.DecimalField(max_digits=5, decimal_places=2)
    gross_weight = models.PositiveIntegerField()

    bed_sheets = models.PositiveIntegerField()
    kitchen_cloths = models.PositiveIntegerField()
    pans = models.PositiveIntegerField()
    pots = models.PositiveIntegerField()
    plates = models.PositiveIntegerField()
    glasses = models.PositiveIntegerField()
    cutlery = models.PositiveIntegerField()
    knives = models.PositiveIntegerField()
    cutting_board = models.BooleanField(default=False)
    toilet_chemical = models.BooleanField(default=False)
    water_hose = models.BooleanField(default=False)
    electricity_cable = models.BooleanField(default=False)
    tv = models.BooleanField(default=False)
    rear_camera = models.BooleanField(default=False)
    reverse_sensor = models.BooleanField(default=False)
    solar_panel = models.BooleanField(default=False)

    fresh_water_capacity = models.PositiveIntegerField()
    grey_water_capacity = models.PositiveIntegerField()
    wc_capacity = models.PositiveIntegerField()

    brand = models.CharField(max_length=100, null=True, blank=True, db_index=True)
    # O si usas un modelo Brand: brand = models.ForeignKey(Brand, on_delete=..., ...)

    # Relación M2M con características adicionales a través de VehicleFeature
    features = models.ManyToManyField("Feature", through="VehicleFeature", blank=True)

    valor_fianza = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    url_pdf_instruction = models.URLField(max_length=500, null=True, blank=True)
    is_available = models.BooleanField(default=True, db_index=True)

    objects = VehicleManager()  # El manager por defecto que excluye delegaciones archivadas
    all_objects = models.Manager()  # Un manager que incluye todos los vehículos

    class Meta:
        # Añadimos los permisos (algunos ya serían por defecto, pero los reiteramos)
        permissions = [
            # ('view_vehicle', 'Puede ver vehículos'),
            # ('add_vehicle', 'Puede crear vehículos'),
            # ('change_vehicle', 'Puede editar vehículos'),
            # ('delete_vehicle', 'Puede eliminar vehículos'),
            # # Permiso personalizado, si deseas controlar la acción de "duplicar"
            ("duplicate_vehicle", "Puede duplicar un vehículo"),
        ]
        
        # Índices compuestos para mejorar consultas comunes
        indexes = [
            models.Index(fields=['delegation', 'for_rental']),
            models.Index(fields=['delegation', 'for_sale']),
            models.Index(fields=['delegation', 'is_available']),
            models.Index(fields=['is_available', 'visible_on_web']),
            models.Index(fields=['capacity_sleep', 'delegation']),
            models.Index(fields=['purchase_date', 'delegation']),
        ]

    def __str__(self):
        return f"{self.vehicle_model} - {self.license_plate}"

    def clean(self):
        if (
            self.sale_date
            and self.purchase_date
            and self.sale_date < self.purchase_date
        ):
            raise ValidationError(
                "La fecha de venta no puede ser anterior a la fecha de compra."
            )


class Feature(models.Model):
    CATEGORY_CHOICES = [
        ('dimensions', 'Dimensiones y Capacidades'),
        ('equipment', 'Equipamiento'),
        ('accessories', 'Accesorios'),
        ('features', 'Características'),
    ]
    
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='features')
    is_boolean = models.BooleanField(default=True)
    default_value = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name


class VehicleFeature(models.Model):
    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE)
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE)
    value = models.CharField(max_length=255, help_text="Valor específico de la característica para este vehículo (e.g., 'Sí', '1.80m', '90L')")

    class Meta:
        unique_together = ('vehicle', 'feature')
        verbose_name = "Característica de Vehículo"
        verbose_name_plural = "Características de Vehículos"

    def __str__(self):
        return f"{self.vehicle.vehicle_model} - {self.feature.name}: {self.value}"


class VehicleImage(models.Model):
    vehicle = models.ForeignKey(
        Vehicle, related_name="images", on_delete=models.CASCADE
    )
    image_url = models.URLField(max_length=500)
    is_principal = models.BooleanField(default=False, help_text="Marcar como foto principal del vehículo")
    order = models.PositiveIntegerField(default=0, help_text="Orden de la imagen en la galería")

    class Meta:
        ordering = ['order']
        verbose_name = "Imagen de Vehículo"
        verbose_name_plural = "Imágenes de Vehículos"

    def __str__(self):
        return f"Image for {self.vehicle.vehicle_model} ({'Principal' if self.is_principal else self.order})"

    def save(self, *args, **kwargs):
        # Si esta imagen se marca como principal, desmarcar las otras del mismo vehículo
        if self.is_principal:
            VehicleImage.objects.filter(vehicle=self.vehicle).exclude(pk=self.pk).update(is_principal=False)
        super().save(*args, **kwargs)


class VehicleInstructionsFile(models.Model):
    vehicle = models.ForeignKey(
        Vehicle, related_name="instruction_files", on_delete=models.CASCADE
    )
    instructions_file = models.FileField(upload_to="vehicle_instructions")
    url_pdf_instruction = models.URLField(max_length=500, null=True, blank=True)

    def __str__(self):
        return f"Instructions for {self.vehicle.vehicle_model}"


class VehicleBlockedDate(models.Model):
    vehicle = models.ForeignKey(
        Vehicle, related_name="blocked_dates", on_delete=models.CASCADE
    )
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=200, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.vehicle.vehicle_model} bloqueado del {self.start_date} al {self.end_date}"

    def clean(self):
        if self.start_date >= self.end_date:
            raise ValidationError("La fecha de inicio debe ser anterior a la fecha de fin.")
        
        # Verificar superposición con otros bloqueos para el mismo vehículo
        overlapping = VehicleBlockedDate.objects.filter(
            vehicle=self.vehicle,
            start_date__lt=self.end_date,
            end_date__gt=self.start_date
        ).exclude(pk=self.pk)
        
        if overlapping.exists():
            raise ValidationError(
                "Las fechas seleccionadas se superponen con otro bloqueo existente para este vehículo."
            )

    class Meta:
        verbose_name = "Fecha de bloqueo de vehículo"
        verbose_name_plural = "Fechas de bloqueo de vehículos"


class Accessory(models.Model):
    CATEGORY_CHOICES = [
        ('general', 'General'),
        ('comfort', 'Comodidad'),
        ('technical', 'Técnico'),
        ('security', 'Seguridad'),
        ('kitchen', 'Cocina'),
        ('camping', 'Camping'),
        ('electronics', 'Electrónica'),
    ]
    
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, null=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='general')
    is_optional = models.BooleanField(default=False)
    price_extra = models.DecimalField(max_digits=8, decimal_places=2, default=0, blank=True, null=True)
    
    # Relación con vehículos - un accesorio puede estar en muchos vehículos
    vehicles = models.ManyToManyField(Vehicle, related_name="accessories", blank=True)
    
    def __str__(self):
        return self.name
    
    class Meta:
        verbose_name = "Accesorio de vehículo"
        verbose_name_plural = "Accesorios de vehículos"
