# Puertas de aceptación propuestas

|Fase|Entregable y evidencia mínima para aprobación|
|---|---|
|0 Documentación|Fuentes legibles, huellas, matriz completa, trazabilidad, ADR, riesgos y límites revisados. Aprobada por el usuario|
|1 Infraestructura|Estructura, compose.yaml, Dockerfile, requirements.txt compatible, .env.example, .gitignore y README. PostgreSQL con PostGIS privado, volumen y red, health checks, comprobaciones independientes de backend y base, pruebas de reinicio y consumo inicial|
|2 Datos|Migraciones repetibles sobre base vacía, restauración ensayada, claves y versiones sin cruce entre empresas|
|3 Directorio y acceso|Alta, revocación, roles y aislamiento verificados con S01–S03 y P01–P05|
|4 Web|Administrar asignación y horario desde móvil y escritorio, comprobar permisos y errores de F01|
|5 Jornadas|Reproducir jornada nocturna y cambio anual, probar N02, L02 y MX03 con eventos sintéticos|
|6 Geografía|Pasar bordes, exclusión, ausencia y superposición de F06 sin perder marcas|
|7 Jaiva|Validar contrato, reintento y conmutación o documentar integración diferida con aprobación y ruta directa probada|
|8 Canales|Cuatro operaciones en cada canal, pruebas de autenticidad, duplicados y latencia externa separada|
|9 Incidencias|Solicitud, decisión, ajuste y consulta con historial inalterado. Ensayar contingencia y MX06|
|10 Operación|Conciliar cuadrillas y dos proyectos sin doble cómputo ni fuga entre supervisores|
|11 Reportes|Conciliar PDF y datos estructurados, probar cierre, ajuste y reproducción de versión original|
|12 Normativa|Revisar cada fila con evidencia, acuerdo, privacidad, capacitación, contingencia y dictamen jurídico. Justificar cada exclusión|
|13 Resiliencia|Ejecutar protocolo de carga, restauración, pruebas negativas y revisión de seguridad. Registrar fallos, corregir y repetir antes de autorizar operación|
