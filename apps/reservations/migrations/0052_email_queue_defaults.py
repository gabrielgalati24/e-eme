from django.db import migrations, models
import django.utils.timezone


def create_email_queue_defaults(apps, schema_editor):
    EmailQueueConfig = apps.get_model('reservations', 'EmailQueueConfig')

    defaults = [
        (
            'email_delay_seconds',
            '5',
            'Segundos de delay entre cada email (evita rate limits)'
        ),
        (
            'email_batch_size',
            '10',
            'Número de emails a procesar por lote'
        ),
        (
            'email_queue_enabled',
            'true',
            'Habilitar/deshabilitar el procesamiento de la cola'
        ),
    ]

    for key, value, description in defaults:
        EmailQueueConfig.objects.get_or_create(
            key=key,
            defaults={'value': value, 'description': description}
        )


class Migration(migrations.Migration):

    dependencies = [
        ('reservations', '0051_reservation_driver_city_province'),
    ]

    operations = [
        migrations.CreateModel(
            name='EmailQueue',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('to_email', models.EmailField(help_text='Destinatario del correo', max_length=254)) ,
                ('subject', models.CharField(help_text='Asunto del correo', max_length=500)),
                ('html_content', models.TextField(help_text='Contenido HTML del correo')),
                (
                    'template_name',
                    models.CharField(blank=True, help_text='Nombre del template usado', max_length=100, null=True)
                ),
                (
                    'template_data',
                    models.TextField(blank=True, help_text='Datos JSON para el template', null=True)
                ),
                ('user_id', models.IntegerField(blank=True, help_text='ID del usuario relacionado', null=True)),
                ('reservation_id', models.IntegerField(blank=True, help_text='ID de la reserva relacionada', null=True)),
                ('delegation_id', models.IntegerField(blank=True, help_text='ID de la delegación relacionada', null=True)),
                (
                    'status',
                    models.CharField(
                        choices=[
                            ('pending', 'Pendiente'),
                            ('sending', 'Enviando'),
                            ('sent', 'Enviado'),
                            ('failed', 'Error'),
                            ('cancelled', 'Cancelado'),
                        ],
                        default='pending',
                        max_length=20
                    )
                ),
                ('priority', models.IntegerField(default=5, help_text='Prioridad (1=alta, 10=baja)')),
                ('max_retries', models.IntegerField(default=3, help_text='Máximo número de reintentos')),
                ('retry_count', models.IntegerField(default=0, help_text='Número de intentos realizados')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                (
                    'scheduled_at',
                    models.DateTimeField(
                        default=django.utils.timezone.now,
                        help_text='Cuándo enviar el correo'
                    )
                ),
                ('sent_at', models.DateTimeField(blank=True, help_text='Cuándo se envió el correo', null=True)),
                ('error_message', models.TextField(blank=True, help_text='Mensaje de error si falla', null=True)),
                ('transaction_id', models.CharField(blank=True, help_text='ID de transacción de Resend', max_length=200, null=True)),
            ],
            options={
                'verbose_name': 'Email en cola',
                'verbose_name_plural': 'Emails en cola',
                'ordering': ['priority', 'scheduled_at', 'created_at'],
                'indexes': [
                    models.Index(fields=['status', 'scheduled_at'], name='emailqueue_status_scheduled_idx'),
                    models.Index(fields=['to_email'], name='emailqueue_to_email_idx'),
                    models.Index(fields=['reservation_id'], name='emailqueue_reservation_idx'),
                ],
            },
        ),
        migrations.CreateModel(
            name='EmailQueueConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.CharField(help_text='Clave de configuración', max_length=100, unique=True)),
                ('value', models.TextField(help_text='Valor de configuración')),
                ('description', models.TextField(blank=True, help_text='Descripción de qué hace esta configuración')),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Configuración de cola de emails',
                'verbose_name_plural': 'Configuraciones de cola de emails',
            },
        ),
        migrations.RunPython(create_email_queue_defaults, migrations.RunPython.noop),
    ]
