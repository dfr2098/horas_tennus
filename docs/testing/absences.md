# Vacaciones, permisos y días de descanso · 0007

Alcance autorizado el 17/12/2026 y aprobado el 18/12/2026, después de la Fase 5 y antes de la Fase 6. Solicitud web de vacaciones y permisos por la persona titular, decisión solo de Recursos humanos, saldo de vacaciones por antigüedad, días de descanso obligatorio del art. 74 y avisos de descanso semanal para supervisión. Sin importes ni nómina. Reglas y decisiones en [labor_rules.md](../regulations/labor_rules.md#revisión-0007--vacaciones-permisos-y-días-de-descanso), filas L04 a L07 de la [matriz](../regulations/compliance_matrix.md#revisión-0007--vacaciones-permisos-y-días-de-descanso).

## Puesta en marcha

1. Respaldar la base y aplicar `make migrar`. 0007 crea los días de descanso agregados por la empresa, las solicitudes de ausencia y sus decisiones. Solicitudes y decisiones son de solo inserción; los días agregados solo admiten baja con fecha y responsable. Las tres tablas tienen RLS por empresa.
2. Revisar la fecha de ingreso de cada persona, porque el saldo de vacaciones se calcula con ella.
3. Agregar en Vacaciones y permisos los días de jornada electoral que correspondan y, si la empresa lo decide, días adicionales.

## Pantallas y permisos

|Ruta|Función|admin|rh|auditor|supervisor|empleado|
|---|---|---|---|---|---|---|
|/mi|Saldo, solicitud, cancelación de pendientes y próximos días de descanso|Si tiene relación|Igual|Igual|Igual|Sí|
|/ausencias|Pendientes, ausencias del mes, vacaciones fuera de plazo y días de descanso del año|Consulta y días|Decide y días|Consulta|Su ámbito, sin motivos|No|
|/empleados/{id}|Saldo e historial de la persona|Sin motivos|Con motivos|Sin motivos|Su ámbito, sin motivos|No|
|/|Solicitudes por decidir y avisos de descanso|Contador|Contador|Contador|Avisos de su ámbito|No|
|/jornadas|Marca Festivo o Domingo en cada jornada|Sí|Sí|Sí|Su ámbito|No|

Nadie decide sus propias solicitudes. Rechazar y revocar exigen motivo. Una ausencia aprobada solo se revoca antes de su inicio. La persona cancela únicamente solicitudes pendientes. El motivo se guarda cifrado y solo lo leen la persona y RH; cada lectura de RH queda auditada.

## Pruebas

- `make probar-db` agrega [check_0007.sql](../../database/check_0007.sql): día repetido, tipo de ley no almacenable, baja con responsable y reactivación, permiso sin motivo, vacaciones sin días, periodo invertido, más días que el periodo, revocación sin aprobación, rechazo sin motivo, segunda decisión, doble revocación, solo inserción, FK por empresa, privilegios del rol de aplicación y RLS.
- [test_leave.py](../../tests/test_leave.py) prueba sin base: tabla del art. 76 de 1 a 31 años, periodos por aniversario, consumo del más antiguo, 29 de febrero y fin de mes en el plazo de seis meses, calendario del art. 74 en 2018, 2024, 2026, 2027 y 2030, días laborables sin festivos con semana de seis y de cinco días, y racha de días seguidos.
- `make probar-web` ejecuta [leave_flow.py](../../tests/leave_flow.py) después de los flujos web y de jornadas: saldo de 42 días con dos periodos vencidos, días laborables sin festivos, traslape, fecha pasada, saldo insuficiente, persona sin año cumplido, permiso sin motivo y motivo cifrado; supervisión y administración sin motivo ni decisión; rechazo con motivo, aprobación, segunda decisión, cancelación, RH sin decidir lo propio, revocación previa e historial; siete jornadas seguidas y jornada en ausencia aprobada; día agregado, duplicado, día de ley, marcas Festivo y Domingo, baja del día; permisos por rol y aislamiento entre empresas.

## Resultado local 17/12/2026

Imagen reconstruida. 37 pruebas unitarias correctas, incluida la de salud con el servicio en marcha. `make probar-db` correcto por Alembic y por psql. `make probar-acceso` con tres bloques correctos. `make probar-web` con veintiún bloques correctos, cinco de ausencias. Base principal respaldada fuera del volumen y llevada a 0007, backend sano.

## Límites y pendientes

Sin registro de días de descanso ni bloqueo de marcas, por decisión de la empresa. Sin catálogo de permisos ni duración legal automática. Sin prima vacacional, prima dominical, salario doble ni proporción por terminación. Constancia anual de vacaciones del art. 81 e inclusión de ausencias en la exportación pendientes de F11. Ajustes de ausencias en curso pendientes de incidencias en F9. Captura de antigüedad anterior al ingreso no prevista. Revisión jurídica pendiente de cada decisión técnica.
