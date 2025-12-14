import json
import os
import math
import time
from decimal import Decimal, InvalidOperation
from datetime import datetime, date
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_date, parse_datetime
from django.utils import timezone
from django.db import transaction, connection
from django.db.utils import InterfaceError, OperationalError
from django.db.models.signals import post_save, pre_save
from django.db.models import Q, Prefetch
from apps.reservations.models import Reservation, ReservationPayment, ReservationExtra
from apps.users.models import CustomUser
from apps.products.models import Vehicle
from apps.delegation.models import Delegation
from apps.reservations import signals as reservation_signals
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from collections import defaultdict
import gc


class Command(BaseCommand):
    help = 'Importa reservas desde ficheros JSON de forma masiva y optimizada.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Ejecuta una simulación sin guardar cambios')
        parser.add_argument('--pedidos-file', type=str, default='apps/reservations/management/commands/pedidos.json', help='Ruta al archivo JSON con las reservas')
        parser.add_argument('--lineapedido-file', type=str, default='apps/reservations/management/commands/lineapedido.json', help='Ruta al archivo JSON con las líneas de pedido')
        parser.add_argument('--pagos-file', type=str, default='apps/reservations/management/commands/pagos_tpv.json', help='Ruta al archivo JSON con los pagos TPV')
        parser.add_argument('--datos-conductor-file', type=str, default='apps/reservations/management/commands/pedidos_contratos.json', help='Ruta al archivo JSON con los datos del conductor')
        parser.add_argument('--desplazamiento-file', type=str, default='apps/reservations/management/commands/desplazamiento.json', help='Ruta al archivo JSON con los datos de desplazamiento')
        parser.add_argument('--excel-output', type=str, default='reporte_importacion_reservas.xlsx', help='Nombre del archivo Excel de salida')
        parser.add_argument('--clear-all', action='store_true', help='PELIGRO: Borra TODAS las reservas y pagos existentes antes de importar')
        parser.add_argument('--batch-size', type=int, default=150, help='Número de reservas a procesar por lote (default: 150, optimizado)')
        parser.add_argument('--max-batch-size', type=int, default=200, help='Tamaño máximo de lote para optimización automática (default: 200)')
        parser.add_argument('--disable-gc', action='store_true', help='Desactiva garbage collection automático para máximo rendimiento')

    def handle(self, *args, **options):
        start_time = time.time()
        self.dry_run = options['dry_run']
        
        self.stdout.write(f"{'[DRY RUN] ' if self.dry_run else ''}Iniciando importación de reservas OPTIMIZADA...")

        if options['clear_all']:
            self._clear_all_reservations()

        # 1. Cargar todos los datos y mapeos en memoria
        self._load_all_data_into_memory(options)
        
        # 2. Desconectar signals para rendimiento
        self._disconnect_email_signals()
        
        # 3. Procesar reservas con optimizaciones de memoria
        try:
            # Usar streaming para archivos grandes
            self.stdout.write("Cargando datos de reservas...")
            with open(options['pedidos_file'], 'r', encoding='utf-8') as f:
                reservations_data = json.load(f)
            
            if not isinstance(reservations_data, list):
                raise CommandError('El JSON de pedidos debe ser una lista.')

            # Almacenar los datos originales para acceso posterior
            self.original_reservations_data = {res['id']: res for res in reservations_data}

            self.stats = self._get_initial_stats()
            total_reservations = len(reservations_data)
            
            # Optimizar tamaño de lote basado en parámetros de configuración
            batch_size = options['batch_size']
            max_batch_size = options['max_batch_size']
            disable_gc = options['disable_gc']
            optimal_batch_size = min(batch_size, max_batch_size)
            total_batches = math.ceil(total_reservations / optimal_batch_size)
            
            self.stdout.write(f"Procesando {total_reservations} reservas en {total_batches} lotes de {optimal_batch_size} (optimizado)...")
            if disable_gc:
                self.stdout.write("⚡ Garbage collection automático DESACTIVADO para máximo rendimiento")

            # Procesar en lotes con gestión de memoria optimizada
            for i in range(total_batches):
                start_idx = i * optimal_batch_size
                end_idx = start_idx + optimal_batch_size
                batch_data = reservations_data[start_idx:end_idx]
                
                self.stdout.write(f"\n--- Procesando Lote {i+1}/{total_batches} ({len(batch_data)} reservas) ---")
                self._process_batch_with_immediate_commit(batch_data, i+1, total_batches)
                
                # Forzar garbage collection cada 3 lotes para liberar memoria (si no está desactivado)
                if not disable_gc and (i + 1) % 3 == 0:
                    gc.collect()
                    self.stdout.write("  🧹 Limpieza de memoria realizada")

            # Limpiar datos originales de memoria después del procesamiento
            del self.original_reservations_data
            if not disable_gc:
                gc.collect()
            
            self._print_summary()
            self._generate_excel_report(options['excel_output'])

        except Exception as e:
            self.stdout.write(self.style.ERROR(f"\nError catastrófico: {e}"))
            import traceback
            self.stdout.write(self.style.ERROR(traceback.format_exc()))
        finally:
            self._reconnect_email_signals()
            # Limpieza final de memoria
            gc.collect()
        
        elapsed_time = time.time() - start_time
        self.stdout.write(f"⚡ Tiempo total de ejecución: {elapsed_time:.2f} segundos.", self.style.SUCCESS)
        
        # Mostrar estadísticas de rendimiento
        if hasattr(self, 'stats'):
            total_processed = self.stats.get('created_count', 0) + self.stats.get('updated_count', 0)
            if total_processed > 0:
                rate = total_processed / elapsed_time
                self.stdout.write(f"📊 Rendimiento: {rate:.1f} reservas/segundo", self.style.SUCCESS)
                self.stdout.write(f"⚙️ Configuración: batch_size={optimal_batch_size}, gc_disabled={disable_gc}", self.style.SUCCESS)

    def _process_batch_with_immediate_commit(self, batch_data, batch_num, total_batches):
        """Procesa un lote de reservas con commit inmediato para visibilidad en tiempo real"""
        reservations_to_create_dict = {}
        reservations_to_update = []
        batch_stats = {'processed': 0, 'created': 0, 'updated': 0, 'skipped': 0, 'errors': 0}
        
        # Fase 1: Preparar datos
        self.stdout.write(f"  Preparando datos del lote {batch_num}...")
        for res_data in batch_data:
            batch_stats['processed'] += 1
            
            is_valid, reason = self._validate_reservation_data(res_data)
            if not is_valid:
                batch_stats['skipped'] += 1
                self.stats['skipped_count'] += 1
                self.stats['skip_stats'][reason] += 1
                self._add_to_report(res_data, 'failed', f"Omitida: {reason}")
                continue

            try:
                vehicle, delegation = self._get_vehicle_and_delegation(res_data)
                user = self._get_user(res_data)
                mapped_data = self._map_reservation_data(res_data, user, vehicle)

                if not all([vehicle, mapped_data.get('start_date'), mapped_data.get('end_date')]):
                    batch_stats['skipped'] += 1
                    self.stats['skipped_count'] += 1
                    self.stats['skip_stats']['invalid_data_for_key'] += 1
                    self._add_to_report(res_data, 'failed', "Datos insuficientes (vehículo/fechas)")
                    continue

                if res_data['id'] in self.existing_reservations:
                    instance = self.existing_reservations[res_data['id']]
                    for key, value in mapped_data.items():
                        if key != 'created_at':
                            setattr(instance, key, value)
                    reservations_to_update.append(instance)
                    batch_stats['updated'] += 1
                else:
                    unique_tuple = (vehicle.id, mapped_data['start_date'], mapped_data['end_date'])
                    
                    if unique_tuple in self.active_reservation_tuples:
                        batch_stats['skipped'] += 1
                        self.stats['skipped_count'] += 1
                        self.stats['skip_stats']['db_conflict'] += 1
                        self._add_to_report(res_data, 'failed', f"Conflicto con reserva existente para {unique_tuple}")
                        continue

                    new_reservation = Reservation(old_id=res_data['id'], **mapped_data)

                    if unique_tuple in reservations_to_create_dict:
                        existing_in_batch = reservations_to_create_dict[unique_tuple]
                        batch_stats['skipped'] += 1
                        self.stats['skipped_count'] += 1
                        self.stats['skip_stats']['intra_batch_duplicate'] += 1
                        
                        if new_reservation.created_at > existing_in_batch.created_at:
                            self._add_to_report(existing_in_batch, 'failed', f"Omitida: Duplicado en lote, reemplazada por ID {new_reservation.old_id}")
                            reservations_to_create_dict[unique_tuple] = new_reservation
                        else:
                            self._add_to_report(new_reservation, 'failed', f"Omitida: Duplicado en lote, se mantiene ID {existing_in_batch.old_id}")
                    else:
                        reservations_to_create_dict[unique_tuple] = new_reservation
                        batch_stats['created'] += 1

                if delegation:
                    self.stats['delegation_stats'][delegation.name] = self.stats['delegation_stats'].get(delegation.name, 0) + 1
            
            except Exception as e:
                batch_stats['errors'] += 1
                self.stats['error_count'] += 1
                self._add_to_report(res_data, 'failed', f"Error en procesamiento: {e}")

        reservations_to_create = list(reservations_to_create_dict.values())
        
        # Fase 2: Guardar en base de datos con commit inmediato
        self.stdout.write(f"  Guardando en BBDD: {len(reservations_to_create)} nuevas, {len(reservations_to_update)} actualizaciones...")
        
        if not self.dry_run:
            try:
                with transaction.atomic():
                    # Actualizar existentes usando bulk_update - MÁS EFICIENTE
                    if reservations_to_update:
                        # Definir todos los campos que pueden cambiar
                        update_fields = [
                            'user', 'vehicle', 'start_date', 'end_date', 'status', 'code',
                            'driver_name', 'dni_conductor', 'name_conductor', 'driver_address',
                            'dni_front_image_url', 'dni_back_image_url', 'license_front_image_url',
                            'license_back_image_url', 'license_expiry_date', 'invoice_holder_name',
                            'invoice_holder_dni', 'comments', 'deposit_amount', 'deposit_payment_method',
                            'deposit_paid', 'deposit_paid_date', 'deposit_returned', 'deposit_returned_date',
                            'deposit_retained_amount', 'deposit_retention_reason', 'daily_price',
                            'season_type', 'total_price', 'custom_daily_prices'
                        ]
                        Reservation.objects.bulk_update(reservations_to_update, update_fields, batch_size=100)
                        self.stdout.write(f"    ✓ {len(reservations_to_update)} reservas actualizadas (bulk)")
                    
                    # Crear nuevas usando bulk_create optimizado
                    if reservations_to_create:
                        created_at_mapping = {res.old_id: res.created_at for res in reservations_to_create}
                        
                        # Usar bulk_create con ignore_conflicts para mejor rendimiento
                        Reservation.objects.bulk_create(reservations_to_create, batch_size=100, ignore_conflicts=False)
                        self.stdout.write(f"    ✓ {len(reservations_to_create)} reservas creadas (bulk)")
                        
                        # Actualizar fechas de creación de forma más eficiente
                        if created_at_mapping:
                            newly_created = Reservation.objects.filter(
                                old_id__in=created_at_mapping.keys()
                            ).only('id', 'old_id', 'created_at')
                            
                            for res in newly_created:
                                correct_date = created_at_mapping.get(res.old_id)
                                if correct_date:
                                    res.created_at = correct_date
                            
                            Reservation.objects.bulk_update(newly_created, ['created_at'], batch_size=100)
                            self.stdout.write(f"    ✓ Fechas de creación históricas actualizadas (bulk)")
                    
                    # Procesar pagos
                    all_reservations = reservations_to_create + reservations_to_update
                    if all_reservations:
                        self._process_payments_for_batch(all_reservations)
                    
                    # Actualizar el set de tuplas activas
                    for res in reservations_to_create:
                        unique_tuple = (res.vehicle.id, res.start_date, res.end_date)
                        self.active_reservation_tuples.add(unique_tuple)
                
                self.stdout.write(f"  ✅ Lote {batch_num} completado exitosamente")
                
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"  ❌ Error en lote {batch_num}: {e}"))
                import traceback
                self.stdout.write(self.style.ERROR(traceback.format_exc()))
                # Continuar con el siguiente lote en caso de error
                
        # Actualizar estadísticas globales
        self.stats['created_count'] += batch_stats['created']
        self.stats['updated_count'] += batch_stats['updated']
        
        # Añadir al reporte
        if not self.dry_run:
            self._add_batch_to_report(reservations_to_create, reservations_to_update)
        
        # Mostrar progreso del lote
        self.stdout.write(f"  📊 Lote {batch_num}: {batch_stats['created']} creadas, {batch_stats['updated']} actualizadas, {batch_stats['skipped']} omitidas, {batch_stats['errors']} errores")
        
        # Mostrar progreso general
        total_processed = self.stats['created_count'] + self.stats['updated_count'] + self.stats['skipped_count'] + self.stats['error_count']
        self.stdout.write(f"  📈 Progreso total: {total_processed} procesadas, {self.stats['created_count']} creadas, {self.stats['updated_count']} actualizadas")

    def _add_batch_to_report(self, created_reservations, updated_reservations):
        """Añade las reservas del lote al reporte"""
        # Para reservas creadas, obtenerlas de la BD
        if created_reservations:
            created_old_ids = [r.old_id for r in created_reservations]
            created_from_db = Reservation.objects.filter(old_id__in=created_old_ids)
            for res in created_from_db:
                self._add_to_report(res, 'successful', 'Creada')
        
        # Para reservas actualizadas
        for res in updated_reservations:
            self._add_to_report(res, 'successful', 'Actualizada')

    def _process_payments_for_batch(self, reservations):
        """Procesa pagos para un lote de reservas - OPTIMIZADO"""
        if not reservations:
            return
            
        batch_old_ids = [r.old_id for r in reservations]
        
        # Obtener reservas de la BD para tener los IDs correctos - optimizado
        reservations_from_db = {
            r.old_id: r for r in Reservation.objects.filter(old_id__in=batch_old_ids)
            .only('id', 'old_id', 'total_price', 'start_date', 'status', 'deposit_amount')
        }
        
        payments_to_create, payments_to_update = [], []
        # Optimizar consulta de pagos existentes
        existing_payments = {
            p.transaction_id: p for p in ReservationPayment.objects.filter(
                reservation__old_id__in=batch_old_ids
            ).select_related('reservation').only(
                'id', 'transaction_id', 'reservation_id', 'amount', 'payment_date', 
                'source', 'payment_method', 'status', 'notes'
            )
        }

        payment_count = 0
        payments_to_delete = []
        auto_payments_from_total_pagado = 0

        for res_old_id, reservation_instance in reservations_from_db.items():
            pagos_data = self.pagos_mapping.get(res_old_id, [])
            total_price_alquiler = reservation_instance.total_price or Decimal('0.00')
            
            # Inicializar la lista de pagos para esta reserva
            current_payments_for_res = []
            
            # Recolectar todos los pagos TPV primero para calcular diferencias
            tpv_payments_for_res = []
            for pago_data in pagos_data:
                payment_count += 1
                transaction_id = f"migrated_{pago_data.get('id')}"
                payment_defaults = self._map_payment_data(pago_data, reservation_instance)

                if transaction_id in existing_payments:
                    instance = existing_payments[transaction_id]
                    for key, value in payment_defaults.items():
                        setattr(instance, key, value)
                    tpv_payments_for_res.append(instance)
                else:
                    new_payment = ReservationPayment(transaction_id=transaction_id, **payment_defaults)
                    tpv_payments_for_res.append(new_payment)
                    payments_to_create.append(new_payment)
            
            # Calcular total TPV
            total_tpv = sum(p.amount for p in tpv_payments_for_res)
            
            # Verificar primero si hay desplazamiento
            codigo_reserva = reservation_instance.code
            has_desplazamiento = False
            desplazamiento_amount = Decimal('0')
            
            if codigo_reserva in self.desplazamiento_mapping:
                desplazamiento_data = self.desplazamiento_mapping[codigo_reserva]
                if desplazamiento_data.get('Acción') == 'Desplazamiento':
                    dif_sin_fianza = desplazamiento_data.get('Dif sin fianza')
                    if dif_sin_fianza is not None:
                        try:
                            # Convertir a decimal y tomar valor absoluto para hacerlo positivo
                            desplazamiento_amount = abs(Decimal(str(dif_sin_fianza)))
                            if desplazamiento_amount > 0:
                                has_desplazamiento = True
                        except (ValueError, InvalidOperation) as e:
                            self.stdout.write(f"    - Error al procesar 'Dif sin fianza' para reserva {res_old_id}: {e}")

            # NUEVA LÓGICA: Implementar las 3 casuísticas de asignación de pagos
            original_reservation_data = self.original_reservations_data.get(res_old_id)
            
            if original_reservation_data and 'total_pagado' in original_reservation_data and original_reservation_data.get('total_pagado') is not None:
                total_pagado_value = self._parse_decimal(original_reservation_data.get('total_pagado', '0.00'))
                
                if total_pagado_value > Decimal('0.01'):
                    fianza_amount = Decimal('540.00')
                    
                    # 🧾 CASUÍSTICA 1: Total pagado MENOR que total alquiler
                    if total_pagado_value < total_price_alquiler:
                        # Pago en delegación = diferencia entre total alquiler y total pagado
                        pago_delegacion_amount = total_price_alquiler - total_pagado_value
                        # Pago por transferencia = total pagado - TPV
                        pago_transferencia_amount = total_pagado_value - total_tpv
                        
                        # Crear pago por delegación
                        if pago_delegacion_amount > Decimal('0.01'):
                            auto_transaction_id_delegacion = f"auto_delegacion_diferencia_{res_old_id}"
                            if auto_transaction_id_delegacion not in existing_payments:
                                pago_delegacion = ReservationPayment(
                                    transaction_id=auto_transaction_id_delegacion,
                                    reservation=reservation_instance,
                                    amount=pago_delegacion_amount,
                                    payment_date=reservation_instance.start_date,
                                    source='delegacion',
                                    payment_method=None,
                                    status='pending',
                                    notes=f"Pago en delegación. Diferencia: {total_price_alquiler}€ - {total_pagado_value}€ = {pago_delegacion_amount}€"
                                )
                                current_payments_for_res.append(pago_delegacion)
                                payments_to_create.append(pago_delegacion)
                                self.stdout.write(f"    - Reserva {res_old_id}: Creado pago DELEGACIÓN (diferencia): {pago_delegacion_amount}€")
                        
                        # Crear pago por transferencia
                        if pago_transferencia_amount > Decimal('0.01'):
                            auto_transaction_id_transferencia = f"auto_transferencia_central_{res_old_id}"
                            if auto_transaction_id_transferencia not in existing_payments:
                                pago_transferencia = ReservationPayment(
                                    transaction_id=auto_transaction_id_transferencia,
                                    reservation=reservation_instance,
                                    amount=pago_transferencia_amount,
                                    payment_date=reservation_instance.start_date,
                                    source='delegacion',
                                    payment_method='transferencia',
                                    status='completed',
                                    notes=f"Pago por transferencia (central). Total pagado: {total_pagado_value}€ - TPV: {total_tpv}€ = {pago_transferencia_amount}€"
                                )
                                current_payments_for_res.append(pago_transferencia)
                                payments_to_create.append(pago_transferencia)
                                self.stdout.write(f"    - Reserva {res_old_id}: Creado pago TRANSFERENCIA: {pago_transferencia_amount}€")
                    
                    # 🧾 CASUÍSTICA 2: Total pagado MAYOR que total alquiler
                    elif total_pagado_value > total_price_alquiler:
                        diferencia = total_pagado_value - total_price_alquiler
                        
                        # Verificar si se ha pagado fianza
                        fianza_pagada = diferencia >= fianza_amount
                        total_ajustado = total_pagado_value - (fianza_amount if fianza_pagada else Decimal('0'))
                        
                        # Calcular desplazamiento
                        desplazamiento_calculado = total_ajustado - total_price_alquiler if fianza_pagada else diferencia
                        
                        # Crear pago por desplazamiento si existe
                        if desplazamiento_calculado > Decimal('0.01'):
                            auto_transaction_id_desplazamiento = f"auto_desplazamiento_{res_old_id}"
                            if auto_transaction_id_desplazamiento not in existing_payments:
                                pago_desplazamiento = ReservationPayment(
                                    transaction_id=auto_transaction_id_desplazamiento,
                                    reservation=reservation_instance,
                                    amount=desplazamiento_calculado,
                                    payment_date=reservation_instance.start_date,
                                    source='pagos_varios_delegacion',
                                    payment_method=None,
                                    status='completed',
                                    notes=f"Pago en delegación - varios (desplazamiento). Excedente: {desplazamiento_calculado}€"
                                )
                                current_payments_for_res.append(pago_desplazamiento)
                                payments_to_create.append(pago_desplazamiento)
                                self.stdout.write(f"    - Reserva {res_old_id}: Creado pago DESPLAZAMIENTO: {desplazamiento_calculado}€")
                        
                        # Crear pago por transferencia = total alquiler + desplazamiento - TPV
                        pago_transferencia_amount = total_price_alquiler + desplazamiento_calculado - total_tpv
                        if pago_transferencia_amount > Decimal('0.01'):
                            auto_transaction_id_transferencia = f"auto_transferencia_central_{res_old_id}"
                            if auto_transaction_id_transferencia not in existing_payments:
                                pago_transferencia = ReservationPayment(
                                    transaction_id=auto_transaction_id_transferencia,
                                    reservation=reservation_instance,
                                    amount=pago_transferencia_amount,
                                    payment_date=reservation_instance.start_date,
                                    source='delegacion',
                                    payment_method='transferencia',
                                    status='completed',
                                    notes=f"Pago por transferencia (central). Cálculo: {total_price_alquiler}€ + {desplazamiento_calculado}€ - {total_tpv}€ = {pago_transferencia_amount}€"
                                )
                                current_payments_for_res.append(pago_transferencia)
                                payments_to_create.append(pago_transferencia)
                                self.stdout.write(f"    - Reserva {res_old_id}: Creado pago TRANSFERENCIA (mayor): {pago_transferencia_amount}€")
                    
                    # 🧾 CASUÍSTICA 3: Total pagado IGUAL al total alquiler
                    else:
                        # Pago por transferencia = total alquiler - TPV
                        pago_transferencia_amount = total_price_alquiler - total_tpv
                        if pago_transferencia_amount > Decimal('0.01'):
                            auto_transaction_id_transferencia = f"auto_transferencia_central_{res_old_id}"
                            if auto_transaction_id_transferencia not in existing_payments:
                                pago_transferencia = ReservationPayment(
                                    transaction_id=auto_transaction_id_transferencia,
                                    reservation=reservation_instance,
                                    amount=pago_transferencia_amount,
                                    payment_date=reservation_instance.start_date,
                                    source='delegacion',
                                    payment_method='transferencia',
                                    status='completed',
                                    notes=f"Pago por transferencia (central). Total alquiler: {total_price_alquiler}€ - TPV: {total_tpv}€ = {pago_transferencia_amount}€"
                                )
                                current_payments_for_res.append(pago_transferencia)
                                payments_to_create.append(pago_transferencia)
                                self.stdout.write(f"    - Reserva {res_old_id}: Creado pago TRANSFERENCIA (igual): {pago_transferencia_amount}€")
                    
                    auto_payments_from_total_pagado += 1
                    payment_count += 1
            
            current_payments_for_res.extend(tpv_payments_for_res)
            
            # La lógica de desplazamiento y excesos ahora se maneja en las 3 casuísticas anteriores
            
            # Añadir los pagos (ya ajustados) a las listas de creación/actualización
            for payment in current_payments_for_res:
                if payment.pk:
                    if payment not in payments_to_update:
                        payments_to_update.append(payment)
                elif payment not in payments_to_create:
                    payments_to_create.append(payment)

        # Crear el batch de pagos
        if payments_to_update:
            ReservationPayment.objects.bulk_update(payments_to_update, ['amount', 'payment_date', 'status', 'notes', 'source'], batch_size=50)
        if payments_to_create:
            ReservationPayment.objects.bulk_create(payments_to_create, batch_size=50)
        
        # Borrar pagos que fueron descartados y ya existían en la BBDD
        if payments_to_delete:
            pks_to_delete = [p.pk for p in payments_to_delete]
            ReservationPayment.objects.filter(pk__in=pks_to_delete).delete()
            self.stdout.write(f"    - Se han borrado {len(pks_to_delete)} pagos existentes que excedían el total.")

        # LÓGICA de pagos automáticos y fianzas
        auto_payments_created = self._create_auto_payments_and_handle_deposits(reservations_from_db)
        
        total_payments = payment_count + auto_payments_created
        if total_payments > 0:
            self.stdout.write(f"    ✓ {len(payments_to_create)} pagos creados, {len(payments_to_update)} actualizados, {auto_payments_created} automáticos.")


    def _create_auto_payments_and_handle_deposits(self, reservations_from_db):
        """
        Gestiona la fianza para reservas en estado DEVOLUCION_FIANZA,
        marcando la fianza como pagada sin crear pagos adicionales.
        También crea pagos automáticos de tipo transferencia para todas las reservas
        cuando el total pagado no cubre el precio del alquiler.
        """
        auto_payments_to_create = []
        payments_to_update = []
        reservations_to_update = []
        
        # Obtener todas las reservas con ID válido
        all_reservation_ids = [r.id for r in reservations_from_db.values() if r.id is not None]
        if not all_reservation_ids:
            return 0
            
        # Filtrar las reservas en estado DEVOLUCION_FIANZA para el manejo especial de fianza
        devolucion_fianza_ids = [r.id for r in reservations_from_db.values() if r.status == 'devolucion_fianza' and r.id is not None]
            
        all_payments = ReservationPayment.objects.filter(reservation_id__in=all_reservation_ids)
        payments_by_reservation = {}
        for payment in all_payments:
            payments_by_reservation.setdefault(payment.reservation_id, []).append(payment)

        # Primero procesamos las reservas en estado DEVOLUCION_FIANZA para el manejo especial de fianza
        for res_old_id, reservation_instance in reservations_from_db.items():
            if reservation_instance.status != 'devolucion_fianza' or not reservation_instance.id:
                continue

            reservation_payments = payments_by_reservation.get(reservation_instance.id, [])
            has_migrated_deposit = any(p.payment_method in ['delegacion_migration', 'transferencia_migration', 'deposit_from_tpv_migration'] for p in reservation_payments)
            if has_migrated_deposit:
                continue

            # NUEVA VERIFICACIÓN: Comprobar si ya existe un pago desde total_pagado
            has_total_pagado_payment = any('total_pagado' in (p.notes or '') for p in reservation_payments)
            if has_total_pagado_payment:
                # Si ya existe un pago desde total_pagado, solo marcar fianza como pagada si corresponde
                total_paid_all = sum(p.amount for p in reservation_payments)
                total_price = reservation_instance.total_price or Decimal('0.00')
                
                # Si el total pagado cubre exactamente el alquiler, marcar fianza como pagada en delegación
                if abs(total_paid_all - total_price) < Decimal('0.01'):
                    if not reservation_instance.deposit_paid:
                        reservation_instance.deposit_paid = True
                        reservation_instance.deposit_payment_method = 'delegacion'
                        reservations_to_update.append(reservation_instance)
                        self.stdout.write(f"    - Reserva {res_old_id}: Fianza marcada como pagada en delegación (pago desde total_pagado ya procesado)")
                continue

            total_paid_tpv = sum(p.amount for p in reservation_payments if p.payment_method == 'tpv_legacy')
            total_price = reservation_instance.total_price or Decimal('0.00')
            deposit_amount = reservation_instance.deposit_amount or Decimal('0.00')
            fianza_amount_check = Decimal('540.00')

            # Escenario 1: El pago TPV ya incluye el alquiler y la fianza.
            if total_paid_tpv > total_price and abs(total_paid_tpv - (total_price + fianza_amount_check)) < Decimal('0.01'):
                # Marcar fianza como pagada y actualizar método de pago
                if not reservation_instance.deposit_paid:
                    reservation_instance.deposit_paid = True
                    reservation_instance.deposit_payment_method = 'tpv'
                    reservations_to_update.append(reservation_instance)
                    self.stdout.write(f"    - Reserva {res_old_id}: Fianza marcada como pagada por TPV (incluida en pago)")
                continue

            # Escenario 2: El pago TPV solo cubre el alquiler, la fianza se pagó en delegación.
            elif abs(total_paid_tpv - total_price) < Decimal('0.01') and deposit_amount > 0:
                # Marcar fianza como pagada en delegación
                if not reservation_instance.deposit_paid:
                    reservation_instance.deposit_paid = True
                    reservation_instance.deposit_payment_method = 'delegacion'
                    reservations_to_update.append(reservation_instance)
                    self.stdout.write(f"    - Reserva {res_old_id}: Fianza marcada como pagada en delegación")
                continue

            # No necesitamos crear pagos automáticos aquí, ya que lo haremos en el bucle general
        
        # Ahora procesamos todas las reservas para crear pagos automáticos cuando sea necesario
        for res_old_id, reservation_instance in reservations_from_db.items():
            if not reservation_instance.id:
                continue
                
            # Obtener todos los pagos existentes para esta reserva
            reservation_payments = payments_by_reservation.get(reservation_instance.id, [])
            
            # Calcular el total pagado y el precio del alquiler
            total_paid = sum(p.amount for p in reservation_payments)
            total_price = reservation_instance.total_price or Decimal('0.00')
            
            # Si el total pagado no cubre el precio del alquiler, crear un pago automático
            pending_amount = total_price - total_paid
            if pending_amount > Decimal('0.01'):
                # Verificar si ya existe un pago automático para esta reserva
                auto_transaction_id = f"auto_transfer_migration_{res_old_id}"
                if not any(p.transaction_id == auto_transaction_id for p in reservation_payments):
                    auto_payment = ReservationPayment(
                        transaction_id=auto_transaction_id, reservation=reservation_instance,
                        amount=pending_amount, payment_date=reservation_instance.end_date,
                        source='transferencia', payment_method='transferencia_migration',
                        status='completed', notes=f"Pago automático generado en migración para cuadrar el alquiler. Saldo pendiente: {pending_amount}€."
                    )
                    auto_payments_to_create.append(auto_payment)
                    self.stdout.write(f"    - Reserva {res_old_id}: Creado pago automático de transferencia por {pending_amount}€ para cuadrar alquiler")
        
        if auto_payments_to_create:
            ReservationPayment.objects.bulk_create(auto_payments_to_create, batch_size=50)
        if payments_to_update:
            ReservationPayment.objects.bulk_update(payments_to_update, ['amount', 'notes'], batch_size=50)
        if reservations_to_update:
            Reservation.objects.bulk_update(reservations_to_update, ['deposit_paid', 'deposit_payment_method'], batch_size=50)
        
        return len(auto_payments_to_create)

    def _validate_reservation_data(self, data):
        if data.get('eliminado') and str(data.get('eliminado')).strip(): return False, 'deleted'
        start_date = self._parse_date(data.get('fechaInicioReserva'))
        end_date = self._parse_date(data.get('fechaFinReserva'))
        if not start_date or not end_date: return False, 'invalid_dates'
        if start_date >= end_date: return False, 'incorrect_dates'
        if start_date < date(2019, 1, 1): return False, 'old_dates'
        if not self.pedido_mapping.get(data.get('id')): return False, 'no_mapping'
        return True, ""
    
    # ... (Keep other helper functions like _parse_date, _safe_string, etc., they are mostly fine)
    # I will rewrite the mapping and fetching functions to use pre-loaded data.
    
    def _load_all_data_into_memory(self, options):
        self.stdout.write("Cargando todos los datos en memoria (optimizado)...")
        
        # Archivos JSON - usar defaultdict para mejor rendimiento
        with open(options['lineapedido_file'], 'r', encoding='utf-8') as f: 
            self.lineapedido_data = json.load(f)
        with open(options['pagos_file'], 'r', encoding='utf-8') as f: 
            self.pagos_data = json.load(f)
        with open(options['datos_conductor_file'], 'r', encoding='utf-8') as f: 
            self.conductor_data = json.load(f)
        
        # Cargar archivo de desplazamiento
        try:
            with open(options['desplazamiento_file'], 'r', encoding='utf-8') as f:
                desplazamiento_data = json.load(f)
                # Extraer la lista de la clave "Hoja1"
                self.desplazamiento_data = desplazamiento_data.get('Hoja1', [])
                self.stdout.write(f"Cargados {len(self.desplazamiento_data)} registros de desplazamiento")
        except FileNotFoundError:
            self.stdout.write(self.style.WARNING(f"Archivo de desplazamiento no encontrado: {options['desplazamiento_file']}"))
            self.desplazamiento_data = []
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Error cargando archivo de desplazamiento: {e}"))
            self.desplazamiento_data = []

        # Mapeos optimizados
        self.pedido_mapping = {line['id_pedido']: line for line in self.lineapedido_data if line.get('id_pedido')}
        
        # Usar defaultdict para pagos - más eficiente
        self.pagos_mapping = defaultdict(list)
        for pago in self.pagos_data:
            if pago.get('id_pedido'): 
                self.pagos_mapping[pago['id_pedido']].append(pago)
        
        self.conductor_mapping = {cond['id_pedido']: cond for cond in self.conductor_data if cond.get('id_pedido')}
        
        # Mapeo de desplazamiento por código de reserva
        self.desplazamiento_mapping = {}
        for desp in self.desplazamiento_data:
            codigo_reserva = desp.get('Codigo_Reserva')
            if codigo_reserva:
                self.desplazamiento_mapping[codigo_reserva] = desp
        self.stdout.write(f"Creado mapeo de desplazamiento para {len(self.desplazamiento_mapping)} códigos de reserva")
        
        # Datos de BBDD optimizados con select_related y only
        self.stdout.write("Cargando usuarios...")
        self.existing_users = {
            u.old_id: u for u in CustomUser.objects.filter(old_id__isnull=False)
            .only('id', 'old_id', 'email').iterator(chunk_size=1000)
        }
        
        self.stdout.write("Cargando vehículos...")
        self.existing_vehicles = {
            v.old_id: v for v in Vehicle.objects.filter(old_id__isnull=False)
            .select_related('delegation').only('id', 'old_id', 'license_plate', 'delegation__id')
            .iterator(chunk_size=1000)
        }
        
        self.stdout.write("Cargando delegaciones...")
        self.existing_delegations = {
            d.old_id: d for d in Delegation.objects.filter(old_id__isnull=False)
            .only('id', 'old_id', 'name').iterator(chunk_size=1000)
        }
        
        self.stdout.write("Cargando reservas existentes...")
        self.existing_reservations = {
            r.old_id: r for r in Reservation.objects.filter(old_id__isnull=False)
            .prefetch_related(
                Prefetch('payments', queryset=ReservationPayment.objects.only(
                    'id', 'reservation_id', 'amount', 'payment_date', 'source', 
                    'payment_method', 'status', 'transaction_id', 'notes'
                ))
            ).only('id', 'old_id').iterator(chunk_size=1000)
        }
        
        # Pre-cargar tuplas de reservas activas para chequeo de duplicados - optimizado
        self.stdout.write("Pre-cargando tuplas de reservas activas para validación de duplicados...")
        self.active_reservation_tuples = set(
            Reservation.objects.exclude(status=Reservation.ANULADA)
            .only('vehicle_id', 'start_date', 'end_date')
            .values_list('vehicle_id', 'start_date', 'end_date')
        )
        self.stdout.write(f"Encontradas {len(self.active_reservation_tuples)} tuplas de reservas activas existentes.")

        # Cargar objetos por defecto una sola vez
        self.target_user = CustomUser.objects.only('id', 'email').get(email='zgabrielgalati@gmail.com')
        self.default_vehicle = Vehicle.objects.select_related('delegation').only('id', 'license_plate', 'delegation__id').first()
        self.default_delegation = Delegation.objects.only('id', 'name').first()
        
        # Forzar garbage collection después de cargar datos
        gc.collect()
        
        self.stdout.write(f"Datos cargados: {len(self.existing_users)} usuarios, {len(self.existing_vehicles)} vehículos, {len(self.existing_delegations)} delegaciones, {len(self.existing_reservations)} reservas")

        self.stdout.write("Datos cargados exitosamente.")

    def _get_vehicle_and_delegation(self, res_data):
        mapping = self.pedido_mapping.get(res_data.get('id'))
        if not mapping: return self.default_vehicle, self.default_delegation
        
        vehicle = self.existing_vehicles.get(mapping.get('id_producto'), self.default_vehicle)
        delegation = self.existing_delegations.get(mapping.get('delegacion'), self.default_delegation)
        
        # Ensure vehicle belongs to the delegation
        if vehicle and delegation and hasattr(vehicle, 'delegation') and vehicle.delegation:
            if vehicle.delegation.id != delegation.id:
                # Buscar un vehículo que pertenezca a la delegación
                delegation_vehicles = [v for v in self.existing_vehicles.values() if v.delegation and v.delegation.id == delegation.id]
                vehicle = delegation_vehicles[0] if delegation_vehicles else self.default_vehicle
        
        return vehicle or self.default_vehicle, delegation or self.default_delegation

    def _get_user(self, res_data):
        id_cliente = res_data.get('id_cliente')
        try:
            user = self.existing_users.get(int(id_cliente))
            if user:
                self.stats['user_stats']['found_by_old_id'] += 1
                return user
        except (ValueError, TypeError, AttributeError):
            pass
        
        self.stats['user_stats']['used_default_user'] += 1
        return self.target_user
    
    def _map_reservation_data(self, data, user, vehicle):
        # (This function is mostly the same as before, just ensure it returns a dict)
        start_date = self._parse_date(data.get('fechaInicioReserva'))
        end_date = self._parse_date(data.get('fechaFinReserva'))
        total_price = self._parse_decimal(data.get('total_alquiler', data.get('totalMasFianzaDesplazamiento', '0')))

        # Fecha de creación original
        created_at_dt = self._parse_datetime(data.get('fecha')) or timezone.now()
        
        conductor_info = self.conductor_mapping.get(data.get('id'), {})
        driver_name = f"{conductor_info.get('nombre', '')} {conductor_info.get('apellidos', '')}".strip()
        
        # Truncar campos que pueden ser muy largos según el modelo Reservation
        code = str(data.get('pedido', '')).strip()
        if len(code) > 50:  # Campo code tiene max_length=50
            code = code[:50]
        
        comments = str(data.get('observaciones', '')).strip()
        if len(comments) > 1000:  # Truncar comentarios muy largos (TextField sin límite)
            comments = comments[:1000]
        
        # Truncar nombre del conductor según el modelo - IMPORTANTE: driver_name no puede ser null
        if len(driver_name) > 100:  # Campo driver_name tiene max_length=100
            driver_name = driver_name[:100]
        
        # Asegurar que driver_name nunca sea None o vacío
        if not driver_name or driver_name.strip() == '':
            # Intentar obtener nombre del usuario si está disponible
            if user and user.first_name and user.last_name:
                driver_name = f"{user.first_name} {user.last_name}".strip()
            elif user and user.first_name:
                driver_name = user.first_name
            elif user and user.last_name:
                driver_name = user.last_name
            else:
                driver_name = "Conductor no especificado"
        
        # Asegurar que no sea None al final
        if not driver_name:
            driver_name = "Conductor no especificado"
        
        # Truncar DNI del conductor según el modelo
        dni_conductor = conductor_info.get('nif', '').strip()
        if len(dni_conductor) > 20:  # Campo dni_conductor tiene max_length=20
            dni_conductor = dni_conductor[:20]
        
        # Truncar dirección del conductor (TextField sin límite, pero limitamos por seguridad)
        driver_address = f"{conductor_info.get('direccion', '')}, {conductor_info.get('localidad', '')}".strip(', ')
        if len(driver_address) > 500:  # Limitar a 500 caracteres por seguridad
            driver_address = driver_address[:500]
        
        return {
            'user': user, 'vehicle': vehicle, 'start_date': start_date, 'end_date': end_date,
            'status': self._determine_status(data),
            'code': code or None,
            'comments': comments or None,
            'deposit_amount': self._parse_decimal(data.get('total_fianza', '0')),
            'deposit_paid': int(data.get('pagado', 0)) == 1,
            'total_price': total_price,
            'daily_price': self._calculate_daily_price(total_price, start_date, end_date),
            'driver_name': driver_name,  # Nunca None
            'dni_conductor': dni_conductor or None,
            'driver_address': driver_address or None,
            'send_update_email': False, 'send_cancel_email': False, 'send_finish_email': False,
            'send_payment_reminder': False,
            'created_at': created_at_dt,
        }
    
    def _map_payment_data(self, pago_data, reservation_instance):
        return {
            'reservation': reservation_instance,
            'amount': self._parse_decimal(pago_data.get('importePagado', pago_data.get('importe_pagado', '0.00'))),
            'payment_date': self._parse_datetime_to_date(pago_data.get('fecha')) or reservation_instance.start_date,
            'source': 'online',
            'payment_method': 'tpv_legacy',
            'status': 'completed',
            'notes': f"Migrado TPV. Comisión: {pago_data.get('comision', '0')}€. ID original: {pago_data.get('id')}"
        }

    # --- Reporting and Stats functions ---
    
    def _get_initial_stats(self):
        return {
            'created_count': 0, 'updated_count': 0, 'error_count': 0, 'skipped_count': 0,
            'delegation_stats': {},
            'skip_stats': {'deleted': 0, 'invalid_dates': 0, 'incorrect_dates': 0, 'old_dates': 0, 'no_mapping': 0, 'db_conflict': 0, 'intra_batch_duplicate': 0, 'invalid_data_for_key': 0},
            'user_stats': {'found_by_old_id': 0, 'used_default_user': 0},
            'successful_report': [],
            'failed_report': []
        }
        
    def _add_to_report(self, res, report_type, status):
        """Añade información detallada al reporte con todos los datos relevantes"""
        if isinstance(res, Reservation):
            # Es una instancia de Reservation ya guardada
            reservation_data = self._get_reservation_report_data(res)
        else:
            # Es un diccionario del JSON original
            reservation_data = self._get_json_report_data(res)
        
        if report_type == 'failed':
            reservation_data['error'] = status
            self.stats['failed_report'].append(reservation_data)
        else:
            reservation_data['accion'] = status
            self.stats['successful_report'].append(reservation_data)

    def _get_reservation_report_data(self, reservation):
        """Obtiene todos los datos de una reserva guardada para el reporte"""
        # Obtener datos del conductor desde el mapping original
        conductor_info = self.conductor_mapping.get(reservation.old_id, {})
        
        # Solo consultar pagos si la reserva tiene ID (está guardada)
        if hasattr(reservation, 'id') and reservation.id:
            payments = ReservationPayment.objects.filter(reservation=reservation)
            total_paid = sum(p.amount for p in payments)
            payment_count = len(payments)
            
            # Separar pagos TPV de pagos automáticos de migración
            tpv_payments = [p for p in payments if not (p.transaction_id and p.transaction_id.startswith('auto_transfer_migration_'))]
            auto_payments = [p for p in payments if p.transaction_id and p.transaction_id.startswith('auto_transfer_migration_')]
            tpv_paid = sum(p.amount for p in tpv_payments)
            auto_paid = sum(p.amount for p in auto_payments)
        else:
            # Si la reserva no está guardada, no hay pagos
            total_paid = 0
            payment_count = 0
            tpv_paid = 0
            auto_paid = 0
        
        # Obtener datos del pedido original
        pedido_info = self.pedido_mapping.get(reservation.old_id, {})
        
        return {
            # Datos básicos de la reserva
            'id_original': reservation.old_id,
            'django_id': reservation.id if hasattr(reservation, 'id') else 'NO GUARDADA',
            'codigo_pedido': reservation.code,
            'estado': reservation.get_status_display() if hasattr(reservation, 'get_status_display') else str(reservation.status),
            'accion': 'CREADA' if hasattr(reservation, 'id') and reservation.id else 'ACTUALIZADA',
            
            # Fechas
            'fecha_inicio': reservation.start_date.strftime('%Y-%m-%d') if reservation.start_date else '',
            'fecha_fin': reservation.end_date.strftime('%Y-%m-%d') if reservation.end_date else '',
            'dias_totales': (reservation.end_date - reservation.start_date).days if reservation.start_date and reservation.end_date else 0,
            
            # Datos del usuario
            'usuario_id': reservation.user.id if reservation.user else '',
            'usuario_email': reservation.user.email if reservation.user else '',
            'usuario_nombre': f"{reservation.user.first_name} {reservation.user.last_name}".strip() if reservation.user else '',
            'usuario_old_id': reservation.user.old_id if reservation.user and reservation.user.old_id else '',
            
            # Datos del vehículo
            'vehiculo_id': reservation.vehicle.id if reservation.vehicle else '',
            'vehiculo_nombre': reservation.vehicle.vehicle_model if reservation.vehicle else '',
            'vehiculo_old_id': reservation.vehicle.old_id if reservation.vehicle and reservation.vehicle.old_id else '',
            'vehiculo_matricula': reservation.vehicle.license_plate if reservation.vehicle else '',
            
            # Datos de la delegación
            'delegacion_id': reservation.vehicle.delegation.id if reservation.vehicle and reservation.vehicle.delegation else '',
            'delegacion_nombre': reservation.vehicle.delegation.name if reservation.vehicle and reservation.vehicle.delegation else '',
            'delegacion_old_id': reservation.vehicle.delegation.old_id if reservation.vehicle and reservation.vehicle.delegation and reservation.vehicle.delegation.old_id else '',
            
            # Precios
            'precio_total': float(reservation.total_price) if reservation.total_price else 0.0,
            'precio_diario': float(reservation.daily_price) if reservation.daily_price else 0.0,
            'fianza': float(reservation.deposit_amount) if reservation.deposit_amount else 0.0,
            'fianza_pagada': 'SÍ' if reservation.deposit_paid else 'NO',
            
            # Datos del conductor
            'conductor_nombre': reservation.driver_name or '',
            'conductor_dni': reservation.dni_conductor or '',
            'conductor_direccion': reservation.driver_address or '',
            'conductor_original_nombre': conductor_info.get('nombre', ''),
            'conductor_original_apellidos': conductor_info.get('apellidos', ''),
            'conductor_original_nif': conductor_info.get('nif', ''),
            'conductor_original_direccion': conductor_info.get('direccion', ''),
            'conductor_original_localidad': conductor_info.get('localidad', ''),
            
            # Datos del pedido original
            'pedido_original_id': pedido_info.get('id_pedido', ''),
            'pedido_original_producto_id': pedido_info.get('id_producto', ''),
            'pedido_original_delegacion_id': pedido_info.get('delegacion', ''),
            'pedido_original_observaciones': pedido_info.get('observaciones', ''),
            
            # Pagos
            'total_pagado': float(total_paid),
            'numero_pagos': payment_count,
            'pagos_tpv': float(tpv_paid),
            'pagos_auto_migracion': float(auto_paid),
            'pendiente_pago': float(reservation.total_price - total_paid) if reservation.total_price else 0.0,
            
            # Datos adicionales
            'observaciones': reservation.comments or '',
            'eliminado_original': 'SÍ' if pedido_info.get('eliminado') else 'NO',
            'pagado_original': 'SÍ' if pedido_info.get('pagado') == 1 else 'NO',
            'confirmado_original': 'SÍ' if pedido_info.get('confirmado') == 1 else 'NO',
            
            # Timestamps
            'fecha_creacion': reservation.created_at.strftime('%Y-%m-%d %H:%M:%S') if hasattr(reservation, 'created_at') and reservation.created_at else '',
            'fecha_modificacion': reservation.updated_at.strftime('%Y-%m-%d %H:%M:%S') if hasattr(reservation, 'updated_at') and reservation.updated_at else '',
        }

    def _get_json_report_data(self, res_data):
        """Obtiene datos del JSON original para el reporte"""
        conductor_info = self.conductor_mapping.get(res_data.get('id'), {})
        pedido_info = self.pedido_mapping.get(res_data.get('id'), {})
        
        start_date = self._parse_date(res_data.get('fechaInicioReserva'))
        end_date = self._parse_date(res_data.get('fechaFinReserva'))
        total_price = self._parse_decimal(res_data.get('totalMasFianzaDesplazamiento', res_data.get('total_alquiler', '0')))
        deposit_amount = self._parse_decimal(res_data.get('total_fianza', '0'))
        
        return {
            # Datos básicos
            'id_original': res_data.get('id'),
            'django_id': 'NO CREADA',
            'codigo_pedido': res_data.get('pedido'),
            'estado': self._determine_status(res_data),
            'accion': 'ERROR',
            
            # Fechas
            'fecha_inicio': start_date.strftime('%Y-%m-%d') if start_date else '',
            'fecha_fin': end_date.strftime('%Y-%m-%d') if end_date else '',
            'dias_totales': (end_date - start_date).days if start_date and end_date else 0,
            
            # Datos del usuario
            'usuario_id': 'NO ASIGNADO',
            'usuario_email': 'NO ASIGNADO',
            'usuario_nombre': 'NO ASIGNADO',
            'usuario_old_id': res_data.get('id_cliente'),
            
            # Datos del vehículo
            'vehiculo_id': 'NO ASIGNADO',
            'vehiculo_nombre': 'NO ASIGNADO',
            'vehiculo_old_id': pedido_info.get('id_producto'),
            'vehiculo_matricula': 'NO ASIGNADO',
            
            # Datos de la delegación
            'delegacion_id': 'NO ASIGNADO',
            'delegacion_nombre': 'NO ASIGNADO',
            'delegacion_old_id': pedido_info.get('delegacion'),
            
            # Precios
            'precio_total': float(total_price),
            'precio_diario': float(total_price / (end_date - start_date).days) if start_date and end_date and (end_date - start_date).days > 0 else 0.0,
            'fianza': float(deposit_amount),
            'fianza_pagada': 'SÍ' if int(res_data.get('pagado', 0)) == 1 else 'NO',
            
            # Datos del conductor
            'conductor_nombre': f"{conductor_info.get('nombre', '')} {conductor_info.get('apellidos', '')}".strip(),
            'conductor_dni': conductor_info.get('nif', ''),
            'conductor_direccion': f"{conductor_info.get('direccion', '')}, {conductor_info.get('localidad', '')}".strip(', '),
            'conductor_original_nombre': conductor_info.get('nombre', ''),
            'conductor_original_apellidos': conductor_info.get('apellidos', ''),
            'conductor_original_nif': conductor_info.get('nif', ''),
            'conductor_original_direccion': conductor_info.get('direccion', ''),
            'conductor_original_localidad': conductor_info.get('localidad', ''),
            
            # Datos del pedido original
            'pedido_original_id': pedido_info.get('id_pedido', ''),
            'pedido_original_producto_id': pedido_info.get('id_producto', ''),
            'pedido_original_delegacion_id': pedido_info.get('delegacion', ''),
            'pedido_original_observaciones': pedido_info.get('observaciones', ''),
            
            # Pagos
            'total_pagado': 0.0,
            'numero_pagos': 0,
            'pagos_tpv': 0.0,
            'pagos_auto_migracion': 0.0,
            'pendiente_pago': float(total_price),
            
            # Datos adicionales
            'observaciones': res_data.get('observaciones', ''),
            'eliminado_original': 'SÍ' if res_data.get('eliminado') else 'NO',
            'pagado_original': 'SÍ' if int(res_data.get('pagado', 0)) == 1 else 'NO',
            'confirmado_original': 'SÍ' if int(res_data.get('confirmado', 0)) == 1 else 'NO',
            
            # Timestamps
            'fecha_creacion': '',
            'fecha_modificacion': '',
        }

    def _print_summary(self):
        self.stdout.write(self.style.SUCCESS("\n--- RESUMEN FINAL ---"))
        self.stdout.write(f"Creadas: {self.stats['created_count']}, Actualizadas: {self.stats['updated_count']}, Omitidas: {self.stats['skipped_count']}, Errores: {self.stats['error_count']}")
        self.stdout.write("Omisiones por razón: " + ", ".join([f"{k}: {v}" for k, v in self.stats['skip_stats'].items()]))
        self.stdout.write("Usuarios: " + ", ".join([f"{k}: {v}" for k, v in self.stats['user_stats'].items()]))

    def _generate_excel_report(self, filename):
        """Genera un reporte Excel completo con múltiples hojas y formato"""
        self.stdout.write("\nGenerando reporte Excel detallado...")
        
        wb = Workbook()
        # Remover la hoja activa por defecto si existe
        if wb.active:
            wb.remove(wb.active)
        
        # Hoja de reservas exitosas
        if self.stats['successful_report']:
            self._create_detailed_sheet(wb, "Reservas Exitosas", self.stats['successful_report'], "366092")
        
        # Hoja de reservas fallidas
        if self.stats['failed_report']:
            self._create_detailed_sheet(wb, "Reservas Fallidas", self.stats['failed_report'], "C5504B")
        
        # Hoja de resumen estadístico
        self._create_summary_sheet(wb)
        
        # Hoja de pagos
        self._create_payments_sheet(wb)
        
        # Intentar guardar con manejo mejorado de errores
        try:
            wb.save(filename)
            self.stdout.write(f"Reporte Excel detallado guardado en: {filename}", self.style.SUCCESS)
        except PermissionError:
            # Si hay error de permisos, crear nombre único
            timestamp = int(time.time())
            base_name, ext = os.path.splitext(filename)
            backup_filename = f"{base_name}_backup_{timestamp}{ext}"
            wb.save(backup_filename)
            self.stdout.write(f"Error de permisos. Reporte guardado como: {backup_filename}", self.style.WARNING)
        except Exception as e:
            # Para cualquier otro error, también crear backup
            timestamp = int(time.time())
            base_name, ext = os.path.splitext(filename)
            backup_filename = f"{base_name}_error_{timestamp}{ext}"
            wb.save(backup_filename)
            self.stdout.write(f"Error guardando Excel: {e}. Reporte guardado como: {backup_filename}", self.style.ERROR)

    def _create_detailed_sheet(self, wb, title, data, color):
        """Crea una hoja detallada con formato"""
        ws = wb.create_sheet(title=title)
        
        # Definir headers en español
        headers = [
            'ID Original', 'Django ID', 'Código Pedido', 'Estado', 'Acción',
            'Fecha Inicio', 'Fecha Fin', 'Días Totales',
            'Usuario ID', 'Usuario Email', 'Usuario Nombre', 'Usuario Old ID',
            'Vehículo ID', 'Vehículo Nombre', 'Vehículo Old ID', 'Vehículo Matrícula',
            'Delegación ID', 'Delegación Nombre', 'Delegación Old ID',
            'Precio Total', 'Precio Diario', 'Fianza', 'Fianza Pagada',
            'Conductor Nombre', 'Conductor DNI', 'Conductor Dirección',
            'Conductor Original Nombre', 'Conductor Original Apellidos', 'Conductor Original NIF',
            'Conductor Original Dirección', 'Conductor Original Localidad',
            'Pedido Original ID', 'Pedido Original Producto ID', 'Pedido Original Delegación ID',
            'Pedido Original Observaciones',
            'Total Pagado', 'Número Pagos', 'Pagos TPV', 'Pagos Auto Migración', 'Pendiente Pago',
            'Observaciones', 'Eliminado Original', 'Pagado Original', 'Confirmado Original',
            'Fecha Creación', 'Fecha Modificación'
        ]
        
        # Añadir headers
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color=color, end_color=color, fill_type="solid")
            ws.column_dimensions[get_column_letter(col)].width = 15
        
        # Añadir datos
        for row_idx, record in enumerate(data, 2):
            for col_idx, header in enumerate(headers, 1):
                # Mapear header a clave del diccionario
                key_map = {
                    'ID Original': 'id_original', 'Django ID': 'django_id', 'Código Pedido': 'codigo_pedido',
                    'Estado': 'estado', 'Acción': 'accion', 'Fecha Inicio': 'fecha_inicio', 'Fecha Fin': 'fecha_fin',
                    'Días Totales': 'dias_totales', 'Usuario ID': 'usuario_id', 'Usuario Email': 'usuario_email',
                    'Usuario Nombre': 'usuario_nombre', 'Usuario Old ID': 'usuario_old_id',
                    'Vehículo ID': 'vehiculo_id', 'Vehículo Nombre': 'vehiculo_nombre', 'Vehículo Old ID': 'vehiculo_old_id',
                    'Vehículo Matrícula': 'vehiculo_matricula', 'Delegación ID': 'delegacion_id',
                    'Delegación Nombre': 'delegacion_nombre', 'Delegación Old ID': 'delegacion_old_id',
                    'Precio Total': 'precio_total', 'Precio Diario': 'precio_diario', 'Fianza': 'fianza',
                    'Fianza Pagada': 'fianza_pagada', 'Conductor Nombre': 'conductor_nombre',
                    'Conductor DNI': 'conductor_dni', 'Conductor Dirección': 'conductor_direccion',
                    'Conductor Original Nombre': 'conductor_original_nombre',
                    'Conductor Original Apellidos': 'conductor_original_apellidos',
                    'Conductor Original NIF': 'conductor_original_nif',
                    'Conductor Original Dirección': 'conductor_original_direccion',
                    'Conductor Original Localidad': 'conductor_original_localidad',
                    'Pedido Original ID': 'pedido_original_id', 'Pedido Original Producto ID': 'pedido_original_producto_id',
                    'Pedido Original Delegación ID': 'pedido_original_delegacion_id',
                    'Pedido Original Observaciones': 'pedido_original_observaciones',
                    'Total Pagado': 'total_pagado', 'Número Pagos': 'numero_pagos', 'Pagos TPV': 'pagos_tpv', 
                    'Pagos Auto Migración': 'pagos_auto_migracion', 'Pendiente Pago': 'pendiente_pago',
                    'Observaciones': 'observaciones', 'Eliminado Original': 'eliminado_original',
                    'Pagado Original': 'pagado_original', 'Confirmado Original': 'confirmado_original',
                    'Fecha Creación': 'fecha_creacion', 'Fecha Modificación': 'fecha_modificacion'
                }
                
                key = key_map.get(header, header.lower().replace(' ', '_'))
                value = record.get(key, '')
                ws.cell(row=row_idx, column=col_idx, value=value)

    def _create_summary_sheet(self, wb):
        """Crea una hoja de resumen estadístico"""
        ws = wb.create_sheet("Resumen Estadístico")
        
        # Headers
        headers = ['Métrica', 'Valor']
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            ws.column_dimensions[get_column_letter(col)].width = 30
        
        # Datos del resumen
        summary_data = [
            ['Total Reservas Procesadas', self.stats['created_count'] + self.stats['updated_count']],
            ['Reservas Creadas', self.stats['created_count']],
            ['Reservas Actualizadas', self.stats['updated_count']],
            ['Reservas Omitidas', self.stats['skipped_count']],
            ['Errores', self.stats['error_count']],
            ['Usuarios Encontrados por Old ID', self.stats['user_stats']['found_by_old_id']],
            ['Usuarios con Usuario por Defecto', self.stats['user_stats']['used_default_user']],
            ['Reservas Eliminadas (Omitidas)', self.stats['skip_stats']['deleted']],
            ['Reservas con Fechas Inválidas', self.stats['skip_stats']['invalid_dates']],
            ['Reservas con Fechas Incorrectas', self.stats['skip_stats']['incorrect_dates']],
            ['Reservas Muy Antiguas', self.stats['skip_stats']['old_dates']],
            ['Reservas Sin Mapeo', self.stats['skip_stats']['no_mapping']],
            ['Reservas con Conflicto en BBDD', self.stats['skip_stats']['db_conflict']],
            ['Reservas Duplicadas en Lote', self.stats['skip_stats']['intra_batch_duplicate']],
            ['Reservas con Datos Insuficientes para Clave Única', self.stats['skip_stats']['invalid_data_for_key']],
        ]
        
        for row_idx, (metric, value) in enumerate(summary_data, 2):
            ws.cell(row=row_idx, column=1, value=metric)
            ws.cell(row=row_idx, column=2, value=value)

    def _create_payments_sheet(self, wb):
        """Crea una hoja con información de pagos"""
        ws = wb.create_sheet("Pagos")
        
        # Headers
        headers = ['Reservation ID', 'Old ID', 'Transaction ID', 'Amount', 'Payment Date', 'Status', 'Notes']
        for col, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="70AD47", end_color="70AD47", fill_type="solid")
            ws.column_dimensions[get_column_letter(col)].width = 20
        
        # Obtener todos los pagos
        payments = ReservationPayment.objects.all().select_related('reservation')
        
        for row_idx, payment in enumerate(payments, 2):
            ws.cell(row=row_idx, column=1, value=payment.reservation.id if payment.reservation else '')
            ws.cell(row=row_idx, column=2, value=payment.reservation.old_id if payment.reservation else '')
            ws.cell(row=row_idx, column=3, value=payment.transaction_id)
            ws.cell(row=row_idx, column=4, value=float(payment.amount))
            ws.cell(row=row_idx, column=5, value=payment.payment_date.strftime('%Y-%m-%d') if payment.payment_date else '')
            ws.cell(row=row_idx, column=6, value=payment.status)
            ws.cell(row=row_idx, column=7, value=payment.notes)

    # --- Utility functions to keep ---
    def _parse_date(self, date_str):
        if not date_str or date_str == '0000-00-00': return None
        try: return parse_date(str(date_str))
        except (ValueError, TypeError): return None
    def _parse_datetime_to_date(self, dt_str):
        if not dt_str: return None
        
        # Primero intentar con el formato específico del JSON de pagos
        try:
            # Formato: "2025-06-30 09:35:17"
            parsed_dt = datetime.strptime(str(dt_str), '%Y-%m-%d %H:%M:%S')
            return parsed_dt.date()
        except (ValueError, TypeError):
            pass
        
        # Si falla, intentar con parse_datetime de Django
        try: 
            parsed_dt = parse_datetime(str(dt_str))
            if parsed_dt:
                return parsed_dt.date()
        except (ValueError, TypeError): 
            pass
        
        # Como último recurso, intentar parsear solo como fecha
        try:
            return self._parse_date(dt_str)
        except (ValueError, TypeError):
            return None

    def _parse_datetime(self, dt_str):
        if not dt_str:
            return None
        try:
            naive_dt = parse_datetime(str(dt_str))
            if naive_dt:
                # Hacemos que el datetime sea "aware" para cumplir con la configuración de Django
                return timezone.make_aware(naive_dt)
            return None
        except (ValueError, TypeError):
            return None
    def _parse_decimal(self, val, default='0.0'):
        try: return Decimal(str(val).replace(',', '.'))
        except (InvalidOperation, ValueError, TypeError): return Decimal(default)
    def _calculate_daily_price(self, total, start, end):
        if not all([total, start, end]): return Decimal('0.00')
        days = (end - start).days
        return total / days if days > 0 else Decimal('0.00')
    def _determine_status(self, data):
        # Prioridad 1: Verificar si la reserva fue eliminada en el sistema original.
        if data.get('eliminado') and str(data.get('eliminado')).strip():
            return Reservation.ANULADA

        # Prioridad 2: Usar el campo `estadoPedido` que es más fiable.
        try:
            # Limpiamos el valor por si viene como string o con espacios
            estado_pedido = int(str(data.get('estadoPedido', '0')).strip())
        except (ValueError, TypeError):
            estado_pedido = 0

        # Mapeo de estados del sistema antiguo al nuevo
        status_map = {
            1: Reservation.PRERESERVA,
            2: Reservation.RESERVA,
            3: Reservation.ALQUILER,
            4: Reservation.DEVOLUCION_FIANZA,  # "Devuelta" se mapea a "Devolución fianza"
            5: Reservation.DEVOLUCION_FIANZA,
        }

        # Si el estado está en nuestro mapeo, lo devolvemos
        if estado_pedido in status_map:
            return status_map[estado_pedido]

        # Prioridad 3 (Fallback): Si no hay estadoPedido, usar la lógica original.
        if int(data.get('pagado', 0)) and int(data.get('confirmado', 0)): 
            return Reservation.RESERVA
        
        return Reservation.PRERESERVA

    # --- Signal and DB functions to keep ---
    def _clear_all_reservations(self):
        if self.dry_run:
            self.stdout.write(self.style.WARNING("[DRY RUN] Se borrarían TODAS las reservas, pagos y extras."))
            return
        
        self.stdout.write(self.style.ERROR("Borrando TODAS las reservas, pagos y extras existentes..."))
        
        # Usar transacción para operaciones de borrado más eficientes
        with transaction.atomic():
            # Contar registros antes del borrado para estadísticas
            payment_count = ReservationPayment.objects.count()
            reservation_count = Reservation.objects.count()
            extra_count = ReservationExtra.objects.count()
            
            # Importar los modelos de email para contar
            from apps.reservations.models import EmailDelegacion, EmailUser
            email_delegacion_count = EmailDelegacion.objects.count()
            email_user_count = EmailUser.objects.count()
            
            # Borrado optimizado usando raw SQL para mejor rendimiento
            # IMPORTANTE: Borrar en orden correcto para evitar violaciones de clave foránea
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM reservations_reservationpayment")
                cursor.execute("DELETE FROM reservations_reservationextra")  # Borrar extras antes que reservas
                cursor.execute("DELETE FROM reservations_emaildelegacion")  # Borrar emails de delegación
                cursor.execute("DELETE FROM reservations_emailuser")  # Borrar emails de usuario
                cursor.execute("DELETE FROM reservations_reservation")
                
            self.stdout.write(self.style.SUCCESS(
                f"Base de datos limpia: {payment_count} pagos, {extra_count} extras, {email_delegacion_count} emails delegación, {email_user_count} emails usuario y {reservation_count} reservas eliminadas."
            ))

    def _disconnect_email_signals(self):
        self.stdout.write(self.style.WARNING("Desconectando signals de correo..."))
        post_save.disconnect(reservation_signals.send_reservation_update_email, sender=Reservation)
        post_save.disconnect(reservation_signals.send_reservation_final_status_email, sender=Reservation)

    def _reconnect_email_signals(self):
        self.stdout.write(self.style.WARNING("Reconectando signals de correo..."))
        post_save.connect(reservation_signals.send_reservation_update_email, sender=Reservation)
        post_save.connect(reservation_signals.send_reservation_final_status_email, sender=Reservation)
