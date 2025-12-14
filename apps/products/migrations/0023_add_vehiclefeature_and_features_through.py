# Generated manually to add VehicleFeature model and features field with through

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0022_remove_vehicle_features'),
    ]

    operations = [
        migrations.AlterField(
            model_name='feature',
            name='category',
            field=models.CharField(choices=[('features', 'Características'), ('dimensions', 'Dimensiones y capacidades'), ('equipment', 'Equipamiento (inventario)'), ('general', 'General'), ('comfort', 'Comodidad'), ('technical', 'Técnico'), ('security', 'Seguridad'), ('accessories', 'Accesorios'), ('kitchen', 'Cocina'), ('bathroom', 'Baño')], default='general', max_length=20),
        ),
        migrations.CreateModel(
            name='VehicleFeature',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('value', models.CharField(help_text="Valor específico de la característica para este vehículo (e.g., 'Sí', '1.80m', '90L')", max_length=255)),
                ('feature', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='products.feature')),
                ('vehicle', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='products.vehicle')),
            ],
            options={
                'verbose_name': 'Característica de Vehículo',
                'verbose_name_plural': 'Características de Vehículos',
            },
        ),
        migrations.AddField(
            model_name='vehicle',
            name='features',
            field=models.ManyToManyField(blank=True, through='products.VehicleFeature', to='products.feature'),
        ),
        migrations.AlterUniqueTogether(
            name='vehiclefeature',
            unique_together={('vehicle', 'feature')},
        ),
    ]
