import os
from io import BytesIO
from django.conf import settings
from django.http import HttpResponse
from django.template.loader import get_template
from xhtml2pdf import pisa
import pandas as pd

def render_to_pdf(template_src, context_dict=None):
    """Renders a Django template to a PDF file, inyectando el logo si está disponible."""
    context = dict(context_dict) if context_dict else {}

    if 'logo_src' not in context:
        default_logo_path = getattr(
            settings,
            'BILLING_PDF_LOGO_PATH',
            os.path.join(settings.BASE_DIR, 'templates', 'billing', 'logo.png')
        )
        if os.path.exists(default_logo_path):
            # Pasar la ruta absoluta normal, el link_callback se encargará del resto
            context['logo_src'] = default_logo_path

    template = get_template(template_src)
    html = template.render(context)
    result = BytesIO()
    
    # Definir callback para resolver rutas
    def link_callback(uri, rel):
        """
        Convert HTML URIs to absolute system paths so xhtml2pdf can access those resources
        """
        # Si ya es una ruta absoluta y existe, devolverla
        if os.path.exists(uri):
            return uri
            
        # Si empieza con file://, limpiar
        if uri.startswith('file://'):
            path = uri.replace('file://', '')
            if os.name == 'nt' and path.startswith('/'):
                path = path[1:]  # Remove leading slash on Windows (e.g. /C:/... -> C:/...)
            if os.path.exists(path):
                return path

        # Manejar rutas estáticas y media de Django si fuera necesario
        sUrl = settings.STATIC_URL
        sRoot = settings.STATIC_ROOT
        mUrl = settings.MEDIA_URL
        mRoot = settings.MEDIA_ROOT

        if uri.startswith(mUrl):
            path = os.path.join(mRoot, uri.replace(mUrl, ""))
        elif uri.startswith(sUrl):
            path = os.path.join(sRoot, uri.replace(sUrl, ""))
        else:
            return uri

        # Asegurar que el archivo existe
        if not os.path.isfile(path):
            # Fallback: intentar buscar en staticfiles si no se encuentra
            if uri.startswith(sUrl):
                # Intentar buscar en directorios de apps
                from django.contrib.staticfiles import finders
                found_path = finders.find(uri.replace(sUrl, ""))
                if found_path:
                    return found_path
            return uri
            
        return path

    pdf = pisa.pisaDocument(BytesIO(html.encode("UTF-8")),
                            dest=result,
                            link_callback=link_callback,
                            encoding='UTF-8')

    if not pdf.err:
        return HttpResponse(result.getvalue(), content_type='application/pdf')
    return None

def export_invoices_to_excel(invoices):
    """
    Exports a queryset of invoices to an Excel file.
    """
    data = []
    for invoice in invoices:
        data.append({
            'Invoice ID': invoice.id,
            'Reservation IDs': ", ".join(str(r.id) for r in invoice.reservations.all()),
            'Customer': invoice.customer_name,
            'Delegation': invoice.delegation.name if invoice.delegation else '',
            'Total Price': invoice.total_price,
            'Commission Rate (%)': invoice.commission_rate,
            'Commission Amount': invoice.commission_amount,
            'Final Price': invoice.final_price,
            'Date': invoice.created_at.strftime('%Y-%m-%d')
        })

    if not data:
        return HttpResponse("No data to export", status=204)

    df = pd.DataFrame(data)
    
    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Invoices')

    output.seek(0)
    
    response = HttpResponse(
        output,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="invoices.xlsx"'
    
    return response
