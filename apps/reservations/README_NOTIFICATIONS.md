# Sistema de Notificaciones por Email

Este sistema permite recibir notificaciones por email cuando se crean o modifican reservas en el sistema.

## 🚀 Funcionalidades

### ✅ Notificaciones Automáticas
- **Creación de reservas**: Email automático cuando se crea una nueva reserva
- **Modificación de reservas**: Email automático cuando se modifica una reserva existente
- **Información detallada**: Incluye datos completos de la reserva, cliente, vehículo y delegación

### 📧 Configuración del Email
- **Email único**: Un solo email configurado para todas las notificaciones
- **Configuración persistente**: El email se guarda en la base de datos
- **Validación**: Se valida el formato del email antes de guardarlo

### 🎨 Email con Diseño Profesional
- **HTML responsive**: Diseño moderno y compatible con todos los clientes de email
- **Información estructurada**: Datos organizados de forma clara y legible
- **Estados visuales**: Colores diferentes para cada estado de reserva
- **Información completa**: Precios, fechas, cliente, vehículo, delegación, etc.

## 🔧 Configuración

### 1. Configurar Email de Notificación

#### Opción A: Comando de Management
```bash
# Configurar email de notificación
python manage.py set_notification_email tu-email@ejemplo.com

# Verificar email actual
python manage.py set_notification_email --show
```

#### Opción B: API REST
```bash
# Obtener email actual
GET /api/notification-configs/notification-email/

# Configurar nuevo email
PUT /api/notification-configs/notification-email/
{
    "email": "tu-email@ejemplo.com"
}
```

#### Opción C: Panel de Administración
- Acceder al panel de administración de Django
- Ir a "Configuraciones de Notificaciones"
- Crear o editar la configuración con clave `notification_email`

### 2. Probar el Sistema

```bash
# Probar con email configurado
python manage.py test_notification_email

# Probar con email específico
python manage.py test_notification_email --test-email otro-email@ejemplo.com

# Probar con reserva específica
python manage.py test_notification_email --reservation-id 123
```

## 📋 Información Incluida en las Notificaciones

### Datos de la Reserva
- **Código de reserva**: Identificador único
- **Estado**: Prerreserva, Reserva, Alquiler, Devolución fianza, Anulada
- **Fechas**: Fecha de inicio y fin
- **Precio total**: Incluyendo extras
- **Fianza**: Importe y estado de pago

### Datos del Cliente
- **Nombre completo**: Nombre y apellidos del cliente
- **Email**: Dirección de correo del cliente

### Datos del Vehículo
- **Modelo**: Modelo del vehículo
- **Matrícula**: Placa del vehículo
- **Delegación**: Delegación asociada

### Información Adicional
- **Comentarios**: Comentarios de la reserva (si existen)
- **Fecha de acción**: Cuándo se creó o modificó la reserva
- **Extras**: Total de extras incluidos en la reserva

## 🔍 Endpoints Disponibles

### Configuración de Notificaciones
```
GET  /api/notification-configs/notification-email/     # Obtener email configurado
PUT  /api/notification-configs/notification-email/     # Configurar email
```

### Gestión Completa de Configuraciones
```
GET    /api/notification-configs/                      # Listar configuraciones
POST   /api/notification-configs/                      # Crear configuración
GET    /api/notification-configs/{id}/                 # Obtener configuración
PUT    /api/notification-configs/{id}/                 # Actualizar configuración
DELETE /api/notification-configs/{id}/                 # Eliminar configuración
```

## 📊 Registro de Emails Enviados

Todos los emails de notificación se registran en la tabla `EmailDelegacion` con:
- **Reserva asociada**: Link a la reserva
- **Asunto**: Título del email
- **Contenido**: HTML completo del email
- **Destinatario**: Email al que se envió
- **Estado**: Enviado o Error
- **Mensaje de error**: Si hubo algún problema

## 🛠️ Comandos de Management

### `set_notification_email`
```bash
# Configurar email
python manage.py set_notification_email admin@evans.com

# Verificar configuración actual
python manage.py set_notification_email --show
```

### `test_notification_email`
```bash
# Probar con datos por defecto
python manage.py test_notification_email

# Probar con email específico
python manage.py test_notification_email --test-email test@ejemplo.com

# Probar con reserva específica
python manage.py test_notification_email --reservation-id 123
```

## 🔒 Permisos y Seguridad

### Configuración de Email
- **Lectura**: Cualquier usuario autenticado
- **Escritura**: Solo administradores y super_admin

### Gestión Completa
- **Acceso**: Solo administradores y super_admin
- **Filtros**: Por clave de configuración

## 🚨 Troubleshooting

### Email no se envía
1. **Verificar configuración**: `python manage.py set_notification_email --show`
2. **Probar envío**: `python manage.py test_notification_email`
3. **Revisar logs**: Buscar errores en los logs del servidor
4. **Verificar Resend API**: Comprobar configuración de RESEND_API_KEY

### Email va a spam
1. **Configurar SPF/DKIM**: Configurar registros DNS del dominio
2. **Usar email corporativo**: Evitar emails personales
3. **Configurar remitente**: Usar dominio verificado en Resend

### No se reciben notificaciones
1. **Verificar signal**: Comprobar que el signal está registrado
2. **Revisar logs**: Buscar errores en la consola
3. **Probar manualmente**: Usar comando de prueba
4. **Verificar base de datos**: Comprobar que NotificationConfig existe

## 📝 Ejemplo de Email

```
Asunto: RESERVA CREADA: RES-2024-001

┌─────────────────────────────────────────────────────────┐
│ 🧪 ESTE ES UN EMAIL DE PRUEBA - NOTIFICACIÓN DEL SISTEMA │
└─────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────┐
│              Notificación de Reserva CREADA            │
└─────────────────────────────────────────────────────────┘

Código de Reserva: RES-2024-001
Estado: [Prerreserva]
Cliente: Juan Pérez
Vehículo: Fiat Ducato - 1234ABC
Delegación: Madrid Centro
Fechas: 15/01/2024 - 20/01/2024
Precio Total: 450.00€
Fianza: 200.00€
Fianza Pagada: No
Fecha de creación: 10/01/2024 14:30
```

## 🔄 Flujo de Notificaciones

1. **Creación/Modificación**: Se crea o modifica una reserva
2. **Signal activado**: `send_notification_email_on_reservation_change`
3. **Obtener email**: Se consulta `NotificationConfig.get_notification_email()`
4. **Generar contenido**: Se crea el HTML con toda la información
5. **Enviar email**: Se usa `send_email_with_resend()`
6. **Registrar envío**: Se guarda en `EmailDelegacion`
7. **Log de resultado**: Se registra éxito o error en logs

## 📈 Monitoreo

### Logs a Revisar
- **Consola del servidor**: Mensajes de INFO y ERROR
- **Base de datos**: Tabla `EmailDelegacion` para historial
- **Resend Dashboard**: Estadísticas de envío

### Métricas Importantes
- **Tasa de envío exitoso**: Emails enviados vs errores
- **Tiempo de entrega**: Desde creación hasta recepción
- **Tasa de apertura**: Emails abiertos por destinatarios 