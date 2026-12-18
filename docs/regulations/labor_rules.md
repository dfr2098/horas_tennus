# Reglas versionadas · L02, L04–L07, MX03, MX04, MX06, MX22

Consultar la matriz para fuentes y alcance. Separar fecha de obligatoriedad del medio electrónico de los límites de jornada. Reforma LFT 01/05/2026, transitorios segundo y cuarto. Horas semanales generales y tramo extraordinario del art. 66.

|Año desde enero|Ordinarias máximas|Extra art. 66|
|---|---:|---:|
|2026, referencia de transición|48|9|
|2027|46|9|
|2028|44|10|
|2029|42|11|
|2030 en adelante según texto actual|40|12|

Desde la reforma, distinguir tiempo a disposición del patrón de presencia. Según arts. 60–64, diurna de 06 a 20 h con máximo de 8 h, nocturna de 20 a 06 con 7 h y mixta de 7.5 h si el tramo nocturno es inferior a 3.5 h. Al alcanzar 3.5 h se considera nocturna. En jornada continua prever media hora mínima de descanso. Si la persona no puede salir durante comida o reposo, computar ese tiempo como efectivo.

Arts. 65–68. Separar emergencia por siniestro o riesgo inminente, pagada a tarifa ordinaria, de extra con recargo del 100 %, hasta cuatro horas por día y cuatro días por semana dentro del tramo anual. Para prolongación superior al art. 66 identificar recargo del 200 %, máximo adicional de cuatro horas por semana y máximo total diario de doce. Registrar incluso excesos, alertar y remitir a revisión. No tratar el exceso como autorización para programarlo. No reducir salario o prestaciones por reducción. Validar regímenes especiales y acuerdos antes de liquidar.

Guardar regla, fuente, intervalo [inicio, fin), zona IANA, contrato y versión de cálculo. Conservar UTC y desfase observado. Segmentar por cambio de vigencia sin cerrar artificialmente un turno. Revisar semanas de transición y traslados con RH. Un turno incompleto queda abierto para aclaración, sin inventar salida.

## Fase 5 · cálculo implementado

Revisión 0005, [workday.py](../../backend/app/workday.py). La tabla anual se guarda como política `mx-jornada` por empresa con intervalo [inicio, fin), desde el 01/05/2026, con fuente y parámetros. Las políticas se siembran al crear la empresa. Cada revisión de jornada y cada fila de horas extra guarda la política aplicada.

Orden de cálculo al registrar la salida. Primero se suman los tramos de trabajo y se excluyen las pausas marcadas. El tiempo entre 20:00 y 06:00 locales decide el tipo de jornada. El ordinario es el menor entre lo trabajado, el máximo diario del tipo menos lo ordinario previo del mismo día, y el límite semanal menos lo ordinario previo de la semana. Del excedente se separa primero lo que rebasa 12 h en el día como exceso. El resto es doble mientras no supere 4 h en el día, 4 días distintos y el tramo anual del art. 66. Después es triple hasta 4 h por semana. Lo que queda también es exceso. Con autorización de siniestro registrada antes de la salida, todo el excedente se clasifica como siniestro sin recargo.

|Decisión técnica para revisión jurídica|Motivo|
|---|---|
|Semana de lunes a domingo|La ley no fija el día de inicio. Debe ajustarse al contrato o reglamento interior|
|Jornada atribuida a la fecha local en que inicia|Un turno nocturno no se parte en dos días, según el criterio de no cerrar artificialmente un turno|
|Semana que cruza el cambio anual prorratea límites por días|La ley fija el límite por año calendario, no por semana de transición|
|Horas asignadas en orden cronológico de las jornadas de la semana|Las primeras horas llenan el ordinario y las últimas generan extra. Una corrección posterior requiere recalcular la semana en F9|
|Tiempo extra sin autorización previa se registra y se marca|Registrar incluso excesos, alertar y remitir a revisión. No se descarta tiempo trabajado|
|Autorización de horas extra por supervisor o administrador, nunca propia|Decisión de la empresa del 17/12/2026. La autorización posterior a la salida queda marcada|
|Siniestro requiere autorización previa a la salida|Evita reclasificar extra pagada como siniestro después de cerrada la jornada|
|Pausa marcada se descuenta del tiempo efectivo|Si la persona no puede salir durante la pausa debe marcar trabajo continuo. Validar con RH caso por caso|

