# Controles propuestos

|ID|Amenaza y control verificable|
|---|---|
|S01|Suplantación. Vinculación independiente, secreto de un uso, límite de intentos y recuperación supervisada. Contraseñas web con derivación resistente, segundo factor administrativo y sesiones revocables|
|S02|Acceso horizontal. Denegar por defecto y verificar empresa, objeto y acción en cada lectura, modificación, descarga y trabajo diferido. Probar cambio de ámbito en conexión reutilizada|
|S03|Manipulación. HTTPS, autenticidad de origen antes de transformar, secretos externos rotables, protección CSRF, cookies seguras, escape de texto y límites de carga. Aislar adjuntos hasta validación|
|S04|Manipulación interna. Privilegios separados, prohibir edición ordinaria del original, auditar lecturas sensibles, cambios y descargas, comparar huellas con copia independiente|
|S05|Pérdida o exposición. Respaldo cifrado, claves separadas, ensayo de restauración, privacidad por finalidad, acceso físico controlado y respuesta a incidentes|

Trabajador accede a lo propio. Supervisor ve asignados. RH gestiona relaciones y revisiones. Auditor consulta evidencia autorizada. Operador técnico ve diagnósticos mínimos. Nadie aprueba su propia corrección. Verificar también personal dado de baja y cambios de turno.
