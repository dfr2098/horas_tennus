# Objetivos propuestos, sin resultados medidos

|Indicador|Meta|
|---|---|
|Instancia inicial|500 empleados, 10 empresas|
|Latencia interna p95|≤ 200 ms|
|Procesamiento de cada registro|≤ 500 ms|
|RAM backend en reposo|≤ 200 MB|
|RAM total propia en reposo|≤ 1 GB|
|Confirmados perdidos y duplicados lógicos|0 y 0|
|Contenedores propios, apps propias y APIs cartográficas pagadas|2, 0 y 0|

Protocolo propuesto. Registrar CPU, RAM, disco, sistema operativo, versiones, límites y revisión. Medir ambos contenedores en bytes decimales durante cinco minutos tras diez de estabilización, publicar máximos y caché. Separar Jaiva, máquina virtual y latencia externa de canales.

Sembrar datos sintéticos de 50 personas por empresa. Ejecutar tres rondas de 500 entradas en 60 segundos, 500 salidas posteriores y reenvío del 10 % con los mismos IDs. Separar tráfico directo y mediado, con y sin geocerca. Repetir con ráfaga de 100 concurrentes. Reiniciar datos entre rondas o diferenciar operaciones.

Cronometrar con reloj monotónico desde ingreso al adaptador interno hasta acuse durable para p95 por ruta, ordenar muestras y tomar rango superior del 95 %. Medir desde recepción del último dato requerido hasta commit de evento y salida para máximo de 500 ms. Informar también espera total, p50, p99, máximo, errores, timeouts, CPU, disco, red y cola. No ocultar fallos en percentiles. Evaluar contingencias por separado.

Por ronda normal esperar 1000 operaciones distintas. Comparar conjuntos de operaciones, eventos y folios confirmados antes y después de reinicios. Un mismo folio repetido por transporte no es doble jornada. Cualquier pérdida, duplicado o incumplimiento requiere investigación y repetición del ensayo.
