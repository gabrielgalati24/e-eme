from rest_framework import serializers
from .models import Delegation, Extra


class ExtraSerializer(serializers.ModelSerializer):
    delegation_id = serializers.IntegerField(write_only=True, required=False)
    
    class Meta:
        model = Extra
        fields = ['id', 'nombre', 'descripcion', 'precio', 'delegation', 'delegation_id', 'visible_en_web']
        read_only_fields = ['delegation']
        error_messages = {
            'precio': {
                'max_digits': 'Asegúrese de que no hay más de 8 dígitos en total.',
                'max_decimal_places': 'Asegúrese de que no hay más de 2 dígitos decimales.',
                'invalid': 'Introduzca un número válido.'
            }
        }


class DelegationSerializer(serializers.ModelSerializer):
    extras = ExtraSerializer(many=True, read_only=True)
    
    # Campos de control de facturación (read-only en este serializer)
    invoice_control_last_number = serializers.SerializerMethodField()
    invoice_control_last_date = serializers.SerializerMethodField()
    invoice_control_current_year = serializers.SerializerMethodField()
    invoice_control_current_prefix = serializers.SerializerMethodField()
    invoice_control_next_number = serializers.SerializerMethodField()
    
    class Meta:
        model = Delegation
        fields = [
            "id",
            "name",
            "location",
            "slug_wordpress",
            "url_amigable",
            "url_resenas_google",
            "razon_social",
            "cif",
            "direccion",
            "localidad",
            "provincia",
            "cp",
            "warehouse_address",
            "google_maps_url",
            "comision",
            "reservation_code_prefix",
            "delegation_vat_label",
            "delegation_vat_percentage",
            "client_vat_label",
            "client_vat_percentage",
            "visible",
            "mostrar_por_defecto",
            "nombre_contacto",
            "telefono",
            "email",
            "direccion_contacto",
            "localidad_contacto",
            "provincia_contacto",
            "emails_formularios",
            "concertar_visita_modelos",
            "concertar_visita_ocasion",
            "pdf_instructions",
            "terms_and_conditions",
            "extras",
            "is_archived",
            "archived_at",
            # Campos de control de facturación
            "invoice_control_last_number",
            "invoice_control_last_date",
            "invoice_control_current_year",
            "invoice_control_current_prefix",
            "invoice_control_next_number",
        ]
        read_only_fields = [
            "archived_at",
            "invoice_control_last_number",
            "invoice_control_last_date",
            "invoice_control_current_year",
            "invoice_control_current_prefix",
            "invoice_control_next_number",
        ]
        error_messages = {
            'comision': {
                'max_digits': 'Asegúrese de que no hay más de 5 dígitos en total.',
                'max_decimal_places': 'Asegúrese de que no hay más de 2 dígitos decimales.',
                'invalid': 'Introduzca un número válido.',
                'max_whole_digits': 'Asegúrese de que no hay más de 3 dígitos antes del punto decimal.'
            },
            'url_amigable': {
                'unique': 'Ya existe una delegación con esta URL amigable.',
                'invalid': 'La URL amigable solo puede contener letras, números, guiones y guiones bajos.'
            }
        }
    
    def get_invoice_control_last_number(self, obj):
        """Retorna el último número de factura."""
        if hasattr(obj, 'invoice_control'):
            return obj.invoice_control.last_invoice_number
        return 0
    
    def get_invoice_control_last_date(self, obj):
        """Retorna la última fecha de emisión."""
        if hasattr(obj, 'invoice_control'):
            return obj.invoice_control.last_issue_date
        return None
    
    def get_invoice_control_current_year(self, obj):
        """Retorna el año actual del control."""
        if hasattr(obj, 'invoice_control'):
            return obj.invoice_control.current_year
        from django.utils import timezone
        return timezone.now().year
    
    def get_invoice_control_current_prefix(self, obj):
        """Retorna el prefijo actual del control."""
        if hasattr(obj, 'invoice_control'):
            return obj.invoice_control.current_prefix
        # Generar prefijo si no existe control
        raw_prefix = obj.reservation_code_prefix or obj.name
        if raw_prefix:
            prefix = ''.join(filter(str.isalpha, raw_prefix.upper()))[:2]
        else:
            prefix = "XX"
        return prefix.ljust(2, 'X')
    
    def get_invoice_control_next_number(self, obj):
        """Retorna el siguiente número de factura disponible."""
        if hasattr(obj, 'invoice_control'):
            return obj.invoice_control.get_next_invoice_number()
        # Si no existe control, retornar el primer número
        from django.utils import timezone
        year = timezone.now().year
        prefix = self.get_invoice_control_current_prefix(obj)
        return f"{year}-{prefix}-0001"
    
    def validate_comision(self, value):
        """
        Validar que la comisión no tenga más de 3 dígitos antes del punto decimal.
        """
        if value and value > 999.99:
            raise serializers.ValidationError("Asegúrese de que no hay más de 3 dígitos antes del punto decimal.")
        return value

