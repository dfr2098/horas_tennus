# Fase 1 · verificación local 16/12/2026

Linux, Docker Compose v5.8.1. Configuración validada, construcción con pip check y dos servicios saludables. Puerto del host 127.0.0.1:18080. PostgreSQL 16.9 y PostGIS 3.5 en red interna sin puerto publicado. Volumen pgdata. Sin migraciones ni datos laborales.

|Escenario|/health|/health/db|
|---|---|---|
|Arranque|200|200|
|docker compose stop attendance_db|200|503 sin detalles internos|
|docker compose up -d --wait|200|200|

El identificador de clúster 7720134444285534247 permaneció igual. Las tres pruebas de tests/test_health.py pasaron antes y después (endpoints, rol sin superusuario y error controlado). No se ensayó pérdida de volumen.

Muestra puntual con docker stats --no-stream después del reinicio. Backend 40.53 MiB y 0.14 % CPU. Base 19.28 MiB y 0.01 % CPU. Total 59.81 MiB. No equivale al ensayo sostenido de performance.md. Pendientes Windows, pruebas de carga y validación de versiones y parches antes de producción. Jaiva independiente, sin pruebas de integración.
