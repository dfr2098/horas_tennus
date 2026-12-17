# Riesgos iniciales

Valoración cualitativa provisional. Revisar en cada fase y registrar riesgo residual aceptado.

|Tipo y prioridad|Escenario o señal|Control y respuesta|Responsable propuesto|
|---|---|---|---|
|Técnico crítico|Folio confirmado ausente tras caída|Detener envíos, restaurar y conciliar, evaluar réplica externa|Operaciones|
|Técnico alto|Reintentos, respuestas perdidas, cola envejecida|Claves estables y alertas, reproceso auditado|Backend|
|Técnico crítico|Cruce de empresa o cuenta comprometida|Revocar acceso, aislar, investigar y evaluar P03|Seguridad|
|Operativo alto|Sin energía, red o proveedor|Series de contingencia, captura y conciliación al volver|Supervisor|
|Operativo alto|Reloj desviado o turno incompleto|Monitorizar desfase, preservar fuentes y revisar antes de cierre|RH|
|Operativo alto|Ubicación manipulada o borde incierto|Revisión humana, sin descuento automático|Supervisor|
|Normativo crítico|Acuerdo o autoría sin demostrar|Revisión probatoria, impedir certificación|Jurídico|
|Normativo alto|Cambio de ley, clasificación errónea|Revisar DOF, versionar y repetir fronteras|Jurídico y RH|
|Normativo crítico|Transferencia sin evaluar o retención excesiva|Bloquear flujo opcional, revisar contratos y plazos|Privacidad|
|Operativo alto|Capacidad insuficiente al cambio de turno|Prueba de ráfaga, limitar lotes y activar contingencia|Operaciones|
