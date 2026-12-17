# Actualización 0002 · UUID v7 y relaciones

Hay 28 tablas de aplicación y una de Alembic. Los nuevos id usan hora.uuid_v7() por defecto en PostgreSQL 16 según [RFC 9562, sección 5.7](https://www.rfc-editor.org/rfc/rfc9562.html#section-5.7). Conservan 48 bits de tiempo en milisegundos y 74 aleatorios. No garantizan orden dentro del mismo milisegundo. Las claves históricas y referencias externas se conservan.

client_site y client_project sustituyen client_id en site y project. project_site registra los pares permitidos para assignment. Crear el vínculo antes de asignar ambos. Las tres relaciones son únicas por empresa y par. company_id se conserva para aislamiento. No hay identidad global compartida. make probar-db verifica la conversión, UUID, duplicados, aislamiento y restauración. make crear-db incluye ambas revisiones. Usar make migrar para actualizaciones y respaldar primero.

# Fase 2 · revisión 0001

[DDL de instalación](../../database/db_hora.sql) y [revisión Alembic](../../database/migrations/versions/0001_initial.py). La sección delimitada 0001 es la fuente común y queda congelada. Registrar los cambios posteriores como revisiones nuevas. SQLAlchemy administra la conexión y la transacción. Alembic lleva el historial. El SQL nativo permite usar PostGIS, políticas de acceso y restricciones de exclusión sin bibliotecas adicionales. btree_gist incorpora comparaciones de igualdad para combinar UUID y códigos con intervalos GiST.

## Modelo físico

|Área|Tablas de hora|Relación principal|
|---|---|---|
|Directorio|company, person, employment, terms, channel_link|La persona puede reingresar. Cada relación tiene condiciones vigentes y vínculos revocables|
|Autorizaciones|account, role_grant|Permiso por cuenta y ámbito con intervalo|
|Operación|client, project, site, assignment, fence, policy|Asignación por relación, sitio y proyecto. Versiones espaciales y laborales sin solape por clave|
|Transporte y auditoría|inbox, event_source, event, outbox, audit|Mensajes y eventos N:M. Una operación admite efectos distintos y un folio por evento|
|Jornadas|shift_revision, shift_event, segment|Revisión vinculada a eventos de la misma relación y segmentos|
|Expedientes|incident, incident_action, period_close, document|Actuaciones por incidencia y documentos por cierre|

## Uso y recuperación

En la raíz ejecutar docker compose up -d --build --wait y luego make migrar y make version. En volumen nuevo el inicializador de PostgreSQL ya instala 0001. En volumen existente Alembic aplica lo pendiente. make crear-db instala las revisiones incluidas en el SQL. Repetir el arranque no modifica el historial. En Windows usar python hora.py con la misma acción.

Las operaciones Alembic usan una instancia efímera de la imagen del backend con acceso administrativo por database/migrate.yaml. Usar solo desde la herramienta, nunca arrancar servicios permanentes con ese archivo. La API conserva la cuenta de diagnóstico. El despliegue mantiene dos servicios permanentes.

Antes de actualizar una base con datos, detener escrituras, guardar pg_dump -Fc fuera del volumen y validar la copia con pg_restore --exit-on-error sobre otra base vacía creada desde template0. Comparar revisión, folios, conteos, claves y permisos antes de cambiar el destino. Conservar el origen para recuperación. No se implementó un downgrade que elimine tablas. La copia de una base no incluye roles del clúster ni archivos externos.

## Evidencia local del 16/12/2026

- make probar-db usa [verify.py](../../database/verify.py) y nombres UUID. Ejecutó upgrade head dos veces en base vacía. En otra base verificó restauración de copia binaria. En una tercera ejecutó el instalador SQL dos veces y después Alembic. Eliminó las bases temporales al finalizar.
- [check.sql](../../database/check.sql) verifica rechazo de relación entre empresas, políticas superpuestas y operación duplicada. Admite intervalos adyacentes, la misma política en otra empresa y ajuste anexo.
- [check_restore.sql](../../database/check_restore.sql) verifica revisión, original y ajuste, bloqueo de modificación y borrado, invisibilidad sin empresa y separación al cambiar contexto en la misma sesión. Concede lectura al usuario de prueba solo dentro de una transacción revertida.
- Base local sin tablas de aplicación antes de migrar. Después, 25 tablas privadas y public.alembic_version en 0001. Ambos servicios saludables y tres pruebas HTTP y de diagnóstico correctas.

## Límites

Las políticas RLS exigen hora.company_id por transacción y fallan cerradas sin contexto en cuentas ordinarias. Un superusuario las omite. El contexto debe establecerlo el servidor desde identidad verificada, nunca desde una petición sin verificar. En F3 crear rol de aplicación sin privilegios administrativos, limitar permisos por tabla y probar reutilización del pool. Las columnas binarias para CURP y contenidos requieren cifrado y gestión de claves fuera de la base antes de usar datos reales. Los triggers no protegen frente al administrador del clúster. Quedan pendientes roles efectivos, autenticación, preservación del historial de cambios de identidad, validación de vigencias al marcar, reglas de jornada, reintentos y ensayo de desastre en otro host. Las pruebas de F2 son estructurales.
