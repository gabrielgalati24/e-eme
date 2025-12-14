from django.contrib import admin
from .models import Delegation, Extra, SeasonPrice

class ExtraInline(admin.TabularInline):
    model = Extra
    extra = 1  # Número de formularios extra para mostrar

class SeasonPriceInline(admin.TabularInline):
    model = SeasonPrice
    extra = 1

@admin.register(Delegation)
class DelegationAdmin(admin.ModelAdmin):
    list_display = ('name', 'location', 'cif', 'visible', 'is_archived')
    list_filter = ('visible', 'is_archived', 'provincia')
    search_fields = ('name', 'location', 'cif', 'razon_social')
    inlines = [ExtraInline, SeasonPriceInline]

    fieldsets = (
        ('Información General', {
            'fields': ('name', 'location', 'visible', 'mostrar_por_defecto')
        }),
        ('Datos Fiscales y de Empresa', {
            'fields': ('razon_social', 'cif', 'direccion', 'localidad', 'provincia', 'cp')
        }),
        ('Datos de IVA', {
            'fields': ('delegation_vat_label', 'delegation_vat_percentage', 'client_vat_label', 'client_vat_percentage')
        }),
        ('Configuración Web y Ubicación', {
            'fields': ('url_amigable', 'slug_wordpress', 'url_resenas_google', 'warehouse_address', 'google_maps_url')
        }),
        ('Datos de Contacto', {
            'fields': ('nombre_contacto', 'telefono', 'email', 'direccion_contacto', 'localidad_contacto', 'provincia_contacto', 'emails_formularios')
        }),
        ('Comisión', {
            'fields': ('comision',)
        }),
        ('Documentos y Enlaces', {
            'fields': ('pdf_instructions', 'concertar_visita_modelos', 'concertar_visita_ocasion')
        }),
        ('Términos y Condiciones', {
            'fields': ('terms_and_conditions',)
        }),
        ('Estado de Archivo', {
            'fields': ('is_archived', 'archived_at')
        }),
        ('Legacy', {
            'classes': ('collapse',),
            'fields': ('old_id',)
        }),
    )

    readonly_fields = ('archived_at',)

# El modelo Extra y SeasonPrice se pueden registrar por separado si se desea una gestión detallada
# admin.site.register(Extra)
# admin.site.register(SeasonPrice)
