import pandas as pd
from django.http import HttpResponse
from io import BytesIO

def export_reservations_to_excel(reservations):
    """
    Exports a queryset of reservations to an Excel file.
    """
    data = []
    for r in reservations:
        data.append({
            'ID Reserva': r.id,
            'Código': r.code,
            'Estado': r.get_status_display(),
            'Fecha Inicio': r.start_date,
            'Fecha Fin': r.end_date,
            'Vehículo': r.vehicle.vehicle_model if r.vehicle else '',
            'Matrícula': r.vehicle.license_plate if r.vehicle else '',
            'Delegación': r.vehicle.delegation.name if r.vehicle and r.vehicle.delegation else '',
                        'Cliente': f"{r.user.first_name} {r.user.last_name}".strip() if r.user else r.driver_name,
            'Email Cliente': r.user.email if r.user else '',
            'Teléfono Cliente': r.user.telefono if r.user else '',
            'Precio Total': r.total_price,
            'Fianza': r.deposit_amount,
            'Fecha Creación': r.created_at,
        })

    if not data:
        return HttpResponse("No data to export", status=404)

    df = pd.DataFrame(data)

    # Convert timezone-aware datetimes to timezone-unaware
    if 'Fecha Creación' in df.columns:
        df['Fecha Creación'] = df['Fecha Creación'].dt.tz_localize(None)

    output = BytesIO()
    with pd.ExcelWriter(output, engine='openpyxl') as writer:
        df.to_excel(writer, index=False, sheet_name='Reservations')

    output.seek(0)

    response = HttpResponse(
        output.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="reservations_export.xlsx"'

    return response
