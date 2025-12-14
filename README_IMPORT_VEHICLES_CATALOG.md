# Importador de Vehículos desde Catálogo

Este comando importa vehículos desde el archivo `vehiculos_catalogo_todo.json` de forma segura usando `old_id` para evitar duplicados.

## Características

- ✅ **Importación segura**: Usa `old_id` para evitar duplicados
- ✅ **Dry run**: Simula la importación sin guardar cambios
- ✅ **Reporte Excel**: Genera reporte detallado con resultados
- ✅ **Mapeo automático**: Asigna precios y características por defecto según tipo de vehículo
- ✅ **Validación de delegaciones**: Verifica que las delegaciones existan
- ✅ **Manejo de errores**: Continúa la importación aunque algunos vehículos fallen

## Estructura del JSON

El archivo `vehiculos_catalogo_todo.json` debe contener una lista de vehículos con los siguientes campos:

```json
[
  {
    "id": 625,
    "nombre": "Mc4 373",
    "Modelo": "Ford 165CV. CAMAS GEMELAS",
    "precio": null,
    "delegacion": 35,
    "matricula": "0000-AAA",
    "fecha_compra": "2020-03-06T00:00:00.000",
    "kms": null,
    "Potencia1": "140CV",
    "Potencia2": null,
    "annoModelo": 2025,
    "numBastidor": "WJMM1234567890123"
  }
]
```

### Campos del JSON

- **id**: ID único del vehículo (usado como `old_id`)
- **nombre**: Nombre del vehículo (T65, A70, MC4, etc.)
- **Modelo**: Modelo completo del vehículo
- **precio**: Precio de compra
- **delegacion**: ID de la delegación (debe existir con `old_id`)
- **matricula**: Matrícula del vehículo
- **fecha_compra**: Fecha de compra (formato ISO)
- **kms**: Kilómetros (informativo)
- **Potencia1**: Potencia del motor
- **Potencia2**: Potencia adicional
- **annoModelo**: Año del modelo
- **numBastidor**: Número de bastidor

## Uso del Comando

### 1. Simulación (Dry Run)

```bash
python manage.py import_vehicles_catalog --dry-run
```

### 2. Importación Real

```bash
python manage.py import_vehicles_catalog
```

### 3. Especificar archivo personalizado

```bash
python manage.py import_vehicles_catalog --file=ruta/al/archivo.json
```

### 4. Personalizar archivo de salida Excel

```bash
python manage.py import_vehicles_catalog --output-excel=mi_reporte.xlsx
```

### 5. Comando completo con todas las opciones

```bash
python manage.py import_vehicles_catalog \
  --file=apps/products/management/commands/vehiculos_catalogo_todo.json \
  --output-excel=reporte_vehiculos_$(date +%Y%m%d).xlsx \
  --dry-run
```

## Características Automáticas

### Mapeo de Precios por Tipo de Vehículo

El comando asigna precios automáticamente según el tipo de vehículo:

#### Furgonetas (MC4, GLAMYS)
- Temporada Reducida: €35.00
- Temporada Baja: €45.00
- Temporada Media: €60.00
- Temporada Media-Alta: €75.00
- Temporada Alta: €90.00

#### Autocaravanas (A70, T67, T68, T69, T65, T60)
- Temporada Reducida: €45.00
- Temporada Baja: €60.00
- Temporada Media: €80.00
- Temporada Media-Alta: €100.00
- Temporada Alta: €120.00

### Capacidades por Tipo

- **Furgonetas**: 2 personas dormir, 2 comer, 4 viajar
- **Autocaravanas**: 4 personas dormir, 4 comer, 4 viajar

### Características por Defecto

- Aire acondicionado: Sí
- Ordenador de a bordo: Sí
- Radio: Sí
- Espejos eléctricos: Sí
- Control de crucero: Sí
- Cámaras traseras: No
- Sensores de aparcamiento: Sí
- Panel solar: No

## Reporte Excel

El comando genera un archivo Excel con dos hojas:

### Hoja 1: Vehículos Importados
- Acción realizada (CREADO/ACTUALIZADO)
- Datos del vehículo
- Información de delegación
- Precios asignados

### Hoja 2: Errores y Omitidos
- Vehículos que fallaron
- Motivo del error
- Detalles específicos

## Prerequisitos

1. **Delegaciones**: Las delegaciones deben existir en la base de datos con sus respectivos `old_id`
2. **Archivo JSON**: El archivo debe estar en el formato correcto
3. **Permisos**: El usuario debe tener permisos para crear/actualizar vehículos

## Ejemplos de Uso

### Importar vehículos nuevos

```bash
# Primero hacer dry run para verificar
python manage.py import_vehicles_catalog --dry-run

# Si todo está bien, importar
python manage.py import_vehicles_catalog
```

