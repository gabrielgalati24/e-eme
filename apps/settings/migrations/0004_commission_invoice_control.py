# Generated migration for commission invoice control fields in CompanySetting

from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ('settings', '0003_companysetting_address_companysetting_cif_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='companysetting',
            name='commission_invoice_last_number',
            field=models.IntegerField(default=0, help_text='Último número secuencial de factura de comisión utilizado', verbose_name='Último Número de Factura de Comisión'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='commission_invoice_last_date',
            field=models.DateField(blank=True, help_text='Última fecha de emisión de factura de comisión', null=True, verbose_name='Última Fecha de Emisión de Factura de Comisión'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='commission_invoice_current_year',
            field=models.IntegerField(blank=True, help_text='Año actual para la secuencia de facturas de comisión', null=True, verbose_name='Año Actual de Facturas de Comisión'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='commission_invoice_prefix',
            field=models.CharField(default='COM', help_text='Prefijo para las facturas de comisión (ej: COM, FC, etc.)', max_length=10, verbose_name='Prefijo de Facturas de Comisión'),
        ),
    ]
