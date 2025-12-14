# Importador de Usuarios desde clientes.json

Este comando importa usuarios desde el archivo `clientes.json` de forma segura usando `old_id` para evitar duplicados y permitir actualizaciones.

## Características

- ✅ **Importación segura**: Usa `old_id` para evitar duplicados
- ✅ **Crear y actualizar**: Puede crear nuevos usuarios y actualizar existentes
- ✅ **Dry run**: Simula la importación sin guardar cambios
- ✅ **Reporte Excel**: Genera reporte detallado con resultados
- ✅ **Manejo de conflictos**: Detecta y resuelve conflictos entre email y old_id
- ✅ **Transaccional**: Todo en una transacción (todo o nada)

## Estructura del JSON

El archivo `clientes.json` debe contener una lista de usuarios con los siguientes campos:

```json
[
  {
    "user_id": 1,
    "nombre": "Marcelino",
    "apellido1": "Elósegui Gutiérrez",
    "apellido2": "",
    "email": "carroceriasmome@telefonica.net",
    "telefono": "669338401",
    "direccion": "Calle Ejemplo 123",
    "username": "romanamor",
    "eliminado": 0
  }
]
```

### Campos del JSON

- **user_id**: ID único del usuario (usado como `old_id`)
- **nombre**: Nombre del usuario
- **apellido1**: Primer apellido
- **apellido2**: Segundo apellido (opcional)
- **email**: Email del usuario (debe ser único)
- **telefono**: Teléfono del usuario
- **direccion**: Dirección del usuario
- **username**: Nombre de usuario (opcional)

## Comandos Disponibles

### 1. Simulación (Dry Run)

```bash
python manage.py import_users_from_json --dry-run
```

### 2. Importación Real

```bash
python manage.py import_users_from_json
```

### 3. Especificar archivo personalizado

```bash
python manage.py import_users_from_json --file=ruta/al/archivo.json
```

### 4. Omitir usuarios existentes

```bash
python manage.py import_users_from_json --skip-existing
```

### 5. Personalizar archivo de salida Excel

```bash
python manage.py import_users_from_json --output-excel=mi_reporte.xlsx
```

### 6. Procesar solo un número limitado (debugging)

```bash
python manage.py import_users_from_json --limit=100 --dry-run
```

### 7. Comando completo con todas las opciones

```bash
python manage.py import_users_from_json \
  --file=apps/users/management/commands/clientes.json \
  --output-excel=reporte_usuarios_$(date +%Y%m%d).xlsx \
  --dry-run
```

## Lógica de Importación

### Casos de Uso

1. **Usuario nuevo**: No existe por email ni old_id → **Se crea**
2. **Usuario existente por email**: Existe por email, no tiene old_id → **Se actualiza y asigna old_id**
3. **Usuario existente por old_id**: Existe por old_id, email diferente → **Se actualiza email**
4. **Usuario existente por ambos**: Existe por email y old_id (mismo usuario) → **Se actualiza**
5. **Conflicto**: Email y old_id apuntan a usuarios diferentes → **Error**

### Campos Mapeados

| Campo JSON | Campo Modelo | Descripción |
|------------|--------------|-------------|
| `user_id` | `old_id` | ID original del sistema anterior |
| `email` | `email` | Email del usuario (único) |
| `nombre` | `first_name` | Nombre del usuario |
| `apellido1` + `apellido2` | `last_name` | Apellidos combinados |
| `telefono` | `telefono` | Teléfono del usuario |
| `direccion` | `direccion` | Dirección del usuario |
| `username` | `username` | Nombre de usuario |

### Valores por Defecto

- **role**: `CustomUser.CUSTOMER`
- **password**: `eVansPassword2024!` (temporal)
- **password_is_migrated**: `False`
- **is_old_user**: `True` (marca como usuario del sistema anterior)
- **is_active**: `True`

## Reporte Excel

El comando genera un archivo Excel con dos hojas:

### Hoja 1: Usuarios Importados
- Acción realizada (CREADO/ACTUALIZADO)
- Old ID y Django ID
- Datos del usuario
- Email, nombre, apellidos, teléfono

### Hoja 2: Errores y Omitidos
- Usuarios que fallaron
- Motivo del error
- Detalles específicos del error

## Ejemplos de Uso

### Flujo Recomendado

```bash
# 1. Primero hacer dry run para verificar
python manage.py import_users_from_json --dry-run

# 2. Si todo está bien, importar
python manage.py import_users_from_json

# 3. Verificar el reporte Excel generado
```

