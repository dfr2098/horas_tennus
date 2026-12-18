# Fase 4 · Plataforma web de administración · 0004

Alcance local. Interfaz web responsiva con Jinja2 y HTMX servida por attendance_backend en `http://127.0.0.1:18080/`. Comparte las funciones de dominio con la API JSON de la [Fase 3](phase3.md). No registra asistencia ni calcula jornadas. Las horas planeadas de un horario son informativas hasta la Fase 5.

## Puesta en marcha

1. Aplicar la revisión con `make migrar`. 0004 agrega código corto y zona horaria a la empresa, motivo de baja, catálogo de horarios versionados y vínculo de cada asignación con la versión de horario vigente al crearla.
2. `make empresa` pide ahora un código de empresa de 3 a 32 caracteres en minúsculas, cifras o guion. Las empresas creadas antes de 0004 no tienen código y siguen entrando por API con su UUID. Asignar código desde la terminal con una sentencia revisada por el operador.
3. Abrir `/entrar` con código de empresa, usuario, contraseña y TOTP. Las personas invitadas activan su cuenta en `/activar` con el código de un uso. La pantalla muestra el secreto TOTP y el enlace `otpauth://` una sola vez.
4. Fuera de loopback publicar solo detrás de HTTPS. La cookie se marca Secure por defecto. `WEB_COOKIE_SECURE=0` solo para pruebas locales por HTTP en navegadores que rechazan cookies Secure en `http://127.0.0.1`.

## Pantallas y permisos

|Ruta|Función|admin|rh|auditor|supervisor|empleado|
|---|---|---|---|---|---|---|
|/|Tablero con totales o equipo en ámbito|Sí|Sí|Sí|Equipo|Redirige a /mi|
|/mi|Relación propia y asignaciones vigentes|Sí|Sí|Sí|Sí|Sí|
|/empleados|Búsqueda, filtros activos o bajas y alta individual|Gestiona|Gestiona|Consulta|Su ámbito|No|
|/empleados/importar|CSV de hasta 1000 filas, validar o importar filas válidas|Sí|Sí|No|No|No|
|/empleados/{id}|Asignaciones, cierre de asignación y baja con fecha y motivo|Gestiona|Gestiona|Consulta|Su ámbito|No|
|/usuarios|Invitación, concesión y revocación de roles, deshabilitar cuenta|Sí|No|No|No|No|
|/organizacion|Clientes, centros con zona IANA y proyectos vinculados a centros|Gestiona|Consulta|Consulta|No|No|
|/horarios|Alta de horario y nuevas versiones|Gestiona|Gestiona|Consulta|No|No|
|/privacidad|Solicitud ARCO propia y resolución referenciada|Resuelve|Resuelve|No|Propias|Propias|

Una cuenta puede acumular roles. Solo supervisor admite ámbito por centro o proyecto. Nadie se concede ni revoca roles a sí mismo, ni se asigna o da de baja a sí mismo. Un objeto de otra empresa devuelve 404 sin datos.

## Reglas de administración

- Asignación presencial o híbrida exige centro. Teletrabajo y campo pueden quedar sin centro fijo. El proyecto debe estar vinculado al centro. No inicia antes del ingreso. Se rechaza traslape con el mismo centro y proyecto. Toma la última versión del horario.
- Horario con un bloque por día. Una salida igual o anterior a la entrada termina al día siguiente. Cada cambio crea versión nueva sin alterar asignaciones existentes. Las versiones no se editan ni borran.
- Baja entre la fecha de ingreso y la fecha local de la empresa, con motivo obligatorio. Cierra asignaciones abiertas, revoca cuentas, sesiones y vínculos de canal.
- Importación UTF-8 con encabezados fijos. Cada fila válida se registra por separado. Las filas con error informan número y causa sin repetir datos. Detecta CURP repetida en el archivo y en la empresa, fechas futuras e inválidas y número de columnas.

## Seguridad web

Cookie `__Host-hora` HttpOnly, SameSite Strict, Secure y vigencia de ocho horas con sesión revocable en base. La casilla «Recordar empresa y usuario» guarda solo esos dos datos durante 180 días en una cookie HttpOnly aparte, con SameSite Lax para conservarlos al llegar desde un enlace. Nunca guarda contraseña ni código, y se siguen pidiendo ambos. Desmarcarla o usar «Entrar con otra cuenta» la borra. Token CSRF derivado de la sesión en cada formulario o cabecera HTMX. Se rechaza toda escritura cuyo Origin no coincida con el host, incluido Origin null. CSP sin scripts ni estilos en línea, `frame-ancestors 'none'`, Referrer-Policy same-origin y Cache-Control no-store en páginas. Los recursos estáticos llevan huella en la URL para invalidar caché al actualizar. HTMX sin evaluación de código ni caché de historial en el navegador. Cuerpo máximo de 16 KB, 600 KB en importación. Cada escritura corre en un punto de guarda para no dejar la transacción en error.

## Pruebas

- `make probar-db` instala SQL repetido, migra, restaura y ejecuta [check_0004.sql](../../database/check_0004.sql): formato y unicidad de código, función de acceso por código, motivo de baja, versiones inmutables, FK de horario por empresa, privilegios y RLS.
- `make probar-acceso` repite [identity_flow.py](../../tests/identity_flow.py) con varios roles por cuenta, duplicado 409, ámbito inválido 422, cruce 404, autoconcesión 403 y revocación.
- `make probar-web` crea una base temporal y ejecuta [web_flow.py](../../tests/web_flow.py) con navegador simulado, dos empresas ficticias y datos sintéticos.

Las pruebas usan la imagen ya construida. Tras cambiar código ejecutar antes `docker compose build attendance_backend`.

## Resultado local · 17/12/2026

- Las tres suites pasaron. probar-web reportó ocho bloques correctos, el último para recordar y olvidar empresa y usuario: acceso por código, cookie, CSP, CSRF, origen y límite de carga. Catálogo y horarios versionados. Alta, importación con errores por fila y búsqueda. Asignación por centro, proyecto vinculado y teletrabajo. Invitación web, activación TOTP, supervisor acotado y varios roles. Aislamiento entre empresas. Cierre de asignación, baja con motivo y cierre de sesión.
- Revisión visual en Chromium con empresa ficticia desechable a 1280 px y 390 px. Ocho pantallas sin desplazamiento horizontal en móvil, menú plegable sin JavaScript y tablas convertidas en tarjetas. Se corrigieron el desbordamiento de horarios e importación, la altura de la barra superior y la caché de estilos. Un primer ensayo detectó que Referrer-Policy no-referrer hace que Chromium envíe Origin null y bloquee el acceso. Se cambió a same-origin y la prueba exige rechazar Origin null. La revisión final igualó la respuesta de entrada y activación cuando el código de empresa no existe, validando el formulario antes de buscarla, y la prueba compara ambas respuestas.
- Base principal respaldada antes de migrar y llevada a 0004. Sin empresas reales. Backend y base saludables, backend cerca de 42 MiB y base cerca de 78 MiB en reposo.

## Límites y pendientes

Sin edición ni renombre de clientes, centros o proyectos. Datos de empresa solo desde terminal. Un bloque por día en horarios. El cierre de asignación sobrescribe su fin con auditoría. Asignaciones futuras posteriores a una baja quedan inertes. Sin cierre de sesión por inactividad ni código QR para TOTP. Error 413 en JSON. El conteo por centro para la excepción de microcentros MX04 y MX22 no se calcula todavía. La geocerca de cada centro corresponde a la Fase 6. Faltan pruebas en Windows y con lector de pantalla.
