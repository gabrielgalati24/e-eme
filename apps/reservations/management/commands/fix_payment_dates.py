from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from apps.reservations.models import Reservation, ReservationPayment
from decimal import Decimal
from datetime import datetime, date

class Command(BaseCommand):
    help = 'Corrige las fechas de los pagos automáticos que fueron creados con end_date en lugar de start_date'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta una simulación sin guardar cambios'
        )
        parser.add_argument(
            '--verify-only',
            action='store_true',
            help='Solo verifica si hay pagos con fechas incorrectas, sin corregir'
        )

    def handle(self, *args, **options):
        self.dry_run = options['dry_run']
        self.verify_only = options['verify_only']
        
        if self.dry_run:
            self.stdout.write(self.style.WARNING('[DRY RUN] Simulación - no se guardarán cambios'))
        
        self.stdout.write("🔧 Iniciando corrección de fechas de pagos automáticos...")
        
        if self.verify_only:
            self._verify_corrections()
            return
        
        # Ejecutar corrección
        stats = self._fix_payment_dates()
        
        # Verificar resultados si se hicieron correcciones
        if stats['corrected'] > 0 and not self.dry_run:
            self.stdout.write("\n🔍 Verificando correcciones aplicadas...")
            self._verify_corrections()
        
        self.stdout.write("\n🏁 Proceso completado.")

    def _fix_payment_dates(self):
        """
        Corrige las fechas de los pagos automáticos que fueron creados con end_date
        en lugar de start_date durante la migración.
        """
        # Buscar pagos automáticos que necesitan corrección
        # Estos son pagos con payment_method 'transferencia_migration' o que contienen 'auto_' en transaction_id
        problematic_payments = ReservationPayment.objects.filter(
            payment_method='transferencia_migration'
        ).select_related('reservation')
        
        # También buscar pagos automáticos por delegación y central que puedan tener el problema
        auto_payments_by_transaction = ReservationPayment.objects.filter(
            transaction_id__startswith='auto_'
        ).select_related('reservation')
        
        # Combinar ambas consultas
        all_problematic_payments = (problematic_payments | auto_payments_by_transaction).distinct()
        
        self.stdout.write(f"📊 Encontrados {all_problematic_payments.count()} pagos automáticos para revisar...")
        
        payments_to_update = []
        stats = {
            'reviewed': 0,
            'corrected': 0,
            'already_correct': 0,
            'no_reservation': 0,
            'different_date': 0,
            'errors': 0
        }
        
        for payment in all_problematic_payments:
            stats['reviewed'] += 1
            
            try:
                if not payment.reservation:
                    self.stdout.write(
                        self.style.WARNING(f"⚠️  Pago {payment.transaction_id} sin reserva asociada")
                    )
                    stats['no_reservation'] += 1
                    continue
                
                reservation = payment.reservation
                
                # Verificar si la fecha del pago coincide con end_date (problema)
                if payment.payment_date == reservation.end_date:
                    # Corregir la fecha al start_date
                    payment.payment_date = reservation.start_date
                    payments_to_update.append(payment)
                    stats['corrected'] += 1
                    
                    self.stdout.write(
                        f"✅ Pago {payment.transaction_id} (Reserva {reservation.old_id or reservation.id}): "
                        f"Fecha corregida de {reservation.end_date} a {reservation.start_date}"
                    )
                          
                elif payment.payment_date == reservation.start_date:
                    # Ya está correcto
                    stats['already_correct'] += 1
                    
                else:
                    # Fecha diferente, informar pero no cambiar
                    stats['different_date'] += 1
                    self.stdout.write(
                        f"🔍 Pago {payment.transaction_id} (Reserva {reservation.old_id or reservation.id}): "
                        f"Fecha actual: {payment.payment_date}, Inicio: {reservation.start_date}, Fin: {reservation.end_date}"
                    )
            
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"❌ Error procesando pago {payment.transaction_id}: {e}")
                )
                stats['errors'] += 1
        
        # Aplicar las correcciones
        if payments_to_update and not self.dry_run:
            self.stdout.write(f"\n💾 Aplicando correcciones a {len(payments_to_update)} pagos...")
            
            try:
                with transaction.atomic():
                    # Actualizar en lotes para mejor rendimiento
                    ReservationPayment.objects.bulk_update(
                        payments_to_update, 
                        ['payment_date'], 
                        batch_size=100
                    )
                    
                    self.stdout.write(
                        self.style.SUCCESS(f"✅ {len(payments_to_update)} pagos actualizados exitosamente")
                    )
                    
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f"❌ Error al actualizar pagos: {e}")
                )
                stats['errors'] += len(payments_to_update)
                stats['corrected'] -= len(payments_to_update)
        
        elif payments_to_update and self.dry_run:
            self.stdout.write(
                self.style.WARNING(f"[DRY RUN] Se habrían actualizado {len(payments_to_update)} pagos")
            )
        
        # Mostrar estadísticas finales
        self.stdout.write("\n📈 RESUMEN DE CORRECCIONES:")
        self.stdout.write(f"   📋 Pagos revisados: {stats['reviewed']}")
        self.stdout.write(f"   ✅ Pagos corregidos: {stats['corrected']}")
        self.stdout.write(f"   ✔️  Pagos ya correctos: {stats['already_correct']}")
        self.stdout.write(f"   📅 Pagos con fecha diferente: {stats['different_date']}")
        self.stdout.write(f"   ⚠️  Pagos sin reserva: {stats['no_reservation']}")
        self.stdout.write(f"   ❌ Errores: {stats['errors']}")
        
        if stats['corrected'] > 0:
            if not self.dry_run:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"\n🎉 Corrección completada. {stats['corrected']} fechas de pago han sido ajustadas."
                    )
                )
                self.stdout.write("   Los pagos automáticos ahora usan la fecha de inicio de la reserva.")
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f"\n[DRY RUN] Se habrían corregido {stats['corrected']} fechas de pago."
                    )
                )
        else:
            self.stdout.write(
                self.style.SUCCESS("\n✨ No se encontraron fechas que necesiten corrección.")
            )
        
        return stats

    def _verify_corrections(self):
        """
        Verifica que las correcciones se aplicaron correctamente.
        """
        self.stdout.write("\n🔍 Verificando estado de las fechas de pagos...")
        
        # Buscar pagos que aún tengan fecha de fin como fecha de pago
        still_problematic = ReservationPayment.objects.filter(
            payment_method='transferencia_migration',
            payment_date=F('reservation__end_date')
        ).select_related('reservation')
        
        auto_still_problematic = ReservationPayment.objects.filter(
            transaction_id__startswith='auto_',
            payment_date=F('reservation__end_date')
        ).select_related('reservation')
        
        total_still_problematic = (still_problematic | auto_still_problematic).distinct().count()
        
        # Contar pagos correctos
        correct_payments = ReservationPayment.objects.filter(
            payment_method='transferencia_migration',
            payment_date=F('reservation__start_date')
        ).count()
        
        auto_correct_payments = ReservationPayment.objects.filter(
            transaction_id__startswith='auto_',
            payment_date=F('reservation__start_date')
        ).count()
        
        total_correct = correct_payments + auto_correct_payments
        
        self.stdout.write(f"📊 Estado actual:")
        self.stdout.write(f"   ✅ Pagos con fecha correcta (inicio de reserva): {total_correct}")
        self.stdout.write(f"   ❌ Pagos con fecha incorrecta (fin de reserva): {total_still_problematic}")
        
        if total_still_problematic == 0:
            self.stdout.write(
                self.style.SUCCESS("✅ Verificación exitosa: No se encontraron pagos con fechas incorrectas.")
            )
        else:
            self.stdout.write(
                self.style.WARNING(
                    f"⚠️  Aún hay {total_still_problematic} pagos con fechas potencialmente incorrectas."
                )
            )
            
            # Mostrar algunos ejemplos
            examples = (still_problematic | auto_still_problematic).distinct()[:5]
            self.stdout.write("   Ejemplos:")
            for payment in examples:
                self.stdout.write(
                    f"   - Pago {payment.transaction_id}: fecha {payment.payment_date} "
                    f"(reserva del {payment.reservation.start_date} al {payment.reservation.end_date})"
                )
        
        return total_still_problematic == 0