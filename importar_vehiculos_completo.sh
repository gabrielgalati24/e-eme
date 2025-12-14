#!/bin/bash

# Script completo para importar vehículos desde catalogo.json
# Uso: ./importar_vehiculos_completo.sh

set -e  # Salir si hay algún error

echo "🚗 === IMPORTACIÓN COMPLETA DE VEHÍCULOS E-VANS === 🚗"
echo ""

# Colores para output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Función para imprimir con colores
print_step() {
    echo -e "${BLUE}📋 PASO $1:${NC} $2"
}

print_success() {
    echo -e "${GREEN}✅ $1${NC}"
}

print_warning() {
    echo -e "${YELLOW}⚠️  $1${NC}"
}

print_error() {
    echo -e "${RED}❌ $1${NC}"
}

# Verificar que estamos en el directorio correcto
if [ ! -f "manage.py" ]; then
    print_error "Este script debe ejecutarse desde el directorio raíz del proyecto Django"
    exit 1
fi

# Verificar que existe el archivo de vehículos
CATALOGO_FILE="apps/products/management/commands/catalogo.json"
if [ ! -f "$CATALOGO_FILE" ]; then
    print_error "No se encontró el archivo $CATALOGO_FILE"
    exit 1
fi

print_success "Archivo de vehículos encontrado: $CATALOGO_FILE"
echo ""

# PASO 1: Verificar delegaciones
print_step "1" "Verificando delegaciones existentes"
DELEGATION_COUNT=$(python manage.py shell -c "from apps.products.models import Delegation; print(Delegation.objects.count())" 2>/dev/null || echo "0")

if [ "$DELEGATION_COUNT" -eq "0" ]; then
    print_error "No hay delegaciones en el sistema. Importa las delegaciones primero."
    echo "Ejecuta: python manage.py import_delegations_safe"
    exit 1
fi

print_success "Encontradas $DELEGATION_COUNT delegaciones en el sistema"
echo ""

# PASO 2: Verificar si necesitamos crear migraciones
print_step "2" "Creando migraciones necesarias"
python manage.py makemigrations products

print_success "Migraciones creadas (si eran necesarias)"
echo ""

# PASO 3: Aplicar migraciones
print_step "3" "Aplicando migraciones"
python manage.py migrate products

print_success "Migraciones aplicadas"
echo ""

# PASO 4: Ejecutar dry run
print_step "4" "Ejecutando simulación (dry-run) de importación"
echo ""
python manage.py import_vehicles_safe --dry-run

echo ""
print_warning "La simulación ha terminado. Revisa los resultados arriba."
echo ""

# Preguntar si continuar
read -p "¿Deseas continuar con la importación real? (s/N): " -r
echo ""

if [[ ! $REPLY =~ ^[Ss]$ ]]; then
    print_warning "Importación cancelada por el usuario"
    exit 0
fi

# PASO 5: Importación real
print_step "5" "Ejecutando importación real"
echo ""
python manage.py import_vehicles_safe

echo ""
print_success "Importación completada"
echo ""

# PASO 6: Verificación post-importación
print_step "6" "Verificando resultados"
VEHICLE_COUNT=$(python manage.py shell -c "from apps.products.models import Vehicle; print(Vehicle.objects.count())" 2>/dev/null || echo "0")
VEHICLE_WITH_OLD_ID=$(python manage.py shell -c "from apps.products.models import Vehicle; print(Vehicle.objects.filter(old_id__isnull=False).count())" 2>/dev/null || echo "0")

print_success "Total de vehículos en el sistema: $VEHICLE_COUNT"
print_success "Vehículos importados con old_id: $VEHICLE_WITH_OLD_ID"
echo ""

# PASO 7: Verificaciones adicionales
print_step "7" "Ejecutando verificaciones adicionales"

# Verificar vehículos sin delegación
NO_DELEGATION=$(python manage.py shell -c "from apps.products.models import Vehicle; print(Vehicle.objects.filter(delegation__isnull=True).count())" 2>/dev/null || echo "0")

if [ "$NO_DELEGATION" -ne "0" ]; then
    print_warning "Hay $NO_DELEGATION vehículos sin delegación asignada"
else
    print_success "Todos los vehículos tienen delegación asignada"
fi

# Verificar matrículas temporales
TEMP_PLATES=$(python manage.py shell -c "from apps.products.models import Vehicle; print(Vehicle.objects.filter(license_plate__startswith='TEMP-').count())" 2>/dev/null || echo "0")

if [ "$TEMP_PLATES" -ne "0" ]; then
    print_warning "Hay $TEMP_PLATES vehículos con matrículas temporales (TEMP-XXX)"
    echo "           Considera actualizarlas manualmente en el admin de Django"
else
    print_success "No hay matrículas temporales"
fi

echo ""
print_success "🎉 ¡IMPORTACIÓN COMPLETADA EXITOSAMENTE! 🎉"
echo ""

# Mostrar comandos útiles para verificación manual
echo -e "${BLUE}🔧 COMANDOS ÚTILES PARA VERIFICACIÓN:${NC}"
echo ""
echo "# Ver todos los vehículos:"
echo "python manage.py shell -c \"from apps.products.models import Vehicle; [print(f'{v.id}: {v.vehicle_model} ({v.license_plate}) - {v.delegation.nombre}') for v in Vehicle.objects.all()[:10]]\""
echo ""
echo "# Ver vehículos con matrículas temporales:"
echo "python manage.py shell -c \"from apps.products.models import Vehicle; [print(f'{v.id}: {v.vehicle_model} - {v.license_plate}') for v in Vehicle.objects.filter(license_plate__startswith='TEMP-')]\""
echo ""
echo "# Acceder al admin de Django:"
echo "python manage.py runserver"
echo "# Luego ve a: http://localhost:8000/admin/"
echo ""

print_success "¡La importación de vehículos ha sido completada con éxito!" 