### Actualizar vehículos existentes

Si ejecutas el comando con vehículos que ya existen (mismo `old_id`), se actualizarán automáticamente.

### Manejo de Errores

El comando continúa ejecutándose aunque algunos vehículos fallen. Los errores se registran en:
- Consola (durante la ejecución)
- Archivo Excel (hoja "Errores y Omitidos")

## Notas Importantes

- ⚠️ **Matrículas temporales**: Si una matrícula está vacía o empieza con "000", se asigna una temporal
- ⚠️ **Delegaciones**: Si una delegación no existe, el vehículo se omite
- ⚠️ **Validación**: El comando valida fechas y precios automáticamente
- ⚠️ **Transacciones**: Todo se ejecuta en una transacción (todo o nada)

## Solución de Problemas

### Error: "Delegación no encontrada"
```
Omitiendo vehículo ID 625 (delegación 35 no encontrada)
```
**Solución**: Verifica que la delegación con `old_id=35` exista en la base de datos.

### Error: "Matrícula duplicada"
```
Error procesando vehículo ID 625: Vehicle with this License plate already exists
```
**Solución**: Cambia la matrícula en el JSON o elimina el vehículo duplicado.

### Error: "Archivo JSON malformado"
```
Error al parsear JSON: Expecting ',' delimiter
```
**Solución**: Verifica que el JSON tenga la sintaxis correcta.

## Comando de Ejemplo Completo

```bash
#!/bin/bash
# Importar vehículos con reporte timestamped

FECHA=$(date +%Y%m%d_%H%M%S)
REPORTE="reporte_vehiculos_${FECHA}.xlsx"

echo "🚀 Iniciando importación de vehículos..."
echo "📁 Archivo: vehiculos_catalogo_todo.json"
echo "📊 Reporte: $REPORTE"

# Dry run primero
echo "🔍 Ejecutando simulación..."
python manage.py import_vehicles_catalog --dry-run --output-excel="dry_run_${REPORTE}"

# Preguntar si continuar
read -p "¿Continuar con la importación real? (y/N): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "✅ Ejecutando importación real..."
    python manage.py import_vehicles_catalog --output-excel="$REPORTE"
    echo "🎉 Importación completada! Revisa el archivo: $REPORTE"
else
    echo "❌ Importación cancelada."
fi
```

## Opciones Avanzadas

### Análisis de Delegaciones Faltantes

Antes de importar, puedes analizar qué delegaciones faltan en tu base de datos:

```bash
python manage.py import_vehicles_catalog --analyze-delegations
```

Esta opción te mostrará:
- 📊 **Estadísticas generales**: Cuántos vehículos se pueden importar vs. cuántos faltan
- ✅ **Delegaciones disponibles**: Delegaciones que existen en tu BD con sus `old_id`
- ❌ **Delegaciones faltantes**: Delegaciones referenciadas en el JSON pero no disponibles
- 💡 **Recomendaciones**: Comandos sugeridos para resolver el problema

### Delegación por Defecto

Si tienes muchos vehículos con delegaciones faltantes, puedes asignarlos todos a una delegación por defecto:

```bash
# Usar delegación ID 31 como por defecto
python manage.py import_vehicles_catalog --default-delegation-id=31

# Combinar con dry run para probar
python manage.py import_vehicles_catalog --dry-run --default-delegation-id=31
```

### Debug de Delegaciones

Para obtener información detallada sobre las delegaciones durante la importación:

```bash
python manage.py import_vehicles_catalog --debug-delegations
```

### Saltar Delegaciones Faltantes

Para continuar la importación omitiendo vehículos con delegaciones faltantes:

```bash
python manage.py import_vehicles_catalog --skip-missing-delegations
```

### Combinando Opciones

```bash
# Análisis completo + delegación por defecto + dry run
python manage.py import_vehicles_catalog \
  --analyze-delegations

# Después de análisis, importar con delegación por defecto
python manage.py import_vehicles_catalog \
  --default-delegation-id=31 \
  --dry-run \
  --output-excel=test_import.xlsx

# Importación final
python manage.py import_vehicles_catalog \
  --default-delegation-id=31 \
  --output-excel=final_import.xlsx
```

## Flujo de Trabajo Recomendado

1. **Análisis inicial**:
   ```bash
   python manage.py import_vehicles_catalog --analyze-delegations
   ```

2. **Prueba con delegación por defecto**:
   ```bash
   python manage.py import_vehicles_catalog --dry-run --default-delegation-id=XX
   ```

3. **Importación final**:
   ```bash
   python manage.py import_vehicles_catalog --default-delegation-id=XX
   ```

Donde `XX` es el ID de la delegación sugerida en el análisis. 