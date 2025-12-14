#!/usr/bin/env python
"""
Script de prueba para verificar la actualización de precios.

Este script ejecuta el comando de actualización en modo dry-run
para verificar que todo funciona correctamente.
"""

import os
import sys
import django
from django.core.management import call_command

# Configurar Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

def test_price_update():
    """Prueba la actualización de precios en modo dry-run."""
    
    print("🧪 Prueba de Actualización de Precios")
    print("=" * 50)
    print("Ejecutando en modo DRY-RUN para verificar funcionamiento...")
    print("=" * 50)
    print()
    
    try:
        # Ejecutar el comando en modo dry-run
        call_command('update_prices_from_json', dry_run=True, verbosity=2)
        
        print()
        print("✅ Prueba completada exitosamente!")
        print("El comando está listo para usar.")
        print()
        print("Para ejecutar la actualización real, usa:")
        print("  python actualizar_precios.py")
        print("  o")
        print("  python manage.py update_prices_from_json")
        
    except Exception as e:
        print(f"❌ Error durante la prueba: {e}")
        print("Verifica que:")
        print("1. El archivo price_vehiculos.json existe")
        print("2. Django está configurado correctamente")
        print("3. La base de datos está accesible")
        sys.exit(1)

if __name__ == '__main__':
    test_price_update()