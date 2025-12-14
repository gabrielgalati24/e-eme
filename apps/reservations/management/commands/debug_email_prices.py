from django.core.management.base import BaseCommand
from django.utils import timezone
from apps.reservations.models import Reservation
from apps.users.models import CustomUser
from utils.email import get_email_template
import re


class Command(BaseCommand):
    help = 'Debugga específicamente los precios que aparecen en el email de confirmación'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reservation-id',
            type=int,
            required=True,
            help='ID de la reserva a analizar',
        )

    def handle(self, *args, **options):
        reservation_id = options['reservation_id']

        try:
            reservation = Reservation.objects.select_related('user', 'vehicle', 'vehicle__delegation').get(id=reservation_id)
        except Reservation.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'❌ Reserva {reservation_id} no encontrada'))
            return

        self.stdout.write(
            self.style.SUCCESS(f'🔍 DEBUG: Precios en email de reserva {reservation.id}')
        )
        self.stdout.write('=' * 80)

        # Mostrar datos de la reserva
        self.stdout.write(f'📊 DATOS DE LA RESERVA:')
        self.stdout.write(f'   ID: {reservation.id}')
        self.stdout.write(f'   Código: {reservation.code}')
        self.stdout.write(f'   Fechas: {reservation.start_date} al {reservation.end_date}')
        self.stdout.write(f'   Días: {(reservation.end_date - reservation.start_date).days + 1}')
        self.stdout.write(f'   Precio diario: {reservation.daily_price}€')
        self.stdout.write(f'   Precio total: {reservation.total_price}€')
        self.stdout.write(f'   Temporada: {reservation.season_type}')
        self.stdout.write('')

        # Calcular datos del email como en views.py
        vehicle = reservation.vehicle
        delegation = vehicle.delegation if vehicle else None
        user = reservation.user

        # MISMO CÁLCULO QUE EN VIEWS.PY
        total_price = float(reservation.total_price)
        vat_rate = 0.21
        subtotal = total_price / (1 + vat_rate)
        vat_amount = total_price - subtotal

        self.stdout.write(f'💰 CÁLCULOS PARA EMAIL:')
        self.stdout.write(f'   Total de reserva: {total_price}€')
        self.stdout.write(f'   Subtotal (sin IVA): {subtotal:.2f}€')
        self.stdout.write(f'   IVA (21%): {vat_amount:.2f}€')
        self.stdout.write('')

        # Construir los datos del email exactamente como en views.py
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

        client_dni = ""
        if reservation.dni_conductor:
            client_dni = reservation.dni_conductor
        elif reservation.invoice_holder_dni:
            client_dni = reservation.invoice_holder_dni
        else:
            client_dni = "DNI/CIF no proporcionado"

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

            "client_full_name": client_full_name,
            "client_address": reservation.driver_address or (user.direccion if user and user.direccion else "Dirección no proporcionada"),
            "client_dni": client_dni,
            "client_phone": user.telefono if user and user.telefono else "",
            "client_email": user.email if user else "",
            
            "invoice_date": reservation.created_at,

            # NUEVOS CAMPOS: Información detallada de la reserva
            "daily_price": f"{reservation.daily_price:.2f}",
            "total_days": str((reservation.end_date - reservation.start_date).days + 1) if reservation.start_date and reservation.end_date else "0",
            "season_type": reservation.season_type if reservation.season_type else "No especificada",

            "delegation_pdf_instructions": delegation.pdf_instructions if delegation and delegation.pdf_instructions else None,
            "vehicle_pdf_instruction": vehicle.url_pdf_instruction if vehicle and vehicle.url_pdf_instruction else None,
        }

        # Filtrar valores None
        email_data = {k: v for k, v in email_data.items() if v is not None}

        self.stdout.write(f'📧 DATOS QUE SE PASAN AL EMAIL:')
        for key, value in email_data.items():
            if key in ['subtotal', 'vat_amount', 'total_price_with_vat', 'deposit_amount', 'daily_price', 'total_days', 'season_type']:
                self.stdout.write(f'   {key}: {value}')
        self.stdout.write('')

        # Generar el email
        user_template = get_email_template("confirm", email_data)
        html_content = user_template["html"]

        # Extraer precios del HTML generado
        self.stdout.write(f'🔍 PRECIOS EN EL HTML GENERADO:')
        
        # Buscar subtotal en el HTML
        subtotal_match = re.search(r'<td align="right"[^>]*>\s*([0-9,]+\.?\d*)\s*€\s*</td>', html_content)
        if subtotal_match:
            self.stdout.write(f'   Subtotal en HTML: {subtotal_match.group(1)}€')
        
        # Buscar IVA
        iva_matches = re.findall(r'IVA[^<]*</td>\s*<td[^>]*>\s*([0-9,]+\.?\d*)\s*€', html_content)
        if iva_matches:
            self.stdout.write(f'   IVA en HTML: {iva_matches[0]}€')
        
        # Buscar total
        total_matches = re.findall(r'Total[^<]*</td>\s*<td[^>]*>\s*([0-9,]+\.?\d*)\s*€', html_content)
        if total_matches:
            self.stdout.write(f'   Total en HTML: {total_matches[0]}€')
        
        # Buscar fianza
        fianza_matches = re.findall(r'<strong>Fianza:</strong>\s*([0-9,]+\.?\d*)\s*€', html_content)
        if fianza_matches:
            self.stdout.write(f'   Fianza en HTML: {fianza_matches[0]}€')

        self.stdout.write('')
        
        # NUEVA SECCIÓN: Extraer y mostrar el concepto detallado
        self.stdout.write(f'📝 CONCEPTO DETALLADO EN EL HTML:')
        
        # Buscar la sección de concepto que contiene toda la información detallada
        concepto_pattern = r'<td style="font-size: 14px; color: #333333; padding-bottom: 10px; border-bottom: 1px solid #dddddd;">\s*(.*?)\s*</td>'
        concepto_match = re.search(concepto_pattern, html_content, re.DOTALL)
        
        if concepto_match:
            concepto_text = concepto_match.group(1)
            # Limpiar las etiquetas HTML para una lectura más clara
            concepto_clean = re.sub(r'<[^>]*>', ' ', concepto_text)
            concepto_clean = re.sub(r'\s+', ' ', concepto_clean).strip()
            self.stdout.write(f'   Concepto: {concepto_clean}')
        else:
            self.stdout.write(f'   ❌ No se pudo extraer el concepto del HTML')

        self.stdout.write('')
        self.stdout.write('✅ DEBUG COMPLETADO')
        self.stdout.write('=' * 80) 