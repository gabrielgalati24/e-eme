#!/usr/bin/env python
import os
import django

# Configuración de Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

from apps.reservations.serializers import ReservationSerializer

def test_payment_method_mapping():
    """
    Prueba que el mapeo de payment_method a deposit_payment_method funciona correctamente
    """
    print("=== PRUEBA DE MAPEO payment_method -> deposit_payment_method ===\n")
    
    # Simular datos que llegan del frontend
    test_data = {
        'vehicle_id': 98,
        'start_date': '2025-08-03', 
        'end_date': '2025-08-05',
        'user_id': 44,
        'payment_method': 'transferencia',  # Campo del frontend
        'status': 'prerreserva'
    }
    
    print(f"📋 Datos de entrada (simulando frontend):")
    for key, value in test_data.items():
        print(f"   {key}: {value}")
    
    # Crear el serializer
    serializer = ReservationSerializer(data=test_data)
    
    print(f"\n🔍 Procesando datos...")
    
    if serializer.is_valid():
        print("✅ Serializer válido")
        deposit_method = serializer.validated_data.get('deposit_payment_method', 'NO ENCONTRADO')
        print(f"✅ Campo mapeado correctamente: deposit_payment_method = '{deposit_method}'")
        
        if deposit_method == 'transferencia':
            print("🎉 ¡ÉXITO! El mapeo funcionó correctamente")
        else:
            print(f"❌ ERROR: Se esperaba 'transferencia' pero se obtuvo '{deposit_method}'")
            
    else:
        print(f"❌ Errores del serializer: {serializer.errors}")
        
    print("\n" + "="*60)

if __name__ == "__main__":
    test_payment_method_mapping() 