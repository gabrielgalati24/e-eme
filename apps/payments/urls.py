from django.urls import path
from . import views

urlpatterns = [
    # URL que Redsys llamará tras el pago
    path("redsys/notify/", views.redsys_notify, name="redsys-notify"),
    # Podrías añadir otras URLs de pago aquí si las necesitas
] 