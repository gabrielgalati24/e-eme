from django.contrib import admin
from .models import CompanySetting

@admin.register(CompanySetting)
class CompanySettingAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'bank_account')

    def has_add_permission(self, request):
        # Permitir la adición solo si no existe ninguna instancia
        return not CompanySetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        # No permitir la eliminación de la configuración
        return False
