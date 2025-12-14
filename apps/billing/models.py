from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

class Invoice(models.Model):
    STATUS_UNPAID = 'unpaid'
    STATUS_PAID = 'paid'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CREDIT_NOTE = 'credit_note'  # Status for rectification invoices (credit notes)

    STATUS_CHOICES = [
        (STATUS_UNPAID, _('Unpaid')),
        (STATUS_PAID, _('Paid')),
        (STATUS_CANCELLED, _('Cancelled')),
        (STATUS_CREDIT_NOTE, _('Credit Note')),
    ]

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_UNPAID,
        verbose_name=_('Status')
    )
    reservations = models.ManyToManyField(
        'reservations.Reservation',
        related_name='invoices',
        verbose_name=_('Reservations'),
        blank=True  # Allows credit notes to not have reservations directly
    )
    # Link to the original invoice for credit notes
    original_invoice = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='credit_notes',
        verbose_name=_('Original Invoice')
    )
    # Snapshot fields from Reservation
    customer_name = models.CharField(max_length=255, verbose_name=_('Customer Name'))
    customer_email = models.EmailField(verbose_name=_('Customer Email'))
    total_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name=_('Total Price'))

    # Delegation and commission fields
    delegation = models.ForeignKey(
        'delegation.Delegation',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='invoices',
        verbose_name=_('Delegation')
    )
    commission_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0, verbose_name=_('Commission Rate (%)'))
    commission_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name=_('Commission Amount'))
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('21.00'), verbose_name=_('VAT Rate (%)'))
    vat_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name=_('VAT Amount'))
    final_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name=_('Final Price'))
    invoice_number = models.CharField(max_length=50, blank=True, null=True, verbose_name=_('Invoice Number'))
    issue_date = models.DateField(null=True, blank=True, verbose_name=_('Issue Date'))
    due_date = models.DateField(null=True, blank=True, verbose_name=_('Due Date'))
    pdf_url = models.URLField(max_length=500, blank=True, null=True, verbose_name=_('PDF URL'))

    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_('Created At'))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_('Updated At'))

    class Meta:
        verbose_name = _('Invoice')
        verbose_name_plural = _('Invoices')

    def __str__(self):
        return f'Invoice {self.id}'

class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='items', verbose_name=_('Invoice'))
    description = models.CharField(max_length=255, verbose_name=_('Description'))
    quantity = models.PositiveIntegerField(default=1, verbose_name=_('Quantity'))
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, verbose_name=_('Unit Price'))

    class Meta:
        verbose_name = _('Invoice Item')
        verbose_name_plural = _('Invoice Items')

    def __str__(self):
        return self.description

    @property
    def total(self):
        return self.quantity * self.unit_price


class DelegationInvoiceControl(models.Model):
    """
    Modelo para controlar la numeración y fechas de emisión de facturas por delegación.
    Asegura que no se creen facturas con fechas anteriores a la última factura emitida.
    """
    delegation = models.OneToOneField(
        'delegation.Delegation',
        on_delete=models.CASCADE,
        related_name='invoice_control',
        verbose_name=_('Delegación')
    )
    last_invoice_number = models.IntegerField(
        default=0,
        verbose_name=_('Último Número de Factura'),
        help_text="Último número secuencial utilizado"
    )
    last_issue_date = models.DateField(
        null=True,
        blank=True,
        verbose_name=_('Última Fecha de Emisión'),
        help_text="Última fecha de emisión utilizada"
    )
    current_year = models.IntegerField(
        verbose_name=_('Año Actual'),
        help_text="Año actual de la secuencia"
    )
    current_prefix = models.CharField(
        max_length=10,
        verbose_name=_('Prefijo Actual'),
        help_text="Prefijo actual basado en la delegación"
    )
    
    class Meta:
        verbose_name = _('Control de Facturación')
        verbose_name_plural = _('Controles de Facturación')
    
    def __str__(self):
        return f'Control {self.delegation.name} - {self.current_year}-{self.current_prefix}-{self.last_invoice_number:04d}'
    
    def get_next_invoice_number(self):
        """Retorna el siguiente número de factura formateado."""
        next_num = self.last_invoice_number + 1
        return f"{self.current_year}-{self.current_prefix}-{next_num:04d}"
    
    def update_control(self, issue_date):
        """Actualiza el control con una nueva fecha de emisión."""
        from django.utils import timezone
        
        # Actualizar el año si cambió
        if issue_date.year != self.current_year:
            self.current_year = issue_date.year
            self.last_invoice_number = 0  # Reiniciar secuencia
        
        self.last_invoice_number += 1
        self.last_issue_date = issue_date
        self.save()
        
        return f"{self.current_year}-{self.current_prefix}-{self.last_invoice_number:04d}"


