# Cambios para Migración de Reservas - Fechas Anteriores

## 📋 Resumen de Cambios

Se han realizado las siguientes modificaciones para permitir la importación de reservas con fechas anteriores y mejorar el reporte de errores:

## 🔧 Cambios en `import_reservations_with_user.py`

### 1. Eliminación de Restricción de Fechas Anteriores a 2022
- **Antes**: Las reservas con fechas anteriores a 2022 se omitían automáticamente
- **Ahora**: Se pueden importar reservas de cualquier año
- **Línea afectada**: Se eliminó el filtro `if fecha_inicio.year < 2022`

### 2. Ampliación del Rango de Fechas Válidas
- **Antes**: Solo se aceptaban fechas entre 2000-2030
- **Ahora**: Se aceptan fechas entre 1900-2050
- **Método afectado**: `_parse_date()`

### 3. Sistema de Errores Detallados
- **Agregado**: Lista `error_details` para capturar errores específicos
- **Mejora**: Resumen detallado de errores al final con:
  - Lista numerada de todos los errores
  - Clasificación por tipo de error
  - Estadísticas de errores agrupadas

### 4. Tipos de Errores Clasificados
- **Sin delegación**: Vehículos/reservas sin delegación asignada
- **No encontrado**: Elementos no encontrados en la base de datos
- **Error de fecha**: Problemas con formato o validación de fechas
- **Error de usuario**: Problemas con asignación de usuarios
- **Otro**: Errores no clasificados

### 5. Generación de Reporte Excel
- **Nuevo**: Se genera automáticamente un archivo Excel con dos hojas
- **Hoja 1**: "Reservas Exitosas" - Todas las reservas importadas correctamente
- **Hoja 2**: "Reservas Fallidas" - Reservas que fallaron con detalle del error
- **Formato**: Colores diferenciados, encabezados en negrita, columnas auto-ajustadas
- **Nombre por defecto**: `reporte_importacion_reservas.xlsx`

## 🔧 Cambios en `models.py`

### 1. Deshabilitación de Validación de Fechas Pasadas
- **Comentadas**: Validaciones que impedían fechas anteriores a hoy
- **Método afectado**: `Reservation.clean()`
- **Razón**: Permitir migración de datos históricos

## 🚀 Uso del Script Actualizado

```bash
# Dry run para ver qué se importaría
python manage.py import_reservations_with_user --dry-run

# Importación real
python manage.py import_reservations_with_user

# Con archivos personalizados y Excel personalizado
python manage.py import_reservations_with_user \
    --pedidos-file ruta/al/pedidos.json \
    --lineapedido-file ruta/al/lineapedido.json \
    --user-email admin@ejemplo.com \
    --excel-output mi_reporte_personalizado.xlsx
```

## 📊 Ejemplo de Salida con Errores Detallados

```
Resumen de la importación:
- Reservas creadas: 150
- Reservas actualizadas: 25
- Reservas omitidas: 10
- Errores: 5

❌ ERRORES DETALLADOS (5 errores):
  1. Reserva ID 141: Vehículo ID 141 sin delegación
  2. Reserva ID 142: Vehículo ID 142 sin delegación
  3. Reserva ID 148: Vehículo ID 148 sin delegación
  4. Reserva ID 149: Vehículo ID 149 sin delegación
  5. Reserva ID 152: Vehículo ID 152 sin delegación

📈 Estadísticas de errores:
  - Sin delegación: 5 errores

📊 Generando reporte Excel: reporte_importacion_reservas.xlsx
✅ Reporte Excel generado: reporte_importacion_reservas.xlsx
  - Reservas exitosas: 150
  - Reservas fallidas: 15
```

## 📊 Estructura del Reporte Excel

### Hoja "Reservas Exitosas" (Verde)
- **ID Original**: ID de la reserva en el sistema anterior
- **Código Pedido**: Código original del pedido
- **Código Generado**: Nuevo código generado por Django
- **Estado**: Creada/Actualizada/DRY RUN
- **Fechas**: Inicio y fin de la reserva
- **Precios**: Total alquiler y fianza
- **Flags**: Confirmado/Pagado (Sí/No)
- **Asignación**: Vehículo y delegación
- **Observaciones**: Comentarios originales

### Hoja "Reservas Fallidas" (Rojo)
- **Mismos campos** que la hoja exitosa
- **Campo ERROR**: Descripción detallada del problema
- **Estado**: Error/Omitida
- **Columna ERROR más ancha** para mejor legibilidad

## ⚠️ Consideraciones Importantes

1. **Fechas Históricas**: El script ahora permite importar reservas muy antiguas
2. **Validaciones Deshabilitadas**: Las validaciones de fechas pasadas están comentadas temporalmente
3. **Errores de Delegación**: Los errores más comunes son vehículos sin delegación asignada
4. **Transaccional**: Si hay errores críticos, todo el proceso se revierte
5. **Reporte Excel**: Se genera automáticamente en cada ejecución (dry-run o real)

## 🔄 Restaurar Validaciones (Post-Migración)

Después de completar la migración, se recomienda:

1. **Descomentar las validaciones de fechas** en `models.py`
2. **Revisar y corregir** los vehículos sin delegación
3. **Verificar** que todas las reservas importadas son correctas

```python
# En models.py - Descomentar después de la migración:
if self.start_date < timezone.now().date():
    raise ValidationError({
        "start_date": "La fecha de inicio no puede ser en el pasado."
    })
``` 