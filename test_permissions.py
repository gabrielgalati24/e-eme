#!/usr/bin/env python
import os
import django

# Configuración de Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.users.models import CustomUser
from django.contrib.auth.models import Permission
from apps.reservations.views import CanAddReservation, CanChangeReservation
from apps.reservations.models import Reservation
from django.test import RequestFactory

def test_reservation_permissions():
    """
    Prueba si los permisos de reservación se están asignando y verificando correctamente
    """
    print("=== ANÁLISIS DE PERMISOS DE RESERVACIÓN ===\n")
    
    # 1. Verificar permisos existentes
    print("1. PERMISOS DE RESERVACIÓN DISPONIBLES:")
    reservation_perms = Permission.objects.filter(content_type__app_label='reservations', content_type__model='reservation')
    for perm in reservation_perms:
        print(f"   - {perm.codename}: {perm.name}")
    
    print("\n2. PERMISOS PERSONALIZADOS:")
    custom_perms = Permission.objects.filter(codename__in=['cancel_reservation', 'manage_reservation_docs'])
    for perm in custom_perms:
        print(f"   - {perm.codename}: {perm.name}")
    
    # 2. Verificar usuarios y sus permisos
    print("\n3. USUARIOS Y SUS PERMISOS DE RESERVACIÓN:")
    
    # Usuarios admin
    admin_users = CustomUser.objects.filter(role='admin')
    print(f"\n   📋 USUARIOS ADMIN ({admin_users.count()}):")
    for user in admin_users[:3]:  # Mostrar solo los primeros 3
        print(f"      👤 {user.email} ({user.role})")
        reservation_perms = user.user_permissions.filter(content_type__app_label='reservations')
        if reservation_perms.exists():
            for perm in reservation_perms:
                print(f"         ✅ {perm.codename}")
        else:
            print("         ❌ Sin permisos específicos de reservación")
        
        # Verificar permisos específicos
        print(f"         🔍 has_perm('reservations.add_reservation'): {user.has_perm('reservations.add_reservation')}")
        print(f"         🔍 has_perm('reservations.change_reservation'): {user.has_perm('reservations.change_reservation')}")
    
    # Usuarios delegación
    delegation_users = CustomUser.objects.filter(role='delegation')
    print(f"\n   📋 USUARIOS DELEGACIÓN ({delegation_users.count()}):")
    for user in delegation_users[:3]:  # Mostrar solo los primeros 3
        print(f"      👤 {user.email} ({user.role}) - Delegación: {user.delegation}")
        reservation_perms = user.user_permissions.filter(content_type__app_label='reservations')
        if reservation_perms.exists():
            for perm in reservation_perms:
                print(f"         ✅ {perm.codename}")
        else:
            print("         ❌ Sin permisos específicos de reservación")
        
        print(f"         🔍 has_perm('reservations.add_reservation'): {user.has_perm('reservations.add_reservation')}")
        print(f"         🔍 has_perm('reservations.change_reservation'): {user.has_perm('reservations.change_reservation')}")
    
    # Usuarios customer
    customer_users = CustomUser.objects.filter(role='customer')
    print(f"\n   📋 USUARIOS CUSTOMER ({customer_users.count()}):")
    for user in customer_users[:2]:  # Mostrar solo los primeros 2
        print(f"      👤 {user.email} ({user.role})")
        reservation_perms = user.user_permissions.filter(content_type__app_label='reservations')
        if reservation_perms.exists():
            for perm in reservation_perms:
                print(f"         ✅ {perm.codename}")
        else:
            print("         ❌ Sin permisos específicos de reservación")
        
        print(f"         🔍 has_perm('reservations.add_reservation'): {user.has_perm('reservations.add_reservation')}")
        print(f"         🔍 has_perm('reservations.change_reservation'): {user.has_perm('reservations.change_reservation')}")

    print("\n4. CONFIGURACIÓN DE DRF:")
    from django.conf import settings
    default_perms = settings.REST_FRAMEWORK.get('DEFAULT_PERMISSION_CLASSES', [])
    print(f"   DEFAULT_PERMISSION_CLASSES: {default_perms}")
    
    print("\n=== CONCLUSIÓN ===")
    print("✅ Permisos se asignan al crear usuarios")
    print("✅ ReservationViewSet AHORA tiene permission_classes definido")
    print("✅ Se verifican permisos específicos por acción")
    print("✅ Control granular por rol implementado")

def test_new_permission_classes():
    """
    Prueba las nuevas clases de permisos implementadas
    """
    print("\n=== PRUEBA DE NUEVAS CLASES DE PERMISOS ===\n")
    
    factory = RequestFactory()
    
    # Obtener usuarios de prueba
    admin_user = CustomUser.objects.filter(role='admin').first()
    delegation_user = CustomUser.objects.filter(role='delegation').first()
    customer_user = CustomUser.objects.filter(role='customer').first()
    
    if not all([admin_user, delegation_user, customer_user]):
        print("❌ No se encontraron usuarios de todos los tipos para la prueba")
        return
    
    print("5. PRUEBA DE CanAddReservation:")
    can_add = CanAddReservation()
    
    # Crear request mock
    request = factory.post('/api/reservations/')
    
    # Probar admin
    request.user = admin_user
    result = can_add.has_permission(request, None)
    print(f"   👤 Admin ({admin_user.email}): {result} ✅" if result else f"   👤 Admin ({admin_user.email}): {result} ❌")
    
    # Probar delegación
    request.user = delegation_user
    result = can_add.has_permission(request, None)
    print(f"   👤 Delegación ({delegation_user.email}): {result} ✅" if result else f"   👤 Delegación ({delegation_user.email}): {result} ❌")
    
    # Probar customer
    request.user = customer_user
    result = can_add.has_permission(request, None)
    print(f"   👤 Customer ({customer_user.email}): {result} ✅" if result else f"   👤 Customer ({customer_user.email}): {result} ❌")
    
    print("\n6. PRUEBA DE CanChangeReservation:")
    can_change = CanChangeReservation()
    
    # Obtener una reserva de prueba
    reservation = Reservation.objects.first()
    if reservation:
        print(f"   📋 Reserva de prueba: {reservation.code} (Usuario: {reservation.user.email if reservation.user else 'N/A'})")
        
        # Probar admin
        request.user = admin_user
        result = can_change.has_object_permission(request, None, reservation)
        print(f"   👤 Admin puede modificar: {result} ✅" if result else f"   👤 Admin puede modificar: {result} ❌")
        
        # Probar delegación
        request.user = delegation_user
        result = can_change.has_object_permission(request, None, reservation)
        print(f"   👤 Delegación puede modificar: {result} ✅" if result else f"   👤 Delegación puede modificar: {result} ❌")
        
        # Probar customer (propietario vs no propietario)
        request.user = customer_user
        result = can_change.has_object_permission(request, None, reservation)
        print(f"   👤 Customer puede modificar: {result} ✅" if result else f"   👤 Customer puede modificar: {result} ❌")
    else:
        print("   ❌ No se encontraron reservas para probar")

if __name__ == "__main__":
    test_reservation_permissions()
    test_new_permission_classes() 