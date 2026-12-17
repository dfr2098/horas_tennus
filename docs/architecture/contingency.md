# Continuidad e idempotencia

1. Validar origen y separar mensajes de un lote. Persistir recepción antes de acusar al transporte. Clave única por proveedor, cuenta receptora, tipo de objeto e ID de mensaje estable, independiente de Jaiva o ruta directa. Mismo ID con contenido semántico diferente pasa a cuarentena. Preservar evidencia mínima de ambas versiones.
2. Reservar trabajo en PostgreSQL por lote con vencimiento. Correlacionar ubicación e intención por emisor, vínculo y operación abierta. Si falta contexto, esperar o pedir aclaración. Ordenar por hora de origen fiable y revisar secuencias ambiguas. Dos intenciones con ID distinto requieren revisión semántica, nunca deduplicar solo por minuto.
3. Serializar por relación. En una transacción aplicar unicidad por empresa, operación y efecto, insertar evento y folio, proyección, auditoría, salida y finalizar entrada. Tras caída previa al commit recuperar reserva. Tras commit devolver el mismo folio al reintentar. Confirmación laboral solo después del commit durable.
4. Salida única por evento, destino y propósito. Reintentar fallos transitorios con espera creciente y variación aleatoria. Respetar límites del proveedor. Si el envío pudo completarse consultar estado disponible antes de reenviar o escalar. No prometer entrega externa exactamente una vez. Alertar por antigüedad, intentos agotados o discrepancia. Reprocesar bajo autorización con claves originales.

## Sin servicio

Supervisor habilita folio temporal por centro y serie, incluso en papel. Anota trabajador, acción, hora y zona originales, motivo, autor y evidencia. Custodia restringida. Al restablecer, incorporar de inmediato con instante de captura separado, conciliar contra mensajes retrasados y registrar decisión. Un segundo ingreso del mismo folio devuelve el resultado previo. Comunicar folio final al trabajador.

## Restauración

Proponer respaldos cifrados fuera del host y archivado WAL. Restaurar en entorno aislado con envíos detenidos, verificar integridad y comparar últimos folios confirmados con inventario independiente. Reconstruir vistas excluyendo efectos externos, conciliar pendientes, autorizar reapertura y registrar duración y brechas. Ensayar pérdida de proceso, volumen y host por separado. Copias periódicas no garantizan cero pérdida ante destrucción del host. Para ese alcance evaluar copia síncrona independiente antes de producción. RTO y alcance de RPO cero pendientes.
