# Fase 5 · Jornadas y horas extra · 0005

Alcance local autorizado el 17/12/2026. Marcaje web con hora del servidor, cálculo de jornada diurna, nocturna y mixta, ordinario, horas dobles, triples, exceso legal y siniestro, autorización previa de horas extra por supervisión, avisos de límites solo para supervisión, rol de turnos y planificación libre. Sin reporte de nómina por decisión de la empresa. Vacaciones, descanso semanal, festivos y permisos se agregaron después en la [revisión 0007](absences.md). Reglas y decisiones en [labor_rules.md](../regulations/labor_rules.md#fase-5--cálculo-implementado).

## Puesta en marcha

1. Respaldar la base y aplicar `make migrar`. 0005 siembra la tabla anual de jornada en cada empresa, agrega planificación a las asignaciones, amplía la revisión de jornada y crea las tablas de horas extra, autorizaciones y rol de turnos. Las tres tablas nuevas son de solo inserción, con RLS por empresa.
2. Las asignaciones existentes quedan como «Horario semanal» si tenían horario, o «Sin horario fijo» si no lo tenían.
3. En la ficha de cada empleado elegir la planificación: horario semanal, rol de turnos programado por la supervisión, o sin horario fijo, que solo mide el tiempo trabajado.

## Pantallas y permisos

|Ruta|Función|admin|rh|auditor|supervisor|empleado|
|---|---|---|---|---|---|---|
|/mi|Marcar entrada, pausa, regreso y salida. Turno programado del día, resumen y jornadas de la semana|Si tiene relación|Igual|Igual|Igual|Sí|
|/|Avisos de límites del equipo|No|No|No|Su ámbito|No|
|/jornadas|Jornadas cerradas y abiertas por semana y empleado|Todas|Todas|Todas|Su ámbito|No|
|/horas-extra|Tiempo extraordinario de la semana y autorizaciones|Autoriza|Consulta|Consulta|Autoriza en su ámbito|No|
|/rol|Programar y cancelar turnos por día|Sí|Sí|No|Su ámbito|No|

Nadie se autoriza horas extra ni se programa turnos a sí mismo. Las autorizaciones aceptan fechas de los últimos siete días o futuras, de 1 minuto a 12 horas. Un turno del rol dura hasta 24 h, cruza la medianoche si la salida es menor que la entrada y no puede encimarse con otro turno vigente. Cancelar inserta un registro que reemplaza al original.

## Marcaje web

La hora la pone la base de datos al recibir la marca. Cada formulario lleva un identificador de operación. Repetir el envío devuelve la marca original sin duplicarla. Un bloqueo por persona serializa marcas simultáneas. Estados: sin jornada, trabajando y en pausa. Desde la revisión 0008 la ubicación es opcional y no impide marcar; sin coordenada el resultado sigue siendo `sin_ubicacion`. Canal `web` y folio `W-` seguido del identificador. La salida cierra la jornada y crea la revisión con sus marcas, segmentos de trabajo y pausa, y las filas de horas extra.

## Pruebas

- `make probar-db` agrega [check_0005.sql](../../database/check_0005.sql): cinco políticas anuales por empresa con 48/9, 46/9, 44/10, 42/11 y 40/12 desde el 01/05/2026, planificación coherente con el horario, tipos de jornada y de extra, semana consistente, autorizaciones de hasta 12 h, turnos de hasta 24 h, cancelación con original, solo inserción, privilegios del rol de aplicación y RLS.
- [test_workday.py](../../tests/test_workday.py) prueba el cálculo sin base: turno nocturno con pausa, mixta, umbral de 3.5 h, semana de transición prorrateada, límite de 2027, ordinario semanal, segundo turno del mismo día, 4 h dobles por día, exceso sobre 12 h, tope semanal de dobles, regla de 4 días, triples y siniestro. Ejecutar con `docker compose run --rm --no-deps -T attendance_backend python -m unittest tests.test_workday`.
- `make probar-web` ejecuta después de [web_flow.py](../../tests/web_flow.py) el flujo [workday_flow.py](../../tests/workday_flow.py) en la misma base temporal: planificación, marcaje web con idempotencia y estados, una semana sintética con todos los tipos de tiempo, vistas por semana, avisos y autorizaciones de supervisión, rol de turnos, permisos y aislamiento.
- `make probar-acceso` sin cambios funcionales. Su inserción directa de asignación declara planificación libre.

Las pruebas usan la imagen construida. Tras cambiar código ejecutar antes `docker compose build attendance_backend`.

## Semana sintética del flujo

Persona sin horario fijo, semana del 07/12/2026, límite 48 h y dobles hasta 9 h.

|Día|Marcas|Tipo|Ordinario|Extra|
|---|---|---|---:|---|
|Lunes|22:00–07:00, pausa 02:00–02:30|Nocturna|7|1.5 dobles, autorizadas antes|
|Martes|14:00–23:00|Mixta|7.5|1.5 dobles|
|Miércoles|07:00–20:00|Diurna|8|4 dobles, 1 exceso por rebasar 12 h|
|Jueves|08:00–19:00|Diurna|8|2 dobles hasta el tope semanal, 1 triple|
|Viernes|08:00–18:00|Diurna|8|2 triples, quinto día sin dobles|
|Sábado|08:00–18:00|Diurna|8|1 triple hasta 4 h, 1 exceso|
|Domingo|08:00–19:00 con siniestro autorizado|Diurna|1.5 por tope semanal|9.5 siniestro|

## Resultado local · 17/12/2026

- Contraste normativo: la LFT consolidada descargada hoy tiene la misma huella SHA-256 que el original archivado. Sin cambios de vigencia en los arts. 58–68.
- 23 pruebas unitarias del cálculo correctas. probar-db correcto con check_0005.sql en base migrada, restaurada e instalada por SQL repetido. probar-acceso con tres bloques correctos. probar-web con quince bloques correctos, ocho de la Fase 4 y siete de jornadas.
- Revisión visual en Chromium con una base temporal y la semana sintética, a 1024 px y a 390 px. Tablero de supervisión con aviso de jornada abierta, rol de turnos, horas extra con estado de autorización, jornadas, y Mi registro con entrada, pausa y salida reales. Sin desplazamiento horizontal en móvil. Se corrigieron tres detalles: la salida no pedía confirmación porque HTMX la lee del formulario y no del botón, las duraciones se partían en la tabla de 12 columnas y ahora usan horas:minutos, y la etiqueta de semana se partía en dos líneas.
- Base principal respaldada antes de migrar y llevada a 0005. La empresa existente recibió sus cinco políticas anuales. Sin datos reales. Backend cerca de 42 MiB y base cerca de 82 MiB en reposo.

## Revisión 0006 · teléfonos

Autorizada el 17/12/2026 al aprobar la Fase 5, para preparar el vínculo de WhatsApp de la Fase 8. En la ficha del empleado administración y RH agregan y quitan teléfonos. Cada número se valida como mexicano a 10 dígitos, con o sin +52 o 521, y se guarda como +52 más 10 dígitos, cifrado, con huella para búsqueda y los últimos cuatro dígitos. Tipos móvil, fijo, trabajo y personal. Hasta cinco por persona, sin repetir número en la misma persona. La casilla de WhatsApp no admite fijo, y un número de WhatsApp vigente pertenece a una sola persona por empresa. Supervisión y auditoría ven el número enmascarado y la persona ve los suyos en Mi registro. Nadie registra ni quita sus propios teléfonos. Quitar conserva fecha y responsable.

El teléfono no permite marcar por sí solo. Marcar por WhatsApp requerirá el vínculo por invitación y la validación de la API oficial en F8.

- [check_0006.sql](../../database/check_0006.sql): duplicado por persona, WhatsApp único, fijo sin WhatsApp, tipos, últimos dígitos, baja con responsable, reactivación tras quitar, FK por empresa, privilegios sin borrado ni edición del número y RLS.
- [test_phones.py](../../tests/test_phones.py): formatos aceptados y rechazados sin eco del dato.
- workday_flow.py: alta con WhatsApp, repetido, WhatsApp de otra persona, mismo número sin WhatsApp en otra persona, fijo con WhatsApp, formato inválido, límite de cinco, cifrado en base, enmascarado para supervisión, vista propia, permisos 403, aislamiento y quitar.

Resultado local 17/12/2026: 26 pruebas unitarias, probar-db, probar-acceso y probar-web con dieciséis bloques correctos. Base principal respaldada y llevada a 0006.

Pendiente: importación CSV de teléfonos, edición del tipo, verificación del número por mensaje y supresión definitiva.

## Límites y pendientes

Sin corrección de marcas ni recálculo de semana, que corresponde a incidencias en F9. Una jornada olvidada queda abierta y genera aviso a las 12 h, sin salida inventada. Sin descansos semanales, vacaciones, festivos, prima dominical ni permisos. Sin importes ni nómina. Sin traslado entre centros ni tiempo por proyecto. Sin medición del desfase del reloj del dispositivo. Los avisos se calculan al abrir el tablero, sin notificaciones. Los regímenes especiales y acuerdos de jornada requieren revisión jurídica antes de liquidar.
