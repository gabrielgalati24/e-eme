# Guía de Importación de Reservas

Esta guía explica cómo importar las reservas desde el archivo `pedidos.json` al sistema Django de forma segura.

## 📋 Prerrequisitos

1. **Delegaciones importadas**: Las delegaciones deben estar importadas con sus `old_id`
2. **Vehículos importados**: Los vehículos deben estar importados con sus `old_id`
3. **Usuarios migrados**: Sistema de usuarios configurado (opcional, puede funcionar sin usuarios específicos)
4. **Migraciones aplicadas**: El modelo `Reservation` debe tener el campo `old_id`

## 🚀 Proceso de Importación

### Paso 1: Aplicar Migraciones

Primero, crea y aplica las migraciones para el nuevo campo `old_id`:

```bash
# Crear la migración
python manage.py makemigrations reservations

# Aplicar las migraciones
python manage.py migrate reservations
```

### Paso 2: Ejecutar Importación (Dry Run)

Siempre ejecuta primero una simulación para verificar qué se va a importar:

```bash
python manage.py import_reservations_safe --dry-run
```

Esto te mostrará:
- Qué reservas se crearían
- Qué reservas se actualizarían
- Qué reservas se omitirían (eliminadas/fechas inválidas)
- Posibles errores antes de hacer cambios reales

### Paso 3: Ejecutar Importación Real

Si el dry run se ve bien, ejecuta la importación real:

```bash
python manage.py import_reservations_safe
```

## 📊 Qué Hace el Script

### Procesamiento de Datos

1. **🚨 Prevención de correos**: Desconecta automáticamente todos los signals de correo durante la migración
2. **Filtrado inteligente**: Omite reservas marcadas como eliminadas o con fechas inválidas
3. **Mapeo de usuarios**: Intenta asociar reservas con usuarios (puede ser None)
4. **Asignación de vehículos**: Mapea cada reserva con un vehículo (requiere implementación específica)
5. **Conversión de estados**: Mapea los estados del sistema anterior a los nuevos:
   - `confirmado + pagado` → **Reserva**
   - `confirmado` → **Prerreserva**
   - `pendiente` → **Prerreserva**
   - `eliminado` → **Anulada**

### 🛡️ Protección contra Correos Masivos

El script incluye **protección automática** contra envío de correos:

- **Desconecta signals**: Desactiva temporalmente todos los signals de correo
- **Flags en False**: Todos los flags de correo se configuran como `False`
- **Reconexión segura**: Reconecta los signals al final, incluso si hay errores

### Campos Mapeados

Del JSON `pedidos.json` al modelo `Reservation`:

| Campo JSON | Campo Django | Descripción |
|------------|--------------|-------------|
| `id` | `old_id` | ID original preservado |
| `id_cliente` | `user` | Usuario asociado (si existe) |
| `fechaInicioReserva` | `start_date` | Fecha de inicio |
| `fechaFinReserva` | `end_date` | Fecha de fin |
| `total_alquiler` | `total_price` | Precio total |
| `total_fianza` | `deposit_amount` | Monto de fianza |
| `observaciones` | `comments` | Comentarios |
| `pedido` | `code` | Código de reserva |
| `pagado` | `deposit_paid` | Estado de pago de fianza |
| `confirmado` | `correo_enviado` | Confirmación enviada |

**🚨 IMPORTANTE - Flags de Correo:**
Todos los campos relacionados con correos se configuran como **`False`** durante la migración:
- `send_update_email` → `False`
- `send_cancel_email` → `False` 
- `send_finish_email` → `False`
- `send_payment_reminder` → `False`
- `correo_enviado` → `False`
- `datos_cliente_enviados` → `False`
- `comentarios_enviados` → `False`

### Validaciones

- **Fechas válidas**: Omite reservas con fechas `0000-00-00` o inválidas
- **Fechas lógicas**: `fecha_inicio` debe ser anterior a `fecha_fin`
- **Reservas eliminadas**: Se omiten automáticamente
- **Vehículo requerido**: Cada reserva debe tener un vehículo asignado
- **🛡️ Sin correos**: Protección automática contra envío de correos masivos

## 🛡️ Protección Específica contra Correos

### Signals Desconectados Automáticamente

Durante la importación, el script desconecta estos signals que normalmente envían correos:

1. **`update_reservation_status_on_payment`**: Envía correos cuando cambia el estado de pago
2. **`send_reservation_update_email`**: Envía correos cuando se actualiza una reserva  
3. **`send_reservation_final_status_email`**: Envía correos cuando una reserva se cancela/finaliza
4. **`cache_previous_status_on_pre_save`**: Signal de apoyo para los anteriores

### Lo Que Verás en el Log

```
⚠️  Desconectando signals de correo automático...
  ✓ Signal de pagos desconectado
  ✓ Signal de email de actualización desconectado  
  ✓ Signal de email de estado final desconectado
  ✓ Signal de pre_save desconectado

[... proceso de importación ...]

🔄 Reconectando signals de correo automático...
  ✓ Signal de pagos reconectado
  ✓ Signal de email de actualización reconectado
  ✓ Signal de email de estado final reconectado
  ✓ Signal de pre_save reconectado
✅ Signals reconectados correctamente
```

### Seguridad Adicional

- **Try/Finally**: Los signals se reconectan SIEMPRE, incluso si hay errores
- **Flags en False**: Doble protección con todos los flags de correo desactivados
- **Sin excepciones**: Los errores de desconexión/reconexión no interrumpen la importación

## 🔧 Opciones del Comando

```bash
# Simulación (recomendado siempre primero)
python manage.py import_reservations_safe --dry-run

# Especificar archivo diferente
python manage.py import_reservations_safe --file ruta/al/archivo.json

# Ambas opciones
python manage.py import_reservations_safe --dry-run --file pedidos_custom.json
```

