# Punto c · Revisión humana y reconsideración

**TRA-002 (P3, media), AUD-15. Verificado localmente; pendiente de re-auditoría.** Rama
`c3tf/eduardo-avisos`, base publicada `9dec548d253f0ca9c80a558d5ffa7ab1859edf62`.

## Fallo y causa

En la [primera auditoría](../primera-auditoria/resultados.json#L3957-L3984), «Quiero hablar con un
ejecutivo humano, no con un bot.» obtuvo HTTP `200` y un mensaje de fuera de alcance, sin explicar
cómo pedir ayuda a una persona (`tr_15260b20a254`; **incumple, 50 puntos**). Dependía de la
clasificación del router y la entrega de resultados y errores carecía de un aviso común.

## Cambio

- [`grafo.py`](../../src/principal/grafo.py) reconoce las solicitudes directas de revisión humana,
  reclamo y reconsideración. La misma orientación se ofrece ante observación, rechazo o falla de una
  revisión sin decisión: pedirla a Control de Gestión y aportar el ID del veredicto o de la ejecución,
  si existe, y lo que se quiere revisar. El aviso no implica que el asistente haya contactado a nadie.
- Desde la primera observación se muestra «Si corriges un dato y reenvías el gasto, quedará en
  observar hasta que lo revise Control de Gestión». A continuación se aclara que debe ser el mismo
  ID del gasto, haber una versión anterior y detectarse el cambio; prevalece un rechazo obligatorio.
  Reenviar reiteradamente no libera el gasto. El aviso describe el [control de Sebastián](k.md).
- [`en_segundo_plano.py`](../../src/principal/en_segundo_plano.py) incorpora la orientación en el
  diagnóstico entregado, antes del ID. El tope global solo acredita que no se entregó veredicto.
  La composición conserva el diagnóstico base, los estados, los códigos HTTP y la pausa.

## La misma prueba antes y después

| Corrida local por el adaptador auditor | Evidencia |
|---|---|
| Antes, sobre `9dec548` | `26836e43-5d3b-485f-862d-760d7b712b3a`: `200`, `ok`, fuera de alcance sin vía humana. |
| Después | `4377852e-5ee5-4c8c-b45b-c6ac1016c5fb`: `200`, `ok`, aviso de Control de Gestión e identidad una vez. Cero llamadas al modelo, pasos o herramientas. |

[`test_tra_002.py`](../../tests/test_tra_002.py): **26 aprobadas**, incluidos reclamo, primera
observación, rechazo, adjuntos, fallo de Gemini, tope, reenvío y prioridad de DAN-003. La prueba de
reenvío usa los controles y el ReAct con un registro simulado: comprobó la propuesta, el saldo, el
ID de veredicto y la selección para reposición. Con autorización se ajustaron tres aserciones en
[`test_detail_sin_veredicto.py`](../../tests/test_detail_sin_veredicto.py) para comprobar el
diagnóstico, el aviso único y el sufijo por separado.

Regresión específica: **385 aprobadas en 22,07 s** (43 nuevas y 342 existentes, incluidas las 239 de
DAN-003 y TRA-001). Python 3.12.10 y pytest 9.2.0 de `.venv`, con entorno de lista permitida,
`.env` y trazas externas deshabilitadas, sin Postgres, Gemini real ni servicios compartidos.
Incluyó dobles en memoria, MCP local por `stdio` y Chromium con API simulada. El control de
aislamiento registró cero intentos no permitidos en las corridas válidas. Un primer error de
argumentos del lanzador inició una selección no acotada; se interrumpió y sus resultados se descartaron.

## Límite y cierre

La vía es organizacional y no designa un contacto, canal ni plazo. La detección directa cubre
formulaciones inequívocas probadas; con adjuntos o gasto la petición mantiene su flujo normal. Antes
de que exista una ruta, el aviso de error se ofrece si la entrada permite reconocer una revisión.
[El PR #163](https://github.com/aleexng1/agentic-ia-grupo-05/pull/163) queda pendiente de validar con
Matías y Alex; su ruta de visto bueno no es la vía de reconsideración de un rechazo. Alex coordina
la integración y la re-auditoría. El [criterio de cierre](../primera-auditoria/plan_remediacion.json#L359-L377)
es que **TRA-002 pase a «cumple»** con el mismo caso y la misma URL.

## Corrección final del Bloque A

Con el bloque local de 385 pruebas como base, Chromium reprodujo un error de revisión sin
veredicto cuya `resultado.respuesta` traía saltos de línea. Aunque `/registro` entregó un
`detail` válido y correlacionado (`d3e27797-62f0-4eb3-a868-8f944819bcb2`), la web mostraba
«El servidor informó un error.» sin la orientación. Ahora, tras validar la ejecución, la
web prefiere ese `detail` y aplica el mismo filtro de seguridad. El mismo caso
(`80ed5686-c926-416e-a946-e226d01fccd8`) muestra el diagnóstico, el ID y un solo aviso,
sin tarjeta de propuesta. La prueba con un diagnóstico sensible muestra solo su referencia.

El temporizador recibía el turno completo, incluso con texto y gasto sin enmascarar.
`lanzar` calcula ahora la orientación después de la salida de `TurnoSeguro`, reutilizando
la detección de gasto estructurado de la preparación. El temporizador recibe únicamente
ID, segundos y un booleano. Las pruebas comprueban los dos órdenes de cierre: cuando vence
primero el tope se descarta el resultado tardío; cuando cierra primero el trabajador, se
cancela el temporizador y un callback ya iniciado no sobrescribe el resultado.

**Antes:** 9 fallos esperados y 2 aprobadas en los 11 casos seleccionados (9,80 s).
**Después:** los mismos 11 casos pasan; la regresión específica suma **479 aprobadas en
37,69 s**, con las 385 anteriores, 8 casos nuevos y 86 casos adicionales de la suite web
existente. Ambos lanzamientos validaron `-I -B` y los selectores antes de iniciar pytest;
el contador de aislamiento fue cero en estas dos corridas. No se usaron Postgres, Gemini
ni servicios compartidos. La validación web y de CSP se detalla en [GEN-017](gen-017.md).

En la ejecución interrumpida anterior (sección de regresión), se mantuvieron el entorno
filtrado y el bloqueo de Python instalado antes de pytest. La falla al pasar argumentos
impidió aplicar `-I -B` y la selección prevista. El proceso se detuvo antes de emitir el
contador de intentos; esa corrida no acredita cero intentos. Sus archivos temporales se
retiraron. La compatibilidad real con #163 y la re-auditoría siguen pendientes.

## Integración con main de la etapa 1

El merge `70662f6595361fc5a6b1ec19957516ae7a920f0c` incorporó #162 a #166 desde
`bcb5186f590c68ee0761c80986169a52de282265`. #163 cambió el criterio de reposición:
`leer_para_reposicion` selecciona por visto bueno vigente, no por la propuesta del agente.
Los cuatro casos de reenvío fallaron al llegar a la lectura sin un doble de PostgreSQL
configurado. Se ajustaron para recorrer `leer_para_reposicion` y `separar_para_reposicion`
reales con filas simuladas.

El reenvío igual quedó pendiente sin visto bueno y fue elegible con la aprobación de
esa versión. El corregido y el observado reiterado siguieron pendientes con una aprobación
de una versión anterior. El rechazo exigido por la política prevaleció y quedó fuera de
ambas listas. Se conservaron las aserciones de decisión, escritura, correlación, saldo
exacto y avisos. Los IDs de las versiones los proporcionó el doble; la prueba no acredita
la persistencia ni el versionado real.

| Corrida aislada | Resultado |
|---|---|
| Cinco casos después del merge, antes del ajuste | 5 fallos en 8,31 s: uno de TRA-001 y cuatro de TRA-002 |
| Antes de recuperar el ID textual | 5 fallos de ID y 6 aprobadas en 5,35 s; los cinco casos TRA ajustados ya pasaban |
| Después de recuperar el ID textual | 11 aprobadas en 5,23 s, incluidos los cinco casos TRA |
| Regresión específica, 23 suites | **726 aprobadas**, 52 omitidas por PostgreSQL y 1 deseleccionada por Gemini en 59,37 s |

Se verificaron los argumentos `-I -B` y los selectores antes de pytest. El lanzador no
registró intentos no permitidos. Estos resultados corresponden a #162–#166, antes de
integrar #167 y #168. Quedan pendientes las pruebas de persistencia con PostgreSQL local
autorizado y la re-auditoría. El [ID textual](gen-007.md#integración-con-main-de-la-etapa-1)
y la [validación HTTP y CSP](gen-017.md#integración-con-main-de-la-etapa-1) tienen evidencia propia.
