# Fase 6 · Geografía · 0008

Alcance autorizado el 18/12/2026 tras aprobar la revisión 0007 y aprobado el mismo día. Captura opcional de ubicación al marcar en web, evaluación espacial con PostGIS, geocercas versionadas por centro y revisión humana cuando el resultado es dudoso. La marca siempre se conserva: el personal trabaja en varias zonas. Administración, Recursos humanos y supervisión publican geocercas. Sin teselas externas en el editor (Leaflet local). El GPS no acredita identidad, permanencia ni fraude.

## Decisiones de la empresa

|Tema|Decisión|
|---|---|
|Alcance|Captura opcional y evaluación espacial juntas|
|Marca sin ubicación o fuera de zona|Se guarda igual; pasa a lista de revisión|
|Quién publica geocercas|Administración, RH y supervisión (esta última en su ámbito)|
|Teselas|No se usan proveedores cartográficos externos en esta entrega|

## Puesta en marcha

1. Respaldar la base y aplicar `make migrar`. 0008 agrega exclusión, autor y fecha a `hora.fence` y concede SELECT/INSERT/UPDATE(valid) al rol de aplicación.
2. En Geocercas o Organización abrir cada centro, dibujar el área (y exclusión si aplica), fijar tolerancia en metros y publicar. Cada publicación cierra la versión anterior.
3. En Mi registro el navegador puede ofrecer ubicación; si la persona niega el permiso o falla la lectura, la marca sigue como `sin_ubicacion`.

## Pantallas y permisos

|Ruta|Función|admin|rh|auditor|supervisor|empleado|
|---|---|---|---|---|---|---|
|/mi|Marcar con ubicación opcional|Si tiene relación|Igual|Igual|Igual|Sí|
|/geocercas|Listar centros del ámbito|Sí|Sí|Sí|Su ámbito|No|
|/centros/{id}/zona|Ver y publicar geocerca|Sí|Sí|Consulta|Su ámbito|No|
|/|Lista de marcas espaciales a revisar|Sí|Sí|Sí|Su ámbito|No|

## Clasificación

Orden por geocerca: exclusión (incluye borde), interior (incluye borde), tolerancia en metros sobre el área, exterior. Varias zonas plausibles → `ambiguo`. Precisión del dispositivo mayor a 100 m → `precision_baja`. Sin geocercas publicadas → `sin_geocerca`. Coordenada ausente → `sin_ubicacion`. En todos los casos se conserva la marca y el detalle en `event.details.spatial`.

## Pruebas

- `make probar-db` agrega [check_0008.sql](../../database/check_0008.sql): versionado sin solape, exclusión, geometría inválida, privilegios y RLS.
- [test_territory.py](../../tests/test_territory.py) etiqueta los resultados de F06.
- `make probar-web` ejecuta [geo_flow.py](../../tests/geo_flow.py): publicación por RH, clasificación (interior, tolerancia, exclusión, exterior, ambiguo, precisión), marca con y sin ubicación, supervisión.

Tras cambiar código: `docker compose build attendance_backend`.
