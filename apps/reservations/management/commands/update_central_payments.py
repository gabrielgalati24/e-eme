from django.core.management.base import BaseCommand
from django.db import transaction
from apps.reservations.models import ReservationPayment


class Command(BaseCommand):
    help = 'Actualiza todos los pagos con source="central" a source="transferencia" y source_display="Transferencia bancaria"'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Ejecuta el comando sin hacer cambios reales en la base de datos',
        )
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Muestra información detallada de cada pago actualizado',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        verbose = options['verbose']
        
        self.stdout.write(self.style.SUCCESS('=== ACTUALIZACIÓN DE PAGOS CON SOURCE="central" ==='))
        
        if dry_run:
            self.stdout.write(self.style.WARNING('MODO DRY-RUN: No se realizarán cambios reales'))
        
        # Buscar todos los pagos con source='central'
        central_payments = ReservationPayment.objects.filter(source='central')
        total_payments = central_payments.count()
        
        if total_payments == 0:
            self.stdout.write(self.style.SUCCESS('No se encontraron pagos con source="central"'))
            return
        
        self.stdout.write(f'Se encontraron {total_payments} pagos con source="central"')
        
        if verbose:
            self.stdout.write('\nDetalle de pagos a actualizar:')
            for payment in central_payments:
                self.stdout.write(
                    f'  - ID: {payment.id}, Reserva: {payment.reservation.code}, '
                    f'Monto: {payment.amount}€, Fecha: {payment.payment_date}, '
                    f'Source actual: {payment.source}'
                )
        
        if not dry_run:
            # Confirmar antes de proceder
            confirm = input(f'\n¿Desea actualizar {total_payments} pagos? (s/N): ')
            if confirm.lower() not in ['s', 'si', 'sí', 'y', 'yes']:
                self.stdout.write(self.style.WARNING('Operación cancelada por el usuario'))
                return
            
            # Realizar la actualización en una transacción
            try:
                with transaction.atomic():
                    updated_count = central_payments.update(
                        source='transferencia'
                    )
                    
                    # Actualizar las notas para indicar el cambio
                    for payment in ReservationPayment.objects.filter(
                        id__in=central_payments.values_list('id', flat=True)
                    ):
                        if payment.notes:
                            payment.notes += ' [ACTUALIZADO: source cambiado de "central" a "transferencia"]'
                        else:
                            payment.notes = '[ACTUALIZADO: source cambiado de "central" a "transferencia"]'
                        payment.save(update_fields=['notes'])
                    
                    self.stdout.write(
                        self.style.SUCCESS(
                            f'✓ Se actualizaron {updated_count} pagos exitosamente'
                        )
                    )
                    
                    # Mostrar resumen
                    self.stdout.write('\n=== RESUMEN DE CAMBIOS ===')
                    self.stdout.write(f'Pagos actualizados: {updated_count}')
                    self.stdout.write('Cambios realizados:')
                    self.stdout.write('  - source: "central" → "transferencia"')
                    self.stdout.write('  - source_display: "central" → "Transferencia bancaria" (automático por choices)')
                    self.stdout.write('  - Notas actualizadas para indicar el cambio')
                    
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f'Error al actualizar los pagos: {str(e)}')
                )
                raise
        else:
            self.stdout.write('\n=== SIMULACIÓN COMPLETADA ===')
            self.stdout.write(f'Se actualizarían {total_payments} pagos')
            self.stdout.write('Cambios que se realizarían:')
            self.stdout.write('  - source: "central" → "transferencia"')
            self.stdout.write('  - source_display: "central" → "Transferencia bancaria" (automático por choices)')
            self.stdout.write('  - Notas actualizadas para indicar el cambio')
            self.stdout.write('\nPara ejecutar los cambios reales, ejecute el comando sin --dry-run')
        
        self.stdout.write(self.style.SUCCESS('\n=== COMANDO COMPLETADO ==='))