class DelegationInvoice(models.Model):
    """
    Factura generada por una delegación para facturar directamente a un cliente.
    Se basa en los datos de facturación de una reserva.
    """
    STATUS_DRAFT = 'draft'
    STATUS_ISSUED = 'issued'
    STATUS_PAID = 'paid'
    STATUS_CANCELLED = 'cancelled'
    STATUS_REFUND = 'refund'  # Estado para facturas rectificativas (abonos)
    
    STATUS_CHOICES = [
        (STATUS_DRAFT, _('Borrador')),
        (STATUS_ISSUED, _('Emitida')),
        (STATUS_PAID, _('Pagada')),
        (STATUS_CANCELLED, _('Cancelada')),
        (STATUS_REFUND, _('Abono')),
    ]
    
    # Número de factura único por delegación
    invoice_number = models.CharField(
        max_length=50,
        unique=True,
        verbose_name=_('Número de Factura'),
        help_text="Número único de factura (ej: DEL001-2025-0001)"
    )
    
    # Relación con la reserva
    reservation = models.ForeignKey(
        'reservations.Reservation',
        on_delete=models.PROTECT,
        related_name='delegation_invoices',
        verbose_name=_('Reserva')
    )
    
    # Delegación que emite la factura
    delegation = models.ForeignKey(
        'delegation.Delegation',
        on_delete=models.PROTECT,
        related_name='customer_invoices',
        verbose_name=_('Delegación')
    )
    
    # Estado de la factura
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
        verbose_name=_('Estado')
    )
    
    # Datos del cliente (snapshot de la reserva)
    customer_name = models.CharField(
        max_length=200,
        verbose_name=_('Nombre del Cliente'),
        help_text="Nombre completo del cliente para la factura"
    )
    customer_dni = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name=_('DNI/CIF del Cliente')
    )
    customer_email = models.EmailField(
        verbose_name=_('Email del Cliente')
    )
    customer_address = models.TextField(
        blank=True,
        null=True,
        verbose_name=_('Dirección del Cliente')
    )
    
    # Fechas
    issue_date = models.DateField(
        verbose_name=_('Fecha de Emisión'),
        help_text="Fecha en que se emite la factura"
    )
    due_date = models.DateField(
        blank=True,
        null=True,
        verbose_name=_('Fecha de Vencimiento')
    )
    payment_date = models.DateField(
        blank=True,
        null=True,
        verbose_name=_('Fecha de Pago')
    )
    
    # Importes
    subtotal = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_('Subtotal')
    )
    vat_percentage = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=21.00,
        verbose_name=_('IVA (%)')
    )
    vat_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_('Importe IVA')
    )
    total = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_('Total')
    )
    
    # Notas y observaciones
    notes = models.TextField(
        blank=True,
        null=True,
        verbose_name=_('Notas'),
        help_text="Notas adicionales para la factura"
    )
    
    # Método de pago
    payment_method = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name=_('Método de Pago')
    )
    
    # URL del PDF generado
    pdf_url = models.URLField(
        max_length=500,
        blank=True,
        null=True,
        verbose_name=_('URL del PDF')
    )
    
    # Timestamps
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_('Fecha de Creación')
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name=_('Fecha de Actualización')
    )
    
    # Usuario que creó la factura
    created_by = models.ForeignKey(
        'users.CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_delegation_invoices',
        verbose_name=_('Creado por')
    )
    
    class Meta:
        verbose_name = _('Factura de Delegación')
        verbose_name_plural = _('Facturas de Delegación')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['delegation', 'status']),
            models.Index(fields=['invoice_number']),
            models.Index(fields=['issue_date']),
        ]
    
    def __str__(self):
        return f'{self.invoice_number} - {self.customer_name}'
    
    def calculate_totals(self):
        """
        Calcula el subtotal (base imponible), IVA y total basándose en los items de la factura.
        Los precios de los items YA INCLUYEN IVA, por lo que debemos desglosarlo.
        """
        from decimal import Decimal
        
        # Calcular el total sumando todos los items (precio CON IVA incluido)
        items_total = sum(
            item.total for item in self.items.all()
        ) if hasattr(self, 'items') else Decimal('0.00')
        
        # Desglosar el IVA del total
        # total = base_imponible * (1 + vat_percentage/100)
        # base_imponible = total / (1 + vat_percentage/100)
        vat_multiplier = Decimal('1') + (self.vat_percentage / Decimal('100'))
        tax_base = items_total / vat_multiplier
        
        self.subtotal = tax_base  # Base imponible (sin IVA)
        self.vat_amount = items_total - tax_base  # IVA desglosado
        self.total = items_total  # Total con IVA incluido
    
    def generate_invoice_number(self, issue_date=None):
        """
        Genera un número de factura único usando el control de delegación.
        
        - YYYY: año de la fecha de emisión.
        - PREFIX: prefijo de dos letras configurado en la delegación.
        - NNNN: número correlativo de cuatro dígitos para la delegación en ese año.
        
        Ejemplo: 2025-BA-0001
        """
        from django.utils import timezone
        
        if issue_date is None:
            issue_date = self.issue_date or timezone.now().date()
        
        # Obtener o crear el control de facturación para esta delegación
        control, created = DelegationInvoiceControl.objects.get_or_create(
            delegation=self.delegation,
            defaults={
                'current_year': issue_date.year,
                'current_prefix': self._get_delegation_prefix(),
                'last_invoice_number': 0
            }
        )
        
        # Si el control fue recién creado, inicializarlo con los datos actuales
        if created:
            control.current_year = issue_date.year
            control.current_prefix = self._get_delegation_prefix()
            control.last_invoice_number = 0
            control.save()
        
        # Generar el número de factura usando el control
        return control.get_next_invoice_number()
    
    def _get_delegation_prefix(self):
        """Obtiene el prefijo de la delegación."""
        raw_prefix = self.delegation.reservation_code_prefix or self.delegation.name
        
        if raw_prefix:
            prefix = ''.join(filter(str.isalpha, raw_prefix.upper()))[:2]
        else:
            prefix = "XX"
        
        return prefix.ljust(2, 'X')
    
    def save(self, *args, **kwargs):
        is_new = self.pk is None
        
        # Generar número de factura si no existe
        if not self.invoice_number:
            self.invoice_number = self.generate_invoice_number(self.issue_date)
            
            # Actualizar el control de facturación
            if self.issue_date:
                control = DelegationInvoiceControl.objects.get_or_create(
                    delegation=self.delegation,
                    defaults={
                        'current_year': self.issue_date.year,
                        'current_prefix': self._get_delegation_prefix(),
                        'last_invoice_number': 0
                    }
                )[0]
                
                if is_new:  # Solo actualizar control en facturas nuevas
                    control.update_control(self.issue_date)
        
        # Calcular totales antes de guardar
        if self.pk:  # Solo si ya existe (para evitar problemas en creación)
            self.calculate_totals()
        
        super().save(*args, **kwargs)