### Importar solo usuarios nuevos

```bash
python manage.py import_users_from_json --skip-existing
```

### Usar archivo personalizado

```bash
python manage.py import_users_from_json --file=mi_archivo_usuarios.json
```

## Manejo de Errores

El comando maneja varios tipos de errores:

- **Usuario sin user_id**: Se omite
- **Usuario sin email**: Se omite
- **Email duplicado**: Se actualiza usuario existente
- **Conflicto old_id/email**: Error detallado
- **Error de integridad**: Error en base de datos

Todos los errores se registran en:
- Consola (durante la ejecución)
- Archivo Excel (hoja "Errores y Omitidos")

## Solución de Problemas

### Error: "Usuario sin user_id"
```
Error procesando usuario ID Desconocido: Usuario sin user_id
```
**Solución**: Verifica que todos los usuarios en el JSON tengan el campo `user_id`.

### Error: "Conflicto: email X y old_id Y apuntan a usuarios diferentes"
```
Conflicto: email test@test.com y old_id 123 apuntan a usuarios diferentes
```
**Solución**: Esto indica que hay un usuario con el email pero otro usuario con el old_id. Revisa los datos y resuelve el conflicto manualmente.

### Error: "Error de integridad al crear usuario"
```
Error de integridad al crear usuario: UNIQUE constraint failed
```
**Solución**: Puede haber un campo único duplicado (como username). Revisa los datos del JSON.

### Error: "An error occurred in the current transaction"
```
An error occurred in the current transaction. You can't execute queries until the end of the 'atomic' block.
```
**Solución**: Este error se ha resuelto en la versión actual del comando. El script ahora usa savepoints individuales para cada usuario, evitando que un error bloquee todo el procesamiento.

### Consejos de Debugging
- Usa `--limit=50` para procesar solo los primeros 50 usuarios y identificar problemas
- Usa `--dry-run` siempre primero para verificar el resultado
- Los errores detallados se muestran en la consola y en el Excel
- Si hay muchos errores similares, revisa la estructura del JSON

## Comandos Relacionados

### Actualizar old_id en usuarios existentes
Si ya tienes usuarios en la base de datos y quieres asignarles su old_id:

```bash
python manage.py update_user_old_id
```

### Verificar usuarios importados
Para verificar que los usuarios se importaron correctamente:

```bash
python manage.py shell
>>> from apps.users.models import CustomUser
>>> CustomUser.objects.filter(old_id__isnull=False).count()
>>> CustomUser.objects.filter(password_is_migrated=False).count()
>>> CustomUser.objects.filter(is_old_user=True).count()  # Usuarios del sistema anterior
>>> CustomUser.objects.filter(is_old_user=False).count()  # Usuarios nuevos del sistema actual
```

## Seguridad

- **Contraseña temporal**: Todos los usuarios importados tienen la contraseña `eVansPassword2024!`
- **password_is_migrated**: Marcado como `False` para forzar cambio de contraseña
- **is_active**: Usuarios activos por defecto
- **role**: Todos los usuarios importados son `CUSTOMER`

## Notas Importantes

- ⚠️ **Contraseña temporal**: Los usuarios deben cambiar su contraseña en el primer login
- ⚠️ **Transaccional**: Si hay un error grave, todos los cambios se revierten
- ⚠️ **Backup**: Siempre haz backup de tu base de datos antes de importar datos masivos
- ⚠️ **Dry run**: Siempre ejecuta dry run primero para verificar el resultado

## Ejemplo de Script Completo

```bash
#!/bin/bash
# Importar usuarios con reporte timestamped

FECHA=$(date +%Y%m%d_%H%M%S)
REPORTE="reporte_usuarios_${FECHA}.xlsx"

echo "🚀 Iniciando importación de usuarios..."
echo "📁 Archivo: clientes.json"
echo "📊 Reporte: $REPORTE"

# Dry run primero
echo "🔍 Ejecutando simulación..."
python manage.py import_users_from_json --dry-run --output-excel="dry_run_${REPORTE}"

# Preguntar si continuar
read -p "¿Continuar con la importación real? (y/N): " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "✅ Ejecutando importación real..."
    python manage.py import_users_from_json --output-excel="$REPORTE"
    echo "🎉 Importación completada! Revisa el archivo: $REPORTE"
else
    echo "❌ Importación cancelada."
fi
``` 