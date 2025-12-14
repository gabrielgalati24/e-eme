#!/bin/bash

# Script de ejemplo para importar delegaciones
# Ejecutar desde el directorio e-vans-backend/

echo "🚀 Importación de Delegaciones - E-VANS"
echo "========================================="
echo ""

# Variables
JSON_FILE="apps/delegation/management/commands/delegaciones_cleaned.json"

echo "📋 Opción 1: Sistema Nuevo (Sin delegaciones existentes)"
echo "--------------------------------------------------------"
echo ""

echo "1️⃣ Probamos la importación (dry-run):"
echo "python manage.py import_delegations_safe $JSON_FILE --dry-run"
echo ""

echo "2️⃣ Si todo se ve bien, ejecutamos la importación real:"
echo "python manage.py import_delegations_safe $JSON_FILE"
echo ""

echo "📋 Opción 2: Sistema con Delegaciones Existentes 🔄"
echo "----------------------------------------------------"
echo ""

echo "1️⃣ Migrar delegaciones existentes (dry-run):"
echo "python manage.py migrate_existing_delegations $JSON_FILE --dry-run"
echo ""

echo "2️⃣ Migrar delegaciones existentes (real):"
echo "python manage.py migrate_existing_delegations $JSON_FILE"
echo ""

echo "3️⃣ Importar nuevas delegaciones (dry-run):"
echo "python manage.py import_delegations_safe $JSON_FILE --dry-run"
echo ""

echo "4️⃣ Importar nuevas delegaciones (real):"
echo "python manage.py import_delegations_safe $JSON_FILE"
echo ""

echo "📋 Opción 3: Proceso Manual (si las opciones 1 y 2 fallan)"
echo "-----------------------------------------------------------"
echo ""

echo "1️⃣ Corregir JSON problemático:"
echo "python manage.py fix_json_syntax $JSON_FILE"
echo ""

echo "2️⃣ Probar importación con JSON corregido:"
echo "python manage.py import_delegations_from_json ${JSON_FILE%.*}_fixed.json --dry-run"
echo ""

echo "3️⃣ Importar delegaciones:"
echo "python manage.py import_delegations_from_json ${JSON_FILE%.*}_fixed.json"
echo ""

echo "📋 Comandos Útiles Adicionales"
echo "-------------------------------"
echo ""

echo "🧹 Limpiar JSON específicamente:"
echo "python manage.py clean_delegations_json $JSON_FILE"
echo ""

echo "📊 Ver delegaciones existentes:"
echo "python manage.py shell -c \"from apps.delegation.models import Delegation; print(f'Delegaciones existentes: {Delegation.objects.count()}')\""
echo ""

echo "🔍 Ver delegaciones con old_id:"
echo "python manage.py shell -c \"from apps.delegation.models import Delegation; print(f'Delegaciones con old_id: {Delegation.objects.filter(old_id__isnull=False).count()}')\""
echo ""

echo "📋 Listar delegaciones con sus old_id:"
echo "python manage.py shell -c \"from apps.delegation.models import Delegation; [print(f'ID: {d.id}, old_id: {d.old_id}, nombre: {d.name}') for d in Delegation.objects.filter(old_id__isnull=False)[:10]]\""
echo ""

echo "🔍 Buscar delegación por old_id (ejemplo old_id=1):"
echo "python manage.py shell -c \"from apps.delegation.models import Delegation; d = Delegation.get_by_old_id(1); print(f'Encontrada: {d.name if d else \"No encontrada\"}')\""
echo ""

echo "🗑️ Eliminar todas las delegaciones (¡CUIDADO!):"
echo "python manage.py shell -c \"from apps.delegation.models import Delegation; Delegation.objects.all().delete(); print('Todas las delegaciones eliminadas')\""
echo ""

echo "✅ ¡Listo! Elige la opción que prefieras."
echo ""
echo "💡 Consejo: Siempre haz backup de tu base de datos antes de importar datos masivos." 