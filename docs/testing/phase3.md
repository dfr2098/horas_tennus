# Fase 3 · Identidad y directorio · 0003

Alcance local. Este módulo ofrece una API JSON para la futura interfaz web. El registro de asistencia mediante mensajería mantiene su propio flujo de vinculación para una fase posterior.

## Puesta en marcha

1. Seguir el [README](../../README.md). Preservar DATA_KEY e INDEX_KEY en una copia segura separada de la base antes de dar altas. La primera protege CURP y semillas TOTP, la segunda permite detectar CURP repetidas por empresa. Sustituirlas sin migración impediría recuperar datos o localizar personas. Las claves hexadecimales son de 32 bytes.
2. Ejecutar `make empresa` desde una terminal privada con acceso a Docker. En Windows usar `python hora.py empresa`. Introducir la razón social, RFC, login en minúsculas y contraseña de 15 a 128 caracteres. Registrar el secreto en un autenticador TOTP de 6 dígitos con periodo de 30 segundos. Validar el código y conservar el UUID de empresa. La tecla de confirmación consume ese código, esperar el siguiente para iniciar sesión. No registrar la pantalla. Cada ejecución completa crea una nueva empresa.
3. La API escucha en `http://127.0.0.1:18080/api`. Enviar POST con cuerpo JSON. Usar Authorization Bearer con el access_token recibido, sin añadirlo a URLs o registros. El token expira a las ocho horas. El cliente debe conservarlo en memoria y descartarlo al salir. No hay cookies de sesión ni alta pública de administradores. No exponer el servicio fuera del host sin HTTPS y revisión de seguridad.

|Método y ruta relativa|Datos y autorización|
|---|---|
|POST /login|company_id, login, password, otp como cadena de seis cifras. Devuelve access_token|
|GET /me y GET /company|Sesión, ámbito y razón social del usuario autenticado|
|POST /employees|Admin o RH. name, curp, position, hired_on, notice_version, delivered_on y evidence_ref. Fechas AAAA-MM-DD. Devuelve employment_id|
|GET /employees y GET /employees/{id}|Consulta por alcance con limit de 1 a 100 y offset. No devuelve CURP|
|POST /invitations|Admin. login, employment_id, role. En supervisor exigir site_id o project_id existente. Devuelve account_id y code de un uso, válido 15 minutos|
|POST /activate|company_id, login, code y password. Entrega totp_secret una vez al titular. El alta no abre sesión|
|POST /accounts/{id}/disable|Admin. Revoca invitación y sesiones. No permite deshabilitarse a sí mismo|
|POST /employees/{id}/end|Admin o RH distinto del titular. Baja a fecha del servidor, revoca cuentas y vínculos. Reingreso posterior mediante nueva relación|
|POST /privacy/requests|Cuenta ligada a trabajador. kind admite acceso, rectificacion, cancelacion u oposicion|
|GET /privacy/requests|El titular ve las propias. RH y admin ven las de la empresa|
|POST /privacy/requests/{id}/resolve|Admin o RH distinto del titular. decision_ref apunta a la decisión documentada|
|POST /logout|Revoca la sesión en uso|

El operador verifica la identidad por canal independiente antes de entregar el código. Para reponer una invitación, deshabilitar la cuenta anterior y emitir otra con login distinto. No utilizar CURP como contraseña. La recuperación del primer administrador requiere un procedimiento supervisado aún pendiente. Una sola concesión activa por cuenta en esta fase. El rol empleado consulta su relación, supervisor consulta asignaciones vigentes en su ámbito, auditor consulta el directorio, rh gestiona empleados y admin también gestiona accesos. Los roles de invitación son empleado, supervisor, auditor y rh. Los errores de autorización y de objeto ajeno se devuelven como 401, 403 o 404 sin datos del registro.

## Pruebas y límites

`make probar-acceso` crea una base temporal, levanta un proceso HTTP local aislado y ejecuta [identity_flow.py](../../tests/identity_flow.py). La preparación usa el propietario para crear empresas ficticias. Las operaciones del directorio usan attendance_app sin privilegio de omitir RLS. La API permanente usa attendance_probe para diagnóstico y attendance_app para directorio. El administrador de base se reserva para tareas locales. RLS requiere un contexto de empresa en cada transacción. El UUID recibido para autenticar solo selecciona el ámbito, nunca autoriza la operación por sí mismo.

El control por cuenta bloquea el acceso después de cinco fallos hasta que administración lo reactive en Usuarios y roles. Argon2id usa 19 MiB y dos iteraciones con tres verificaciones simultáneas por proceso. Las sesiones y códigos se guardan por huella. Un token robado sigue siendo válido hasta revocación o expiración. Faltan límites en el proxy, política de claves en producción, recuperación supervisada, calendario laboral por sitio, autenticación del canal y pruebas en Windows.

El alta valida formato de CURP y requiere referencia de aviso. RH debe verificar identidad, fundamento y entrega real. El registro ARCO permite seguimiento, sin resolver automáticamente derechos, plazos, supresión o notificación. Las bajas requieren conservar una vía humana para solicitudes posteriores. Esta fase no habilita transferencias a terceros. Revisar proveedores, contratos, incidentes y avisos antes de tratar datos reales.

## Resultado local · 16/12/2026

- make probar-db pasó instalación SQL repetida, migración, aislamiento, controles de historial, restauración y revisión 0003 en bases temporales.
- make probar-acceso pasó con dos empresas ficticias, TOTP y rechazo de reutilización, roles de supervisor, auditor, RH y empleado, invitación de un uso, baja, revocación, bloqueo tras cinco fallos, solicitud ARCO y aislamiento de la resolución. También se verificaron CURP cifrada, aviso obligatorio, rechazo de propiedades adicionales y carga excesiva.
- Tras aplicar 0003, ambos servicios quedaron saludables. Pasaron las tres pruebas de diagnóstico y GET /api/me sin sesión devolvió 401. La base local quedó sin empresas ni usuarios. El ensayo creó administradores mediante la función de alta en la base temporal. La captura interactiva de credenciales reales queda reservada al operador.
