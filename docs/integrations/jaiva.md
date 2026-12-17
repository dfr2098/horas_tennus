# Contrato propuesto v1 · pendiente de prueba

Motor seleccionado por el usuario, [dfr2098/jaiva](https://github.com/dfr2098/jaiva.git). La copia local coincide por remoto SSH. Despliegue independiente. En F1 no se necesita Jaiva para arrancar.
Inspección local de solo lectura de jaiva, revisión Git 4e5768f. README.md muestra DAG con retry por procesador. crates/jaiba-runtime/src/processors/mod.rs registra ai_trigger_webhook. En processors/ai_prep/trigger_webhook.rs este procesador se orienta a trabajos ML y admite cabeceras, tiempo límite y registros opcionales. No se ha acreditado que preserve el cuerpo original ni que sirva para este intercambio. Falta comparar con la instalación efectiva. No se ejecutaron flujos.

## Frontera

- Entrada a Python, un sobre del [catálogo](../architecture/event_catalog.md) por objeto, referencia al original verificable, identificador de correlación e identidad técnica autenticada. Preservar ID, emisor, destino, tiempo y contenido. Validar autenticidad del proveedor antes de transformar o remitir bytes y metadatos verificables a Python. Si no es posible, recibir directamente en Python.
- Salida de Python, reply.requested con destino opaco, plantilla decidida y parámetros mínimos. Devolver referencia externa y estado técnico correlacionado. Jaiva solo transporta, transforma formato y enruta por canal. Prohibido decidir empresa, horario, persona, geocerca, aceptación laboral o texto según asistencia.
- Semántica HTTP propuesta sin asignar URL. 202 tras persistir, 200 para duplicado idéntico, 400/422 para esquema incompatible, 401/403 para autenticación, 409 ante conflicto de contenido, 429/5xx o timeout para reintento acotado. No acusar al proveedor antes de persistencia durable. Aislar errores permanentes, alertar y restringir acceso a cargas.
- Seleccionar un responsable de reintentos por tramo. Credenciales separadas y rotables, TLS, registros sin contenido sensible. Si Jaiva falta, usar adaptador directo con mismas claves. Conmutación controlada mediante configuración del canal, sin suponer dos webhooks simultáneos.

## Prueba de habilitación

Comparar entrega directa y transformada con lote, adjunto, duplicado, interrupción después del commit y respuesta perdida. Exigir identidad verificable, misma operación, un folio y reanudación sin reglas en DAG. Verificar límites, reintentos persistentes y acuses en versión instalada. Hasta entonces mantener contrato documental y ruta directa como base. Ningún cambio de núcleo previsto.
