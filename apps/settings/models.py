from django.db import models
from django.core.exceptions import ValidationError


class CompanySetting(models.Model):
    """
    Modelo para almacenar la configuración de la empresa.
    Está diseñado para tener solo una instancia (Singleton).
    """
    # Datos de la empresa
    company_name = models.CharField(
        max_length=255,
        verbose_name="Nombre de la Empresa",
        help_text="Razón social o nombre de la empresa",
        blank=True,
        null=True
    )
    cif = models.CharField(
        max_length=20,
        verbose_name="CIF",
        help_text="CIF de la empresa",
        blank=True,
        null=True
    )
    address = models.CharField(
        max_length=255,
        verbose_name="Dirección",
        help_text="Dirección de la empresa",
        blank=True,
        null=True
    )
    city = models.CharField(
        max_length=100,
        verbose_name="Ciudad",
        help_text="Ciudad",
        blank=True,
        null=True
    )
    postal_code = models.CharField(
        max_length=20,
        verbose_name="Código Postal",
        help_text="Código postal",
        blank=True,
        null=True
    )
    
    # Datos bancarios y contacto
    bank_account = models.CharField(
        max_length=255,
        verbose_name="Cuenta Bancaria",
        help_text="IBAN de la cuenta bancaria de la empresa",
        blank=True,
        null=True
    )
    contact_number = models.CharField(
        max_length=20,
        verbose_name="Número de Contacto",
        help_text="Número de teléfono de contacto de la empresa",
        blank=True,
        null=True
    )
    
    # Control de facturación de comisiones (Invoice)
    commission_invoice_last_number = models.IntegerField(
        default=0,
        verbose_name="Último Número de Factura de Comisión",
        help_text="Último número secuencial de factura de comisión utilizado"
    )
    commission_invoice_last_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="Última Fecha de Emisión de Factura de Comisión",
        help_text="Última fecha de emisión de factura de comisión"
    )
    commission_invoice_current_year = models.IntegerField(
        null=True,
        blank=True,
        verbose_name="Año Actual de Facturas de Comisión",
        help_text="Año actual para la secuencia de facturas de comisión"
    )
    commission_invoice_prefix = models.CharField(
        max_length=10,
        default="COM",
        verbose_name="Prefijo de Facturas de Comisión",
        help_text="Prefijo para las facturas de comisión (ej: COM, FC, etc.)"
    )

    def __str__(self):
        return "Configuración de la empresa"

    class Meta:
        verbose_name = "Configuración de la empresa"
        verbose_name_plural = "Configuración de la empresa"

    def save(self, *args, **kwargs):
        if not self.pk and CompanySetting.objects.exists():
            raise ValidationError('Solo puede existir una instancia de Configuración de la empresa.')
        
        # Inicializar año si está vacío
        if not self.commission_invoice_current_year:
            from django.utils import timezone
            self.commission_invoice_current_year = timezone.now().year
        
        return super(CompanySetting, self).save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, created = cls.objects.get_or_create(pk=1)
        return obj
    
    def get_next_commission_invoice_number(self):
        """Retorna el siguiente número de factura de comisión disponible."""
        next_num = self.commission_invoice_last_number + 1
        year = self.commission_invoice_current_year or self.get_current_year()
        prefix = self.commission_invoice_prefix or "COM"
        return f"{year}-{prefix}-{next_num:04d}"
    
    def update_commission_invoice_control(self, issue_date):
        """Actualiza el control con una nueva fecha de emisión."""
        from django.utils import timezone
        
        # Actualizar el año si cambió
        current_year = self.commission_invoice_current_year or timezone.now().year
        if issue_date.year != current_year:
            self.commission_invoice_current_year = issue_date.year
            self.commission_invoice_last_number = 0  # Reiniciar secuencia
        
        self.commission_invoice_last_number += 1
        self.commission_invoice_last_date = issue_date
        self.save()
        
        prefix = self.commission_invoice_prefix or "COM"
        return f"{self.commission_invoice_current_year}-{prefix}-{self.commission_invoice_last_number:04d}"
    
    @staticmethod
    def get_current_year():
        from django.utils import timezone
        return timezone.now().year

