from rest_framework import serializers
from .models import DelegationInvoiceControl


class DelegationInvoiceControlSerializer(serializers.ModelSerializer):
    """Serializer para obtener información de control de facturación."""
    next_invoice_number = serializers.SerializerMethodField()
    delegation_name = serializers.CharField(source='delegation.name', read_only=True)
    
    class Meta:
        model = DelegationInvoiceControl
        fields = [
            'delegation',
            'delegation_name',
            'last_invoice_number',
            'last_issue_date',
            'current_year',
            'current_prefix',
            'next_invoice_number'
        ]
        read_only_fields = ['delegation', 'delegation_name']
    
    def get_next_invoice_number(self, obj):
        """Retorna el siguiente número de factura disponible."""
        return obj.get_next_invoice_number()
