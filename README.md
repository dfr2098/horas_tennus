# Registro de jornada en campo · México

[Vacaciones, permisos y días de descanso](docs/testing/absences.md), revisión 0007 en espera de aprobación. Antes [Fase 5 · Jornadas y horas extra](docs/testing/phase5.md), aprobada el 17/12/2026, [Fase 4 · Administración web](docs/testing/phase4.md) y [Fase 3 · Directorio y acceso](docs/testing/phase3.md). Sin certificación. [Jaiva](https://github.com/dfr2098/jaiva.git) es el motor de integración elegido y mantiene su propio despliegue. El repositorio de Jaiva pertenece al motor y no es el remoto de asistencia.

## Instalación local

Usar Docker Engine con Compose v2 o posterior, o Docker Desktop con contenedores Linux. Ejecutar desde la raíz. Conservar el .env existente. El siguiente comando genera las claves locales faltantes para la instalación. Para restaurar una instalación anterior recuperar primero las claves originales desde su copia protegida.

```sh
python database/keys.py
```

En Linux usar python3 si corresponde. Restringir el acceso al archivo local. No compartir la configuración expandida. Elegir otro ATTENDANCE_PORT si 18080 está ocupado.

```sh
docker compose config --quiet
docker compose up -d --build --wait
python hora.py migrar
docker compose ps
docker compose exec -T attendance_backend python -m unittest discover -s tests -v
```

- [Estado del backend](http://127.0.0.1:18080/health) devuelve 200 sin consultar dependencias.
- [Estado de PostgreSQL y PostGIS](http://127.0.0.1:18080/health/db) devuelve 200 si puede consultar PostGIS y 503 ante fallo de conexión o consulta.
- [Administración web](http://127.0.0.1:18080/entrar) pide código de empresa, usuario, contraseña y TOTP.
- Solo se publica el puerto HTTP en loopback. No exponer a internet. El uso externo requiere TLS y revisión de seguridad. WEB_COOKIE_SECURE=1 marca la cookie como Secure. Desactivarla solo para pruebas locales sin HTTPS.

## Operación

```sh
docker compose logs --tail 40 attendance_backend
docker compose restart attendance_db
docker compose up -d --wait
docker compose exec -T attendance_backend python -m unittest discover -s tests -v
docker compose stop
```

Reanudar con docker compose up -d --wait. El volumen pgdata conserva el clúster. No usar down -v para reiniciar. Las variables y database/99-health.sh inicializan la cuenta de diagnóstico solo con volumen vacío. Cambiar .env después no rota credenciales en PostgreSQL. Ante error comprobar las claves originales y revisar los registros antes de intervenir el volumen. El backend usa una cuenta sin privilegios de administración. El Compose de desarrollo no sustituye respaldos externos.

## Documentación de diseño


1. Leer [alcance y decisiones abiertas](docs/PROJECT_MASTER.md), [riesgos](docs/risks.md) y [ruta de entrega](docs/ROADMAP.md).
2. Revisar [fuentes originales](docs/regulations/official/README.md), [matriz legal](docs/regulations/compliance_matrix.md), [jornadas](docs/regulations/labor_rules.md) y [privacidad](docs/regulations/privacy.md).
3. Consultar requisitos [funcionales](docs/requirements/functional.md), [de calidad](docs/requirements/non_functional.md) y [de seguridad](docs/requirements/security.md).
4. Recorrer [arquitectura](docs/architecture/overview.md), [datos](docs/architecture/data_model.md), [eventos](docs/architecture/event_catalog.md), [identidad](docs/architecture/authentication.md), [geocercas](docs/architecture/geofencing.md), [contingencias](docs/architecture/contingency.md) y [ADR](docs/architecture/adr/README.md).
5. Revisar [Jaiva](docs/integrations/jaiva.md), [WhatsApp](docs/integrations/whatsapp.md) y [Telegram](docs/integrations/telegram.md).
6. Aprobar con ayuda del [plan](docs/testing/test_plan.md), [trazabilidad](docs/testing/traceability_matrix.md), [aceptación](docs/testing/acceptance_criteria.md) y [rendimiento](docs/testing/performance.md).

[Resultados de la Fase 1](docs/testing/phase1.md)

## Control de terminal

Desde la raíz usa `make` o `python3 hora.py` para abrir el menú. En Windows usa `python hora.py` con Python 3.9 o posterior. También puedes pasar una acción directamente, por ejemplo `python hora.py estado`.

|Comando|Uso|
|---|---|
|make iniciar|Crear o arrancar servicios y esperar disponibilidad|
|make estado|Ver servicios activos o detenidos|
|make detener|Parar conservando el volumen|
|make reiniciar|Reiniciar y esperar disponibilidad|
|make logs|Mostrar las últimas 50 líneas por servicio|
|make empresa|Registrar empresa y administrador desde terminal privada con autenticador TOTP|
|make probar-acceso|Ensayar la API en una base desechable y eliminarla al terminar|
|make probar-web|Ensayar la interfaz web, el marcaje y el cálculo de jornadas con empresas ficticias en una base desechable|
|make tablas|Consultar tablas de aplicación|
|make sql|Abrir psql con attendance_probe y lectura por defecto. Salir con `\q`|
|make modelo|Mostrar [el script de creación](database/db_hora.sql)|
|make prompt|Imprimir instrucciones, modelo preliminar, eventos, matrices|
|make crear-db|Ejecutar database/db_hora.sql con psql en attendance_db activo|
|make migrar|Aplicar revisiones Alembic pendientes tras construir la imagen|
|make version|Consultar versión Alembic|
|make probar-db|Ensayar instalación y restauración en tres bases desechables del clúster local|

En un volumen nuevo la imagen crea la base configurada en POSTGRES_DB. El script comprueba su existencia e instala las revisiones hasta 0007. Con un volumen existente ejecuta `make crear-db` para aplicar el script manualmente. Se ejecuta con permisos administrativos, revisa el archivo antes de usarlo. No borra datos ni crea tablas laborales.

El [prompt de diseño](docs/architecture/prompt_db.md) se edita por separado. Para guardarlo con el contexto documental usa `make prompt > prompt_hora.md`.
