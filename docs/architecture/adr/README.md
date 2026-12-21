# Registro de decisiones · 16/12/2026

Las restricciones provienen del encargo. Las propuestas requieren aprobación. Conservar historial y sustituir mediante nuevo ID.

|ADR y estado|Problema y decisión|Alternativa evaluada|Consecuencia y revisión|
|---|---|---|---|
|001 Restricción|Bajo consumo, monolito modular y dos contenedores|Microservicios|Escalado conjunto, revisar p95 y RAM en F13|
|002 Restricción|Portabilidad de reglas, Python decide con o sin Jaiva|Reglas en DAG|Adaptadores equivalentes, probar conmutación F7|
|003 Propuesta|Recuperación, inbox y outbox transaccionales|Cola externa|Menos servicios, vigilar bloqueo y acumulación F4|
|004 Propuesta|Aislamiento, claves compuestas y evaluar RLS|Base por empresa|Probar fuga mediante conexiones reutilizadas en F2 antes de decidir RLS|
|005 Propuesta|Auditoría, eventos anexos y vistas reconstruibles|Editar filas originales|Más almacenamiento, conciliar supresión y custodia F12|
|006 Aceptada en F6|Precisión, PostGIS decide y H3 apoya|Decisión solo por celda|En 0008 PostGIS clasifica; la resolución H3 se guarda y el índice por celda queda pendiente hasta medir volumen|
|007 Propuesta|Identidad, vínculo revocable y verificación adicional según riesgo|Biometría|Menor captación de sensibles, validar atribución F3 y F12|

### ADR 008 · F3 · Identidad local

Usar argon2-cffi para derivación de contraseñas Argon2id, cryptography para cifrado autenticado Fernet y PyOTP para interoperabilidad TOTP. Evitan implementar primitivas criptográficas propias. El coste de memoria se limita con concurrencia acotada. Revisar rotación de claves y coste antes del piloto. Autenticación API con token opaco en Authorization, sin cookies ni credenciales en URL.

### ADR 009 · F4 · Interfaz web

Jinja2 3.1.6 genera las páginas en servidor con escape automático. python-multipart 0.0.34 es el analizador de formularios y archivos que exige FastAPI. HTMX 2.0.11, licencia 0BSD, se sirve desde la imagen con huella SHA-256 d6fdc75f204e6bdefa99b69bf1e6d4ac69b8a364f77929f45c13476b4000f717 comprobada contra la integridad publicada en npm, sin CDN ni paso de compilación. Alternativa evaluada: aplicación de una sola página con compilación JavaScript, descartada por peso, superficie de dependencias y almacenamiento de tokens en el navegador. La web usa la misma sesión opaca en cookie `__Host-` HttpOnly, SameSite Strict y Secure, con token CSRF derivado y comprobación de Origin. La API conserva Authorization sin cookies. Revisar versiones y huella de HTMX en cada actualización y antes del piloto.

### ADR 010 · F6 · Cartografía local

Leaflet 1.9.4 (BSD-2-Clause) se sirve desde `backend/app/static` con huellas SHA-256 `db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a` (JS) y `a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6` (CSS). El editor de geocercas no carga teselas externas: la validación espacial corre en PostGIS y las marcas no se envían a un proveedor cartográfico. Alternativa evaluada: OpenStreetMap u otro mosaico en CDN, descartada en esta entrega por privacidad y CSP. Revisar términos si más adelante se habilitan teselas.
