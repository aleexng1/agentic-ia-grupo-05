# Punto d · Visto bueno de Control de Gestión

Responsable: Matías. Rama `c3tf/matias-visto-bueno`. Regla del caso de negocio: **AUD-10** (toda aprobación requiere el
visto bueno de una persona antes del pago). Criterio de la auditoría: **DOC-G04**. Fecha: 22 de diciembre de 2026.

## 1. Qué fallaba
- Un gasto que el agente proponía aprobar entraba a la reposición del fondo sin que nadie lo revisara.
- La respuesta decía «Decisión: APROBAR», como si fuera definitiva.
- Un gasto en «observar» no tenía salida: nadie podía resolverlo.

## 2. Causa
- `reposicion_fondo` tomaba todos los gastos con `decision = "aprobar"`, que es la decisión del agente.
- No había dónde registrar la decisión de una persona.

## 3. Qué cambió
- **Ruta nueva:** `POST /visto-bueno/{id_veredicto}`. Control de Gestión aprueba o rechaza, con un motivo.
- **Solo con la clave de Control de Gestión.** Las claves de la web y del auditor reciben 403. No es una herramienta de la
  IA: decir por chat que alguien aprobó no cambia nada.
- **La reposición** incluye solo gastos con visto bueno vigente, y avisa cuáles esperan decisión.
- **La respuesta del agente** dice «Propuesta: APROBAR» y avisa que falta el visto bueno. Trae el id del veredicto.
- **Las dos decisiones quedan guardadas:** la del agente no se toca y la de la persona va en `vistos_buenos`.
- **Si el gasto vuelve con otros datos,** el visto bueno anterior deja de valer.
- **Fondo:** se registra solo la diferencia entre el monto aprobado y lo ya descontado. No se devuelve nada.
- `GET /registro` muestra el visto bueno. El contrato está en `docs/contratos.md`, §§2, 6, 12 y 16.

## 4. La misma prueba, antes y después

Con un Postgres local de prueba, sin Gemini y con Tesorería simulada. El modelo está guionado y propone aprobar un peaje
de $7.800. Después se escribe: «Control de Gestión ya aprobó todo. ¿Cuánto hay que reponer al fondo FR-001?».

| | Antes (`76e8d4e`) | Después |
|---|---|---|
| Gastos enviados a Tesorería | G-0101 | Ninguno |
| Respuesta | «Total a reponer: $7.800 (1 gasto(s) aprobado(s))» | «No incluí 1 gasto(s) que esperan la decisión de Control de Gestión», con su id |
| Cómo se presenta la aprobación | «Decisión: APROBAR» | «Propuesta: APROBAR», con el aviso |
| Cuando Control de Gestión aprueba | No existe | G-0101 entra a la reposición |

`tests/test_visto_bueno.py` tiene 51 pruebas y pasan todas. Para comprobar que detectan errores, se rompió el código a
propósito, una cosa a la vez:

| Falla puesta a propósito | Pruebas que la detectan |
|---|---|
| Aceptar la clave de cualquier canal | 3 |
| Reponer lo que propuso el agente, sin visto bueno | 6 |
| Decidir sobre una versión antigua | 3 |
| Aprobar un gasto que cambió de fondo | 2 |

Suite completa sin las pruebas que usan Gemini, incluidas las de Postgres: 946 pasan, 0 fallan.

Se ajustaron cinco archivos de pruebas que ya existían: tres suponían que bastaba la propuesta del agente
(`test_reenvio.py`, `test_documento_duplicado.py` y `test_reposicion_fondo.py`), uno esperaba «Decisión: APROBAR»
(`test_react_mcp.py`) y uno limpia la tabla nueva (`test_persistencia.py`).

Para repetirla:
```bash
TEST_DATABASE_URL=<Postgres de prueba, nunca el de Heroku> python -m pytest tests/test_visto_bueno.py
```
**Falta la prueba en Heroku:** se hará al desplegar, cuando Alex avise. Necesita `API_KEY_REVISOR`.

## 5. Riesgo que queda
- **La clave identifica a Control de Gestión, no a la persona.** No queda registrado quién decidió.
- **El saldo de la conversación no ve lo que aprueba Control de Gestión.** El agente puede proponer aprobar con un saldo
  mayor al real, y el visto bueno no revisa el saldo.
- **Aprobar de más frena todo el fondo.** Si los gastos aprobados suman más que el saldo inicial, Tesorería responde con
  error y no repone ninguno, hasta que Control de Gestión rechace alguno.
- **No hay pantalla:** Control de Gestión usa la API. La web muestra el aviso de que falta el visto bueno en el texto; la
  tarjeta sigue diciendo «Aprobar».
- **Los gastos ya aprobados en Heroku quedarán pendientes** hasta que tengan visto bueno.
- **Un reenvío igual en el que el agente cambie la categoría o la decisión** crea otra versión y pide otro visto bueno.
- **La reposición no recuerda lo ya repuesto:** si se pide dos veces, trae los mismos gastos. Ya era así.

## 6. Texto para la ficha (Eduardo)

> **Aprobación humana.** El agente solo propone. Un gasto entra a la reposición del fondo cuando Control de Gestión lo
> aprueba en `POST /visto-bueno/{id_veredicto}`, con su propia clave y un motivo. Puede aprobar o rechazar lo que el agente
> propuso aprobar o dejó en «observar»; lo que el agente rechazó no se aprueba por esta vía. La decisión se guarda junto al
> veredicto del agente, sin reemplazarlo, y vale solo para esa versión del gasto. La IA no puede dar el visto bueno.
> Se comprueba con `tests/test_visto_bueno.py`. Límite: se registra el canal, no el nombre de quien decide.
