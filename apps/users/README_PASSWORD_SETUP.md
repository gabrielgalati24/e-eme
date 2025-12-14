# 🔐 Sistema de Configuración de Contraseñas para Usuarios Migrados

## 📋 Descripción General

Este sistema permite a los usuarios migrados desde el sistema anterior configurar nuevas contraseñas de manera segura. Cuando un usuario migrado intenta hacer login, se le envía automáticamente un correo electrónico con instrucciones para crear una nueva contraseña.

## 🎯 Características Principales

- **Detección automática**: El sistema detecta automáticamente cuando un usuario migrado intenta hacer login
- **Envío de correos**: Se envía un correo electrónico con un enlace seguro para configurar la contraseña
- **Tokens seguros**: Utiliza tokens criptográficos con tiempo de expiración
- **Validación robusta**: Validación completa de contraseñas y tokens
- **Estadísticas**: Comando para ver el progreso de migración
- **Recordatorios**: Posibilidad de enviar recordatorios masivos

## 🔄 Flujo de Funcionamiento

### 1. Intento de Login
```
Usuario migrado intenta hacer login
     ↓
Sistema detecta: is_old_user=True && password_is_migrated=False
     ↓
Se envía email con enlace de configuración (independientemente de si la contraseña es correcta)
     ↓
Usuario recibe error con mensaje explicativo
```

### 2. Configuración de Contraseña
```
Usuario hace clic en enlace del email
     ↓
Se valida token y usuario
     ↓
Usuario ingresa nueva contraseña
     ↓
Sistema actualiza: password_is_migrated=True
     ↓
Usuario puede hacer login normalmente
```

## 🛠️ Endpoints de la API

### 1. Login de Usuario (Modificado)
```
POST /api/auth/login/
```
**Comportamiento modificado:**
- Si el usuario es migrado y no ha configurado contraseña, devuelve error específico
- Se envía automáticamente email de configuración (independientemente de si la contraseña es correcta)

**Respuesta para usuario migrado:**
```json
{
  "password_setup_required": true,
  "message": "Se ha enviado un correo electrónico con instrucciones para configurar tu nueva contraseña.",
  "detail": "Como usuario migrado, necesitas crear una nueva contraseña para mayor seguridad."
}
```

### 2. Solicitar Configuración de Contraseña
```
POST /api/users/password-setup/request/
```
**Payload:**
```json
{
  "email": "usuario@ejemplo.com"
}
```

**Respuesta exitosa:**
```json
{
  "message": "Se ha enviado un correo electrónico con instrucciones para configurar tu contraseña.",
  "detail": "Revisa tu bandeja de entrada y sigue las instrucciones."
}
```

### 3. Verificar Estado del Token
```
GET /api/users/password-setup/status/{uid}/{token}/
```

**Respuesta exitosa:**
```json
{
  "valid": true,
  "user_email": "usuario@ejemplo.com",
  "user_name": "Juan Pérez"
}
```

### 4. Confirmar Nueva Contraseña
```
POST /api/users/password-setup/confirm/
```
**Payload:**
```json
{
  "uid": "MQ",
  "token": "c4u-b8b4c89e8d4f9a8b7c6d",
  "new_password": "nuevaPassword123",
  "confirm_password": "nuevaPassword123"
}
```

**Respuesta exitosa:**
```json
{
  "message": "Contraseña configurada exitosamente.",
  "detail": "Ya puedes iniciar sesión con tu nueva contraseña."
}
```

## 📧 Templates de Email

### Ubicación
```
e-vans-backend/utils/templates/emails/
├── password_setup.html    # Template HTML
└── password_setup.txt     # Template texto plano
```

### Variables disponibles
- `{{ user.first_name }}` - Nombre del usuario
- `{{ user.email }}` - Email del usuario
- `{{ reset_url }}` - URL para configurar contraseña
- `{{ site_name }}` - Nombre del sitio (configurado en settings)

## 🔧 Configuración

### Settings requeridos
```python
# settings.py

# URL del frontend para los enlaces de email
FRONTEND_URL = 'https://tu-frontend.com'

# Nombre del sitio
SITE_NAME = 'E-Vans'

# Configuración de email
DEFAULT_FROM_EMAIL = 'noreply@e-vans.es'
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.gmail.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = 'tu-email@gmail.com'
EMAIL_HOST_PASSWORD = 'tu-password'
```

## 🖥️ Comandos de Management

### Ver Estadísticas
```bash
# Estadísticas básicas
python manage.py migration_stats

# Estadísticas detalladas por rol
python manage.py migration_stats --detailed

# Solo usuarios pendientes
python manage.py migration_stats --pending-only

# Enviar recordatorios masivos
python manage.py migration_stats --send-reminders
```

### Ejemplo de salida:
```
=== ESTADÍSTICAS DE MIGRACIÓN DE USUARIOS ===
Total de usuarios: 1250
Usuarios migrados: 890
Usuarios configurados: 652
Usuarios pendientes: 238
Tasa de configuración: 73.3%
```

## 🛡️ Decoradores Disponibles

### 1. `@migrated_user_required`
Permite acceso solo a usuarios migrados.

