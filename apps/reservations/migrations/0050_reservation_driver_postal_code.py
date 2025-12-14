from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("reservations", "0049_reservationpayment_gateway_response_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="reservation",
            name="driver_postal_code",
            field=models.CharField(
                blank=True,
                help_text="Código postal del conductor",
                max_length=20,
                null=True,
            ),
        ),
    ]
