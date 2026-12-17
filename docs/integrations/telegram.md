# Telegram Bot API · diseño de adaptador

Usar chat privado. Identificar bot y actualización, conservar contexto de chat y mensaje para correlación. Verificar secreto del webhook y distinguir pulsaciones de mensajes. Revisar ubicación disponible por cliente y vinculación sin depender del teléfono.

Validar contrato real con documentación oficial y cuenta de prueba en F8. No hay endpoints ni credenciales aprobados. Resolver identidad en Python. Normalizar al [catálogo](../architecture/event_catalog.md) sin incluir datos legales en el chat.

|Elección|Interacción prevista|
|---|---|
|Entrada o salida|Guardar intención, solicitar ubicación puntual si corresponde y devolver estado, sitio si procede, hora local y folio. Ante falta de señal usar contingencia|
|Incidencia|Pedir descripción breve y ofrecer evidencia opcional. Devolver folio|
|Consulta|Mostrar últimas marcas propias y facilitar aclaración vinculada|

Ejemplo de respuesta final «Entrada registrada · Planta Norte · 08:00 · AS-01». Si el sitio es dudoso indicar «Registro recibido para revisión · AS-01». No anunciar éxito ante fallo de persistencia. Probar cuenta revocada, ubicación tardía y respuesta perdida.
