# Trazabilidad bidireccional

Una fila por requisito. T-ID identifica una prueba futura, no un resultado. Para filas jurídicas ejecutar el control de la última columna de [cumplimiento](../regulations/compliance_matrix.md). El código y las evidencias se completan al implementar. La fase indica verificación principal.

|Requisito|Función|Fase|Prueba|Código|Resultado|
|---|---|---|---|---|---|
|MX01|Exportar con cada alternativa y detectar ausencia de ambas|12|T-MX01 · |backend/app/directory.py, security.py, bootstrap.py · 0003|Empresa y RFC. Falta exportar expediente. Ver tests/identity_flow.py y phase3.md|
|MX02|Cambiar puesto y reproducir el histórico|12|T-MX02 · |backend/app/directory.py, security.py, bootstrap.py · 0003. web.py · 0004|Persona, CURP cifrada y puesto en alta e importación. Falta cambio de puesto con histórico. Ver tests/identity_flow.py, tests/web_flow.py, phase3.md y phase4.md|
|MX03|Comparar turno nocturno con expediente y totales|12|T-MX03 · Turno 22:00–07:00 con pausa|database/db_hora.sql · 0001, 0005. backend/app/workday.py close_shift|Revisión de jornada con fecha, inicio, fin, pausas, tipo y extra por tipo. Turno nocturno con pausa conciliado en tests/test_workday.py y tests/workday_flow.py. Expediente e incidencias pendientes. Ver phase5.md|
|MX04|Expediente motivado, probar excepción voluntaria y supervisor sin autonomía|12|T-MX04 · |Pendiente|Pendiente|
|MX05|Consultar propios y denegar otra identidad|12|T-MX05 · |backend/app/web.py /mi, /jornadas · 0005|Mi registro con jornadas propias. Empleado recibe 403 en vistas de equipo, supervisor ve solo su ámbito y otra empresa 404. Exportación pendiente. Ver tests/workday_flow.py y phase5.md|
|MX06|Probar días 14, 15 y 16, conservar solicitud y criterio|12|T-MX06 · |Pendiente|Pendiente|
|MX07|Simular reloj desviado y verificar alerta y marcas|12|T-MX07 · |backend/app/workday.py record_mark · 0005|Hora del servidor y rechazo de marca anterior a la última. Alerta de desfase pendiente. Ver tests/workday_flow.py y phase5.md|
|MX08|Revocar vínculo y bloquear uso posterior|12|T-MX08 · |backend/app/directory.py, security.py, bootstrap.py · 0003. web.py · 0004|Identificación web con contraseña y TOTP, revocación de roles y cierre de sesión probados. Recordar empresa y usuario conserva ambos factores. Canal pendiente. Ver tests/identity_flow.py, tests/web_flow.py y phase4.md|
|MX09|Restaurar y verificar original y ajustes|12|T-MX09 · |database/db_hora.sql · 0001|Estructura parcial F2, ver phase2.md. Prueba final pendiente|
|MX10|Inspeccionar permisos, custodia y procedimientos|12|T-MX10 · |backend/app/directory.py, security.py, bootstrap.py · 0003|Acceso RLS y secreto cifrado. Medidas organizativas pendientes. Ver tests/identity_flow.py y phase3.md|
|MX11|Abrir PDF y CSV y conciliar identidad, filas y horas|12|T-MX11 · |Pendiente|Pendiente|
|MX12|Simular corte y comprobar hora inicial y evidencia sin duplicar|12|T-MX12 · |Pendiente|Pendiente|
|MX13|Simular baja, reingreso y bloqueo de purga|12|T-MX13 · |backend/app/directory.py end_employment · 0004|Baja con fecha local validada y motivo obligatorio. Reingreso y bloqueo de purga pendientes. Ver tests/web_flow.py, check_0004.sql y phase4.md|
|MX14|Verificar manifiesto contra folio y emisor|12|T-MX14 · |Pendiente|Pendiente|
|MX15|Alterar copia y detectar discrepancia|12|T-MX15 · |database/db_hora.sql · 0001|Estructura parcial F2, ver phase2.md. Prueba final pendiente|
|MX16|Denegar descarga fuera de ámbito|12|T-MX16 · |database/db_hora.sql · 0001|Estructura parcial F2, ver phase2.md. Prueba final pendiente|
|MX17|Reconstruir autor y validación de ajuste, someter a peritaje|12|T-MX17 · |Pendiente|Pendiente|
|MX18|Verificar ausencia en alcance y bloquear incorporación sin revisión|12|T-MX18 · |Pendiente|Pendiente|
|MX19|Revisar instrumento y versión por relación|12|T-MX19 · |Pendiente|Pendiente|
|MX20|Conciliar semana mixta sin exigir GPS remoto|12|T-MX20 · |backend/app/catalog.py create_assignment · 0004. workday.py · 0005|Marca sin ubicación en cualquier modalidad y semana conciliada por persona. Traslado entre centros pendiente de F6. Ver tests/web_flow.py, tests/workday_flow.py, phase4.md y phase5.md|
|MX21|Comparar constancias con plantilla|12|T-MX21 · |Pendiente|Pendiente|
|MX22|Probar fronteras 10/11, 50/51 y 250/251 antes y después|12|T-MX22 · |Pendiente|Pendiente|
|L01|Recuperar acuerdo de ambas partes, marcar falta de evidencia|12|T-L01 · |Pendiente|Pendiente|
|L02|Probar tabla anual, descansos y excedentes, conciliar prenómina|12|T-L02 · Tabla 48/46/44/42/40, transición y excedentes|database/db_hora.sql · 0005. backend/app/workday.py classify, week_limits|Tabla anual sembrada y verificada en check_0005.sql. Dobles, triples, exceso, regla de 4 días, 12 h y siniestro en tests/test_workday.py y tests/workday_flow.py. Descansos y prenómina pendientes. Ver phase5.md|
|L03|Distinguir vigencia contractual de conservación de controles|12|T-L03 · |Pendiente|Pendiente|
|P01|Revisar inventario y rechazar finalidad sin fundamento|12|T-P01 · |backend/app/directory.py, security.py, bootstrap.py · 0003. directory.py add_phone, phones · 0006|Listado limitado y sin CURP. Teléfonos cifrados con finalidad declarada, enmascarados fuera de RH. Base jurídica por validar. Ver tests/identity_flow.py, tests/workday_flow.py, phase3.md y phase5.md|
|P02|Verificar contenido y entrega de aviso por versión|12|T-P02 · |backend/app/directory.py, security.py, bootstrap.py · 0003|Se exige referencia de aviso. RH verifica entrega. Ver tests/identity_flow.py y phase3.md|
|P03|Simular exposición y revisar decisión y aviso|12|T-P03 · |backend/app/directory.py, security.py, bootstrap.py · 0003. directory.py phones · 0006|Denegación cruzada. Teléfono cifrado, lectura completa auditada y 422 entre empresas. Simulacro de notificación pendiente. Ver tests/identity_flow.py, tests/workday_flow.py, phase3.md y phase5.md|
|P04|Validar identidad, plazos y resolución documentada|12|T-P04 · |backend/app/directory.py, security.py, bootstrap.py · 0003. web.py /privacidad · 0004|Entrada ARCO y resolución referenciada en API y web. Plazos a cargo del responsable. Ver tests/identity_flow.py, tests/web_flow.py y phase4.md|
|P05|Revisar destinatario, aviso, obligaciones y consentimiento o excepción|12|T-P05 · |backend/app/directory.py, security.py, bootstrap.py · 0003|API local sin destinatarios externos. Contratos pendientes. Ver tests/identity_flow.py y phase3.md|
|F01|Administrar empresas, empleados, centros, usuarios, clientes, asignaciones vigentes, horarios e importación con errores por fila|4|T-F01 · Importar una fila inválida y aislarla|backend/app/web.py, catalog.py, directory.py, templates, static · 0004|Web responsiva para empleados, usuarios, clientes, centros, proyectos, horarios versionados y asignaciones. Importación aísla filas inválidas sin eco de datos. Empresa solo por terminal y sin edición de catálogo. Ver tests/web_flow.py y phase4.md|
|F02|Ofrecer entrada, salida, incidencia y consulta en ambos canales|8|T-F02 · Cuatro opciones por canal con ubicación tardía|backend/app/web.py /marcar · 0005|Entrada, pausa, regreso, salida y consulta en web con operación idempotente. Incidencia y canales de mensajería pendientes. Ver tests/workday_flow.py y phase5.md|
|F03|Separar jornada, presencia, descanso, traslado y tiempo por proyecto|5|T-F03 · Conciliar dos sitios con turno nocturno|backend/app/workday.py spans_of, close_shift · 0005|Segmentos de trabajo y pausa por jornada, rol de turnos y planificación libre. Traslado y tiempo por proyecto pendientes de F6. Ver tests/workday_flow.py y phase5.md|
|F04|Recibir omisiones, acceso, conectividad, retraso, ubicación, fallas, seguridad, ausencias y correcciones|9|T-F04 · Rechazo y aprobación con historial|Pendiente|Pendiente|
|F05|Web responsiva con tablero, administración, configuración, auditoría y exportación local diaria y mensual, jornada, extras, descansos, incidencias, correcciones e inspección|11|T-F05 · Comparar totales PDF y CSV|Pendiente|Pendiente|
|F06|Comercial|6|T-F06 · Borde y exclusión conservan marca|Pendiente|Pendiente|
|F07|Comercial|10|T-F07 · Reabrir sin cambiar reporte emitido|Pendiente|Pendiente|
|F08|Integración opcional con Jaiva y estado de entregas visible para operadores|7|T-F08 · Repetir ID por ruta directa y Jaiva|Pendiente|Pendiente|
|F09|Continuidad, folios temporales y reconciliación asistida ante fallas|9|T-F09 · Conciliar serie temporal repetida|Pendiente|Pendiente|
|S01|Suplantación|3|T-S01 · Reusar invitación y exigir rechazo|backend/app/directory.py, security.py, bootstrap.py · 0003. web.py · 0004|Argon2id, invitación, TOTP y bloqueo. Activación web y cookie HttpOnly con sesión revocable. Ver tests/identity_flow.py, tests/web_flow.py y phase4.md|
|S02|Acceso horizontal|3|T-S02 · Denegar descarga cruzada|backend/app/directory.py, security.py, bootstrap.py · 0003. web.py, catalog.py · 0004|Separación de directorios, supervisor acotado y 404 entre empresas en lectura y escritura web. Exportación pendiente. Ver tests/web_flow.py y phase4.md|
|S03|Manipulación|8|T-S03 · Rechazar firma inválida y carga excesiva|backend/app/main.py, web.py · 0004|Límite de cuerpo, CSRF, origen, CSP y autorización por cabecera o cookie. TLS externo y webhooks pendientes. Ver tests/identity_flow.py, tests/web_flow.py y phase4.md|
|S04|Manipulación interna|12|T-S04 · Detectar alteración de copia|database/db_hora.sql · 0001|Estructura parcial F2, ver phase2.md. Prueba final pendiente|
|S05|Pérdida o exposición|13|T-S05 · Restaurar sin exponer secretos|Pendiente|Pendiente|
|N01|Capacidad, latencia, memoria y restricciones según [protocolo](|13|T-N01 · Aplicar protocolo de carga|Pendiente|Pendiente|
|N02|Reintento seguro, cero eventos de negocio duplicados y cero confirmados perdidos|5|T-N02 · Reiniciar al confirmar y conciliar folios|database/db_hora.sql · 0001. backend/app/workday.py record_mark · 0005|Marca web repetida con la misma operación devuelve la original. Bloqueo por persona evita carreras. Reinicio durante confirmación pendiente de F9. Ver tests/workday_flow.py y phase5.md|
|N03|Operar con dos contenedores propios en Linux y Windows con Docker Compose, sin Jaiva, aplicaciones móviles propias ni APIs cartográficas de pago|1|T-N03 · Arrancar sin Jaiva en ambos sistemas|compose.yaml, Dockerfile, tests/test_health.py|Linux verificado en phase1.md. Windows pendiente|
|N04|Diagnóstico por correlación, estado de dependencias, desfase de reloj, tiempo y profundidad de cola, tasa de errores y alertas sin datos personales|13|T-N04 · Provocar cola y verificar alerta sin datos|Pendiente|Pendiente|
