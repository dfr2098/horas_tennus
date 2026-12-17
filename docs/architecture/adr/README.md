# Registro de decisiones · 16/12/2026

Las restricciones provienen del encargo. Las propuestas requieren aprobación. Conservar historial y sustituir mediante nuevo ID.

|ADR y estado|Problema y decisión|Alternativa evaluada|Consecuencia y revisión|
|---|---|---|---|
|001 Restricción|Bajo consumo, monolito modular y dos contenedores|Microservicios|Escalado conjunto, revisar p95 y RAM en F13|
|002 Restricción|Portabilidad de reglas, Python decide con o sin Jaiva|Reglas en DAG|Adaptadores equivalentes, probar conmutación F7|
|003 Propuesta|Recuperación, inbox y outbox transaccionales|Cola externa|Menos servicios, vigilar bloqueo y acumulación F4|
|004 Propuesta|Aislamiento, claves compuestas y evaluar RLS|Base por empresa|Probar fuga mediante conexiones reutilizadas en F2 antes de decidir RLS|
|005 Propuesta|Auditoría, eventos anexos y vistas reconstruibles|Editar filas originales|Más almacenamiento, conciliar supresión y custodia F12|
|006 Propuesta|Precisión, PostGIS decide y H3 apoya|Decisión solo por celda|Revisar coste en bordes F6|
|007 Propuesta|Identidad, vínculo revocable y verificación adicional según riesgo|Biometría|Menor captación de sensibles, validar atribución F3 y F12|

### ADR 008 · F3 · Identidad local

Usar argon2-cffi para derivación de contraseñas Argon2id, cryptography para cifrado autenticado Fernet y PyOTP para interoperabilidad TOTP. Evitan implementar primitivas criptográficas propias. El coste de memoria se limita con concurrencia acotada. Revisar rotación de claves y coste antes del piloto. Autenticación API con token opaco en Authorization, sin cookies ni credenciales en URL.
