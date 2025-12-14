import json
from django.core.management.base import BaseCommand
from django.db import transaction
from apps.reservations.models import Reservation
from apps.products.models import Vehicle
from apps.delegation.models import Delegation
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from datetime import datetime


class Command(BaseCommand):
    help = 'Corrige las reservas que fueron asignadas a delegación/vehículo incorrecto debido al bug de múltiples líneas de pedido'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta una simulación sin guardar cambios (RECOMENDADO PRIMERO)'
        )
        parser.add_argument(
            '--pedidos-file',
            type=str,
            default='apps/reservations/management/commands/pedidos.json',
            help='Ruta al archivo JSON con las reservas'
        )
        parser.add_argument(
            '--lineapedido-file',
            type=str,
            default='apps/reservations/management/commands/lineapedido.json',
            help='Ruta al archivo JSON con las líneas de pedido'
        )
        parser.add_argument(
            '--reservation-code',
            type=str,
            help='Código específico de reserva para corregir (opcional)'
        )
        parser.add_argument(
            '--export-excel',
            type=str,
            default='correcciones_delegaciones.xlsx',
            help='Nombre del archivo Excel con el reporte de cambios'
        )
        parser.add_argument(
            '--skip-confirmation',
            action='store_true',
            help='Omitir confirmación antes de aplicar cambios (NO RECOMENDADO)'
        )

    def handle(self, *args, **options):
        self.dry_run = options['dry_run']
        
        self.stdout.write(self.style.WARNING(
            f"\n{'='*80}\n"
            f"{'[DRY RUN MODE] ' if self.dry_run else '[LIVE MODE - CAMBIOS REALES] '}"
            f"CORRECCION DE DELEGACIONES/VEHICULOS INCORRECTOS\n"
            f"{'='*80}\n"
        ))

        if not self.dry_run:
            self.stdout.write(self.style.ERROR(
                "ADVERTENCIA: Estas en modo LIVE. Los cambios se aplicaran a la base de datos.\n"
                "   Usa --dry-run primero para verificar que se va a cambiar.\n"
            ))

        # Cargar datos JSON
        self._load_json_data(options)
        
        # Cargar datos de la base de datos
        self._load_db_data()
        
        # Analizar cambios
        corrections = self._analyze_corrections(options.get('reservation_code'))
        
        if not corrections:
            self.stdout.write(self.style.SUCCESS(
                "\nNo se encontraron reservas que necesiten correccion.\n"
            ))
            return
        
        # Mostrar resumen
        self._show_summary(corrections)
        
        # Exportar a Excel
        excel_file = options.get('export_excel')
        self._export_to_excel(corrections, excel_file)
        self.stdout.write(self.style.SUCCESS(f"\nReporte exportado a: {excel_file}"))
        
        # Confirmar antes de aplicar en modo LIVE
        if not self.dry_run and not options.get('skip_confirmation'):
            self.stdout.write(self.style.WARNING(
                f"\nSe van a modificar {len(corrections)} reservas.\n"
                "   Revisa el archivo Excel antes de continuar.\n"
            ))
            confirm = input("Deseas continuar? (escribe 'SI' para confirmar): ")
            if confirm.strip().upper() != 'SI':
                self.stdout.write(self.style.ERROR("\nOperacion cancelada por el usuario."))
                return
        
        # Aplicar correcciones
        if not self.dry_run:
            self._apply_corrections(corrections)
        
        self.stdout.write(self.style.SUCCESS(
            f"\n{'='*80}\n"
            f"Proceso completado\n"
            f"{'='*80}\n"
        ))

    def _load_json_data(self, options):
        """Carga los datos de los archivos JSON"""
        self.stdout.write("Cargando datos de archivos JSON...")
        
        # Cargar pedidos
        with open(options['pedidos_file'], 'r', encoding='utf-8') as f:
            pedidos_data = json.load(f)
        self.pedidos_by_code = {p.get('pedido'): p for p in pedidos_data}
        self.pedidos_by_id = {p.get('id'): p for p in pedidos_data}
        
        # Cargar líneas de pedido
        with open(options['lineapedido_file'], 'r', encoding='utf-8') as f:
            lineapedido_data = json.load(f)
        
        # Agrupar líneas de pedido por id_pedido (múltiples líneas por pedido)
        self.lineapedido_by_pedido = defaultdict(list)
        for lp in lineapedido_data:
            id_pedido = lp.get('id_pedido')
            if id_pedido:
                self.lineapedido_by_pedido[id_pedido].append(lp)

        # Cargar catálogo para obtener matrículas
        catalogo_file = options['lineapedido_file'].replace('lineapedido.json', 'catalogo.json')
        try:
            with open(catalogo_file, 'r', encoding='utf-8') as f:
                catalogo_data = json.load(f)
            self.catalogo_by_id = {c.get('id'): c for c in catalogo_data}
            self.stdout.write(f"  {len(self.catalogo_by_id)} productos del catalogo cargados")
        except Exception as e:
            self.stdout.write(self.style.WARNING(f"  No se pudo cargar catalogo.json: {e}"))
            self.catalogo_by_id = {}
        
        self.stdout.write(self.style.SUCCESS(
            f"  {len(self.pedidos_by_code)} pedidos cargados\n"
            f"  {len(self.lineapedido_by_pedido)} pedidos con lineas de pedido"
        ))

    def _load_db_data(self):
        """Carga datos de la base de datos"""
        self.stdout.write("\nCargando datos de la base de datos...")
        
        # Cargar vehículos por old_id
        self.vehicles_by_old_id = {
            v.old_id: v 
            for v in Vehicle.objects.filter(old_id__isnull=False).select_related('delegation')
        }

        # Cargar vehículos por matrícula (para fallback)
        self.vehicles_by_plate = {}
        for v in Vehicle.objects.all().select_related('delegation'):
            if v.license_plate:
                # Normalizar matrícula (quitar espacios, mayúsculas)
                clean_plate = v.license_plate.replace('-', '').replace(' ', '').upper()
                self.vehicles_by_plate[clean_plate] = v
        
        # Cargar delegaciones por old_id
        self.delegations_by_old_id = {
            d.old_id: d 
            for d in Delegation.objects.filter(old_id__isnull=False)
        }
        
        self.stdout.write(self.style.SUCCESS(
            f"  {len(self.vehicles_by_old_id)} vehiculos cargados por old_id\n"
            f"  {len(self.vehicles_by_plate)} vehiculos cargados por matricula\n"
            f"  {len(self.delegations_by_old_id)} delegaciones cargadas"
        ))

    def _get_correct_vehicle(self, old_id):
        """Busca el vehículo correcto por old_id o matrícula"""
        # 1. Intentar por old_id
        vehicle = self.vehicles_by_old_id.get(old_id)
        if vehicle:
            return vehicle
        
        # 2. Intentar por matrícula desde el catálogo
        catalogo_item = self.catalogo_by_id.get(old_id)
        if catalogo_item and catalogo_item.get('matricula'):
            plate = catalogo_item.get('matricula')
            clean_plate = plate.replace('-', '').replace(' ', '').upper()
            vehicle = self.vehicles_by_plate.get(clean_plate)
            if vehicle:
                return vehicle
        
        return None

    def _analyze_corrections(self, specific_code=None):
        """Analiza qué reservas necesitan corrección"""
        self.stdout.write(f"\nAnalizando reservas...")
        
        # Obtener reservas a analizar
        if specific_code:
            reservations = Reservation.objects.filter(code=specific_code).select_related('vehicle', 'vehicle__delegation')
            self.stdout.write(f"  Analizando solo la reserva: {specific_code}")
        else:
            reservations = Reservation.objects.filter(
                old_id__isnull=False
            ).select_related('vehicle', 'vehicle__delegation')
            self.stdout.write(f"  Analizando todas las reservas con old_id")
        
        total_reservations = reservations.count()
        self.stdout.write(f"  Total de reservas a revisar: {total_reservations}\n")
        
        corrections = []
        stats = {
            'total_analyzed': 0,
            'with_multiple_lines': 0,
            'needs_correction': 0,
            'skipped_no_difference': 0,
            'skipped_vehicle_not_found': 0,
        }
        
        for reservation in reservations:
            stats['total_analyzed'] += 1
            
            # Mostrar progreso cada 100 reservas
            if stats['total_analyzed'] % 100 == 0:
                self.stdout.write(f"  ... procesadas {stats['total_analyzed']}/{total_reservations}")
            
            # Buscar el pedido en los datos JSON
            pedido_data = self.pedidos_by_id.get(reservation.old_id)
            if not pedido_data:
                continue
            
            pedido_id = pedido_data.get('id')
            pedido_code = pedido_data.get('pedido')
            
            # Obtener las líneas de pedido
            lineas = self.lineapedido_by_pedido.get(pedido_id, [])
            
            if not lineas:
                continue
            
            # Usar la PRIMERA línea (la correcta)
            primera_linea = lineas[0]
            
            # Obtener delegación y vehículo correctos (de la primera línea)
            correct_vehicle_old_id = primera_linea.get('id_producto')
            
            # Buscar el vehículo correcto (usando fallback de matrícula)
            correct_vehicle = self._get_correct_vehicle(correct_vehicle_old_id)
            
            # VALIDACIÓN 2: El vehículo correcto debe existir
            if not correct_vehicle:
                stats['skipped_vehicle_not_found'] += 1
                # Solo mostrar advertencia si es la reserva específica o en modo debug
                if specific_code:
                    self.stdout.write(self.style.WARNING(
                        f"  ADVERTENCIA - Reserva {pedido_code}: Vehiculo correcto (old_id={correct_vehicle_old_id}) no encontrado en BD ni por matricula"
                    ))
                continue
            
            # Verificar si realmente necesita corrección comparando con el estado actual
            current_vehicle = reservation.vehicle
            
            # VALIDACIÓN 3: Solo corregir si el vehículo actual es diferente del correcto
            if current_vehicle and current_vehicle.id == correct_vehicle.id:
                stats['skipped_no_difference'] += 1
                continue
            
            stats['needs_correction'] += 1
            
            # Guardar información de la corrección
            corrections.append({
                'reservation': reservation,
                'pedido_code': pedido_code,
                'pedido_id': pedido_id,
                'num_lines': len(lineas),
                'current_vehicle': current_vehicle,
                'current_vehicle_plate': current_vehicle.license_plate if current_vehicle else 'N/A',
                'current_vehicle_old_id': current_vehicle.old_id if current_vehicle else None,
                'current_delegation': current_vehicle.delegation if current_vehicle else None,
                'current_delegation_name': current_vehicle.delegation.name if current_vehicle and current_vehicle.delegation else 'N/A',
                'correct_vehicle': correct_vehicle,
                'correct_vehicle_plate': correct_vehicle.license_plate,
                'correct_vehicle_old_id': correct_vehicle.old_id,
                'correct_delegation': correct_vehicle.delegation,
                'correct_delegation_name': correct_vehicle.delegation.name if correct_vehicle.delegation else 'N/A',
                'start_date': reservation.start_date,
                'end_date': reservation.end_date,
            })
        
        self.stdout.write(f"\nAnalisis completado:")
        self.stdout.write(f"  - Total analizadas: {stats['total_analyzed']}")
        self.stdout.write(f"  - Necesitan correccion: {stats['needs_correction']}")
        self.stdout.write(f"  - Sin diferencia (OK): {stats['skipped_no_difference']}")
        self.stdout.write(f"  - Vehiculo no encontrado: {stats['skipped_vehicle_not_found']}")
        
        return corrections

    def _show_summary(self, corrections):
        """Muestra un resumen de las correcciones a realizar"""
        self.stdout.write(f"\n{'='*80}")
        self.stdout.write(self.style.WARNING("RESERVAS QUE NECESITAN CORRECCION:"))
        self.stdout.write(f"{'='*80}\n")
        
        # Mostrar las primeras 10 en detalle
        for i, correction in enumerate(corrections[:10], 1):
            self.stdout.write(f"\n{i}. Reserva: {correction['pedido_code']} (ID: {correction['reservation'].id})")
            self.stdout.write(f"   Fechas: {correction['start_date']} -> {correction['end_date']}")
            self.stdout.write(f"   Tiene {correction['num_lines']} lineas de pedido")
            self.stdout.write(
                f"   ACTUAL: {correction['current_delegation_name']} / {correction['current_vehicle_plate']}"
            )
            self.stdout.write(
                f"   CORRECTO: {correction['correct_delegation_name']} / {correction['correct_vehicle_plate']}"
            )
        
        if len(corrections) > 10:
            self.stdout.write(f"\n... y {len(corrections) - 10} mas (ver archivo Excel para detalles completos)")

    def _export_to_excel(self, corrections, filename):
        """Exporta las correcciones a un archivo Excel"""
        wb = Workbook()
        ws = wb.active
        ws.title = "Correcciones"
        
        # Estilos
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)
        
        # Encabezados
        headers = [
            "Codigo Reserva", "ID Reserva", "Num Lineas", "Fechas",
            "Delegacion ACTUAL", "Vehiculo ACTUAL",
            "Delegacion CORRECTA", "Vehiculo CORRECTO",
            "Cambio Necesario"
        ]
        
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
        
        # Datos
        for row, correction in enumerate(corrections, 2):
            ws.cell(row=row, column=1, value=correction['pedido_code'])
            ws.cell(row=row, column=2, value=correction['reservation'].id)
            ws.cell(row=row, column=3, value=correction['num_lines'])
            ws.cell(row=row, column=4, value=f"{correction['start_date']} -> {correction['end_date']}")
            ws.cell(row=row, column=5, value=correction['current_delegation_name'])
            ws.cell(row=row, column=6, value=correction['current_vehicle_plate'])
            ws.cell(row=row, column=7, value=correction['correct_delegation_name'])
            ws.cell(row=row, column=8, value=correction['correct_vehicle_plate'])
            
            # Marcar tipo de cambio
            if correction['current_delegation_name'] != correction['correct_delegation_name']:
                ws.cell(row=row, column=9, value="Delegacion y Vehiculo")
            else:
                ws.cell(row=row, column=9, value="Solo Vehiculo")
        
        # Ajustar anchos
        for col in range(1, len(headers) + 1):
            ws.column_dimensions[chr(64 + col)].width = 20
        
        wb.save(filename)

    def _apply_corrections(self, corrections):
        """Aplica las correcciones a la base de datos"""
        self.stdout.write(f"\nAplicando {len(corrections)} correcciones...")
        
        success_count = 0
        error_count = 0
        
        for i, correction in enumerate(corrections, 1):
            try:
                with transaction.atomic():
                    reservation = correction['reservation']
                    reservation.vehicle = correction['correct_vehicle']
                    reservation.save(update_fields=['vehicle'])
                    success_count += 1
                    
                    if i % 10 == 0:
                        self.stdout.write(f"  ... {i}/{len(corrections)} correcciones aplicadas")
                        
            except Exception as e:
                error_count += 1
                self.stdout.write(self.style.ERROR(
                    f"  Error al corregir {correction['pedido_code']}: {e}"
                ))
        
        self.stdout.write(self.style.SUCCESS(
            f"\nCorrecciones aplicadas: {success_count}"
        ))
        if error_count > 0:
            self.stdout.write(self.style.ERROR(
                f"Errores: {error_count}"
            ))
