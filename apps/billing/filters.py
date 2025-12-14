import django_filters
from .models import Invoice
from apps.delegation.models import Delegation

class InvoiceFilter(django_filters.FilterSet):
    start_date = django_filters.DateFilter(field_name="created_at", lookup_expr='gte', label='Start Date')
    end_date = django_filters.DateFilter(field_name="created_at", lookup_expr='lte', label='End Date')
    delegation = django_filters.ModelChoiceFilter(
        queryset=Delegation.objects.all(),
        field_name='delegation',
        label='Delegation'
    )

    class Meta:
        model = Invoice
        fields = ['start_date', 'end_date', 'delegation', 'status']
