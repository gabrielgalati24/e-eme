# Generated manually to remove features field from Vehicle model

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0021_vehicle_texto_destacado'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='vehicle',
            name='features',
        ),
    ]
