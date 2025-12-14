from django.contrib import admin
from .models import Vehicle

# Register your models here.

@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('vehicle_model', 'delegation', 'license_plate', 'numero_bastidor', 'mileage', 'for_rental', 'for_sale', 'sale_type', 'capacity_children', 'low_season_price', 'is_available')
    list_filter = ('delegation', 'for_rental', 'for_sale', 'sale_type', 'is_available', 'brand')
    search_fields = ('vehicle_model', 'license_plate', 'numero_bastidor', 'brand')
    ordering = ('delegation__name', 'low_season_price', 'vehicle_model')

    def get_queryset(self, request):
        # Sobrescribimos para usar `all_objects` y así incluir vehículos de delegaciones archivadas.
        return Vehicle.all_objects.all()