# Funcionalidad de Archivado de Delegaciones

## Descripción

Se ha implementado un sistema de archivado para las delegaciones que permite "ocultar delegaciones sin eliminarlas completamente de la base de datos. Las delegaciones archivadas no aparecen en los endpoints por defecto, pero se pueden recuperar.

## Campos Agregados

- `is_archived`: Boolean que indica si la delegación está archivada (default: False)
- `archived_at`: DateTime que registra cuándo se archivó la delegación

## Endpoints Disponibles

### 1. Obtener Delegaciones (con filtro de archivado)

**GET** `/api/delegations/`

**Parámetros de query:**
- `show_archived=true`: Incluye delegaciones archivadas en la respuesta
- `show_archived=false` o sin parámetro: Solo muestra delegaciones activas (por defecto)

**Ejemplos:**
```bash
# Solo delegaciones activas (por defecto)
GET /api/delegations/

# Incluir delegaciones archivadas
GET /api/delegations/?show_archived=true
```

### 2. Archivar una Delegación

**POST** `/api/delegations/{id}/archive/`

Archiva una delegación específica.

**Ejemplo:**
```bash
POST /api/delegations/1chive/
```

**Respuesta:**
```json
[object Object]    id": 1 Delegación Madrid",
is_archived: true,
  archived_at: 22411510,
    // ... otros campos
}
```

### 3archivar una Delegación

**POST** `/api/delegations/{id}/unarchive/`

Desarchiva una delegación específica.

**Ejemplo:**
```bash
POST /api/delegations/1unarchive/
```

**Respuesta:**
```json
[object Object]    id": 1 Delegación Madrid",
is_archived:false,
archived_at: null,
    // ... otros campos
}
```

### 4. Obtener Solo Delegaciones Archivadas

**GET** `/api/delegations/archived/`

Obtiene únicamente las delegaciones que están archivadas.

**Ejemplo:**
```bash
GET /api/delegations/archived/
```

**Respuesta:**
```json
   [object Object]
        id: 1 name": Delegación Archivada,
    is_archived: true,
      archived_at:202410300      // ... otros campos
    }
]
```

## Comportamiento por Defecto

- **Todos los endpoints** por defecto **NO incluyen** delegaciones archivadas
- Para ver delegaciones archivadas, debes usar el parámetro `show_archived=true`
- Las delegaciones archivadas mantienen todas sus relaciones y datos
- Se puede desarchivar en cualquier momento

## Casos de Uso
1elegaciones temporales**: Archivar delegaciones que no están operativas temporalmente2**Delegaciones cerradas**: Archivar delegaciones que ya no operan pero mantener historial
3. **Limpieza de interfaz**: Ocultar delegaciones sin eliminarlas completamente4 **Recuperación**: Poder recuperar delegaciones archivadas si es necesario

## Permisos

- Cualquier usuario autenticado puede archivar/desarchivar delegaciones
- Los endpoints de archivado requieren autenticación

## Migración

Para aplicar los cambios a la base de datos:

```bash
python manage.py makemigrations delegation
python manage.py migrate
``` 