from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reservations", "0050_reservation_driver_postal_code"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservation",
            name="driver_city",
            field=models.CharField(
                blank=True,
                help_text="Ciudad de residencia del conductor",
                max_length=100,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="reservation",
            name="driver_province",
            field=models.CharField(
                blank=True,
                help_text="Provincia de residencia del conductor",
                max_length=100,
                null=True,
            ),
        ),
    ]