### 2. `@password_setup_required`
Redirige a configuración de contraseña si es necesario.

### 3. `@role_required(role)`
Verifica rol específico del usuario.

### 4. `@any_role_required(*roles)`
Permite múltiples roles.

### 5. `@delegation_access_required`
Acceso para delegaciones y administradores.

## 📊 Modelo de Datos

### Campos añadidos a CustomUser
```python
is_old_user = models.BooleanField(
    default=False, 
    help_text="Indica si el usuario proviene del sistema anterior"
)

password_is_migrated = models.BooleanField(
    default=True,
    help_text="Indica si el usuario ha configurado su nueva contraseña"
)
```

### Estados posibles
| is_old_user | password_is_migrated | Estado |
|-------------|---------------------|--------|
| False | True | Usuario normal |
| True | False | **Usuario migrado pendiente** |
| True | True | Usuario migrado configurado |

## 🧪 Tests

### Ejecutar tests
```bash
python manage.py test apps.users.tests
```

### Cobertura de tests
- ✅ Login de usuarios migrados
- ✅ Solicitud de configuración de contraseña
- ✅ Verificación de tokens
- ✅ Confirmación de nueva contraseña
- ✅ Validación de formularios
- ✅ Envío de correos electrónicos

## 🔒 Seguridad

### Medidas implementadas
1. **Tokens seguros**: Uso de `default_token_generator` de Django
2. **Expiración**: Los tokens expiran en 24 horas
3. **Uso único**: Cada token solo puede usarse una vez
4. **Validación robusta**: Múltiples capas de validación
5. **Logging**: Registro de errores para auditoría

### Validaciones
- Email debe existir en el sistema
- Usuario debe ser migrado (`is_old_user=True`)
- Usuario no debe haber configurado contraseña ya
- Token debe ser válido y no expirado
- Contraseñas deben coincidir y cumplir requisitos

## 🐛 Troubleshooting

### Problemas comunes

#### 1. Emails no se envían
```bash
# Verificar configuración de email
python manage.py shell
>>> from django.core.mail import send_mail
>>> send_mail('Test', 'Test message', 'from@example.com', ['to@example.com'])
```

#### 2. Templates no se encuentran
Verificar que existan:
- `e-vans-backend/utils/templates/emails/password_setup.html`
- `e-vans-backend/utils/templates/emails/password_setup.txt`

#### 3. Tokens inválidos
Los tokens expiran en 24 horas. Generar nuevo enlace:
```bash
python manage.py migration_stats --send-reminders
```

#### 4. Usuario no puede hacer login
Verificar estado del usuario:
```python
from apps.users.models import CustomUser
user = CustomUser.objects.get(email='usuario@ejemplo.com')
print(f"is_old_user: {user.is_old_user}")
print(f"password_is_migrated: {user.password_is_migrated}")
```

## 🔄 Ejemplo de Uso Completo

### 1. Usuario migrado intenta hacer login
```bash
curl -X POST http://localhost:8000/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"email": "migrado@ejemplo.com", "password": "tempPassword123"}'
```

**Respuesta:**
```json
{
  "password_setup_required": true,
  "message": "Se ha enviado un correo electrónico con instrucciones..."
}
```

### 2. Usuario recibe email y verifica enlace
```bash
curl -X GET http://localhost:8000/api/users/password-setup/status/MQ/c4u-b8b4c89e8d4f9a8b7c6d/
```

### 3. Usuario configura nueva contraseña
```bash
curl -X POST http://localhost:8000/api/users/password-setup/confirm/ \
  -H "Content-Type: application/json" \
  -d '{
    "uid": "MQ",
    "token": "c4u-b8b4c89e8d4f9a8b7c6d",
    "new_password": "nuevaPassword123",
    "confirm_password": "nuevaPassword123"
  }'
```

### 4. Usuario puede hacer login normalmente
```bash
curl -X POST http://localhost:8000/api/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"email": "migrado@ejemplo.com", "password": "nuevaPassword123"}'
```

## 📈 Monitoreo

### Métricas importantes
- Tasa de configuración de contraseñas
- Tiempo promedio para configurar contraseña
- Usuarios pendientes por delegación
- Errores de envío de email

### Comandos útiles
```bash
# Ver progreso general
python manage.py migration_stats

# Usuarios pendientes por delegación
python manage.py migration_stats --detailed

# Enviar recordatorios semanales
python manage.py migration_stats --send-reminders
```

## 🎨 Personalización

### Personalizar templates de email
Editar archivos en `e-vans-backend/utils/templates/emails/`

### Personalizar validaciones
Modificar `PasswordSetupConfirmSerializer` en `serializers.py`

### Personalizar URLs de frontend
Configurar `FRONTEND_URL` en settings.py

---

## 📞 Soporte

Si tienes problemas con esta funcionalidad:

1. Revisa los logs de Django
2. Ejecuta los tests: `python manage.py test apps.users.tests`
3. Verifica la configuración de email
4. Consulta las estadísticas: `python manage.py migration_stats`

¡La funcionalidad está lista para producción! 🚀 