#!/usr/bin/env python
"""
Script para actualizar precios de caravanas desde el archivo JSON.

Este script facilita la ejecución del comando de Django para actualizar
los precios de las caravanas usando el archivo price_vehiculos.json.

Uso:
    python actualizar_precios.py [--dry-run] [--json-file nombre_archivo.json]

Ejemplos:
    # Ejecutar en modo dry-run (sin guardar cambios)
    python actualizar_precios.py --dry-run
    
    # Ejecutar y guardar cambios
    python actualizar_precios.py
    
    # Usar un archivo JSON diferente
    python actualizar_precios.py --json-file mi_archivo.json
"""

import os
import sys
import django
from django.core.management import execute_from_command_line

# Configurar Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
django.setup()

def main():
    """Función principal para ejecutar el comando de actualización de precios."""
    
    # Construir argumentos para el comando de Django
    command_args = ['manage.py', 'update_prices_from_json']
    
    # Procesar argumentos de línea de comandos
    if len(sys.argv) > 1:
        command_args.extend(sys.argv[1:])
    
    print("🚐 Actualizador de Precios de Caravanas")
    print("=" * 50)
    print(f"Ejecutando comando: {' '.join(command_args)}")
    print("=" * 50)
    print()
    
    try:
        # Ejecutar el comando de Django
        execute_from_command_line(command_args)
    except Exception as e:
        print(f"❌ Error al ejecutar el comando: {e}")
        sys.exit(1)

if __name__ == '__main__':
    main()