class DelegationInvoiceItem(models.Model):
    """
    Línea de factura (item) para una DelegationInvoice.
    """
    invoice = models.ForeignKey(
        DelegationInvoice,
        on_delete=models.CASCADE,
        related_name='items',
        verbose_name=_('Factura')
    )
    description = models.CharField(
        max_length=255,
        verbose_name=_('Descripción')
    )
    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=1,
        verbose_name=_('Cantidad')
    )
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        verbose_name=_('Precio Unitario')
    )
    
    # Opcional: referencia al extra si este item es un extra
    extra = models.ForeignKey(
        'reservations.ReservationExtra',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='invoice_items',
        verbose_name=_('Extra de Reserva')
    )
    
    class Meta:
        verbose_name = _('Línea de Factura')
        verbose_name_plural = _('Líneas de Factura')
        ordering = ['id']
    
    def __str__(self):
        return f'{self.description} - {self.quantity} x {self.unit_price}'
    
    @property
    def total(self):
        """Calcula el total de esta línea."""
        return self.quantity * self.unit_price


class DepositInvoice(models.Model):
    """
    Factura/Recibo de fianza retenida.
    Se genera cuando se retiene total o parcialmente la fianza de una reserva.
    """
    STATUS_DRAFT = 'draft'
    STATUS_ISSUED = 'issued'
    STATUS_PAID = 'paid'
    STATUS_CANCELLED = 'cancelled'
    
    STATUS_CHOICES = [
        (STATUS_DRAFT, _('Borrador')),
        (STATUS_ISSUED, _('Emitida')),
        (STATUS_PAID, _('Pagada')),
        (STATUS_CANCELLED, _('Cancelada')),
    ]
    
    # Número de factura único
    invoice_number = models.CharField(
        max_length=50,
        unique=True,
        verbose_name=_('Número de Recibo'),
        help_text="Número único de recibo de fianza (ej: DEL001-2025-FIA-0001)"
    )
    
    # Relación con la reserva
    reservation = models.ForeignKey(
        'reservations.Reservation',
        on_delete=models.PROTECT,
        related_name='deposit_invoices',
        verbose_name=_('Reserva')
    )
    
    # Delegación que emite el recibo
    delegation = models.ForeignKey(
        'delegation.Delegation',
        on_delete=models.PROTECT,
        related_name='deposit_invoices',
        verbose_name=_('Delegación')
    )
    
    # Pago de confirmación de fianza (redsys_confirm)
    payment = models.ForeignKey(
        'reservations.ReservationPayment',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='deposit_invoice',
        verbose_name=_('Pago de Confirmación'),
        help_text="Pago de confirmación de la preautorización"
    )
    
    # Estado del recibo
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_DRAFT,
        verbose_name=_('Estado')
    )
    
    # Datos del cliente (snapshot de la reserva)
    customer_name = models.CharField(
        max_length=200,
        verbose_name=_('Nombre del Cliente')
    )
    customer_dni = models.CharField(
        max_length=20,
        blank=True,
        null=True,
        verbose_name=_('DNI/CIF del Cliente')
    )
    customer_email = models.EmailField(
        verbose_name=_('Email del Cliente')
    )
    customer_address = models.TextField(
        blank=True,
        null=True,
        verbose_name=_('Dirección del Cliente')
    )
    
    # Fechas
    issue_date = models.DateField(
        verbose_name=_('Fecha de Emisión'),
        help_text="Fecha en que se emite el recibo"
    )
    payment_date = models.DateField(
        blank=True,
        null=True,
        verbose_name=_('Fecha de Cobro'),
        help_text="Fecha en que se cobró la fianza retenida"
    )
    
    # Importes de fianza
    deposit_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_('Importe Total Fianza'),
        help_text="Importe total de la fianza preautorizada"
    )
    retained_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_('Importe Retenido'),
        help_text="Importe retenido de la fianza"
    )
    returned_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        verbose_name=_('Importe Devuelto'),
        help_text="Importe devuelto al cliente"
    )
    
    # Motivo de retención
    retention_reason = models.TextField(
        verbose_name=_('Motivo de Retención'),
        help_text="Descripción detallada del motivo de retención"
    )
    
    # Notas adicionales
    notes = models.TextField(
        blank=True,
        null=True,
        verbose_name=_('Notas'),
        help_text="Notas adicionales para el recibo"
    )
    
    # URL del PDF generado
    pdf_url = models.URLField(
        max_length=500,
        blank=True,
        null=True,
        verbose_name=_('URL del PDF')
    )
    
    # Timestamps
    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name=_('Fecha de Creación')
    )
    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name=_('Fecha de Actualización')
    )
    
    # Usuario que creó el recibo
    created_by = models.ForeignKey(
        'users.CustomUser',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_deposit_invoices',
        verbose_name=_('Creado por')
    )
    
    class Meta:
        verbose_name = _('Recibo de Fianza')
        verbose_name_plural = _('Recibos de Fianza')
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['delegation', 'status']),
            models.Index(fields=['invoice_number']),
            models.Index(fields=['issue_date']),
            models.Index(fields=['reservation']),
        ]
    
    def __str__(self):
        return f'{self.invoice_number} - {self.customer_name} - {self.retained_amount}€'
    
    def generate_invoice_number(self):
        """
        Genera un número de recibo único basado en la delegación y el año.
        Formato: DEL{delegation_id}-{year}-FIA-{sequential}
        Ejemplo: DEL001-2025-FIA-0001
        """
        from django.utils import timezone
        current_year = timezone.now().year
        
        # Obtener el último número de recibo de esta delegación para este año
        last_invoice = DepositInvoice.objects.filter(
            delegation=self.delegation,
            invoice_number__contains=f'-{current_year}-FIA-'
        ).order_by('-invoice_number').first()
        
        if last_invoice:
            # Extraer el número secuencial del último recibo
            try:
                last_number = int(last_invoice.invoice_number.split('-')[-1])
                next_number = last_number + 1
            except (ValueError, IndexError):
                next_number = 1
        else:
            next_number = 1
        
        # Formatear el número de recibo
        delegation_code = f"DEL{str(self.delegation.id).zfill(3)}"
        sequential = str(next_number).zfill(4)
        
        return f"{delegation_code}-{current_year}-FIA-{sequential}"
    
    def save(self, *args, **kwargs):
        # Generar número de recibo si no existe
        if not self.invoice_number:
            self.invoice_number = self.generate_invoice_number()
        
        # Calcular importe devuelto automáticamente
        self.returned_amount = self.deposit_amount - self.retained_amount
        
        super().save(*args, **kwargs)