Avisos para supervisión dentro de su ámbito: extra sin autorización o parcial, triples, exceso legal, 80 % del límite semanal sin extra, y jornada abierta más de 12 h. No se generan reportes de nómina ni importes, por decisión de la empresa.

## Revisión 0007 · vacaciones, permisos y días de descanso

[leave.py](../../backend/app/leave.py). Fuentes: LFT arts. 69–81, 132 XXVII Bis y 170, texto con última reforma 14/05/2026, sin cambios al 17/12/2026. Filas L04 a L07 de la matriz.

Vacaciones (art. 76): al cumplir cada año de servicio se ganan 12, 14, 16, 18 y 20 días laborables del primero al quinto año, y desde el sexto 2 más por cada 5 años: 22 del sexto al décimo, 24 del undécimo al decimoquinto, y así sucesivamente. Cada periodo debe concederse dentro de los seis meses siguientes al aniversario (art. 81). Los días aprobados se descuentan del periodo más antiguo. Una solicitud no puede exceder los días ganados a la fecha de inicio menos los aprobados y los pendientes.

Días de descanso obligatorio (art. 74): 1 de enero, primer lunes de febrero, tercer lunes de marzo, 1 de mayo, 16 de septiembre, tercer lunes de noviembre, 1 de octubre cada seis años desde 2024, 25 de diciembre y jornada electoral. Antes de 2024 la transmisión del Ejecutivo era el 1 de diciembre en los mismos años.

|Decisión técnica o de la empresa para revisión jurídica|Motivo|
|---|---|
|Solo RH aprueba, rechaza o revoca; nadie decide lo propio|Decisión de la empresa del 17/12/2026. Supervisión consulta sin ver motivos|
|Días laborables: con horario semanal, los días del horario; con rol o sin horario fijo, de lunes a sábado|La empresa no registra días de descanso. Art. 69 exige uno por cada seis y art. 71 sugiere domingo. RH revisa el conteo al aprobar|
|Los días de descanso obligatorio no cuentan como laborables|Art. 74. Un día agregado después de la solicitud no cambia los días ya contados|
|Saldo solo con la fecha de ingreso registrada|Decisión de la empresa. La antigüedad anterior no se captura; se corrige con la fecha de ingreso correcta en el alta|
|Los días vencidos no se pierden|La LFT no prevé caducidad dentro del sistema. Se señala el plazo del art. 81 para que RH actúe; la prescripción la valora el área jurídica|
|Sin forzar 12 días continuos|Art. 78 deja la distribución a potestad de la persona trabajadora. Se informa en pantalla|
|Vacaciones desde hoy; permisos hasta 30 días atrás; periodos de hasta 180 días|Permite registrar un permiso ya ocurrido sin abrir correcciones de periodos antiguos, que corresponden a F9|
|Se revoca solo antes del inicio|Una ausencia en curso se ajusta como incidencia en F9 para no reescribir lo ocurrido|
|Permiso con motivo libre, sin catálogo ni duración legal automática|Decisión de la empresa. RH valida paternidad, maternidad, adopción o incapacidad al aprobar|
|Aviso de siete días seguidos con jornada en las últimas dos semanas|Art. 69. Solo supervisión de su ámbito. No bloquea la marca|
|Aviso de jornada en fecha con ausencia aprobada|Evita que una ausencia aprobada oculte trabajo efectivo. La marca nunca se rechaza|
|Marcas Festivo y Domingo en jornadas, sin importes|Arts. 71, 73 y 75. La prima y el salario doble los calcula nómina fuera del sistema|

## Aplicabilidad

Quinta I–XV. Registrar fracción exacta, evidencia, revisor y vigencia. Revisar microcentros, buques, tripulaciones aéreas, ferrocarril, autotransporte, maniobras públicas, deportistas profesionales, artistas y producción indicada, trabajo a domicilio, hogar, industria familiar, prospección y preparación minera, plataformas marítimas, agentes externos comprendidos y personal de confianza o categorías enumeradas con autonomía efectiva. No equiparar trabajo a domicilio con teletrabajo. Ante ambigüedad requerir revisión. Mantener las demás obligaciones y permitir adopción voluntaria.

Para aclaraciones usar fecha del registro original y versión del instrumento aplicable. Mostrar plazo orientativo hasta validar cómputo. Recibir solicitudes tardías con marca de revisión, incluso con periodo cerrado.
