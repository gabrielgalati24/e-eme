from django.db import transaction
from rest_framework import viewsets, permissions, status, serializers
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from .models import Invoice, InvoiceItem, DelegationInvoice, DelegationInvoiceItem, DepositInvoice, DelegationInvoiceControl
from django.db import models
from .serializers import (
    InvoiceSerializer, 
    ReservationPreviewSerializer, 
    CustomerInvoiceSerializer,
    DelegationInvoiceSerializer,
    CreateDelegationInvoiceSerializer,
    UpdateDelegationInvoiceSerializer,
    DelegationInvoiceItemSerializer,
    DepositInvoiceSerializer,
    CreateDepositInvoiceSerializer,
    UpdateDepositInvoiceSerializer
)
from .utils import render_to_pdf, export_invoices_to_excel
from apps.reservations.utils import export_reservations_to_excel
from .filters import InvoiceFilter
from apps.delegation.models import Delegation
from apps.reservations.models import Reservation
from decimal import Decimal
from django.utils import timezone

class InvoiceViewSet(viewsets.ModelViewSet):
    """
    API endpoint that allows invoices to be viewed or created.
    - POST to `/api/billing/invoices/` with a `reservation_id` to create a single invoice.
    - POST to `/api/billing/invoices/bulk-create/` with `reservation_ids` to create multiple invoices.
    """
    queryset = Invoice.objects.all().order_by('-created_at')
    permission_classes = [permissions.IsAuthenticated]
    filterset_class = InvoiceFilter

    serializer_class = InvoiceSerializer

    def get_queryset(self):
        # ADVERTENCIA: Permisos desactivados temporalmente para depuración.
        # Esto devuelve todas las facturas a cualquier usuario autenticado.
        return Invoice.objects.all().order_by('-created_at')


    @action(detail=True, methods=['get'], url_path='download-pdf')
    def download_pdf(self, request, *args, **kwargs):
        """
        Generates and returns a PDF version of the invoice.
        """
        from apps.settings.models import CompanySetting
        
        invoice = self.get_object()
        company_setting = CompanySetting.get_solo()
        
        pdf = render_to_pdf(
            'billing/invoice_pdf.html',
            {
                'invoice': invoice,
                'company': company_setting
            }
        )
        if pdf:
            response = pdf
            filename = f"invoice_{invoice.id}.pdf"
            content = f"attachment; filename='{filename}'"
            response['Content-Disposition'] = content
            return response
        return Response("Error generating PDF", status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    @action(detail=False, methods=['get'], url_path='export-excel')
    def export_excel(self, request, *args, **kwargs):
        """
        Exports a list of invoices to an Excel file, with optional filtering.
        """
        queryset = self.filter_queryset(self.get_queryset())
        return export_invoices_to_excel(queryset)

    @action(detail=True, methods=['get'], url_path='download-excel')
    def download_reservations_excel(self, request, *args, **kwargs):
        """
        Exports all reservations associated with a specific invoice to an Excel file.
        """
        invoice = self.get_object()
        reservations = invoice.reservations.all()
        
        if not reservations.exists():
            return Response({'detail': 'No reservations found for this invoice.'}, status=status.HTTP_404_NOT_FOUND)

        return export_reservations_to_excel(reservations)

    @action(detail=True, methods=['post'], url_path='mark-as-paid')
    def mark_as_paid(self, request, *args, **kwargs):
        """
        Marks an invoice as paid.
        """
        invoice = self.get_object()
        if invoice.status == Invoice.STATUS_PAID:
            return Response({'detail': 'Invoice is already marked as paid.'}, status=status.HTTP_400_BAD_REQUEST)

        invoice.status = Invoice.STATUS_PAID
        invoice.save()
        serializer = self.get_serializer(invoice)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='unmark-as-paid')
    def unmark_as_paid(self, request, *args, **kwargs):
        """Reverts an invoice back to unpaid status."""
        invoice = self.get_object()

        if invoice.status != Invoice.STATUS_PAID:
            return Response(
                {'detail': 'Invoice is not currently marked as paid.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        invoice.status = Invoice.STATUS_UNPAID
        invoice.save(update_fields=['status'])
        serializer = self.get_serializer(invoice)
        return Response(serializer.data)

    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel_invoice(self, request, *args, **kwargs):
        """
        Cancels an invoice and creates a corresponding credit note.

        When an invoice is canceled:
        1. Its status is set to 'cancelled'.
        2. The associated reservations are released and can be invoiced again.
        3. A new invoice (credit note) is created with a 'credit_note' status.
        4. The credit note has the same details as the original but with all financial values negated.
        5. The credit note is linked to the original invoice for tracking.
        """
        original_invoice = self.get_object()

        # Prevent cancelling already cancelled invoices or credit notes themselves
        if original_invoice.status in [Invoice.STATUS_CANCELLED, Invoice.STATUS_CREDIT_NOTE]:
            return Response(
                {'detail': f'Invoice is already {original_invoice.status} and cannot be cancelled again.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            # Obtener la fecha de emisión del request o usar la fecha de la factura original
            issue_date_str = request.data.get('issue_date')
            if issue_date_str:
                from datetime import datetime
                try:
                    issue_date = datetime.strptime(issue_date_str, '%Y-%m-%d').date()
                except ValueError:
                    issue_date = original_invoice.issue_date or timezone.now().date()
            else:
                issue_date = original_invoice.issue_date or timezone.now().date()
            
            # Generar número de factura para el abono
            # Formato similar: año-COM-número secuencial
            current_year = issue_date.year
            last_invoice = Invoice.objects.filter(
                invoice_number__contains=f'-{current_year}-COM-'
            ).exclude(
                status=Invoice.STATUS_CREDIT_NOTE
            ).order_by('-invoice_number').first()
            
            if last_invoice and last_invoice.invoice_number:
                try:
                    # Extraer el número secuencial del último invoice
                    parts = last_invoice.invoice_number.split('-')
                    if len(parts) >= 3:
                        last_number = int(parts[-1])
                        next_number = last_number + 1
                    else:
                        next_number = 1
                except (ValueError, IndexError):
                    next_number = 1
            else:
                next_number = 1
            
            invoice_number = f"{current_year}-COM-{next_number:04d}"
            
            # Step 1: Create the credit note (rectification invoice)
            credit_note = Invoice.objects.create(
                original_invoice=original_invoice,
                status=Invoice.STATUS_CREDIT_NOTE,
                customer_name=original_invoice.customer_name,
                customer_email=original_invoice.customer_email,
                delegation=original_invoice.delegation,
                invoice_number=invoice_number,
                issue_date=issue_date,
                # Invert all financial values
                total_price=-original_invoice.total_price,
                commission_rate=original_invoice.commission_rate,
                commission_amount=-original_invoice.commission_amount,
                final_price=-original_invoice.final_price,
                vat_rate=original_invoice.vat_rate,
                vat_amount=-original_invoice.vat_amount if original_invoice.vat_amount else 0
            )

            # Step 2: Copy items from the original invoice to the credit note with negative prices
            items_to_create = []
            for item in original_invoice.items.all():
                items_to_create.append(
                    InvoiceItem(
                        invoice=credit_note,
                        description=item.description,
                        quantity=item.quantity,
                        unit_price=-item.unit_price
                    )
                )
            InvoiceItem.objects.bulk_create(items_to_create)

            # Step 3: Update the original invoice's status to 'cancelled'
            # The reservations are now implicitly released as they are no longer tied to an 'unpaid' or 'paid' invoice.
            original_invoice.status = Invoice.STATUS_CANCELLED
            original_invoice.save()

        # Return both the cancelled invoice and the credit note
        return Response({
            'cancelled_invoice': self.get_serializer(original_invoice).data,
            'credit_note': self.get_serializer(credit_note).data
        })

    @action(detail=False, methods=['post'], url_path='preview-invoice')
    def preview_invoice(self, request, *args, **kwargs):
        """
        Previews the total price for a list of reservations, including commission and VAT.
        Accepts a POST request with a list of `reservation_ids`.
        """
        serializer = ReservationPreviewSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        reservation_ids = serializer.validated_data['reservation_ids']
        
        reservations = Reservation.objects.filter(id__in=reservation_ids).select_related('vehicle__delegation')

        if not reservations.exists():
            return Response({'detail': 'No reservations found for the given IDs.'}, status=status.HTTP_404_NOT_FOUND)
        
        if len(reservation_ids) != reservations.count():
            found_ids = list(reservations.values_list('id', flat=True))
            missing_ids = list(set(reservation_ids) - set(found_ids))
            return Response({'detail': f'Some reservations were not found: {missing_ids}'}, status=status.HTTP_404_NOT_FOUND)

        first_delegation = reservations.first().vehicle.delegation
        if not all(r.vehicle.delegation == first_delegation for r in reservations):
            return Response({'detail': 'All reservations must belong to the same delegation.'}, status=status.HTTP_400_BAD_REQUEST)

        delegation = first_delegation
        if not delegation:
             return Response({'detail': 'Could not determine the delegation for the given reservations.'}, status=status.HTTP_400_BAD_REQUEST)

        subtotal = reservations.aggregate(total=models.Sum('total_price'))['total'] or Decimal('0.00')

        commission_rate = delegation.comision or Decimal('0.00')
        commission_decimal = commission_rate / Decimal('100') if commission_rate else Decimal('0.00')
        total_commission = subtotal * commission_decimal

        vat_percentage = delegation.client_vat_percentage or Decimal('21.00')
        vat_decimal = vat_percentage / Decimal('100')
        vat_amount = total_commission * vat_decimal

        final_price = subtotal + total_commission + vat_amount

        return Response({
            'subtotal': f"{subtotal:.2f}",
            'commission_rate': f"{commission_rate:.2f}",
            'total_commission': f"{total_commission:.2f}",
            'vat_amount': f"{vat_amount:.2f}",
            'final_price': f"{final_price:.2f}"
        })

    @action(
        detail=False, 
        methods=['post'], 
        url_path='create-customer-invoice', 
        permission_classes=[IsAdminUser]  # Only admins can use this endpoint
    )
    def create_customer_invoice(self, request, *args, **kwargs):
        """
        Creates a direct-to-customer invoice from a single reservation.
        This endpoint is for admin use only and does not calculate any commissions.
        The final price is the total price of the reservation.
        """
        serializer = CustomerInvoiceSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        reservation_id = serializer.validated_data['reservation_id']

        try:
            reservation = Reservation.objects.select_related('user', 'vehicle__delegation').get(id=reservation_id)
        except Reservation.DoesNotExist:
            raise serializers.ValidationError(f"Reservation with ID {reservation_id} not found.")


        # Validate that the reservation is not already part of an active invoice
        if reservation.invoices.filter(status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PAID]).exists():
            raise serializers.ValidationError(f"Reservation {reservation.id} is already part of an active invoice.")

        customer_user = reservation.user
        # IMPORTANTE: Usar get_final_total_with_extras en lugar de get_total_with_extras
        # para que incluya los descuentos (cupones y manuales) además de los extras
        total_price = reservation.get_final_total_with_extras()

        with transaction.atomic():
            # Create the invoice without commission
            invoice = Invoice.objects.create(
                status=Invoice.STATUS_UNPAID,
                customer_name=f"{customer_user.first_name} {customer_user.last_name}",
                customer_email=customer_user.email,
                delegation=reservation.vehicle.delegation,  # For record-keeping
                total_price=total_price,
                commission_rate=0,  # No commission
                commission_amount=0,  # No commission
                final_price=total_price # Final price is the total price
            )
            invoice.reservations.set([reservation])

            # Create a single invoice item for the total amount
            InvoiceItem.objects.create(
                invoice=invoice,
                description=f"Alquiler de {reservation.vehicle.vehicle_model} (Reserva #{reservation.id})",
                quantity=1,
                unit_price=total_price
            )

        # Return the data of the newly created invoice
        response_serializer = InvoiceSerializer(invoice)
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class DelegationInvoiceViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gestionar facturas de delegaciones a clientes.
    
    Endpoints disponibles:
    - GET /api/billing/delegation-invoices/ - Listar facturas
    - POST /api/billing/delegation-invoices/ - Crear factura desde reserva
    - GET /api/billing/delegation-invoices/{id}/ - Ver detalle de factura
    - PUT/PATCH /api/billing/delegation-invoices/{id}/ - Actualizar factura
    - DELETE /api/billing/delegation-invoices/{id}/ - Eliminar factura
    - POST /api/billing/delegation-invoices/{id}/mark-as-issued/ - Marcar como emitida
    - POST /api/billing/delegation-invoices/{id}/mark-as-paid/ - Marcar como pagada
    - POST /api/billing/delegation-invoices/{id}/cancel/ - Cancelar factura
    - GET /api/billing/delegation-invoices/{id}/download-pdf/ - Descargar PDF
    """
    permission_classes = [IsAuthenticated]
    
    def get_serializer_class(self):
        """Devuelve el serializer apropiado según la acción."""
        if self.action == 'create':
            return CreateDelegationInvoiceSerializer
        elif self.action in ['update', 'partial_update']:
            return UpdateDelegationInvoiceSerializer
        return DelegationInvoiceSerializer
    
    def get_queryset(self):
        """
        Filtra las facturas según el rol del usuario.
        - Admin/superuser: ve todas las facturas
        - Delegation: solo ve facturas de su delegación
        """
        user = self.request.user
        queryset = DelegationInvoice.objects.select_related(
            'delegation', 'reservation', 'reservation__vehicle', 'created_by'
        ).prefetch_related('items').order_by('-created_at')
        
        # Filtrar por delegación si el usuario es de tipo delegation
        if user.role == 'delegation' and user.delegation:
            queryset = queryset.filter(delegation=user.delegation)
        
        # Filtros por query params
        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        delegation_id = self.request.query_params.get('delegation_id')
        if delegation_id:
            queryset = queryset.filter(delegation_id=delegation_id)
        
        reservation_id = self.request.query_params.get('reservation_id')
        if reservation_id:
            queryset = queryset.filter(reservation_id=reservation_id)
        
        return queryset
    
    def create(self, request, *args, **kwargs):
        """Crea una nueva factura de delegación desde una reserva."""
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        invoice = serializer.save()
        
        # Devolver la factura completa con el serializer de lectura
        output_serializer = DelegationInvoiceSerializer(invoice)
        return Response(output_serializer.data, status=status.HTTP_201_CREATED)
    
    def update(self, request, *args, **kwargs):
        """Actualiza una factura existente."""
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        
        # No permitir actualizar facturas canceladas o pagadas
        if instance.status in [DelegationInvoice.STATUS_CANCELLED, DelegationInvoice.STATUS_PAID]:
            return Response(
                {'detail': f'No se puede actualizar una factura {instance.get_status_display()}.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        invoice = serializer.save()
        
        output_serializer = DelegationInvoiceSerializer(invoice)
        return Response(output_serializer.data)
    
    def destroy(self, request, *args, **kwargs):
        """Elimina una factura (solo si está en borrador)."""
        instance = self.get_object()
        
        if instance.status != DelegationInvoice.STATUS_DRAFT:
            return Response(
                {'detail': 'Solo se pueden eliminar facturas en estado borrador.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    
    @action(detail=True, methods=['post'], url_path='mark-as-issued')
    def mark_as_issued(self, request, pk=None):
        """Marca una factura como emitida."""
        invoice = self.get_object()
        
        if invoice.status != DelegationInvoice.STATUS_DRAFT:
            return Response(
                {'detail': 'Solo se pueden emitir facturas en estado borrador.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        invoice.status = DelegationInvoice.STATUS_ISSUED
        if not invoice.issue_date:
            invoice.issue_date = timezone.now().date()
        invoice.save()
        
        serializer = DelegationInvoiceSerializer(invoice)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'], url_path='mark-as-paid')
    def mark_as_paid(self, request, pk=None):
        """Marca una factura como pagada."""
        invoice = self.get_object()
        
        if invoice.status == DelegationInvoice.STATUS_PAID:
            return Response(
                {'detail': 'La factura ya está marcada como pagada.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if invoice.status == DelegationInvoice.STATUS_CANCELLED:
            return Response(
                {'detail': 'No se puede marcar como pagada una factura cancelada.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Obtener fecha de pago del request o usar la fecha actual
        payment_date = request.data.get('payment_date')
        if payment_date:
            from datetime import datetime
            try:
                payment_date = datetime.strptime(payment_date, '%Y-%m-%d').date()
            except ValueError:
                return Response(
                    {'detail': 'Formato de fecha inválido. Use YYYY-MM-DD.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            payment_date = timezone.now().date()
        
        invoice.status = DelegationInvoice.STATUS_PAID
        invoice.payment_date = payment_date
        invoice.save()
        
        serializer = DelegationInvoiceSerializer(invoice)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel_invoice(self, request, pk=None):
        """
        Cancela una factura y crea automáticamente una factura rectificativa (abono).
        
        Cuando se cancela una factura:
        1. Su estado se cambia a 'cancelled'
        2. Se crea una nueva factura (abono) con los mismos datos pero valores negativos
        3. El abono se marca con un estado especial para identificarlo
        """
        original_invoice = self.get_object()
        
        if original_invoice.status == DelegationInvoice.STATUS_CANCELLED:
            return Response(
                {'detail': 'La factura ya está cancelada.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        with transaction.atomic():
            # Obtener la fecha de emisión del request o usar la fecha actual
            issue_date_str = request.data.get('issue_date')
            if issue_date_str:
                from datetime import datetime
                try:
                    issue_date = datetime.strptime(issue_date_str, '%Y-%m-%d').date()
                except ValueError:
                    issue_date = timezone.now().date()
            else:
                issue_date = timezone.now().date()
            
            # Paso 1: Crear la factura rectificativa (abono) con valores negativos
            credit_note = DelegationInvoice.objects.create(
                reservation=original_invoice.reservation,
                delegation=original_invoice.delegation,
                status='refund',  # Estado especial para abonos
                customer_name=original_invoice.customer_name,
                customer_dni=original_invoice.customer_dni,
                customer_email=original_invoice.customer_email,
                customer_address=original_invoice.customer_address,
                issue_date=issue_date,  # Usar la fecha proporcionada o actual
                vat_percentage=original_invoice.vat_percentage,
                notes=f'Abono de factura {original_invoice.invoice_number}',
                payment_method=original_invoice.payment_method,
                created_by=request.user
            )
            
            # Paso 2: Copiar los items con valores negativos
            items_to_create = []
            for item in original_invoice.items.all():
                items_to_create.append(
                    DelegationInvoiceItem(
                        invoice=credit_note,
                        description=item.description,
                        quantity=item.quantity,
                        unit_price=-item.unit_price,  # Precio negativo
                        extra=item.extra
                    )
                )
            DelegationInvoiceItem.objects.bulk_create(items_to_create)
            
            # Paso 3: Calcular totales del abono (serán negativos)
            credit_note.calculate_totals()
            credit_note.save()
            
            # Paso 4: Marcar la factura original como cancelada
            original_invoice.status = DelegationInvoice.STATUS_CANCELLED
            original_invoice.save()
        
        # Devolver tanto la factura cancelada como el abono creado
        return Response({
            'cancelled_invoice': DelegationInvoiceSerializer(original_invoice).data,
            'credit_note': DelegationInvoiceSerializer(credit_note).data
        })
    
    @action(detail=True, methods=['get'], url_path='download-pdf')
    def download_pdf(self, request, pk=None):
        """
        Genera y descarga el PDF de la factura.
        """
        invoice = self.get_object()
        
        pdf = render_to_pdf(
            'billing/delegation_invoice_pdf.html',
            {'invoice': invoice}
        )
        
        if pdf:
            response = pdf
            filename = f"factura_{invoice.invoice_number}.pdf"
            content = f"attachment; filename='{filename}'"
            response['Content-Disposition'] = content
            return response
        
        return Response(
            {'detail': 'Error generando PDF'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
    @action(detail=False, methods=['get'], url_path='by-reservation/(?P<reservation_id>[^/.]+)')
    def by_reservation(self, request, reservation_id=None):
        """Obtiene todas las facturas asociadas a una reserva específica."""
        invoices = self.get_queryset().filter(reservation_id=reservation_id)
        serializer = DelegationInvoiceSerializer(invoices, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'], url_path='invoice-control')
    def invoice_control(self, request):
        """
        Obtiene información de control de facturación para la delegación del usuario.
        Retorna: last_invoice_number, last_issue_date, current_year, current_prefix, next_invoice_number
        """
        user = request.user
        
        # Determinar la delegación
        if user.role == 'delegation' and user.delegation:
            delegation = user.delegation
        else:
            # Si es admin, permitir especificar delegación por query param
            delegation_id = request.query_params.get('delegation_id')
            if not delegation_id:
                return Response(
                    {'detail': 'Debe especificar delegation_id como parámetro.'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            try:
                delegation = Delegation.objects.get(id=delegation_id)
            except Delegation.DoesNotExist:
                return Response(
                    {'detail': f'Delegación con ID {delegation_id} no existe.'},
                    status=status.HTTP_404_NOT_FOUND
                )
        
        # Obtener o crear el control de facturación
        from django.utils import timezone
        control, created = DelegationInvoiceControl.objects.get_or_create(
            delegation=delegation,
            defaults={
                'current_year': timezone.now().year,
                'current_prefix': self._get_delegation_prefix(delegation),
                'last_invoice_number': 0
            }
        )
        
        return Response({
            'delegation_id': delegation.id,
            'delegation_name': delegation.name,
            'last_invoice_number': control.last_invoice_number,
            'last_issue_date': control.last_issue_date,
            'current_year': control.current_year,
            'current_prefix': control.current_prefix,
            'next_invoice_number': control.get_next_invoice_number()
        })
    
    def _get_delegation_prefix(self, delegation):
        """Obtiene el prefijo de la delegación."""
        raw_prefix = delegation.reservation_code_prefix or delegation.name
        
        if raw_prefix:
            prefix = ''.join(filter(str.isalpha, raw_prefix.upper()))[:2]
        else:
            prefix = "XX"
        
        return prefix.ljust(2, 'X')
    
    @action(detail=False, methods=['get'], url_path='stats')
    def stats(self, request):
        """
        Devuelve estadísticas de facturas para la delegación del usuario.
        """
        queryset = self.get_queryset()
        
        stats = {
            'total': queryset.count(),
            'draft': queryset.filter(status=DelegationInvoice.STATUS_DRAFT).count(),
            'issued': queryset.filter(status=DelegationInvoice.STATUS_ISSUED).count(),
            'paid': queryset.filter(status=DelegationInvoice.STATUS_PAID).count(),
            'cancelled': queryset.filter(status=DelegationInvoice.STATUS_CANCELLED).count(),
            'total_amount': queryset.filter(
                status__in=[DelegationInvoice.STATUS_ISSUED, DelegationInvoice.STATUS_PAID]
            ).aggregate(total=models.Sum('total'))['total'] or 0,
            'paid_amount': queryset.filter(
                status=DelegationInvoice.STATUS_PAID
            ).aggregate(total=models.Sum('total'))['total'] or 0,
            'pending_amount': queryset.filter(
                status=DelegationInvoice.STATUS_ISSUED
            ).aggregate(total=models.Sum('total'))['total'] or 0,
        }
        
        return Response(stats)


class DepositInvoiceViewSet(viewsets.ModelViewSet):
    """
    ViewSet para gestionar recibos de fianza retenida.
    
    Endpoints disponibles:
    - GET /api/billing/deposit-invoices/ - Listar recibos
    - POST /api/billing/deposit-invoices/ - Crear recibo desde reserva
    - GET /api/billing/deposit-invoices/{id}/ - Ver detalle de recibo
    - PUT/PATCH /api/billing/deposit-invoices/{id}/ - Actualizar recibo
    - DELETE /api/billing/deposit-invoices/{id}/ - Eliminar recibo
    - POST /api/billing/deposit-invoices/{id}/mark-as-issued/ - Marcar como emitido
    - POST /api/billing/deposit-invoices/{id}/cancel/ - Cancelar recibo
    - GET /api/billing/deposit-invoices/{id}/download-pdf/ - Descargar PDF
    - GET /api/billing/deposit-invoices/by-reservation/{reservation_id}/ - Buscar por reserva
    - GET /api/billing/deposit-invoices/stats/ - Estadísticas
    """
    permission_classes = [IsAuthenticated]
    
    def get_serializer_class(self):
        """Devuelve el serializer apropiado según la acción."""
        if self.action == 'create':
            return CreateDepositInvoiceSerializer
        elif self.action in ['update', 'partial_update']:
            return UpdateDepositInvoiceSerializer
        return DepositInvoiceSerializer
    
    def get_queryset(self):
        """
        Filtra los recibos según el rol del usuario.
        - Admin/superuser: ve todos los recibos
        - Delegation: solo ve recibos de su delegación
        """
        user = self.request.user
        queryset = DepositInvoice.objects.select_related(
            'delegation', 'reservation', 'reservation__vehicle', 
            'reservation__user', 'payment', 'created_by'
        ).order_by('-created_at')
        
        # Filtrar por delegación si el usuario es de tipo delegation
        if user.role == 'delegation' and user.delegation:
            queryset = queryset.filter(delegation=user.delegation)
        
        # Filtros por query params
        status_filter = self.request.query_params.get('status')
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        
        delegation_id = self.request.query_params.get('delegation_id')
        if delegation_id:
            queryset = queryset.filter(delegation_id=delegation_id)
        
        reservation_id = self.request.query_params.get('reservation_id')
        if reservation_id:
            queryset = queryset.filter(reservation_id=reservation_id)
        
        customer_email = self.request.query_params.get('customer_email')
        if customer_email:
            queryset = queryset.filter(customer_email__icontains=customer_email)
        
        return queryset
    
    def create(self, request, *args, **kwargs):
        """Crea un nuevo recibo de fianza desde una reserva."""
        serializer = self.get_serializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        
        # Validar estado de la fianza
        reservation = serializer.validated_data['reservation']
        if reservation.deposit_status != 'amount_retained':
            return Response(
                {'detail': 'Solo se pueden facturar fianzas con estado "Importe Retenido".'},
                status=status.HTTP_400_BAD_REQUEST
            )

        with transaction.atomic():
            invoice = serializer.save()
            
            # Actualizar estado de la fianza en la reserva
            reservation.deposit_status = 'invoiced'
            reservation.deposit_invoice_generated = True
            reservation.deposit_invoice_number = invoice.invoice_number
            reservation.save(update_fields=['deposit_status', 'deposit_invoice_generated', 'deposit_invoice_number'])
        
        # Devolver el recibo completo con el serializer de lectura
        output_serializer = DepositInvoiceSerializer(invoice)
        return Response(output_serializer.data, status=status.HTTP_201_CREATED)
    
    def update(self, request, *args, **kwargs):
        """Actualiza un recibo existente."""
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        
        # No permitir actualizar recibos cancelados o emitidos
        if instance.status in [DepositInvoice.STATUS_CANCELLED, DepositInvoice.STATUS_ISSUED]:
            return Response(
                {'detail': f'No se puede actualizar un recibo {instance.get_status_display()}.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        invoice = serializer.save()
        
        output_serializer = DepositInvoiceSerializer(invoice)
        return Response(output_serializer.data)
    
    def destroy(self, request, *args, **kwargs):
        """Elimina un recibo (solo si está en borrador)."""
        instance = self.get_object()
        
        if instance.status != DepositInvoice.STATUS_DRAFT:
            return Response(
                {'detail': 'Solo se pueden eliminar recibos en estado borrador.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        instance.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    
    @action(detail=True, methods=['post'], url_path='mark-as-issued')
    def mark_as_issued(self, request, pk=None):
        """Marca un recibo como emitido."""
        invoice = self.get_object()
        
        if invoice.status != DepositInvoice.STATUS_DRAFT:
            return Response(
                {'detail': 'Solo se pueden emitir recibos en estado borrador.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        invoice.status = DepositInvoice.STATUS_ISSUED
        if not invoice.issue_date:
            invoice.issue_date = timezone.now().date()
        invoice.save()
        
        serializer = DepositInvoiceSerializer(invoice)
        return Response(serializer.data)
    
    @action(detail=True, methods=['post'], url_path='cancel')
    def cancel_invoice(self, request, pk=None):
        """Cancela un recibo."""
        invoice = self.get_object()
        
        if invoice.status == DepositInvoice.STATUS_CANCELLED:
            return Response(
                {'detail': 'El recibo ya está cancelado.'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        invoice.status = DepositInvoice.STATUS_CANCELLED
        invoice.save()
        
        serializer = DepositInvoiceSerializer(invoice)
        return Response(serializer.data)
    
    @action(detail=True, methods=['get'], url_path='download-pdf')
    def download_pdf(self, request, pk=None):
        """
        Genera y descarga el PDF del recibo de fianza.
        """
        invoice = self.get_object()
        
        # Generar PDF usando la plantilla
        pdf = render_to_pdf(
            'billing/deposit_invoice_pdf.html',
            {'invoice': invoice}
        )
        
        if pdf:
            response = pdf
            filename = f"recibo_fianza_{invoice.invoice_number}.pdf"
            content = f"attachment; filename='{filename}'"
            response['Content-Disposition'] = content
            return response
        
        return Response(
            {'detail': 'Error generando PDF'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    
    @action(detail=False, methods=['get'], url_path='by-reservation/(?P<reservation_id>[^/.]+)')
    def by_reservation(self, request, reservation_id=None):
        """Obtiene todos los recibos asociados a una reserva específica."""
        invoices = self.get_queryset().filter(reservation_id=reservation_id)
        serializer = DepositInvoiceSerializer(invoices, many=True)
        return Response(serializer.data)
    
    @action(detail=False, methods=['get'], url_path='stats')
    def stats(self, request):
        """
        Devuelve estadísticas de recibos de fianza para la delegación del usuario.
        """
        queryset = self.get_queryset()
        
        stats = {
            'total': queryset.count(),
            'draft': queryset.filter(status=DepositInvoice.STATUS_DRAFT).count(),
            'issued': queryset.filter(status=DepositInvoice.STATUS_ISSUED).count(),
            'paid': queryset.filter(status=DepositInvoice.STATUS_PAID).count(),
            'cancelled': queryset.filter(status=DepositInvoice.STATUS_CANCELLED).count(),
            'total_retained': queryset.filter(
                status__in=[DepositInvoice.STATUS_ISSUED, DepositInvoice.STATUS_PAID]
            ).aggregate(total=models.Sum('retained_amount'))['total'] or 0,
            'total_returned': queryset.filter(
                status__in=[DepositInvoice.STATUS_ISSUED, DepositInvoice.STATUS_PAID]
            ).aggregate(total=models.Sum('returned_amount'))['total'] or 0,
        }
        
        return Response(stats)

