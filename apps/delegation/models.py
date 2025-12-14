from django.db import models


class Delegation(models.Model):
    # ID original de la migración (para mantener relaciones con datos viejos)
    old_id = models.IntegerField(unique=True, blank=True, null=True, help_text="ID original del sistema anterior")
    
    name = models.CharField(max_length=100, blank=True, null=True)
    location = models.CharField(max_length=255, blank=True, null=True)

    # Datos Generales
    url_amigable = models.SlugField(max_length=100, blank=True, null=True)
    slug_wordpress = models.CharField(max_length=200, blank=True, null=True, help_text="Slug usado en WordPress")
    url_resenas_google = models.URLField(max_length=500, blank=True, null=True)
    razon_social = models.CharField(max_length=255, blank=True, null=True)
    cif = models.CharField(max_length=50, blank=True, null=True)
    direccion = models.CharField(max_length=255, blank=True, null=True)
    localidad = models.CharField(max_length=100, blank=True, null=True)
    provincia = models.CharField(max_length=100, blank=True, null=True)
    cp = models.CharField(max_length=20, blank=True, null=True)
    warehouse_address = models.CharField(max_length=255, blank=True, null=True, help_text="Ubicación exacta de la nave")
    google_maps_url = models.URLField(max_length=500, blank=True, null=True, help_text="URL de Google Maps")
    comision = models.DecimalField(max_digits=5, decimal_places=2, default=0, blank=True, null=True)

    reservation_code_prefix = models.CharField(
        max_length=2,
        blank=True,
        null=True,
        help_text="Prefijo de dos letras para generar códigos de reserva"
    )

    # Datos de IVA
    delegation_vat_label = models.CharField(max_length=50, default='IVA', blank=True, null=True, help_text="Etiqueta para el IVA de la delegación.")
    delegation_vat_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=21.00, blank=True, null=True, help_text="Porcentaje de IVA de la delegación.")
    client_vat_label = models.CharField(max_length=50, default='IVA', blank=True, null=True, help_text="Etiqueta para el IVA del cliente.")
    client_vat_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=21.00, blank=True, null=True, help_text="Porcentaje de IVA del cliente.")

    visible = models.BooleanField(default=True)
    mostrar_por_defecto = models.BooleanField(default=False)

    # Datos de Contacto
    nombre_contacto = models.CharField(max_length=100, blank=True, null=True)
    telefono = models.CharField(max_length=50, blank=True, null=True)
    email = models.EmailField(max_length=100, blank=True, null=True)
    direccion_contacto = models.CharField(max_length=255, blank=True, null=True)
    localidad_contacto = models.CharField(max_length=100, blank=True, null=True)
    provincia_contacto = models.CharField(max_length=100, blank=True, null=True)
    emails_formularios = models.TextField(blank=True, null=True)
    concertar_visita_modelos = models.URLField(max_length=500, blank=True, null=True)
    concertar_visita_ocasion = models.URLField(max_length=500, blank=True, null=True)

    # Datos de Acceso
    # fecha_alta = models.DateTimeField(auto_now_add=True)
    # login = models.CharField(max_length=100, blank=True, null=True)
    # cambiar_password = models.BooleanField(default=False)

    # Ficheros
    pdf_instructions = models.URLField(max_length=500, blank=True, null=True)
    
    # Texto de aceptación de condiciones
    terms_and_conditions = models.TextField(blank=True, null=True)
    
    # Campos de archivado
    is_archived = models.BooleanField(default=False, help_text="Indica si la delegación está archivada")
    archived_at = models.DateTimeField(null=True, blank=True, help_text="Fecha y hora cuando se archivó la delegación")

    class Meta:
        permissions = [
            ("can_read_delegation", "Puede leer la delegación"),
            ("can_create_delegation", "Puede crear una delegación"),
            ("can_edit_delegation", "Puede editar la delegación"),
            ("can_delete_delegation", "Puede eliminar la delegación"),
        ]

    def __str__(self):
        return self.name if self.name else "Delegación sin nombre"
    
    @classmethod
    def get_by_old_id(cls, old_id):
        """Busca una delegación por su ID original del sistema anterior"""
        try:
            return cls.objects.get(old_id=old_id)
        except cls.DoesNotExist:
            return None
    
    @property 
    def legacy_id(self):
        """Alias para old_id para claridad"""
        return self.old_id
    
    def archive(self):
        """Archiva la delegación y actualiza sus vehículos."""
        from django.utils import timezone
        from django.apps import apps

        self.is_archived = True
        self.archived_at = timezone.now()
        self.save()

        # Usar el manager que incluye todos los vehículos, sin filtrar por delegación archivada
        Vehicle = apps.get_model('products', 'Vehicle')
        Vehicle.all_objects.filter(delegation=self).update(visible_on_web=False, is_available=False)
    
    def unarchive(self):
        """Desarchiva la delegación"""
        self.is_archived = False
        self.archived_at = None
        self.save()
    
    @classmethod
    def get_active(cls):
        """Obtiene solo las delegaciones activas (no archivadas)"""
        return cls.objects.filter(is_archived=False)
    
    @classmethod
    def get_archived(cls):
        """Obtiene solo las delegaciones archivadas"""
        return cls.objects.filter(is_archived=True)


class Extra(models.Model):
    delegation = models.ForeignKey(Delegation, on_delete=models.CASCADE, related_name='extras')
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True, null=True)
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    visible_en_web = models.BooleanField(default=True, help_text="Indica si el extra es visible en la web")

    def __str__(self):
        return self.nombre


class SeasonPrice(models.Model):
    """
    Modelo para gestionar precios específicos por temporada a nivel de delegación.
    """
    SEASON_CHOICES = [
        ('reduced', 'Temporada Reducida'),
        ('low', 'Temporada Baja'),
        ('mid', 'Temporada Media'),
        ('mid_high', 'Temporada Media-Alta'),
        ('high', 'Temporada Alta'),
    ]
    
    # Colores por defecto para cada temporada
    SEASON_COLORS = {
        'reduced': '#FFEB3B',  # Amarillo
        'low': '#2196F3',      # Azul
        'mid': '#4CAF50',      # Verde
        'mid_high': '#E91E63', # Rosa
        'high': '#9C27B0',     # Púrpura
    }
    
    delegation = models.ForeignKey(Delegation, on_delete=models.CASCADE, related_name='season_prices')
    season_type = models.CharField(max_length=10, choices=SEASON_CHOICES)
    min_days = models.PositiveIntegerField(help_text="Días mínimos para esta temporada")
    default_price = models.DecimalField(max_digits=10, decimal_places=2, help_text="Precio por defecto para esta temporada")
    color = models.CharField(max_length=7, blank=True, null=True, help_text="Color en formato hexadecimal (ejemplo: #FF0000)")
    
    class Meta:
        unique_together = ['delegation', 'season_type']
        verbose_name = "Precio de temporada"
        verbose_name_plural = "Precios de temporada"
        ordering = ['season_type']
    
    def save(self, *args, **kwargs):
        # Asignar color por defecto si no se especifica uno
        if not self.color:
            self.color = self.SEASON_COLORS.get(str(self.season_type), '#FFFFFF')
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.delegation.name} - {self.get_season_type_display()}: {self.default_price}€"