## 📈 Interpretando los Resultados

Al final verás un resumen como:

```
Resumen de la importación:
- Reservas creadas: 1250
- Reservas actualizadas: 45  
- Reservas omitidas: 320
- Errores: 15
```

### Tipos de Resultado

- **Creadas**: Reservas nuevas agregadas al sistema
- **Actualizadas**: Reservas existentes que se modificaron
- **Omitidas**: Reservas eliminadas o con fechas inválidas
- **Errores**: Problemas durante el procesamiento

## 🚨 Casos Especiales

### Reservas Sin Usuario
- Se permite crear reservas sin usuario asociado (`user = None`)
- Útil para reservas de clientes no registrados

### Mapeo de Vehículos
- **CRÍTICO**: Necesitas implementar `_get_vehicle_for_reservation()`
- Actualmente asigna el primer vehículo disponible como fallback
- Debes modificar esta función según tu lógica de negocio

### Estados de Reserva
- Se mapean automáticamente basado en flags del JSON
- Las reservas eliminadas se marcan como "anulada"
- El estado por defecto es "prerreserva"

### Fechas Problemáticas
- Se omiten reservas con `fechaInicioReserva` o `fechaFinReserva` como `0000-00-00`
- Se valida que la fecha de inicio sea anterior a la de fin

## 🔄 Flujo Completo Recomendado

```bash
# 1. Verificar prerrequisitos
python manage.py shell -c "
from apps.products.models import Vehicle; 
from apps.delegation.models import Delegation;
print(f'Delegaciones: {Delegation.objects.count()}');
print(f'Vehículos: {Vehicle.objects.count()}')
"

# 2. Crear y aplicar migraciones
python manage.py makemigrations reservations
python manage.py migrate reservations

# 3. Dry run para verificar
python manage.py import_reservations_safe --dry-run

# 4. Si todo se ve bien, importar
python manage.py import_reservations_safe

# 5. Verificar resultados
python manage.py shell -c "
from apps.reservations.models import Reservation;
print(f'Reservas: {Reservation.objects.count()}');
print(f'Con old_id: {Reservation.objects.filter(old_id__isnull=False).count()}')
"
```

## 🆘 Solución de Problemas

### Error: "No hay vehículos en el sistema"
- Importa los vehículos primero usando `import_vehicles_safe`
- Verifica que hay vehículos disponibles en la base de datos

### Error: "Fechas inválidas"
- Revisa el formato de fechas en el JSON
- Asegúrate de que no hay fechas `0000-00-00`

### Muchas reservas omitidas
- Normal si hay muchas reservas eliminadas en el sistema anterior
- Revisa el campo `eliminado` en el JSON

### Problemas de mapeo de usuarios
- Por defecto, las reservas se crean sin usuario (`user = None`)
- Implementa `_get_user()` para mapear `id_cliente` a usuarios reales

## ⚙️ Customización Requerida

### 1. Mapeo de Vehículos

Debes modificar la función `_get_vehicle_for_reservation()`:

```python
def _get_vehicle_for_reservation(self, reservation_data):
    # Implementa tu lógica específica aquí
    # Ejemplos:
    
    # Si hay un campo directo:
    # vehicle_id = reservation_data.get('id_vehiculo')
    # return Vehicle.objects.get(old_id=vehicle_id)
    
    # Si se mapea por delegación:
    # delegation_id = reservation_data.get('id_delegacion')
    # delegation = Delegation.objects.get(old_id=delegation_id)
    # return delegation.vehicles.first()
    
    # Tu implementación aquí
    pass
```

### 2. Mapeo de Usuarios

Modifica la función `_get_user()`:

```python
def _get_user(self, id_cliente):
    if not id_cliente or id_cliente == "0":
        return None
    
    # Tu lógica de mapeo aquí
    # Ejemplo:
    # return CustomUser.objects.filter(old_client_id=id_cliente).first()
    pass
```

## 📝 Notas Importantes

- **Preservación de datos**: Las reservas existentes sin `old_id` no se tocan
- **Reversibilidad**: Puedes ejecutar el comando múltiples veces de forma segura
- **Performance**: Usa transacciones para mejor rendimiento
- **Logging**: Todos los cambios se registran en la consola

## ✅ Verificación Post-Importación

Después de la importación, verifica:

1. **Conteo de reservas**: `Reservation.objects.count()`
2. **Reservas con old_id**: `Reservation.objects.filter(old_id__isnull=False).count()`
3. **Estados correctos**: Verificar distribución de estados
4. **Fechas válidas**: Comprobar que no hay fechas problemáticas
5. **Asociaciones**: Verificar que las reservas tienen vehículos asignados

## 🔗 Orden de Importación

**IMPORTANTE:** Ejecuta los scripts en este orden:

1. **Delegaciones** (`import_delegations_safe`)
2. **Vehículos** (`import_vehicles_safe`)  
3. **Usuarios** (si aplica)
4. **Reservas** (`import_reservations_safe`) ← Este script

## 🎯 Próximos Pasos

Después de importar las reservas básicas, considera:

1. **Importar extras de reservas** (si hay datos adicionales)
2. **Importar historial de pagos**
3. **Migrar documentos adjuntos**
4. **Verificar integridad de datos**
5. **Activar correos manualmente** (si es necesario):
   ```python
   # Si quieres activar correos para reservas específicas después
   from apps.reservations.models import Reservation
   
   # Ejemplo: Activar recordatorios de pago para reservas en prerreserva
   Reservation.objects.filter(
       status=Reservation.PRERESERVA,
       old_id__isnull=False
   ).update(send_payment_reminder=True)
   ``` 