# Modelo lógico preliminar

Cada entidad privada lleva empresa y clave interna opaca. Referencias compuestas por empresa e ID evitan cruces. Organización agrupadora opcional sin acceso implícito. Catálogo orientativo, sin DDL.

|Entidades y cardinalidad|Atributos e invariantes|
|---|---|
|Empresa 1:N centro, persona 1:N relación por empresa|Razón, RFC o patronal, nombre, CURP protegida, alta, baja, puesto, régimen, excepción motivada. Reingreso crea relación|
|Relación 1:N acuerdo, capacitación, asignación, vínculo|Instrumento, versión, evidencia de ambas partes, vigencia, canal, cuenta, fecha de revocación. Un vínculo activo por identidad y ámbito. Resolver ambigüedad antes de marcar|
|Persona 1:N teléfono|Desde 0006. Tipo, uso para WhatsApp, número cifrado, huella y últimos cuatro dígitos, alta y baja con responsable. Un número de WhatsApp vigente por persona y empresa|
|Relación 1:N solicitud de ausencia 1:N decisión|Desde 0007. Vacaciones o permiso, periodo, días laborables contados al solicitar y motivo cifrado. Decisiones de solo inserción: aprobada, rechazada, cancelada y revocada después de aprobada|
|Empresa 1:N día de descanso agregado|Desde 0007. Jornada electoral o día adicional, con baja y responsable. Los días del art. 74 I a VIII se calculan|
|Usuario N:M rol por ámbito|Empresa, centro o proyecto, permisos y vigencia|
|Cliente 1:N sitio 1:N versión geográfica|Desde 0008. Zona IANA, polígono, exclusión opcional, tolerancia, resolución H3 opcional, autor y vigencia sin solape. PostGIS clasifica; H3 queda para acelerar candidatos|
|Proyecto N:M relación vía asignación|Cliente, sitio, cuadrilla, supervisor, intervalo, horario y modalidad|
|Política 1:N versión|Fuente, vigencia, parámetros, aprobador. Evitar solapes de igual prioridad|
|Recepción 1:N mensajes, operación 1:N mensajes|ID externo, ámbito del canal, huella, tiempos, estado técnico, intentos, vencimiento de reserva|
|Relación 1:N evento, jornada N:M evento por revisión|Folio único por empresa, actor, tipo, origen, recepción, procesamiento, fecha laboral, canal, mensaje, operación, sitio, latitud y longitud opcionales, H3, resultado espacial, política y antecedente|
|Jornada 1:N segmentos y cálculos|Inicio, fin opcional, descanso, traslado, permanencia, ordinarias, extra, incidencias y versión reproducible|
|Revisión de jornada 1:N horas extra, relación 1:N autorización y turno de rol|Desde 0005. Revisión con fecha laboral, zona, tipo diurna, nocturna o mixta, trabajado, pausas y nocturno. Extra por tipo doble, triple, exceso o siniestro con política y semana. Autorización previa extra o siniestro con tope y motivo. Turno de rol con inicio, fin y pausa, cancelado mediante registro que reemplaza. Todo de solo inserción|
|Incidencia 1:N actuaciones y evidencias|Folio, descripción, tipo, responsable, estado, autor, motivo, huella y custodia|
|Periodo 1:N cierre 1:N documento|Versión, filtros, emisor, momento, folios incluidos, huella y referencia a versión anterior|
|Evento 1:N salidas, acción 1:N entradas de auditoría|Destino, clave lógica, intentos, próximo envío, identidad, sesión, decisión y evidencia|

Índices candidatos por empresa, relación y tiempo, pendientes por fecha, espacial GiST y unicidad de mensaje y operación según catálogo. Mantener datos identificativos fuera de índices de diagnóstico. Validar volumen y aislamiento en F2. Proteger originales contra edición ordinaria y separar supresión legal autorizada de correcciones.
