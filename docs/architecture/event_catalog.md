# Contrato lógico de eventos v1

Ejemplo ficticio de entrada normalizada. Adaptador autenticado determina la cuenta receptora. Python resuelve empresa y persona. La operación deriva del mensaje inicial o del token de interacción emitido por el servidor.

```json
{"v":1,"kind":"message.received","channel":"telegram","receiver":"bot-demo","source_id":"704","sender_ref":"u-demo","occurred_at":"2027-05-03T14:00:00Z","received_at":"2027-05-03T14:00:02Z","correlation":"op-demo","payload":{"type":"choice","value":"entrada"}}
```

```json
{"v":1,"kind":"shift.started","event_id":"ev-demo","company":"co-demo","employment":"rel-demo","actor":"u-demo","operation":"op-demo","source_ids":["704"],"occurred_at":"2027-05-03T14:00:00Z","processed_at":"2027-05-03T14:00:03Z","policy":"mx-2027-v1","payload":{"folio":"AS-01","review":"pending_location"}}
```

|Familia y nombres|Contenido adicional y efecto|
|---|---|
|message.received|choice con entrada, salida, incidencia o consulta. location con lat, lon y precisión opcional. text con descripción. attachment con referencia privada. Cada parte tiene ID propio|
|shift.started, shift.ended|Folio, estado y modalidad. Abren o cierran jornada tras validación. Conflictos generan revisión|
|site.entered, site.left, break.started, break.ended, travel.started, travel.ended|Sitio o intervalo y fuente confirmada. No inferir descanso o salida laboral de una coordenada|
|location.assessed|Operación, versión, sitio y resultado. Adjunta evidencia sin reescribir marcación|
|case.opened, case.decided, record.adjusted|Motivo, responsable, decisión y evento afectado. Solo ajuste aprobado cambia proyección|
|fallback.imported|Folio temporal, autor, hora original y evidencia, enlaza evento correspondiente|
|period.closed, period.reopened, document.issued|Versión, actor, alcance y motivo o huella|
|reply.requested, reply.delivered, reply.failed|Destino opaco, plantilla, folio y resultado del proveedor. La entrega no cambia horas|

Registrar UTC con desfase explícito, hora de recepción propia y origen de cada tiempo. Si falta hora de proveedor conservar ausencia y asignar captura automática con procedencia. No aceptar coordenadas fuera de rango. Aislar versión mayor desconocida sin perder evidencia. Campos adicionales opcionales compatibles. Una consulta solo genera auditoría y respuesta.
