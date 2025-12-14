#!/bin/bash

# Script para importar reservas con generación de reporte Excel
# Uso: ./importar_reservas_con_excel.sh [dry-run|real]

set -e  # Salir si hay algún error

echo "🚀 Script de Importación de Reservas con Reporte Excel"
echo "=================================================="

# Verificar argumentos
MODE=${1:-dry-run}
if [[ "$MODE" != "dry-run" && "$MODE" != "real" ]]; then
    echo "❌ Uso: $0 [dry-run|real]"
    echo "   dry-run: Simulación sin guardar cambios"
    echo "   real: Importación real"
    exit 1
fi

# Configuración
PEDIDOS_FILE="apps/reservations/management/commands/pedidos.json"
LINEAPEDIDO_FILE="apps/reservations/management/commands/lineapedido.json"
USER_EMAIL="zgabrielgalati@gmail.com"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
EXCEL_OUTPUT="reporte_reservas_${MODE}_${TIMESTAMP}.xlsx"

echo "📋 Configuración:"
echo "  - Modo: $MODE"
echo "  - Archivo pedidos: $PEDIDOS_FILE"
echo "  - Archivo líneas: $LINEAPEDIDO_FILE"
echo "  - Usuario: $USER_EMAIL"
echo "  - Excel salida: $EXCEL_OUTPUT"
echo ""

# Verificar archivos necesarios
echo "🔍 Verificando archivos necesarios..."
if [[ ! -f "$PEDIDOS_FILE" ]]; then
    echo "❌ Error: No se encuentra $PEDIDOS_FILE"
    exit 1
fi

if [[ ! -f "$LINEAPEDIDO_FILE" ]]; then
    echo "❌ Error: No se encuentra $LINEAPEDIDO_FILE"
    exit 1
fi

echo "✅ Archivos encontrados"
echo ""

# Activar entorno virtual si existe
if [[ -f "venv/Scripts/activate" ]]; then
    echo "🔧 Activando entorno virtual..."
    source venv/Scripts/activate
elif [[ -f "venv/bin/activate" ]]; then
    echo "🔧 Activando entorno virtual..."
    source venv/bin/activate
fi

# Cambiar al directorio del backend
cd e-vans-backend

echo "📊 Iniciando importación de reservas..."
echo ""

# Construir comando
CMD="python manage.py import_reservations_with_user"
CMD="$CMD --pedidos-file ../$PEDIDOS_FILE"
CMD="$CMD --lineapedido-file ../$LINEAPEDIDO_FILE"
CMD="$CMD --user-email $USER_EMAIL"
CMD="$CMD --excel-output ../$EXCEL_OUTPUT"

if [[ "$MODE" == "dry-run" ]]; then
    CMD="$CMD --dry-run"
fi

echo "🚀 Ejecutando: $CMD"
echo ""

# Ejecutar comando
if $CMD; then
    echo ""
    echo "✅ Importación completada exitosamente"
    echo ""
    echo "📊 Reporte Excel generado:"
    echo "  - Archivo: $EXCEL_OUTPUT"
    echo "  - Ubicación: $(pwd)/../$EXCEL_OUTPUT"
    echo ""
    
    if [[ "$MODE" == "dry-run" ]]; then
        echo "ℹ️  Esto fue una simulación. Para importar realmente:"
        echo "   $0 real"
    else
        echo "🎉 Las reservas han sido importadas a la base de datos"
        echo ""
        echo "📋 Próximos pasos:"
        echo "  1. Revisar el archivo Excel generado"
        echo "  2. Corregir errores si los hay"
        echo "  3. Verificar las reservas en el panel de administración"
        echo "  4. Descomentar validaciones de fechas en models.py"
    fi
    
else
    echo ""
    echo "❌ Error durante la importación"
    echo "📊 Revisa el archivo Excel para más detalles: $EXCEL_OUTPUT"
    exit 1
fi 