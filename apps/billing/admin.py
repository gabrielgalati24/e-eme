from django.contrib import admin
from .models import Invoice, InvoiceItem, DelegationInvoice, DelegationInvoiceItem

class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 1  # Number of extra forms to display
    readonly_fields = ('total',)

@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'status',
        'customer_name',
        'delegation',
        'total_price',
        'commission_amount',
        'final_price',
        'created_at',
    )
    list_filter = ('status', 'delegation', 'created_at')
    search_fields = ('customer_name', 'customer_email', 'reservations__id')
    readonly_fields = ('created_at', 'updated_at')
    inlines = [InvoiceItemInline]

@admin.register(InvoiceItem)
class InvoiceItemAdmin(admin.ModelAdmin):
    list_display = ('id', 'invoice', 'description', 'quantity', 'unit_price', 'total')
    list_filter = ('invoice__delegation',)
    search_fields = ('description', 'invoice__id')
    readonly_fields = ('total',)


class DelegationInvoiceItemInline(admin.TabularInline):
    model = DelegationInvoiceItem
    extra = 1
    readonly_fields = ('total',)


@admin.register(DelegationInvoice)
class DelegationInvoiceAdmin(admin.ModelAdmin):
    list_display = (
        'invoice_number',
        'status',
        'customer_name',
        'delegation',
        'reservation',
        'subtotal',
        'vat_amount',
        'total',
        'issue_date',
        'created_at',
    )
    list_filter = ('status', 'delegation', 'issue_date', 'created_at')
    search_fields = (
        'invoice_number',
        'customer_name',
        'customer_email',
        'customer_dni',
        'reservation__code',
    )
    readonly_fields = (
        'invoice_number',
        'subtotal',
        'vat_amount',
        'total',
        'created_at',
        'updated_at',
        'created_by',
    )
    inlines = [DelegationInvoiceItemInline]
    
    fieldsets = (
        ('Información de Factura', {
            'fields': ('invoice_number', 'status', 'reservation', 'delegation', 'created_by')
        }),
        ('Datos del Cliente', {
            'fields': ('customer_name', 'customer_dni', 'customer_email', 'customer_address')
        }),
        ('Fechas', {
            'fields': ('issue_date', 'due_date', 'payment_date')
        }),
        ('Importes', {
            'fields': ('subtotal', 'vat_percentage', 'vat_amount', 'total')
        }),
        ('Información Adicional', {
            'fields': ('notes', 'payment_method', 'pdf_url')
        }),
        ('Metadatos', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    
    def save_model(self, request, obj, form, change):
        """Asigna el usuario que crea la factura si es nueva."""
        if not change:  # Si es una nueva factura
            obj.created_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(DelegationInvoiceItem)
class DelegationInvoiceItemAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'invoice',
        'description',
        'quantity',
        'unit_price',
        'total',
    )
    list_filter = ('invoice__delegation', 'invoice__status')
    search_fields = ('description', 'invoice__invoice_number')
    readonly_fields = ('total',)
