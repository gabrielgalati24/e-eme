# Comandos de Gestión de Delegaciones

Este directorio contiene comandos de Django para gestionar la importación y limpieza de datos de delegaciones.

## 🔄 Migración de Datos Existentes

**IMPORTANTE**: El sistema ahora usa un campo `old_id` para mantener la compatibilidad con IDs del sistema anterior. Esto permite:
- ✅ **Mantener relaciones** con otros datos que usan los IDs antiguos
- ✅ **No perder delegaciones actuales** en la base de datos
- ✅ **Trazabilidad** entre sistema viejo y nuevo

## Comandos Disponibles

### 1. `import_delegations_from_json.py`
**Propósito**: Importa delegaciones desde un archivo JSON al modelo de Django.

**Características**:
- ✅ **No borra delegaciones existentes** - Usa `update_or_create`
- ✅ **Mantiene los IDs originales** del JSON
- ✅ **Mapea automáticamente** los campos del JSON al modelo actual
- ✅ **Modo dry-run** para probar sin hacer cambios
- ✅ **Conversión automática** de tipos de datos (decimal, boolean)

**Uso**:
```bash
# Importar delegaciones (modo normal)
python manage.py import_delegations_from_json apps/delegation/management/commands/delegaciones_cleaned.json

# Probar sin hacer cambios (modo dry-run)
python manage.py import_delegations_from_json apps/delegation/management/commands/delegaciones_cleaned.json --dry-run
```

**Mapeo de Campos**:
| Campo JSON | Campo Modelo | Conversión |
|------------|--------------|------------|
| `id` | `old_id` | ⭐ **ID original para relaciones** |
| `nombre` | `name` | Directo |
| `localidad` | `location` | Directo |
| `slug` (generado) | `url_amigable` | slugify(nombre) |
| `urlResenaGoogle` | `url_resenas_google` | Directo |
| `ctc_nombre` | `nombre_contacto` | Directo |
| `ctc_telefono` | `telefono` | Directo |
| `ctc_email` | `email` | Directo |
| `email1,email2,email3` | `emails_formularios` | Concatenados con coma |
| `visible` ('s'/'n') | `visible` | Boolean |
| `defecto` (0/1) | `mostrar_por_defecto` | Boolean |
| `comision` | `comision` | Decimal |
| `provincia` (número) | `provincia` | String |

### 2. `fix_json_syntax.py`
**Propósito**: Corrige errores de sintaxis en archivos JSON.

**Uso**:
```bash
# Corregir JSON y guardar como _fixed.json
python manage.py fix_json_syntax apps/delegation/management/commands/delegaciones_cleaned.json

# Especificar archivo de salida
python manage.py fix_json_syntax delegaciones.json --output delegaciones_corregido.json
```

### 3. `clean_delegations_json.py`
**Propósito**: Limpia específicamente el JSON de delegaciones extrayendo objetos válidos.

**Uso**:
```bash
# Limpiar JSON específicamente para delegaciones
python manage.py clean_delegations_json apps/delegation/management/commands/delegaciones_cleaned.json
```

### 4. `import_delegations_safe.py` ⭐ **RECOMENDADO**
**Propósito**: Importa delegaciones manejando JSON problemático con múltiples estrategias de recuperación.

**Características**:
- 🛡️ **Manejo robusto de errores** - Múltiples estrategias de parsing
- 📊 **Salida visual mejorada** - Emojis y resúmenes claros
- 🔧 **Auto-reparación** - Corrige automáticamente JSON problemático
- ⚡ **Fallback manual** - Extrae campos básicos si JSON falla completamente
- 🔄 **Usa old_id** - Guarda el ID original en campo `old_id` para relaciones

**Uso**:
```bash
# Importar con manejo robusto de errores (RECOMENDADO)
python manage.py import_delegations_safe apps/delegation/management/commands/delegaciones_cleaned.json --dry-run

# Importación real
python manage.py import_delegations_safe apps/delegation/management/commands/delegaciones_cleaned.json
```

### 5. `migrate_existing_delegations.py` 🔧 **PARA DATOS EXISTENTES**
**Propósito**: Migra delegaciones que ya existen en la base de datos para asignarles su `old_id` correspondiente.

**Cuándo usar**:
- Cuando ya tienes delegaciones en la base de datos
- Necesitas asignar los `old_id` a delegaciones existentes
- Quieres mantener compatibilidad con relaciones antiguas

**Uso**:
```bash
# Migrar delegaciones existentes (dry-run)
python manage.py migrate_existing_delegations apps/delegation/management/commands/delegaciones_cleaned.json --dry-run

# Migrar delegaciones existentes (real)
python manage.py migrate_existing_delegations apps/delegation/management/commands/delegaciones_cleaned.json

# Usar otro campo para hacer match (por defecto usa 'name')
python manage.py migrate_existing_delegations delegaciones.json --field-match=url_amigable
```

