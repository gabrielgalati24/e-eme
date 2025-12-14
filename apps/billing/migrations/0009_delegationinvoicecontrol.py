# Generated migration for DelegationInvoiceControl model

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('billing', '0008_alter_delegationinvoice_status'),
        ('delegation', '0001_initial'),  # Ajustar según la última migración de delegation
    ]

    operations = [
        migrations.CreateModel(
            name='DelegationInvoiceControl',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('last_invoice_number', models.IntegerField(default=0, help_text='Último número secuencial utilizado', verbose_name='Último Número de Factura')),
                ('last_issue_date', models.DateField(blank=True, help_text='Última fecha de emisión utilizada', null=True, verbose_name='Última Fecha de Emisión')),
                ('current_year', models.IntegerField(help_text='Año actual de la secuencia', verbose_name='Año Actual')),
                ('current_prefix', models.CharField(help_text='Prefijo actual basado en la delegación', max_length=10, verbose_name='Prefijo Actual')),
                ('delegation', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='invoice_control', to='delegation.delegation', verbose_name='Delegación')),
            ],
            options={
                'verbose_name': 'Control de Facturación',
                'verbose_name_plural': 'Controles de Facturación',
            },
        ),
    ]
