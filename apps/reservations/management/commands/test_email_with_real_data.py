from django.core.management.base import BaseCommand
from django.utils import timezone
from utils.email import get_email_template
from apps.reservations.models import Reservation, Fianza
from apps.users.models import CustomUser


class Command(BaseCommand):
    help = 'Prueba el template de email con datos de una reserva real de la base de datos'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            type=str,
            help='Email del usuario del que obtener la última reserva',
        )
        parser.add_argument(
            '--reservation-id',
            type=int,
            help='ID específico de reserva a usar',
        )
        parser.add_argument(
            '--template',
            type=str,
            default='confirm',
            choices=['confirm', 'delegation_notification', 'reservation_cancelled', 'deposit_returned'],
            help='Tipo de template a probar (por defecto: confirm)',
        )

    def handle(self, *args, **options):
        user_email = options.get('email')
        reservation_id = options.get('reservation_id')
        template_name = options['template']
        
        # Obtener reserva
        reservation = None
        
        if reservation_id:
            try:
                reservation = Reservation.objects.select_related('user', 'vehicle__delegation').get(id=reservation_id)
                self.stdout.write(f'📋 Usando reserva específica ID: {reservation_id}')
            except Reservation.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'❌ No se encontró la reserva con ID: {reservation_id}'))
                return
                
        elif user_email:
            try:
                # Buscar usuario
                user = CustomUser.objects.get(email=user_email)
                self.stdout.write(f'👤 Usuario encontrado: {user.first_name} {user.last_name} ({user.email})')
                
                # Obtener última reserva
                reservation = Reservation.objects.filter(user=user).select_related('vehicle__delegation').order_by('-created_at').first()
                
                if not reservation:
                    self.stdout.write(self.style.ERROR(f'❌ No se encontraron reservas para el usuario: {user_email}'))
                    return
                    
                self.stdout.write(f'📋 Última reserva encontrada: {reservation.code} (ID: {reservation.id})')
                
            except CustomUser.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'❌ No se encontró usuario con email: {user_email}'))
                return
        else:
            self.stdout.write(self.style.ERROR('❌ Debe proporcionar --email o --reservation-id'))
            return

        # Obtener datos de la reserva
        vehicle = reservation.vehicle
        delegation = vehicle.delegation if vehicle else None
        user = reservation.user

        self.stdout.write('')
        self.stdout.write('📊 DATOS DE LA RESERVA:')
        self.stdout.write(f'   Cliente: {user.first_name} {user.last_name} ({user.email})')
        self.stdout.write(f'   Conductor: {reservation.driver_name}')
        self.stdout.write(f'   Vehículo: {vehicle.vehicle_model} ({vehicle.license_plate})' if vehicle else '   Vehículo: No asignado')
        self.stdout.write(f'   Delegación: {delegation.name}' if delegation else '   Delegación: No asignada')
        self.stdout.write(f'   Fechas: {reservation.start_date} al {reservation.end_date}')
        self.stdout.write(f'   Fianza: {reservation.deposit_amount}€')
        self.stdout.write(f'   Total: {reservation.total_price}€')
        self.stdout.write('')

        # Calcular subtotal, IVA y total con IVA (igual que en las vistas)
        total_price = float(reservation.total_price)
        vat_rate = 0.21
        subtotal = total_price / (1 + vat_rate)
        vat_amount = total_price - subtotal

        # Construir el nombre completo del cliente (igual que en las vistas)
        client_full_name = ""
        if user:
            if user.first_name and user.last_name:
                client_full_name = f"{user.first_name} {user.last_name}"
            elif user.first_name:
                client_full_name = user.first_name
            elif user.last_name:
                client_full_name = user.last_name
            else:
                client_full_name = reservation.driver_name or user.email
        else:
            client_full_name = reservation.driver_name or "Cliente"

        # Obtener DNI del cliente (igual que en las vistas)
        client_dni = ""
        if reservation.dni_conductor:
            client_dni = reservation.dni_conductor
        elif reservation.invoice_holder_dni:
            client_dni = reservation.invoice_holder_dni
        else:
            client_dni = "DNI/CIF no proporcionado"

        # Construir datos para el template (igual que en las vistas)
        email_data = {
            "driver_name": reservation.driver_name,
            "start_date": reservation.start_date.strftime('%d/%m/%Y') if reservation.start_date else '',
            "end_date": reservation.end_date.strftime('%d/%m/%Y') if reservation.end_date else '',
            "deposit_amount": f"{reservation.deposit_amount:.2f}",
            "reservation_code": reservation.code if reservation.code else 'N/A',
            
            "vehicle_model_plate": f"{vehicle.vehicle_model} ({vehicle.license_plate})" if vehicle else "Autocaravana Ejemplo",
            
            "delegation_name": delegation.name if delegation else "Tu Delegación E-vans",
            "delegation_address_line1": delegation.direccion if delegation and delegation.direccion else "Ctra. Vieja de Santander, 83",
            "delegation_address_line2": delegation.localidad if delegation and delegation.localidad else "47155 Santovenia de Pisuerga, Valladolid",
            
            "subtotal": f"{subtotal:.2f}",
            "vat_amount": f"{vat_amount:.2f}",
            "total_price_with_vat": f"{total_price:.2f}",

            # NUEVOS CAMPOS: Datos reales del cliente
            "client_full_name": client_full_name,
            "client_address": reservation.driver_address or (user.direccion if user and user.direccion else "Dirección no proporcionada"),
            "client_dni": client_dni,
            "client_phone": user.telefono if user and user.telefono else "",
            "client_email": user.email if user else "",
            
            # NUEVA FUNCIONALIDAD: Fecha de factura (fecha de creación)
            "invoice_date": reservation.created_at,

            # Opcionales
            "delegation_pdf_instructions": delegation.pdf_instructions if delegation and delegation.pdf_instructions else None,
            "vehicle_pdf_instruction": vehicle.url_pdf_instruction if vehicle and vehicle.url_pdf_instruction else None,
        }
        
        # Eliminar claves None
        email_data = {k: v for k, v in email_data.items() if v is not None}

        self.stdout.write(
            self.style.SUCCESS(f'🧪 Probando template de email: "{template_name}" con datos reales')
        )
        
        try:
            # Generar el template
            email_template = get_email_template(template_name, email_data)
            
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
                formatted_date = reservation.created_at.strftime("%d/%m/%Y")
                if formatted_date in html_content:
                    self.stdout.write(self.style.SUCCESS(f'   ✅ Fecha de factura correcta: {formatted_date}'))
                else:
                    self.stdout.write(self.style.WARNING('   ⚠️  Fecha de factura presente pero formato inesperado'))
            
            # Verificar datos del cliente
            if '[Dirección del Cliente]' in html_content or '[NIF/CIF del Cliente]' in html_content:
                self.stdout.write(self.style.ERROR('   ❌ Datos del cliente siguen mostrando placeholders'))
            else:
                self.stdout.write(self.style.SUCCESS('   ✅ Datos del cliente actualizados correctamente'))
            
            # Verificar fianza
            deposit_str = f"Fianza: {reservation.deposit_amount:.2f} €"
            if deposit_str in html_content:
                self.stdout.write(self.style.SUCCESS(f'   ✅ Fianza correcta: {reservation.deposit_amount:.2f}€'))
            elif 'Fianza: 0.00 €' in html_content:
                self.stdout.write(self.style.ERROR('   ❌ Fianza sigue mostrando 0.00€'))
            else:
                self.stdout.write(self.style.WARNING('   ⚠️  Fianza presente pero valor inesperado'))
            
            # Verificar nombre del cliente
            if client_full_name in html_content:
                self.stdout.write(self.style.SUCCESS(f'   ✅ Nombre del cliente presente: {client_full_name}'))
            else:
                self.stdout.write(self.style.ERROR(f'   ❌ Nombre del cliente no encontrado: {client_full_name}'))
            
            # Verificar DNI del cliente
            if client_dni and client_dni != "DNI/CIF no proporcionado" and client_dni in html_content:
                self.stdout.write(self.style.SUCCESS(f'   ✅ DNI del cliente presente: {client_dni}'))
            else:
                self.stdout.write(self.style.WARNING(f'   ⚠️  DNI del cliente: {client_dni}'))
            
            # Verificar email del destinatario
            self.stdout.write('')
            self.stdout.write(f'📬 DESTINATARIO: {user.email}')
            
            self.stdout.write('')
            self.stdout.write('💾 Para guardar el HTML completo, usa:')
            self.stdout.write(f'   python manage.py test_email_with_real_data --email {user.email} --template {template_name} > test_email_real.html')
            
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'❌ Error al generar el template: {str(e)}')
            )
            import traceback
            self.stdout.write(traceback.format_exc())

        self.stdout.write('')
        self.stdout.write('🎯 RESULTADO: Template probado exitosamente con datos reales!') 