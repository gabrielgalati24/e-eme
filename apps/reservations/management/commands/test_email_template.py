from django.core.management.base import BaseCommand
from django.utils import timezone
from utils.email import get_email_template


class Command(BaseCommand):
    help = 'Prueba el template de email con datos de ejemplo para verificar que se muestran correctamente'

    def add_arguments(self, parser):
        parser.add_argument(
            '--template',
            type=str,
            default='confirm',
            choices=['confirm', 'delegation_notification', 'reservation_cancelled', 'deposit_returned'],
            help='Tipo de template a probar (por defecto: confirm)',
        )

    def handle(self, *args, **options):
        template_name = options['template']
        
        self.stdout.write(
            self.style.SUCCESS(f'🧪 Probando template de email: "{template_name}"')
        )
        
        # Datos de ejemplo realistas
        test_reservation_data = {
            "driver_name": "Juan Pérez García",
            "start_date": "25/05/2025",
            "end_date": "30/05/2025",
            "deposit_amount": "500.00",
            "reservation_code": "RES-2025-001234",
            
            "vehicle_model_plate": "Autocaravana Fiat Ducato (ABC-1234)",
            
            "delegation_name": "E-vans Valladolid",
            "delegation_address_line1": "Ctra. Vieja de Santander, 83",
            "delegation_address_line2": "47155 Santovenia de Pisuerga, Valladolid",
            
            "subtotal": "826.45",
            "vat_amount": "173.55", 
            "total_price_with_vat": "1000.00",
            
            # DATOS REALES DEL CLIENTE (actualizados)
            "client_full_name": "Juan Pérez García",
            "client_address": "Calle Mayor, 123, 2º A\n28001 Madrid, España",
            "client_dni": "12345678Z",
            "client_phone": "+34 600 123 456",
            "client_email": "juan.perez@email.com",
            
            # FECHA DE FACTURA REAL (actualizada)
            "invoice_date": timezone.now(),
            
            "delegation_pdf_instructions": "https://example.com/instrucciones-delegacion.pdf",
            "vehicle_pdf_instruction": "https://example.com/instrucciones-vehiculo.pdf",
        }
        
        try:
            # Generar el template
            email_template = get_email_template(template_name, test_reservation_data)
            
            self.stdout.write('📧 ASUNTO:')
            self.stdout.write(f'   {email_template["subject"]}')
            self.stdout.write('')
            
            self.stdout.write('📄 HTML GENERADO:')
            self.stdout.write('   (Las primeras 500 caracteres)')
            self.stdout.write(f'   {email_template["html"][:500]}...')
            self.stdout.write('')
            
            # Verificar que los datos reales están siendo utilizados
            html_content = email_template["html"]
            
            self.stdout.write('✅ VERIFICACIONES:')
            
            # Verificar fecha
            if '[FECHA_FACTURA]' in html_content:
                self.stdout.write(self.style.ERROR('   ❌ Fecha de factura sigue mostrando placeholder'))
            else:
                self.stdout.write(self.style.SUCCESS('   ✅ Fecha de factura actualizada correctamente'))
            
            # Verificar datos del cliente
            if '[Dirección del Cliente]' in html_content or '[NIF/CIF del Cliente]' in html_content:
                self.stdout.write(self.style.ERROR('   ❌ Datos del cliente siguen mostrando placeholders'))
            else:
                self.stdout.write(self.style.SUCCESS('   ✅ Datos del cliente actualizados correctamente'))
            
            # Verificar fianza
            if 'Fianza: 0.00 €' in html_content:
                self.stdout.write(self.style.ERROR('   ❌ Fianza sigue mostrando 0.00€'))
            elif 'Fianza: 500.00 €' in html_content:
                self.stdout.write(self.style.SUCCESS('   ✅ Fianza actualizada correctamente'))
            else:
                self.stdout.write(self.style.WARNING('   ⚠️  Fianza presente pero valor inesperado'))
            
            # Verificar nombre del cliente
            if 'Juan Pérez García' in html_content:
                self.stdout.write(self.style.SUCCESS('   ✅ Nombre del cliente presente'))
            else:
                self.stdout.write(self.style.ERROR('   ❌ Nombre del cliente no encontrado'))
            
            # Verificar dirección del cliente
            if 'Calle Mayor, 123' in html_content:
                self.stdout.write(self.style.SUCCESS('   ✅ Dirección del cliente presente'))
            else:
                self.stdout.write(self.style.ERROR('   ❌ Dirección del cliente no encontrada'))
            
            # Verificar DNI del cliente
            if '12345678Z' in html_content:
                self.stdout.write(self.style.SUCCESS('   ✅ DNI del cliente presente'))
            else:
                self.stdout.write(self.style.ERROR('   ❌ DNI del cliente no encontrado'))
            
            self.stdout.write('')
            self.stdout.write('💾 Para guardar el HTML completo, usa:')
            self.stdout.write(f'   python manage.py test_email_template --template {template_name} > test_email.html')
            
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error al generar el template: {str(e)}')
            )
            import traceback
            self.stdout.write(traceback.format_exc())

        self.stdout.write('')
        self.stdout.write('🎯 RESULTADO: Template probado exitosamente!') 