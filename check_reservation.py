#!/usr/bin/env python
import os
import sys
import django

# Configurar Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.models import ReservationPayment, Reservation

def check_reservation(reservation_id):
    try:
        # Buscar la reserva
        r = Reservation.objects.get(id=reservation_id)
        print(f"✅ Reserva encontrada:")
        print(f"   ID: {r.id}")
        print(f"   Old ID: {r.old_id}")
        print(f"   Estado: {r.status}")
        print(f"   Total: {r.total_price}€")
        print(f"   Código: {r.code}")
        print(f"   Usuario: {r.user.email if r.user else 'Sin usuario'}")
        print(f"   Vehículo: {r.vehicle.vehicle_model if r.vehicle else 'Sin vehículo'}")
        
        # Buscar pagos
        payments = ReservationPayment.objects.filter(reservation=r)
        print(f"\n📊 Pagos encontrados: {payments.count()}")
        
        if payments.exists():
            total_tpv = 0
            total_auto = 0
            
            for p in payments:
                print(f"   • ID: {p.id}")
                print(f"     Método: {p.payment_method}")
                print(f"     Importe: {p.amount}€")
                print(f"     Fecha: {p.payment_date}")
                print(f"     Transaction: {p.transaction_id}")
                print(f"     Source: {p.source}")
                print(f"     Status: {p.status}")
                print(f"     ---")
                
                if p.payment_method == 'tpv_legacy':
                    total_tpv += p.amount
                elif p.payment_method == 'transferencia_migration':
                    total_auto += p.amount
            
            print(f"\n💰 Resumen de pagos:")
            print(f"   TPV Legacy: {total_tpv}€")
            print(f"   Transferencia Auto: {total_auto}€")
            print(f"   Total pagado: {total_tpv + total_auto}€")
            print(f"   Pendiente: {r.total_price - (total_tpv + total_auto)}€")
        else:
            print("   ❌ No se encontraron pagos para esta reserva")
        
        return True
        
    except Reservation.DoesNotExist:
        print(f"❌ La reserva {reservation_id} no existe")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

if __name__ == "__main__":
    reservation_id = 92418
    print(f"🔍 Verificando reserva {reservation_id}...\n")
    check_reservation(reservation_id) 