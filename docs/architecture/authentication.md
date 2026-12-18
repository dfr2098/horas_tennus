# Identidad y atribución

RH verifica identidad por canal independiente y entrega invitación breve de un uso vinculada a empresa y relación. Guardar verificador protegido, caducidad e intentos. El trabajador activa en chat privado. Confirmar alta y alertar al cambiar vínculo. Exigir nueva verificación independiente ante recuperación, sospecha o cambio de número. Revocar sesiones y operaciones pendientes anteriores.

Resolver cada mensaje por contexto autenticado del proveedor y vínculo activo. Si hay varias asignaciones usar contexto previamente confirmado o pedir selección mínima. No usar CURP, teléfono o GPS como secreto. Web con autenticación reforzada para privilegios, sesiones revocables y separación de solicitante y aprobador.

Para atribución guardar actor real, persona afectada, método de verificación, instante, sesión, mensaje de origen, autorización y versión del acuerdo. Para documentos conservar manifiesto, huella y versiones. Evaluar firma y custodia independiente de claves ante administrador comprometido. Ni el hash ni controlar una cuenta demuestra por sí solo autoría o acuerdo. Pendiente dictamen MX17 y L01.

## Implementación web de Fase 3

Ver [protocolo de acceso local](../testing/phase3.md). El usuario web y la vinculación por mensajería tienen ciclos separados. El administrador nace en la terminal, la activación web de otros perfiles requiere invitación y cada sesión exige contraseña y TOTP. Cambiar la empresa de un token invalida la verificación de su huella. No se aceptan roles ni identificadores de empresa en el alta de empleados.

## Interfaz web de Fase 4

Ver [administración web](../testing/phase4.md). La entrada web usa código corto de empresa resuelto por una función de base acotada, sin revelar si existe. Usuario inexistente y contraseña errónea consumen el mismo coste de verificación. El navegador puede recordar empresa y usuario para simplificar la entrada, sin omitir contraseña ni TOTP. La sesión viaja en cookie HttpOnly con CSRF y la API en Authorization. Una cuenta puede acumular roles y solo supervisor lleva ámbito. Conceder y revocar roles corresponde a admin, nunca sobre su propia cuenta. Revocar un rol cierra su vigencia sin borrar la concesión.
