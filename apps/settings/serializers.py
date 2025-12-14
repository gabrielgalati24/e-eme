from rest_framework import serializers
from .models import CompanySetting


class CompanySettingSerializer(serializers.ModelSerializer):
    # Campo calculado para mostrar el siguiente número
    commission_invoice_next_number = serializers.SerializerMethodField()
    
    class Meta:
        model = CompanySetting
        fields = (
            'company_name',
            'cif',
            'address',
            'city',
            'postal_code',
            'bank_account',
            'contact_number',
            # Campos de control de facturas de comisión
            'commission_invoice_last_number',
            'commission_invoice_last_date',
            'commission_invoice_current_year',
            'commission_invoice_prefix',
            'commission_invoice_next_number',  # Read-only calculado
        )
        read_only_fields = ('commission_invoice_next_number',)
    
    def get_commission_invoice_next_number(self, obj):
        """Retorna el siguiente número de factura de comisión."""
        return obj.get_next_commission_invoice_number()