## Proceso Recomendado de Importación

### Opción A: Sistema Nuevo (Sin Delegaciones Existentes) 🚀

#### Paso 1: Probar la Importación Segura (Dry Run)
```bash
python manage.py import_delegations_safe apps/delegation/management/commands/delegaciones_cleaned.json --dry-run
```

#### Paso 2: Importar las Delegaciones
Si todo se ve bien, ejecuta la importación real:
```bash
python manage.py import_delegations_safe apps/delegation/management/commands/delegaciones_cleaned.json
```

### Opción B: Sistema con Delegaciones Existentes 🔄

#### Paso 1: Migrar Delegaciones Existentes (Dry Run)
Primero asigna `old_id` a las delegaciones que ya existen:
```bash
python manage.py migrate_existing_delegations apps/delegation/management/commands/delegaciones_cleaned.json --dry-run
```

#### Paso 2: Migrar Delegaciones Existentes (Real)
```bash
python manage.py migrate_existing_delegations apps/delegation/management/commands/delegaciones_cleaned.json
```

#### Paso 3: Importar Nuevas Delegaciones (Dry Run)
```bash
python manage.py import_delegations_safe apps/delegation/management/commands/delegaciones_cleaned.json --dry-run
```

#### Paso 4: Importar Nuevas Delegaciones (Real)
```bash
python manage.py import_delegations_safe apps/delegation/management/commands/delegaciones_cleaned.json
```

### Opción C: Proceso Manual (si las opciones A y B fallan)

#### Paso 1: Verificar el JSON
Primero, verifica si el JSON tiene errores de sintaxis:
```bash
python manage.py fix_json_syntax apps/delegation/management/commands/delegaciones_cleaned.json
```

#### Paso 2: Probar la Importación (Dry Run)
Prueba la importación sin hacer cambios reales:
```bash
python manage.py import_delegations_from_json apps/delegation/management/commands/delegaciones_cleaned_fixed.json --dry-run
```

#### Paso 3: Importar las Delegaciones
Si todo se ve bien, ejecuta la importación real:
```bash
python manage.py import_delegations_from_json apps/delegation/management/commands/delegaciones_cleaned_fixed.json
```

## Estructura del JSON Esperado

```json
[
  {
    "id": 1,
    "nombre": "Valencia",
    "razon_social": "RO-AL c.b.",
    "cif": "E-97251920",
    "direccion": "c/ Pla de Foios, 24 - B",
    "localidad": "Moncada",
    "provincia": 48,
    "cp": "46113",
    "ctc_nombre": "Fernando Angel Roca Alfonso",
    "ctc_telefono": "651658492",
    "ctc_email": "valencia@e-vans.es",
    "comision": "6.00",
    "email1": "valencia@e-vans.es",
    "email2": "valencia@e-vans.es", 
    "email3": "",
    "visible": "s",
    "defecto": 0,
    "eliminado": 0,
    "urlResenaGoogle": "https://g.page/r/CVQBYbDcEWMFEAg/review"
  }
]
```

## Solución de Problemas

### Error: "JSON decode error"
- Usa `fix_json_syntax.py` para corregir errores de sintaxis
- Verifica que las comillas estén correctamente escapadas en campos HTML

### Error: "Field doesn't exist"
- Verifica que el modelo Delegation tenga todos los campos necesarios
- Algunos campos del JSON pueden no tener equivalente en el modelo actual

### Delegaciones no se crean
- Verifica que el JSON contenga campos `id` y `nombre`
- Usa `--dry-run` para ver qué registros se omiten y por qué

## 🔧 Métodos de Utilidad del Modelo

El modelo `Delegation` incluye métodos para trabajar con `old_id`:

```python
# Buscar delegación por old_id
delegation = Delegation.get_by_old_id(123)

# Obtener old_id de una delegación (alias)
old_id = delegation.legacy_id

# Filtrar por old_id
delegations = Delegation.objects.filter(old_id__in=[1, 2, 3])
```

## Notas Importantes

1. **Campo old_id**: Los comandos ahora guardan el ID original en `old_id` para mantener relaciones
2. **No Destructivo**: No se borran delegaciones existentes, solo se actualizan o crean nuevas
3. **Transaccional**: Toda la importación se ejecuta en una transacción - si algo falla, se revierte todo
4. **Encoding**: Los archivos deben estar en UTF-8
5. **Backup**: Siempre haz backup de tu base de datos antes de importar datos masivos
6. **Relaciones**: Usa `old_id` para mantener relaciones con otros modelos del sistema anterior 