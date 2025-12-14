import json
import os
from decimal import Decimal, InvalidOperation
from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_date, parse_datetime
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from apps.reservations.models import Reservation
from apps.users.models import CustomUser
from apps.products.models import Vehicle
from apps.reservations import signals as reservation_signals


class Command(BaseCommand):
    help = 'Importa reservas desde pedidos.json de forma segura usando old_id'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta una simulación sin guardar cambios',
        )
        parser.add_argument(
            '--file',
            type=str,
            default='apps/reservations/management/commands/pedidos.json',
            help='Ruta al archivo JSON con las reservas',
        )

    def handle(self, *args, **options):
        json_file = options['file']
        dry_run = options['dry_run']
        
        if not os.path.exists(json_file):
            raise CommandError(f'El archivo {json_file} no existe')

        self.stdout.write(f"{'[DRY RUN] ' if dry_run else ''}Iniciando importación de reservas...")
        
        # 🚨 DESCONECTAR SIGNALS PARA EVITAR CORREOS AUTOMÁTICOS
        self.stdout.write(self.style.WARNING("⚠️  Desconectando signals de correo automático..."))
        self._disconnect_email_signals()
        
        # Contadores
        created_count = 0
        updated_count = 0
        error_count = 0
        skipped_count = 0

        try:
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    reservations_data = json.load(f)
            except json.JSONDecodeError as e:
                # Intentar corregir JSON común
                self.stdout.write(self.style.WARNING(f"Error al parsear JSON: {e}"))
                self.stdout.write("Intentando corregir JSON...")
                
                with open(json_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                # Correcciones comunes
                corrected_content = self._fix_json_content(content)
                
                try:
                    reservations_data = json.loads(corrected_content)
                    self.stdout.write(self.style.SUCCESS("JSON corregido exitosamente"))
                except json.JSONDecodeError as e2:
                    raise CommandError(f'No se pudo parsear el JSON ni siquiera después de correcciones: {e2}')

            if not isinstance(reservations_data, list):
                raise CommandError('El JSON debe contener una lista de reservas')

            self.stdout.write(f"Encontradas {len(reservations_data)} reservas en el archivo")

            with transaction.atomic():
                for reservation_data in reservations_data:
                    try:
                        result = self._process_reservation(reservation_data, dry_run)
                        if result == 'created':
                            created_count += 1
                        elif result == 'updated':
                            updated_count += 1
                        elif result == 'skipped':
                            skipped_count += 1
                            
                    except Exception as e:
                        error_count += 1
                        reservation_id = reservation_data.get('id', 'Unknown')
                        self.stdout.write(
                            self.style.ERROR(
                                f"Error procesando reserva ID {reservation_id}: {str(e)}"
                            )
                        )
                        # Información adicional para debug
                        if hasattr(self, 'verbosity') and self.verbosity >= 2:
                            self.stdout.write(f"  Datos de la reserva: {reservation_data}")
                        continue

                if dry_run:
                    self.stdout.write(self.style.WARNING("DRY RUN - Los cambios NO se han guardado"))
                    # En dry run, hacemos rollback
                    transaction.set_rollback(True)

            # Resumen
            self.stdout.write(self.style.SUCCESS(f"\nResumen de la importación:"))
            self.stdout.write(f"- Reservas creadas: {created_count}")
            self.stdout.write(f"- Reservas actualizadas: {updated_count}")
            self.stdout.write(f"- Reservas omitidas: {skipped_count}")
            self.stdout.write(f"- Errores: {error_count}")
            
            if not dry_run:
                self.stdout.write(self.style.SUCCESS("✅ Importación completada exitosamente"))
            else:
                self.stdout.write(self.style.WARNING("ℹ️  Simulación completada. Ejecuta sin --dry-run para aplicar los cambios"))
        
        finally:
            # 🔄 RECONECTAR SIGNALS AL FINAL (SIEMPRE, INCLUSO SI HAY ERRORES)
            self.stdout.write(self.style.WARNING("🔄 Reconectando signals de correo automático..."))
            self._reconnect_email_signals()
            self.stdout.write(self.style.SUCCESS("✅ Signals reconectados correctamente"))
    
    def _fix_json_content(self, content):
        """Aplica correcciones comunes a contenido JSON malformado"""
        import re
        
        # Corregir comillas simples por dobles en valores de strings
        content = re.sub(r"'([^']*)':", r'"\1":', content)
        content = re.sub(r": '([^']*)'", r': "\1"', content)
        
        # Remover comas al final antes de }
        content = re.sub(r',(\s*})', r'\1', content)
        content = re.sub(r',(\s*])', r'\1', content)
        
        # Escapar comillas dentro de strings
        content = re.sub(r'": "([^"]*)"([^"]*)"([^"]*)"', r'": "\1\"\2\"\3"', content)
        
        return content

    def _process_reservation(self, reservation_data, dry_run=False):
        """Procesa una reserva individual"""
        
        reservation_id = reservation_data.get('id')
        if not reservation_id:
            raise ValueError("Reserva sin ID")

        # Verificar si la reserva está eliminada
        eliminado = reservation_data.get('eliminado')
        if eliminado and self._safe_string(eliminado).strip():
            self.stdout.write(f"  Omitiendo reserva ID {reservation_id} (eliminada)")
            return 'skipped'

        # Verificar fechas válidas
        fecha_inicio = self._parse_date(reservation_data.get('fechaInicioReserva'))
        fecha_fin = self._parse_date(reservation_data.get('fechaFinReserva'))
        
        if not fecha_inicio or not fecha_fin:
            self.stdout.write(f"  Omitiendo reserva ID {reservation_id} (fechas inválidas)")
            return 'skipped'
        
        if fecha_inicio == fecha_fin or fecha_inicio > fecha_fin:
            self.stdout.write(f"  Omitiendo reserva ID {reservation_id} (fechas incorrectas)")
            return 'skipped'

        # Obtener usuario (puede ser None si id_cliente es "0" o vacío)
        user = self._get_user(reservation_data.get('id_cliente'))
        
        # Obtener vehículo (necesitaremos implementar la lógica de mapeo)
        vehicle = self._get_vehicle_for_reservation(reservation_data)
        if not vehicle:
            raise ValueError(f"No se pudo determinar el vehículo para la reserva ID {reservation_id}")

        # Mapear datos de la reserva
        reservation_defaults = self._map_reservation_data(reservation_data, user, vehicle)
        
        if dry_run:
            # En dry run, solo verificamos si existiría
            existing = Reservation.objects.filter(old_id=reservation_id).first()
            if existing:
                self.stdout.write(f"  [DRY RUN] Actualizaría reserva: {reservation_data.get('pedido', 'Sin código')} (ID: {reservation_id})")
                return 'updated'
            else:
                self.stdout.write(f"  [DRY RUN] Crearía reserva: {reservation_data.get('pedido', 'Sin código')} (ID: {reservation_id})")
                return 'created'
        
        # Crear o actualizar reserva
        reservation, created = Reservation.objects.update_or_create(
            old_id=reservation_id,
            defaults=reservation_defaults
        )
        
        action = "Creada" if created else "Actualizada"
        self.stdout.write(f"  {action} reserva: {reservation.code} (ID: {reservation_id})")
        
        return 'created' if created else 'updated'

    def _map_reservation_data(self, data, user, vehicle):
        """Mapea los datos del JSON al modelo Reservation"""
        
        # Fechas
        start_date = self._parse_date(data.get('fechaInicioReserva'))
        end_date = self._parse_date(data.get('fechaFinReserva'))
        
        # Estado de la reserva
        status = self._determine_status(data)
        
        # Precios y fianza
        total_price = self._parse_decimal(data.get('total_alquiler', '0'))
        deposit_amount = self._parse_decimal(data.get('total_fianza', '0'))
        
        # Información de pago
        deposit_paid = self._parse_int(data.get('pagado', 0)) == 1
        confirmado = self._parse_int(data.get('confirmado', 0)) == 1
        
        # Comentarios
        comments = self._safe_string(data.get('observaciones')).strip() or None
        
        # Código de pedido
        pedido_code = self._safe_string(data.get('pedido')).strip()
        
        return {
            'user': user,
            'vehicle': vehicle,
            'start_date': start_date,
            'end_date': end_date,
            'status': status,
            'code': pedido_code if pedido_code and pedido_code != '000000' else None,
            
            # Comentarios
            'comments': comments,
            
            # Fianza
            'deposit_amount': deposit_amount,
            'deposit_paid': deposit_paid,
            'deposit_paid_date': start_date if deposit_paid else None,
            'deposit_returned': False,  # Por defecto no devuelta
            'deposit_retained_amount': Decimal('0.00'),
            
            # Precios
            'total_price': total_price,
            'daily_price': self._calculate_daily_price(total_price, start_date, end_date),
            
            # 🚨 TODOS LOS FLAGS DE CORREO EN FALSE DURANTE MIGRACIÓN
            'send_update_email': False,
            'send_cancel_email': False, 
            'send_finish_email': False,
            'send_payment_reminder': False,  # También False durante migración
            
            # Otros flags - también False para evitar correos
            'correo_enviado': False,  # No marcar como enviado durante migración
            'datos_cliente_enviados': False,
            'comentarios_enviados': False,  # No marcar como enviado durante migración
        }

    def _determine_status(self, data):
        """Determina el estado de la reserva basado en los datos del JSON"""
        eliminado = data.get('eliminado')
        if eliminado and self._safe_string(eliminado).strip():
            return Reservation.ANULADA
        
        confirmado = self._parse_int(data.get('confirmado', 0))
        pagado = self._parse_int(data.get('pagado', 0))
        pendiente = self._parse_int(data.get('pendiente', 0))
        
        # Lógica de estado basada en los flags
        if pagado and confirmado:
            return Reservation.RESERVA
        elif confirmado:
            return Reservation.PRERESERVA
        elif pendiente:
            return Reservation.PRERESERVA
        else:
            return Reservation.PRERESERVA

    def _get_user(self, id_cliente):
        """Obtiene el usuario basado en el id_cliente del JSON"""
        # Por ahora, asignamos todas las reservas al usuario específico
        # zgabrielgalati@gmail.com
        try:
            user = CustomUser.objects.get(email='zgabrielgalati@gmail.com')
            return user
        except CustomUser.DoesNotExist:
            self.stdout.write(
                self.style.WARNING(
                    f"Usuario 'zgabrielgalati@gmail.com' no encontrado. "
                    f"Creando reserva sin usuario (id_cliente: {id_cliente})"
                )
            )
            return None

    def _get_vehicle_for_reservation(self, reservation_data):
        """
        Obtiene el vehículo para la reserva.
        
        Estrategia: 
        1. Buscar por old_id si existe en el JSON
        2. Buscar por otros campos identificadores
        3. Asignar el primer vehículo disponible como fallback
        """
        # Estrategia 1: Si hay algún campo que identifique el vehículo
        # (Necesitarías verificar qué campos tiene tu JSON para esto)
        
        # Por ahora, usamos el primer vehículo disponible
        # En un futuro, podrías mapear según el tipo de reserva, delegación, etc.
        
        try:
            # Obtener el primer vehículo disponible
            vehicle = Vehicle.objects.filter(is_available=True).first()
            
            if not vehicle:
                # Si no hay vehículos disponibles, usar cualquier vehículo
                vehicle = Vehicle.objects.first()
            
            if not vehicle:
                raise ValueError("No hay vehículos en el sistema")
            
            # Mostrar información del vehículo asignado
            delegation_name = vehicle.delegation.name if vehicle.delegation else "Sin delegación"
            self.stdout.write(
                f"    Vehículo asignado: {vehicle.vehicle_model} - {vehicle.license_plate} "
                f"(Delegación: {delegation_name})"
            )
            
            return vehicle
            
        except Exception as e:
            raise ValueError(f"Error al obtener vehículo: {str(e)}")

    def _calculate_daily_price(self, total_price, start_date, end_date):
        """Calcula el precio diario promedio"""
        if not total_price or not start_date or not end_date:
            return Decimal('0.00')
        
        days = (end_date - start_date).days
        if days <= 0:
            return Decimal('0.00')
        
        return total_price / days

    def _parse_int(self, value, default=0):
        """Convierte un valor a entero de forma segura"""
        if value is None or value == '':
            return default
        try:
            return int(value)
        except (ValueError, TypeError):
            return default

    def _parse_decimal(self, value, default='0.00'):
        """Convierte un valor a Decimal de forma segura"""
        if value is None or value == '' or value == '0000-00-00':
            return Decimal(str(default))
        try:
            # Limpiar el valor
            clean_value = str(value).replace(',', '.')
            return Decimal(clean_value)
        except (ValueError, TypeError, InvalidOperation):
            return Decimal(str(default))

    def _parse_date(self, date_str):
        """Convierte una fecha string a objeto date de forma segura"""
        if not date_str or date_str == '0000-00-00' or date_str == '':
            return None
        
        try:
            # Intentar formato YYYY-MM-DD
            parsed_date = parse_date(date_str)
            if parsed_date:
                return parsed_date
            
            # Si no funciona, intentar parsear como datetime y extraer la fecha
            parsed_datetime = parse_datetime(date_str)
            if parsed_datetime:
                return parsed_datetime.date()
            
            return None
        except (ValueError, TypeError):
            return None

    def _safe_string(self, value, default=''):
        """Convierte un valor a string de forma segura, manejando None"""
        if value is None:
            return default
        return str(value)

    def _disconnect_email_signals(self):
        """
        Desconecta temporalmente todos los signals que envían correos automáticos
        """
        try:
            # Desconectar signal de actualización de estado por pago
            post_save.disconnect(
                reservation_signals.update_reservation_status_on_payment, 
                sender=self._get_payment_model()
            )
            self.stdout.write("  ✓ Signal de pagos desconectado")
        except:
            pass
        
        try:
            # Desconectar signal de email de actualización
            post_save.disconnect(
                reservation_signals.send_reservation_update_email, 
                sender=Reservation
            )
            self.stdout.write("  ✓ Signal de email de actualización desconectado")
        except:
            pass
        
        try:
            # Desconectar signal de email de estado final
            post_save.disconnect(
                reservation_signals.send_reservation_final_status_email, 
                sender=Reservation
            )
            self.stdout.write("  ✓ Signal de email de estado final desconectado")
        except:
            pass
        
        try:
            # Desconectar signal de pre_save
            pre_save.disconnect(
                reservation_signals.cache_previous_status_on_pre_save, 
                sender=Reservation
            )
            self.stdout.write("  ✓ Signal de pre_save desconectado")
        except:
            pass

    def _reconnect_email_signals(self):
        """
        Reconecta todos los signals que envían correos automáticos
        """
        try:
            # Reconectar signal de actualización de estado por pago
            post_save.connect(
                reservation_signals.update_reservation_status_on_payment, 
                sender=self._get_payment_model()
            )
            self.stdout.write("  ✓ Signal de pagos reconectado")
        except:
            pass
        
        try:
            # Reconectar signal de email de actualización
            post_save.connect(
                reservation_signals.send_reservation_update_email, 
                sender=Reservation
            )
            self.stdout.write("  ✓ Signal de email de actualización reconectado")
        except:
            pass
        
        try:
            # Reconectar signal de email de estado final
            post_save.connect(
                reservation_signals.send_reservation_final_status_email, 
                sender=Reservation
            )
            self.stdout.write("  ✓ Signal de email de estado final reconectado")
        except:
            pass
        
        try:
            # Reconectar signal de pre_save
            pre_save.connect(
                reservation_signals.cache_previous_status_on_pre_save, 
                sender=Reservation
            )
            self.stdout.write("  ✓ Signal de pre_save reconectado")
        except:
            pass

    def _get_payment_model(self):
        """
        Obtiene el modelo ReservationPayment de forma segura
        """
        try:
            from apps.reservations.models import ReservationPayment
            return ReservationPayment
        except ImportError:
            return None 