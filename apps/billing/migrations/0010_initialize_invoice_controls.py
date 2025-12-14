# Generated data migration to initialize invoice control for existing delegations

from django.db import migrations
from django.utils import timezone


def initialize_invoice_controls(apps, schema_editor):
    """
    Inicializa los controles de facturación para todas las delegaciones existentes.
    Para cada delegación, encuentra la última factura emitida y configura el control.
    """
    Delegation = apps.get_model('delegation', 'Delegation')
    DelegationInvoice = apps.get_model('billing', 'DelegationInvoice')
    DelegationInvoiceControl = apps.get_model('billing', 'DelegationInvoiceControl')
    
    for delegation in Delegation.objects.all():
        # Obtener el prefijo de la delegación
        raw_prefix = delegation.reservation_code_prefix or delegation.name
        if raw_prefix:
            prefix = ''.join(filter(str.isalpha, raw_prefix.upper()))[:2]
        else:
            prefix = "XX"
        prefix = prefix.ljust(2, 'X')
        
        # Buscar la última factura de esta delegación
        last_invoice = DelegationInvoice.objects.filter(
            delegation=delegation
        ).order_by('-issue_date', '-id').first()
        
        if last_invoice and last_invoice.invoice_number:
            # Extraer el número secuencial del invoice_number
            try:
                parts = last_invoice.invoice_number.split('-')
                if len(parts) >= 3:
                    year = int(parts[0])
                    seq_number = int(parts[-1])
                else:
                    year = timezone.now().year
                    seq_number = 0
            except (ValueError, IndexError):
                year = timezone.now().year
                seq_number = 0
            
            # Crear el control con los datos de la última factura
            DelegationInvoiceControl.objects.create(
                delegation=delegation,
                last_invoice_number=seq_number,
                last_issue_date=last_invoice.issue_date,
                current_year=year,
                current_prefix=prefix
            )
        else:
            # No hay facturas, crear control inicial
            DelegationInvoiceControl.objects.create(
                delegation=delegation,
                last_invoice_number=0,
                last_issue_date=None,
                current_year=timezone.now().year,
                current_prefix=prefix
            )


def reverse_initialize(apps, schema_editor):
    """Elimina todos los controles de facturación."""
    DelegationInvoiceControl = apps.get_model('billing', 'DelegationInvoiceControl')
    DelegationInvoiceControl.objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0009_delegationinvoicecontrol'),
    ]

    operations = [
        migrations.RunPython(initialize_invoice_controls, reverse_initialize),
    ]
