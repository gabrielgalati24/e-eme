# Guía de Importación de Vehículos

Esta guía explica cómo importar los vehículos desde el archivo `catalogo.json` al sistema Django de forma segura.

## 📋 Prerrequisitos

1. **Delegaciones importadas**: Asegúrate de que las delegaciones ya estén importadas con sus `old_id` correspondientes
2. **Migraciones aplicadas**: El modelo `Vehicle` debe tener el campo `old_id`

## 🚀 Proceso de Importación

### Paso 1: Aplicar Migraciones

Primero, crea y aplica las migraciones para el nuevo campo `old_id`:

```bash
# Crear la migración
python manage.py makemigrations products

# Aplicar las migraciones
python manage.py migrate products
```

### Paso 2: Ejecutar Importación (Dry Run)

Siempre ejecuta primero una simulación para verificar qué se va a importar:

```bash
python manage.py import_vehicles_safe --dry-run
```

Esto te mostrará:
- Qué vehículos se crearían
- Qué vehículos se actualizarían
- Qué vehículos se omitirían (eliminados/de baja)
- Posibles errores antes de hacer cambios reales

### Paso 3: Ejecutar Importación Real

Si el dry run se ve bien, ejecuta la importación real:

```bash
python manage.py import_vehicles_safe
```

## 📊 Qué Hace el Script

### Procesamiento de Datos

1. **Filtrado inteligente**: Omite vehículos marcados como eliminados o de baja
2. **Asociación con delegaciones**: Vincula cada vehículo con su delegación usando `old_id`
3. **Mapeo de campos**: Convierte los datos del JSON al esquema de Django:
   - Precios por temporada (reducida, baja, media, alta, media-alta)
   - Capacidades (dormir, comer, viajar)
   - Tipo de vehículo (alquiler/segunda mano)
   - Datos de compra/venta
   - Características técnicas

### Valores por Defecto

Para campos que no están en el JSON, el script aplica valores sensatos:
- **Equipamiento**: Aire acondicionado, radio, retrovisores eléctricos, etc.
- **Dimensiones**: Medidas típicas de autocaravanas (6.99m x 2.32m x 2.89m)
- **Capacidades**: Depósitos de agua (100L fresca, 95L grises, 20L WC)
- **Menaje**: Ropa de cama, vajilla, utensilios según capacidad

### Seguridad

- **Transacciones**: Todo se ejecuta en una transacción, si algo falla se revierte todo
- **Update or Create**: No duplica datos, actualiza los existentes
- **Matrículas únicas**: Genera matrículas temporales para vehículos sin matrícula
- **Validación**: Verifica que existan las delegaciones antes de crear vehículos

## 🔧 Opciones del Comando

```bash
# Simulación (recomendado siempre primero)
python manage.py import_vehicles_safe --dry-run

# Especificar archivo diferente
python manage.py import_vehicles_safe --file ruta/al/archivo.json

# Ambas opciones
python manage.py import_vehicles_safe --dry-run --file catalogo_custom.json
```

## 📈 Interpretando los Resultados

Al final verás un resumen como:

```
Resumen de la importación:
- Vehículos creados: 45
- Vehículos actualizados: 12  
- Vehículos omitidos: 8
- Errores: 2
```

### Tipos de Resultado

- **Creados**: Vehículos nuevos agregados al sistema
- **Actualizados**: Vehículos existentes que se modificaron
- **Omitidos**: Vehículos eliminados o de baja que se ignoraron
- **Errores**: Problemas durante el procesamiento (delegación no encontrada, etc.)

## 🚨 Casos Especiales

### Vehículos Sin Matrícula
- Se genera una matrícula temporal: `TEMP-{ID}`
- Puedes editarlas manualmente después en el admin

### Delegaciones No Encontradas
- El script falla si un vehículo referencia una delegación que no existe
- Asegúrate de importar delegaciones primero

### Vehículos Existentes
- Si ya tienes vehículos en el sistema, se preservan
- Solo se modifican los que coinciden por `old_id`
- Los nuevos se crean sin afectar los existentes

## 🔄 Flujo Completo Recomendado

```bash
# 1. Verificar que las delegaciones están importadas
python manage.py shell -c "from apps.products.models import Delegation; print(f'Delegaciones: {Delegation.objects.count()}')"

# 2. Crear y aplicar migraciones
python manage.py makemigrations products
python manage.py migrate products

# 3. Dry run para verificar
python manage.py import_vehicles_safe --dry-run

# 4. Si todo se ve bien, importar
python manage.py import_vehicles_safe

# 5. Verificar resultados
python manage.py shell -c "from apps.products.models import Vehicle; print(f'Vehículos: {Vehicle.objects.count()}')"
```

## 🆘 Solución de Problemas

### Error: "No se encontró delegación con old_id X"
- Verificar que las delegaciones estén importadas
- Revisar que el archivo de delegaciones tenga el ID referenciado

### Error: "duplicate key value violates unique constraint"
- Posible problema con matrículas duplicadas
- Revisar los datos del JSON o ejecutar con dry-run primero

### JSON malformado
- El script intenta corregir errores comunes automáticamente
- Si persiste, revisar el archivo `catalogo.json`

## 📝 Notas Adicionales

- **Preservación de datos**: Los vehículos existentes sin `old_id` no se tocan
- **Reversibilidad**: Puedes ejecutar el comando múltiples veces de forma segura
- **Logging**: Todos los cambios se registran en la consola
- **Performance**: Usa bulk operations para mejor rendimiento

## ✅ Verificación Post-Importación

Después de la importación, verifica:

1. **Conteo de vehículos**: `Vehicle.objects.count()`
2. **Delegaciones asignadas**: Todos los vehículos deben tener delegación
3. **Matrículas**: Revisar las temporales y actualizarlas si es necesario
4. **Precios**: Verificar que los precios por temporada se importaron correctamente 