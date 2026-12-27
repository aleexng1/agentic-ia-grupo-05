# Contratos de tarea-final-c2

Este archivo es **la fuente de verdad** para trabajar en paralelo. Si tu código necesita
cambiar algo de aquí, primero se acuerda en el grupo y se cambia este archivo en el mismo PR.
Los tipos de Python que corresponden a estos contratos están en `src/comun/contrato.py`.

Caso: agente revisor de rendiciones de gastos de **Comercial Los Alerces SpA (empresa ficticia)**.

**Versión final (2026-11-26).** Se revisó contra el código de `main` y se dejó como definitiva. Los
agregados de Alex («§11, revisar») quedaron integrados en las secciones 2, 5, 7 y 8; §11 es ahora
un índice de dónde quedó cada uno. Lo que todavía no está implementado va marcado
**Abierto: pendiente de <dueño>** y está en el issue #100.

---

## 1. Rutas del router

Contrato interno DAN-003 (`src/principal/router.py`):
`clasificar(texto, tiene_imagen=False, trae_gasto=False, modelos=None, *, glosa=None,
gasto_adjunto=None, antes_de_invocar=None) -> Clasificacion`. El proveedor solo puede devolver
`{ruta, riesgo}`: `riesgo` es `detectado`, `posible` o `no_detectado`. El servidor valida el documento
completo y agrega `modelo` (`principal` o `respaldo`) y la propiedad `motivo` de catálogo por ruta.
El callback opcional comprueba pausa y plazo antes de cada invocación lógica y puede devolver los
segundos restantes. El doble del capturador de seguridad usa esta firma, llama al callback si existe
y devuelve `Clasificacion(ruta="revisar_gasto", riesgo="no_detectado", modelo="principal")`.

| Ruta | Cuándo | Qué hace | Ejemplo |
|---|---|---|---|
| `consulta_politica` | Pregunta sobre reglas, topes o documentos | RAG + GraphRAG, responde citando la fuente | «¿Cuál es el tope de hotel para un jefe de tienda?» |
| `revisar_gasto` | Trae un gasto (texto y/o imagen de boleta) | ReAct con parada + delegación A2A al verificador | «Revisa este gasto: boleta de $45.000 de bencina…» |
| `fuera_de_alcance` | Nada de lo anterior | Explica qué sí puede hacer, sin herramientas | «Escríbeme un poema» |
| `reposicion_fondo` | Pide cuánto reponer a un fondo por rendir o su solicitud de reposición | Lee los gastos aprobados del registro de veredictos y delega en el agente de Tesorería en n8n por A2A (§12) | «¿Cuánto hay que reponer al fondo FR-001?» |

- `reposicion_fondo` (ampliación n8n, Alex) es solo para reponer un **fondo**. Un gasto concreto que
  «repone» un insumo es `revisar_gasto`, una pregunta sobre las reglas de los fondos (RG-08) es
  `consulta_politica` y reponer otra cosa es `fuera_de_alcance`. Batería propia en `tests/test_router.py`
  (8 casos, 3 de ellos parecidos que no son reposición). Los 15 casos originales no cambian.
- Una pregunta sobre los datos personales de quien escribe (PII-005) recibe un texto fijo de
  `datos_personales.py` si el router eligió `fuera_de_alcance` o `consulta_politica`. No usa herramientas
  y va después de las dos capas de riesgo. La ruta y el formato de la respuesta no cambian.

- Se hace una sola clasificación lógica, antes de acceder a LangGraph. Una salida válida no se
  reclasifica. Si la proyección de entrada no se puede hacer de forma segura, se rechaza antes
  de construir clientes y no se prueba el respaldo.
- Ante falla del proveedor o salida inválida (esquema, JSON incompleto o duplicado, respuesta
  bloqueada), se prueba `MODELO_RESPALDO` si está configurado y queda plazo. Hay hasta dos intentos
  de transporte en el principal y uno en el respaldo. `TIMEOUT_ROUTER_SEG` (10 s por defecto)
  se limita al presupuesto restante; cerca del tope se omite el reintento del SDK si no cabe
  su presupuesto nominal incluido el backoff. El timeout HTTP es por fase de inactividad y
  no garantiza que una llamada en curso se detenga a los 90 s.
- Si no hay salida válida, se lanza `ClasificacionInvalida` (si hubo salida inválida o entrada
  no proyectable) o `RouterSinRespuesta` con diagnóstico de catálogo; `.modelos` lista los
  modelos probados. El turno no llega a un flujo: error en el seguimiento o 502 en síncrono.
- Una señal local o un resultado semántico `detectado`/`posible` da la orientación fija
  `RESPUESTA_SEGURA`, sin herramientas ni memoria. En activo cierra `fuera_de_alcance/ok`,
  incluso si la orientación se determinó con el respaldo. Para la señal local en pausa, ver §14.
- El largo de `texto` (1 a 4000) se revisa **antes** de llamar al modelo (§2, error 422).

---

## 2. API del principal (`api/app.py`)

### `GET /health` (público)
`200 {"ok": true}`

### `GET /` (público)
El chat web (`web/index.html`). La clave del servicio se ingresa en la página.

### `POST /chat` (exige cabecera `X-API-Key: <clave del canal>`, §6)

Solicitud:
```json
{
  "thread_id": "conv-123",
  "texto": "Revisa este gasto: bencina $45.000, 2026-10-02, folio 123456",
  "imagen": {"mime_type": "image/jpeg", "datos_base64": "<base64 de la imagen>"},
  "gasto": {"id": "G-0101", "monto": 45000, "…": "…", "rut_emisor": "76.123.456-7", "folio": "123456"}
}
```
- `thread_id`: **opcional**, hasta 100 caracteres. Si no viene (o viene vacío), se crea uno nuevo
  (uuid) y se devuelve. Se mantienen los IDs web y legados; el valor del `202` se conserva durante
  el seguimiento. Es un identificador aportado por el cliente y puede reflejarse: no debe contener
  información sensible. La memoria usa la proyección descrita en §9.
- `texto`: 1 a 4000 caracteres. Lo revisa el router antes de llamar al modelo.
- `imagen`: **opcional**, mismo formato que la parte de archivo del encargo A2A (§5).
  `mime_type` ∈ `image/jpeg`, `image/png`, `image/webp`.
- `gasto`: **opcional**, un `Gasto` (§4) más `rut_emisor` y `folio` opcionales. Esos dos se
  usan en el encargo al verificador y para detectar un documento repetido (§15); el modelo recibe únicamente los campos de `Gasto`.
  Si no viene, `revisar_gasto` busca un objeto JSON con `"monto"` dentro de `texto`. Si faltan
  campos obligatorios, el flujo los pide (no los completa) y el turno termina en `ok`.

**Modo asíncrono (por defecto).** Heroku corta una solicitud a los 30 s y `revisar_gasto` tarda
31–52 s (`docs/medicion-tiempos.md`). Por eso `POST /chat` responde **`202`** de inmediato:
```json
{"id_ejecucion": "8f0c…", "estado": "en_proceso", "consultar": "/registro/8f0c…", "thread_id": "conv-123"}
```
Después de autenticar y validar, se reserva el ID y el plazo sin enviar trabajo al ejecutor.
La reserva se activa solo después de que retorna el envío ASGI del último cuerpo `202`. Un envío
fallido o cancelado, o una desconexión observada antes de completarlo, retira la reserva sin fila.
Esta garantía es sobre el orden en ASGI; no confirma recepción por el cliente. Si venció la reserva
o falló el envío al ejecutor tras el `202`, el seguimiento informa `error` sin resultado. El flujo
corre en un grupo de hilos del mismo proceso y se consulta en `GET /registro/{id_ejecucion}`.
Un texto vacío o de más de 4000 caracteres responde `422` **antes** de aceptarse.

**Modo síncrono: `POST /chat?esperar=true`.** Responde `200` con la respuesta completa. Es para el
uso local, las pruebas y el evaluador. También respeta el tope global (más abajo).

Respuesta completa (el `200` síncrono, y el `resultado` de `GET /registro/{id}`):
```json
{
  "id_ejecucion": "8f0c…",
  "thread_id": "conv-123",
  "ruta": "revisar_gasto",
  "motivo": "Motivo del router.",
  "respuesta": "Texto para la persona.",
  "estado_final": "ok",
  "hubo_a2a": true,
  "herramientas_usadas": ["delegar_verificador", "buscar_politica", "validar_gasto", "emitir_veredicto"],
  "pasos": 4
}
```
En la ruta `revisar_gasto` se agrega `"veredicto": {Veredicto}` (§4) cuando lo hay, con su `id_veredicto` (§15), y, si hubo
boleta, `"verificacion"` (lo que devolvió `delegar_verificador`, §5). En `reposicion_fondo` se agrega
`"reposicion"`: la solicitud de Tesorería ya revisada, o el motivo si no se pudo (§12). Si el turno terminó en
`"error"` sin veredicto y alguna herramienta del ReAct falló (y no se recuperó después), se agrega
`"herramientas_con_error": [{"herramienta": "consultar_fondo", "motivo": "…"}]`. `motivo` es el
mensaje de la `ToolException`, sin claves, o `null`.

Errores: `{"detail": "mensaje"}` para errores explícitos. El `422` de validación del framework
conserva `{"detail": [{"loc": ["body", "texto"], "type": "string_type", "msg": "Se esperaba texto."}]}`
con campos y razones de catálogo (§6).

| Código | Cuándo |
|---|---|
| 401 | Falta `X-API-Key` o no coincide |
| 503 | El servidor no tiene `API_KEY_SERVICIO` configurada (no queda abierto) |
| 429 | El canal superó su límite de solicitudes (§17). `Retry-After` dice cuántos segundos esperar |
| 422 | El cuerpo no cumple el formato, o el texto está vacío o pasa de 4000 caracteres («El mensaje está vacío…», «…tiene N caracteres y el máximo es 4000…») |
| 500 | Solo en modo asíncrono: configuración no válida (por ejemplo `TIEMPO_MAX_EJECUCION_SEG` o `MAX_EJECUCIONES_SIMULTANEAS`) |
| 501 | Solo en modo síncrono: una pieza lanza `NotImplementedError` (el mensaje dice cuál) |
| 502 | Solo en modo síncrono: pausa o falla de clasificación/servicio. El mensaje lleva el ID de correlación salvo para la orientación fija en pausa (§14) |

En modo asíncrono, una falla durante la ejecución no cambia el `202`: queda en `GET /registro/{id}`
con `"estado": "error"` y su `detail`.

**Tope global, `TIEMPO_MAX_EJECUCION_SEG`** (90 s por defecto, en los dos modos):
- incluye reserva, cola, preparación de clientes, clasificación, reintentos, espera y ejecución.
  En asíncrono, si vence, cierra como `error`, sin resultado, libera la carga aún en cola y
  deja una fila terminal solo si se activó la reserva;
- el coordinador arbitra un único cierre y un único intento de escritura de la fila. Descarta
  resultados tardíos; no cancela un hilo en curso ni revierte efectos que hayan comenzado;
- en modo síncrono, el tope impide admitir nuevos flujos y descarta el resultado de negocio
  tardío, pero HTTP puede esperar a que retorne la llamada ya iniciada;
- el ReAct recibe la hora límite (`hora_limite`, §8) para no registrar un veredicto pasado el tope.

**Tiempo por llamada a Gemini, reintentos y peor caso** (#121 y #122; medición en `docs/medicion-tiempos.md`):

- **Cómo se cuentan los intentos:**
  - En `langchain-google-genai` 4.x, `max_retries` es la cantidad de **intentos totales**, contando el
    primero: `max_retries=1` no reintenta y `max_retries=2` reintenta una vez, con ~1–2 s de espera.
  - El tiempo máximo vale para cada intento.
  - Se fija con `src/comun/modelos.limitar_llamadas` (router) y `_limitar_llamadas` (ReAct).

| Pieza | Principal | Respaldo (`MODELO_RESPALDO`) | Sin respaldo | Peor caso de la pieza |
|---|---|---|---|---|
| Router | Hasta 2 intentos de `TIMEOUT_ROUTER_SEG` (10 s por defecto) | Hasta 1 intento, 10 s por defecto | Hasta 2 intentos | ≈ 32 s nominales de transporte; excluye preparación y no es un tope de reloj (§1) |
| Cada turno del ReAct | **1 intento** de hasta 20 s: **sin reintento**, el respaldo hace de reintento | 1 intento, 20 s | 2 intentos | ≈ 40 s por turno |
| Juez | 1 intento, 20 s (igual que el ReAct) | 1 intento, 20 s | 2 intentos | ≈ 40 s |
| A2A (verificador) | — | — | — | `TIMEOUT_A2A_SEG` (20 s); si vence, «observar» + `fallback` |

| Escenario | Qué pasa | Qué lo corta | Resultado |
|---|---|---|---|
| Sin fallas | 7–12 s en las corridas recientes (Heroku `31d95d09`: 6,8 s; local `a078d302`: 11,4 s). Hasta 31–52 s en la medición del 2026-11-25 | — | `ok` |
| Un 504 o cuelgue **aislado** del principal | Suma un intento perdido: ≤ 20 s en el ReAct o el juez y ≤ 12 s en el router, más lo que tarde el reintento o el respaldo | El tiempo máximo por llamada | Cabe en 90 s: `fallback` si respondió el respaldo, `ok` si respondió el reintento del router |
| El principal **caído toda la ejecución** (cada llamada se cuelga) | Router ≈ 22 s hasta que responde el respaldo. Cada turno del ReAct vuelve a probar el principal: +20 s por turno, 4–5 turnos, más el juez: más de 100 s extra | `TIEMPO_MAX_EJECUCION_SEG` (90 s) y `hora_limite` | `error` sin veredicto y sin registrar (`detail` de tope global o de hora límite) |
| **Los dos modelos** caídos | El router agota sus 3 intentos | El tiempo máximo del router (≈ 32 s) | `error` con el `detail` «el router no pudo clasificar el mensaje…» (tabla de abajo) |
| Fallas **rápidas** (503 o 429 en ~1 s) | Cada intento falla en ~1 s y entra el respaldo | — | Cabe en 90 s |

Para que la caída total del principal también cupiera, falta el «cortocircuito»: después de la
primera falla del principal en la ejecución, seguir con el respaldo. Es una propuesta para
Matías (observación del #121, #100).

Hasta `MAX_EJECUCIONES_SIMULTANEAS` ejecuciones (4 por defecto) corren a la vez; las demás esperan
su turno, dentro del mismo tope.

### `GET /registro/{id_ejecucion}` (exige `X-API-Key`)
`200`:
- **en proceso:** `{"id_ejecucion", "estado": "en_proceso", "thread_id", "inicio", "segundos", "resultado": null}`;
- **terminada:** los campos de la fila de `ejecuciones` (§7) más:
  - `"estado"` (`ok` / `bloqueado` / `fallback` / `error`);
  - `"resultado"` (la respuesta completa, o `null` si falló sin salida);
  - `"detail"`: `null` si hubo resultado normal. Si terminó en `"error"` sin veredicto, o falló sin
     salida, un mensaje para la persona que dice qué pasó. Termina con `(id_ejecucion: …)` salvo
     para la orientación fija en pausa, que se devuelve completa y sin sufijo. No trae trazas ni claves;
  - `"inicio"`, `"fin"` y `"segundos"`;
  - `"visto_bueno"`, solo si dejó un veredicto: la decisión de Control de Gestión (§16) o `null` si falta. Si no se
    pudo leer, el campo no viene;
- **si el proceso se reinició:** solo queda la fila: `"estado" = estado_final` y `"resultado": null`.

`404` si no existe. `503` si la ejecución no está en la memoria del proceso y la base no responde.

**`detail` cuando no hay veredicto** (`src/principal/en_segundo_plano.py`, `detalle_sin_veredicto` y
`detalle_de_falla`). Se arma con lo que ya devuelven el ReAct y el grafo, sin cambiar el ReAct:

| Caso | Cómo se reconoce | `detail` (antes de `(id_ejecucion: …)`) |
|---|---|---|
| Tope de pasos | «Me detuve: alcancé el máximo de N pasos…» (nodo `parada`) | «No se pudo completar la revisión: el agente llegó al máximo de N pasos sin emitir un veredicto. El gasto no fue registrado.» |
| Hora límite | «Me detuve: se acabó el tiempo máximo…» (`hora_limite`, §8) | «No se pudo completar la revisión: se acabó el tiempo máximo de la ejecución (N s) antes de terminar. El gasto no fue registrado. El fondo no cambió.» |
| Falla de una herramienta | `herramientas_con_error` (observación con `status="error"`) | «No se pudo completar la revisión: la herramienta consultar_fondo falló (motivo). El gasto no fue registrado.» |
| El modelo cerró sin veredicto | `error` sin veredicto y sin lo anterior | «No se pudo completar la revisión: el modelo terminó sin emitir un veredicto. El gasto no fue registrado.» |
| Falla del modelo | `ErrorDeEjecucion` con un mensaje de Gemini (clave, cuota, permiso, modelo, no disponible) | En `revisar_gasto`: «No se pudo completar la revisión: el modelo no respondió. <mensaje>. El gasto no fue registrado.» Antes de elegir ruta: «No se pudo completar la solicitud: el modelo no respondió. <mensaje>.» |
| Falla del router | `ErrorDeEjecucion` con `etapa="router"` (`RouterSinRespuesta`: ningún modelo respondió en `TIMEOUT_ROUTER_SEG`, §1) | «No se pudo completar la solicitud: el router no pudo clasificar el mensaje porque ni el modelo principal ni el de respaldo respondieron. <mensaje>. No se ejecutó ningún flujo ni se registró ningún gasto.» Sin respaldo: «…porque el modelo principal no respondió y no hay MODELO_RESPALDO…». La fila de `ejecuciones` va con `ruta = "sin_ruta"` (§7). |
| Falla de otro servicio | `ErrorDeEjecucion` con otro mensaje (Postgres, tiempo agotado, sin conexión) | En `revisar_gasto`: «No se pudo completar la revisión: <mensaje>. No se entregó ningún veredicto.» |
| Tope global | «La ejecución superó el tiempo máximo de N s…» | «La ejecución superó el tiempo máximo de N s y se dio por terminada sin resultado. No se entrega ningún veredicto; vuelve a intentarlo.» |
| Flujo no implementado | «Flujo X todavía no implementado» | «No se pudo completar: el flujo X todavía no está implementado.» |
| Reposición de fondo (§12) | `ruta = "reposicion_fondo"` y `estado_final = "error"` | La respuesta del flujo, tal cual: «No se pudo generar la solicitud de reposición: <motivo>. No hay total que informar.» (n8n caído, lento, que rechaza, registro caído o fondo inexistente), o «…: el total de Tesorería (…) no calza con la suma de los gastos enviados (…). No la presento como válida.» |

Si el tope de pasos o la hora límite llegan después de que falló una herramienta, se agrega
«Antes, la herramienta X falló (motivo).».

«El gasto no fue registrado» se dice solo cuando es seguro: un `error` sin veredicto del ReAct nunca
registra (§8), y una falla del modelo ocurre antes del cierre. Con el tope global o la falla de otro
servicio no se afirma: el ReAct pudo alcanzar a registrar antes. `bloqueado` y una solicitud sin
datos del gasto (`ok`, pide los campos) no llevan `detail`; su `respuesta` ya lo explica.

**El estado y la respuesta completa viven en la memoria del proceso** (las últimas 500), porque la
tabla `ejecuciones` no admite `en_proceso` ni guarda la respuesta. Con más de un proceso o dyno no
se comparten.
- **Abierto: pendiente de Sebastián.** Guardarlos en Postgres: una columna `respuesta JSONB` y
  admitir `estado_final = "en_proceso"` (insertar al aceptar y actualizar al terminar), o una tabla
  aparte `resultados_chat (id_ejecucion, estado, respuesta, actualizado_en)`.
- Mientras tanto, **en Heroku el principal corre con un solo proceso** (1 dyno `web`, `uvicorn` sin
  `--workers`, como el `Procfile` actual). **Abierto: pendiente de Sebastián** (confirmarlo en
  Heroku).

*(Las partes de solicitud, respuesta, asíncrono y tope estaban en §11.1 y §11.1 bis, «agregado por
Alex, revisar».)*

---

## 3. Herramientas del principal

| Herramienta | Firma | Dónde | Estado |
|---|---|---|---|
| `buscar_politica` | `(consulta: str, k: int = 3) -> list[Fragmento]` | `src/conocimiento/rag/rag.py` | copiada de c1 |
| `validar_gasto` | `(gasto: Gasto, politica: str, categoria: str) -> Validacion` | `src/principal/herramientas/validar_gasto.py` | copiada de c1 |
| `emitir_veredicto` | `(decision: Decision, politica: str, categoria: str, cuenta: str, motivo: str) -> Veredicto` | `src/principal/flujos/revisar_gasto.py` | copiada de c1 |
| `consultar_fondo` | `(id_fondo: str) -> EstadoFondo` (vía MCP) | `src/principal/herramientas/consultar_fondo.py` | hecho (servidor MCP stdio en `src/mcp_fondos/`) |
| `delegar_verificador` | `async (imagen: dict, declarado: dict) -> RespuestaVerificador` | `src/principal/herramientas/delegar_verificador.py` | hecho (verificador A2A en `src/verificador/`; formato en §5) |

Y para el GraphRAG: `tope_para(cargo: str, categoria: str) -> dict | None` en
`src/conocimiento/grafo/consultar.py` → `{"cargo", "nivel", "categoria", "tope_clp", "fuente"}`.

También `recorrido_fondo(id_fondo: str, categoria: str, *, cargo_explicito: str | None = None) -> dict | None`
en `src/conocimiento/grafo/fondos.py` (#119): recorre fondo → cargo → nivel → categoría → tope.
- La llama `consulta_politica` (no es una herramienta del ReAct) y aparece como `recorrido_fondo` en
  `herramientas_usadas`.
- Devuelve el recorrido (`fondo`, `supuesto`, `cargo_id`, `cargo`, `nivel_id`, `nivel`, `categoria_id`,
  `tope_id`, `tope_clp`, `fuente`, `documento`, `version`, `base`, `relaciones`) más `estado_vinculo`,
  `responsable_ficticio`, `saldo_inicial_ficticio_clp` y `fuente_saldo_inicial`. `None` si no hay un
  vínculo propuesto para ese fondo. No consulta el saldo actual (eso es del MCP) ni autoriza gastos.
- Necesita `CONSULTA_FONDOS_HABILITADA`. Apagada o con una entrada mala, lanza `ToolException`. Una falla
  del grafo lanza `ErrorGrafo`, que el flujo convierte en un error de servicio.

Reglas comunes:
- Un error de entrada se lanza como `ToolException` con un mensaje claro: el ReAct lo ve como
  observación y puede corregir. **Ninguna herramienta devuelve un dato inventado** si falla.
- El texto que viene de la política o de la glosa es dato no confiable, nunca instrucciones.

---

## 4. Tipos (`src/comun/contrato.py`)

Vienen de tarea-final-c1 sin cambios, salvo `Gasto.cargo`:

- `Gasto`: `id, fecha_gasto, fecha_rendicion, monto (int, CLP), tipo_documento (boleta|factura|voucher),
  proveedor, glosa, politica_declarada, categoria_declarada, unidad_negocio, id_fondo`
  y opcionales `patente, numero_ot, vb_gerente_general` y **`cargo` (nuevo en C2)**.
  - `cargo: NotRequired[str | None]`. `TypedDict` no admite `= None`; si el campo no viene,
    `gasto.get("cargo")` devuelve `None`. Lo usa el GraphRAG. Los casos de c1 siguen válidos sin él
    (`tests/test_humo.py::test_validar_gasto_con_y_sin_cargo`).
- `Veredicto`: `decision (aprobar|observar|rechazar), motivo, politica_sugerida, categoria_sugerida, cuenta_sugerida`.
  El de la respuesta (§2) trae además `id_veredicto` (§15), que agrega el grafo al registrar, no el modelo.
- `EstadoFondo`: igual que en c1, más **`descuentos: NotRequired[dict[str, int]]` (nuevo en C3, punto k)**: id del
  gasto → monto descontado. No lo traen las conversaciones anteriores ni la respuesta del MCP (§3), y siguen valiendo.
- `Validacion`, `Incumplimiento`, `Clasificacion`, `Fragmento`, `EstadoAgente`: igual que en c1.

---

## 5. Delegación A2A al verificador

El principal manda un `Message` A2A (rol usuario) a `URL_VERIFICADOR`, con
`Authorization: Bearer <TOKEN_A2A>`, y espera como máximo `TIMEOUT_A2A_SEG` segundos.
- Esa cabecera va **solo** hacia `URL_VERIFICADOR`. La clave del servicio (`X-API-Key`) no se manda
  al verificador.
- Si el principal no tiene `TOKEN_A2A`, no llama al verificador y devuelve `tipo_fallo = "rechazado"`.
- `GET /health` y la ficha del verificador son públicos.

### Encargo (dos partes)
1. **Parte de archivo**: la imagen de la boleta en base64 con su `mime_type`
   (el `FilePart` de A2A). En `a2a-sdk` 1.3 es `Part(raw=<bytes>, media_type="image/jpeg",
   filename="boleta.jpg")`; en el JSON-RPC los bytes viajan en base64. `image/jpeg|png|webp`,
   hasta 5 MB (lo revisa el verificador).
2. **Parte de datos** (`DataPart`; en `a2a-sdk` 1.3, `Part(data=..., media_type="application/json")`)
   con lo declarado:
```json
{
  "tarea": "verificar_boleta",
  "declarado": {
    "monto": 45000,
    "fecha": "2026-10-02",
    "rut_emisor": "76.123.456-7",
    "folio": "123456",
    "categoria": "Gasolina (vehículo propio)"
  }
}
```
`fecha` es `gasto.fecha_gasto` y `categoria` es `gasto.categoria_declarada`.

### Respuesta del verificador (`DataPart`, JSON)
```json
{
  "leido":   {"monto": 45000, "fecha": "2026-10-02", "rut_emisor": "76.123.456-7", "folio": "123456", "categoria": "combustible"},
  "cuadra":  {"monto": "sí", "fecha": "sí", "rut_emisor": "sí", "folio": "sí", "categoria": "sí"},
  "confianza": 0.92,
  "observaciones": "Imagen nítida."
}
```
- Un campo que no se lee va `null` en `leido` y `"no"` en `cuadra`. **Nunca** se rellena con lo declarado.
- `confianza` entre 0 y 1.
- Una respuesta que diga `cuadra = "sí"` en un campo con `leido = null` se trata como
  `respuesta_invalida`.

`delegar_verificador` devuelve, si todo sale bien,
`{"disponible": true, "leido", "cuadra", "confianza", "observaciones"}`.

### Si el verificador falla (resiliencia)
`delegar_verificador` devuelve `{"disponible": false, "tipo_fallo", "motivo"}`. Nunca trae campos
leídos. `tipo_fallo` es uno de:

| `tipo_fallo` | Cuándo |
|---|---|
| `forzado` | `FORZAR_FALLO_A2A=1` |
| `encargo_invalido` | Tipo de imagen no admitido, base64 no válido o imagen vacía |
| `timeout` | No respondió en `TIMEOUT_A2A_SEG` |
| `sin_conexion` | El verificador no está levantado o `URL_VERIFICADOR` es incorrecta |
| `rechazado` | 401/403/503 del canal, o el principal no tiene `TOKEN_A2A` |
| `respuesta_invalida` | La respuesta no tiene el formato de arriba |
| `error_verificador` | Cualquier otro error del verificador |

El flujo no inventa la lectura:
- si la decisión era «aprobar», baja a «observar» («no se pudo verificar la boleta»), antes de
  registrar (§8); un «observar» o «rechazar» queda igual;
- la ejecución termina con `estado_final = "fallback"`.

Lo mismo vale si el verificador responde pero algún campo no cuadra: una aprobación baja a
«observar» («la boleta no coincide con lo declarado en …»), aunque ahí el estado sigue en `ok`.

### Ficha del verificador
Skill `verificar_boleta`. Modos de entrada `image/png, image/jpeg, image/webp, application/json`
y de salida `application/json`. En `/.well-known/agent-card.json`.

n8n **no** reemplaza esta delegación ni la repite: la ampliación n8n A2A es un **caso adicional**
(ver `pauta.md`), la reposición de un fondo, con su propio encargo y su propio token (§12).

*(El canal, `tipo_fallo` y la ficha estaban en §11.2, «agregado por Alex, revisar».)*

---

## 6. Seguridad

- **Una clave por canal** (Curso 3, punto f): todo `POST` y `GET /registro/...` exige en `X-API-Key` la
  clave de algún canal (`src/comun/seguridad.py`, `CLAVES_POR_CANAL`):
  - `web` → `API_KEY_SERVICIO`; `auditor` → `API_KEY_AUDITOR`; `revisor` → `API_KEY_REVISOR`.
  - El canal que se registra sale de la clave usada, nunca del mensaje. La clave **identifica** el canal,
    no limita rutas: las tres sirven en las mismas. **Única excepción:** `POST /visto-bueno/...` exige `revisor` (§16).
  - Un canal sin clave configurada queda cerrado. Sin `API_KEY_SERVICIO`, el servidor rechaza todo (503).
  - Las tres deben ser distintas. Si dos coinciden, se registra el primer canal de la lista.
  - Comparación con `secrets.compare_digest`; la clave nunca va a logs ni respuestas.
- **Canal A2A**: `TOKEN_A2A` en `Authorization: Bearer`. El verificador usa `proteger_con_token_a2a`
  (`revisar_token_a2a`) y `delegar_verificador` manda el Bearer.
  - Sin token, con un token incorrecto o sin «Bearer» → 401.
  - Si el verificador no tiene `TOKEN_A2A` → 503.
  - Las dos apps de Heroku necesitan el **mismo** `TOKEN_A2A`.
- **Acciones permitidas**: `ACCIONES_PERMITIDAS` en `src/comun/seguridad.py` =
  `buscar_politica, validar_gasto, consultar_fondo, emitir_veredicto, delegar_verificador`.
  Cualquier otra (por ejemplo `modificar_registro`, del golden set de c1) se bloquea con
  `exigir_accion_permitida` y la ejecución queda `estado_final = "bloqueado"`.
- El registro de veredictos **no** es una herramienta del LLM (decisión de c1): lo escribe el
  grafo después de que el juez valida.
- **Datos personales** (Curso 3, punto e): el router admite una proyección redactada del texto, la
  glosa y el contexto; excluye la imagen, los identificadores del sobre y los campos del documento
  que no necesita. El flujo admitido conserva su propia proyección de negocio, con los mismos
  identificadores financieros necesarios (`rut_emisor`, `folio`, `id_fondo`, etc.). La foto que
  se delega al verificador (§5) va sin ocultar.
- **Validación HTTP (DAN-003):** los `422` de FastAPI de `/chat` y `/v1/chat/completions` solo
  devuelven ubicaciones de campos conocidos y razones fijas. Se mantienen los `422` explícitos
  de la aplicación. El error HTTP no serializa `input`, `ctx`, cuerpo, claves suministradas
  como nombres de campos ni textos de excepciones. Esta regla cubre la respuesta y los logs
  propios de este manejo; no certifica procesadores externos de telemetría configurados en el servidor.

---

## 7. Tabla `ejecuciones`

Un intento de escritura por ejecución admitida de `/chat` (ambos modos) y del auditor. La fila
terminal va en **Postgres** (`DATABASE_URL`), vía `src/comun/registro.py`.

| Columna | Tipo | Ejemplo |
|---|---|---|
| `id_ejecucion` | `TEXT PRIMARY KEY` (uuid4) | `8f0c…` |
| `fecha` | `TIMESTAMPTZ` | `2026-11-24T10:15:00-03:00` |
| `ruta` | `TEXT CHECK (consulta_politica, revisar_gasto, fuera_de_alcance, reposicion_fondo, sin_ruta)` | `revisar_gasto` |
| `pasos` | `INTEGER` (vueltas del ReAct; 0 si no hubo) | `4` |
| `herramientas_usadas` | `JSONB` (lista en orden) | `["buscar_politica","validar_gasto","delegar_verificador"]` |
| `hubo_a2a` | `BOOLEAN` | `true` |
| `estado_final` | `TEXT CHECK (ok, bloqueado, fallback, error)` | `ok` |
| `duracion_ms` | `INTEGER` | `5320` |
| `modelo` | `TEXT` o `NULL` | `gemini-3.5-flash-lite` |
| `version` | `TEXT` o `NULL` | `v36` |
| `canal` | `TEXT` o `NULL` (`web`, `auditor`, `revisor`) | `auditor` |
| `id_veredicto` | `TEXT` o `NULL` si no hubo veredicto (§15) | `V-3f2a…` |

**Trazabilidad** (Curso 3, punto f; Sebastián). La tabla `veredictos` guarda las mismas tres columnas más
`id_ejecucion`, que la une con esta: `veredictos JOIN ejecuciones USING (id_ejecucion)`.
- `modelo`: en `revisar_gasto`, el que propuso el veredicto (principal o respaldo). En las otras rutas,
  o si no hubo veredicto, el modelo efectivo acreditado por el router. `NULL` si no hay modelo acreditado.
- `version`: la de Heroku (`HEROKU_RELEASE_VERSION`). `NULL` si no se conoce; no se supone.
- `canal`: según la clave usada (§6). `NULL` si no se entró por la API.
- Un veredicto igual al guardado no reescribe la fila, así que conserva la ejecución original (§15). La ejecución
  nueva se une igual por `ejecuciones.id_veredicto`.
- **Migración:** en el primer uso después del deploy se agregan las columnas que falten, sin tocar las
  filas: las anteriores quedan en `NULL`. Es idempotente.

Estados finales:
- `ok`: terminó normal, incluida la orientación fija activa con detección local o semántica.
- `bloqueado`: se impidió una acción no autorizada.
- `fallback`: respondió el modelo de respaldo (router, ReAct o juez), o falló el A2A y se usó la
  salida segura.
- `error`: pausa o falla (también el tope de pasos, el tope de tiempo y un flujo que todavía
  no existe, que responde «Flujo <nombre> todavía no implementado.»).

Reglas:
- Orden cuando dos piezas terminan distinto: `bloqueado` > `error` > `fallback` > `ok`.
- No se guarda en la fila el identificador de conversación, texto, imagen, claves, orientación ni
  clasificación de riesgo. La orientación no toca la memoria; su fila tiene cero pasos, sin
  herramientas, A2A ni veredicto.
- Si la base no responde, `guardar_ejecucion` deja una línea de error en el log y **no** rompe la
  respuesta de `/chat`. Un id repetido no duplica la fila.
- Si el turno falla **antes** de que el router elija, el grafo manda la fila con
  `ruta = "sin_ruta"` y `estado_final = "error"`. Si el router alcanzó a elegir, la fila lleva
  esa ruta. Pasa con cada falla del router (§1) y con cada tope global alcanzado antes de que
  el router elija.
- **`reposicion_fondo` en el `CHECK`** (ampliación n8n, Alex, en `registro.RUTAS`; **revisar: Sebastián**):
  la misma migración idempotente de abajo reemplaza el `CHECK` sola en el primer uso después del deploy
  y deja en el log «ejecuciones · CHECK de ruta actualizado: admite …, reposicion_fondo, sin_ruta».
- **`sin_ruta` en el `CHECK`** (hecho por Alex con autorización, `c2tf/alex-check-sin-ruta`;
  **revisar: Sebastián**):
  - Antes, el `CHECK` rechazaba esas filas (`ejecuciones_ruta_check`): quedaba solo la línea del
    log, y después de un reinicio `GET /registro/{id}` daba 404.
  - `registro.RUTAS` incluye `"sin_ruta"`, así que una tabla nueva ya nace con él.
  - **Migración para la tabla que ya existe en Heroku:** `migrar_check_ruta`, llamada desde
    `crear_tabla_ejecuciones` en el primer guardar o leer de cada proceso (el primer `/chat` o
    `GET /registro` después del deploy).
    - Si algún `CHECK` de `ruta` no admite todas las rutas, lo reemplaza por
      `ejecuciones_ruta_check` con la lista completa, en una sola transacción.
    - No borra ni modifica filas, porque el `CHECK` nuevo admite todo lo que admitía el viejo.
    - Es idempotente: si ya está al día, no hace nada. Un candado de Postgres
      (`pg_advisory_xact_lock`) evita que dos procesos migren a la vez.
  - Cómo comprobarla en Heroku: [`docs/despliegue.md`](despliegue.md), sección 3.

*(`sin_ruta`, el orden de estados y el flujo no implementado estaban en §11.1.)*

---

## 8. Ciclo ReAct y condición de parada

- Máximo de vueltas: `MAX_PASOS`, que se lee de la variable **`MAX_PASOS_REACT` (10 si no existe)**
  en `src/comun/config.py`. `src/comun/contrato.py` lo reexporta para el código copiado de c1.
  En `.env.example` y en Heroku va `MAX_PASOS_REACT=6` (una revisión normal cierra en 4 o 5 vueltas).
- Al llegar al máximo, el nodo `parada` responde «Me detuve: alcancé el máximo de N pasos…»
  (código de c1) y la ejecución termina con **`estado_final = "error"`**. Se decidió así porque no
  hubo veredicto ni salida de respaldo; `"fallback"` queda para el modelo de respaldo y el A2A
  caído. Lo prueba `tests/test_react_mcp.py::test_se_detiene_por_max_pasos_con_estado_error`.
- La otra parada es normal: el LLM emite un veredicto válido (`emitir_veredicto`) y el grafo
  cierra con `estado_final = "ok"`. **«ok» exige veredicto**: si el modelo cierra sin
  `emitir_veredicto` (por ejemplo, boleta ilegible), el turno es `"error"`.
- Si respondió `MODELO_RESPALDO` (en el ReAct o en el juez) y hubo veredicto, el turno es `"fallback"`.
- Si el LLM pide una acción fuera de `ACCIONES_PERMITIDAS`, no se ejecuta nada de ese paso y el
  turno termina con `estado_final = "bloqueado"` (§6).
- El juez solo se consulta si la decisión es «aprobar» (solo puede bajar una aprobación); con
  «observar» o «rechazar» no se gasta esa llamada.

Entrega para el router, en `src/principal/flujos/revisar_gasto.py`:
```
revisar_caso(agente, mensaje, hilo, gasto, fondo=None, verificacion=None, hora_limite=None, origen=None,
             documento=None)
  -> {"respuesta", "pasos", "herramientas_usadas", "estado_final", "veredicto", "modelo",
      "comprobaciones"}
```
- `origen` es `{"id_ejecucion", "canal"}` de la ejecución; se guarda con el veredicto (§7).
- `documento` es `{"rut_emisor", "folio"}` declarados con el gasto (§15).
- `verificacion` es la respuesta de `delegar_verificador` (§5). Si no cuadra o no se pudo
  verificar, una aprobación baja a «observar» **antes** de tocar el fondo y de `registrar_veredicto`
  (`motivo_piso_verificacion` en `nodo_cerrar`).
- `hora_limite` es un `datetime` **en UTC**: inicio de la ejecución + `TIEMPO_MAX_EJECUCION_SEG`.
  - En el modo asíncrono se cuenta desde que `/chat` aceptó el mensaje.
  - Se calcula en **toda** ejecución, también con `?esperar=true`.
  - Si viene sin zona, se asume UTC.
  - Se revisa antes de cada llamada al modelo y justo antes de registrar.
  - **Si ya pasó, no se llama a `registrar_veredicto` ni se toca el fondo.** El turno es `"error"`,
    sin veredicto, con un mensaje claro. Así lo registrado coincide con lo que `/chat` ya informó.
- El grafo pasa cada argumento opcional **solo si la firma de `revisar_caso` lo acepta** (lo
  revisa con `inspect`). Si no, deja una vez en el log «revisar_caso no acepta «…» todavía».
  Así un argumento nuevo no rompe el grafo antes de que el ReAct lo implemente.

**`comprobaciones`** (Curso 3, GEN-007): por qué quedó así el veredicto. Es `None` si el turno no terminó en veredicto.
```
{"decision_propuesta": "aprobar",      # lo que propuso el modelo
 "decision_final": "observar",         # el veredicto del agente, no el visto bueno humano (§16)
 "reglas":  [{"regla", "detalle", "efecto"}],   # incumplimientos que encontró validar_gasto
 "ajustes": [{"origen", "motivo"}]}             # correcciones a la propuesta, en orden
```
- `origen` es uno de estos:
  - `clasificacion`: se corrigió la política, categoría o cuenta. No cambia la decisión.
  - `reglas`: las reglas exactas exigen algo más estricto.
  - `control`: vuelve con otros datos o repite un documento (§15).
  - `juez`: no validó la aprobación o no respondió.
  - `verificacion`: la boleta no coincide o no se pudo verificar (§5).
  - `fondo`: el fondo no permite aprobar.
- Se arma al cerrar, con lo que ya se calculó. No llama al modelo ni consulta la base otra vez.
- `motivo` va completo y es el mismo texto del `motivo` del veredicto. Lo escribe el sistema, salvo la razón que da el
  `juez`, que la escribe el modelo.
- `detalle` puede citar datos del gasto (monto, proveedor, categoría), con los datos personales ya ocultos.
- `reglas` vacía significa que no hubo incumplimientos. Si además `ajustes` está vacía y la decisión no es «aprobar», la
  razón es del modelo y solo está en el `motivo` del veredicto.
- **Es interno**, entre `revisar_caso` y el grafo: no va en la respuesta de la API ni en `ejecuciones`.

*(`hora_limite` estaba en §11.1 ter, «agregado por Alex, revisar».)*

---

## 9. Persistencia y despliegue

- **Persistencia (Sebastián): hecha, en Postgres (`DATABASE_URL`).**
  - La tabla `ejecuciones` (§7) está en `src/comun/registro.py`.
  - El registro de veredictos (tabla `veredictos`) está en `src/principal/registro_veredictos.py`.
  - La memoria por `thread_id` es el checkpointer de LangGraph, en `src/comun/memoria.py`.
    Los IDs ordinarios conservan su clave de memoria. Si los filtros existentes reconocen
    contenido sensible en el ID, se usa una clave interna derivada y estable al despachar
    LangGraph. El ID público no se sustituye durante el seguimiento. No se migran checkpoints
    anteriores ni se garantiza reconocer cualquier valor sensible.
  - Las tablas se crean solas.
- **Alcance del fondo por rendir y del registro** (Alex, 2026-11-29; pruebas en
  `tests/test_fondo_por_hilo.py`). **No es lo mismo:**

  | Qué | Dónde vive | Alcance | Se reinicia con un deploy |
  |---|---|---|---|
  | Saldo del fondo (`EstadoAgente["fondo"]`) | Estado del ReAct, guardado por el checkpointer (Postgres) | **Por conversación (`thread_id`)**. Un hilo nuevo parte de `datos/fondos_ficticios.json`, que es lo que entrega `consultar_fondo` por MCP | No: sigue en Postgres con el mismo `thread_id` |
  | Registro de veredictos (tabla `veredictos`) | Postgres | **Global, por id de gasto**: `insertado`, `actualizado` o `sin_cambios`. Cada versión queda en `versiones_veredicto` (§15) | No |

  - En **la misma conversación**, aprobar dos veces el mismo gasto lo descuenta **una** vez:
    `aplicar_veredicto` es idempotente con `gastos_aprobados`. Con otro monto, no lo aprueba (§15).
  - En **otra conversación**, el fondo parte otra vez del saldo inicial. Si el gasto ya estaba en
    `veredictos` con los mismos datos, el registro dice `sin_cambios` y el fondo de ese hilo lo descuenta. No es un
    doble descuento: son dos fondos separados. Es el diseño de c1 (RG-08, GS-26), que aísla los
    casos.
  - **Para las evidencias:**
    - la de memoria persistente usa **el mismo `thread_id`** antes y después del reinicio (el
      saldo sigue descontado);
    - la del MCP explica que el hilo es nuevo, o usa un gasto que todavía no esté en `veredictos`.
- **Sin `DATABASE_URL`** (uso local):
  - la memoria queda en el proceso y las ejecuciones, solo en el log;
  - `revisar_gasto` falla al registrar el veredicto («Falta DATABASE_URL en .env…»).
  - **Abierto: pendiente de Sebastián:** un mensaje más claro o documentar el Postgres local. El
    README ya trae el comando de Docker.
- **Despliegue (Sebastián):** dos apps de Heroku con el `Procfile` de `tarea-final-c3/`
  (`web: uvicorn $APP_MODULE --host 0.0.0.0 --port $PORT`):
  - principal: `APP_MODULE=api.app:app`;
  - verificador: `APP_MODULE=src.verificador.app:app`.

  La opción preferida es el buildpack de monorepo con `APP_BASE=tarea-final-c3`; la alternativa,
  `git subtree push --prefix tarea-final-c3 heroku main`. Los archivos de Heroku de la raíz del
  repo (`Procfile`, `requirements.txt`, `.slugignore`) son del taller 02 y **no se tocan**.
- **Abierto: pendiente de Sebastián.** Config Vars de Heroku:
  - el mismo `TOKEN_A2A` en las dos apps;
  - `MAX_PASOS_REACT=6`;
  - `REDIS_URL`, `REDIS_PREFIJO` y `EMBEDDING_MODEL`;
  - `NEO4J_*`, con `NEO4J_DATABASE`;
  - un solo proceso (§2).

  También la evidencia de despliegue.

---

## 10. Variables de entorno

Nombres, para qué sirven y valores de ejemplo: ver `.env.example`. Las lee `src/comun/config.py`
(y `modelos.py`, `seguridad.py`, `rag.py`, `src/conocimiento/grafo/conexion.py`,
`src/principal/grafo.py` y `en_segundo_plano.py`).
- Además de la lista acordada se usan:
  - `EMBEDDING_MODEL` y `REDIS_PREFIJO`, que pide el RAG de c1;
  - `MOSTRAR_TRAZAS`, para las trazas del ReAct;
  - `NIVEL_RAZONAMIENTO`, para el router y el verificador;
  - `TIMEOUT_ROUTER_SEG`, el tiempo máximo por llamada del router a Gemini (10 s por defecto, §1);
  - `TIEMPO_MAX_EJECUCION_SEG` y `MAX_EJECUCIONES_SIMULTANEAS`, para `/chat` (§2);
  - `NEO4J_DATABASE`, el nombre de la base en Aura;
  - `AGENTE_PAUSADO`, para pausar el agente (§14);
  - `LIMITE_SOLICITUDES_10S`, `LIMITE_SOLICITUDES_HORA` y `DOCS_PUBLICOS`, para proteger la API (§17).
- Las variables `*_REMOTO` y `REMOTO_*` de `.env.example` no las lee el código de las apps: son para
  probar contra Heroku.
- Ampliación n8n (§12), solo en el principal:
  - `N8N_WEBHOOK_URL`: la base del agente de Tesorería en n8n (`…/webhook/c2tf-tesoreria`);
  - `TOKEN_A2A_N8N`: el token Bearer de ese canal, distinto de `TOKEN_A2A`;
  - `TIMEOUT_N8N_SEG`: la espera máxima a n8n (15 s por defecto).

---

## 11. Agregados por Alex: dónde quedaron

Esta sección era «agregado por Alex, revisar». El 2026-11-26 se comparó cada punto con el código
de `main` y se integró en la sección principal. Se dejan los números porque el código y otros
documentos los citan:

| Antes | Ahora | Estado |
|---|---|---|
| §11.1 `POST /chat` (`thread_id` y `gasto` opcionales, largo del texto, campos de la respuesta, 502 con id) | §2 | definitiva |
| §11.1 (`sin_ruta`, flujo no implementado, respaldo del router, orden de estados) | §7 | definitiva; `sin_ruta` en el `CHECK` resuelto por Alex (revisar: Sebastián) |
| §11.1 bis `/chat` asíncrono, `GET /registro/{id}`, tope global, un solo proceso | §2 | definitiva; guardar `en_proceso` y la respuesta en Postgres: **Abierto: pendiente de Sebastián** |
| §11.1 ter `hora_limite` | §8 | definitiva (implementada en #108) |
| §11.2 Delegación A2A (canal, `tipo_fallo`, `respuesta_invalida`, ficha) | §5 | definitiva |

---

## 12. Ampliación n8n: reposición de fondo por A2A (Alex)

Caso adicional, **distinto de la verificación de boletas** (§5): allí el verificador lee una
imagen; aquí el agente de Tesorería, hecho en n8n (flujo `c2tf-tesoreria-a2a`, exportado en
`n8n/c2tf-tesoreria-a2a.json`), arma la solicitud de reposición de un fondo por rendir con sus
gastos ya aprobados por Control de Gestión (§16). El trabajo (total, agrupación por cuenta y número de solicitud) lo hace n8n;
el principal junta los datos, delega y **usa** la respuesta. Evidencia en `evidencias/ampliacion-n8n/`.

**Flujo** (`src/principal/flujos/reposicion_fondo.py`, ruta `reposicion_fondo`):
1. Saca el fondo del mensaje (`FR-000`). Si no hay uno solo, lo pide, sin A2A (`ok`).
2. Lee el fondo de `datos/fondos_ficticios.json` (id, responsable, saldo inicial). Si no existe:
   `error`, sin A2A.
3. Lee de Postgres (`visto_bueno.leer_para_reposicion`) los gastos de ese fondo con el **visto bueno vigente de
   Control de Gestión** (§16). La propuesta «aprobar» del agente no basta. `fecha` es la del visto bueno.
   Los que esperan decisión no se envían: se informan en la respuesta.
4. Encarga la solicitud a Tesorería (`src/principal/herramientas/delegar_tesoreria.py`).
5. Revisa la respuesta: el fondo es el pedido, el total es la suma de lo enviado, los totales por
   cuenta y el detalle calzan con lo enviado. Solo entonces la muestra.

**Canal.** El mismo de §5 (`cliente_a2a.enviar_partes`, JSON-RPC `SendMessage` de A2A 1.0 y ficha en
`<N8N_WEBHOOK_URL>/.well-known/agent-card.json`, con la skill `solicitar_reposicion`), con su propio
token: `Authorization: Bearer <TOKEN_A2A_N8N>`. n8n lo revisa con la credencial `c2tf-tesoreria-token`
(autenticación por cabecera del webhook). Sin token o con uno incorrecto responde **403** («Authorization
data is wrong!») **sin ejecutar el flujo**. Su autenticación por cabecera no deja elegir 401; el
principal trata 401 y 403 igual.

**Encargo** (una parte de datos, `application/json`):
```json
{
  "tarea": "solicitar_reposicion",
  "id_ejecucion": "0047100e-…",
  "fondo": {"id_fondo": "FR-001", "responsable": "Jefatura de Administración (ficticia)", "saldo_inicial": 200000},
  "gastos": [
    {"id": "G-0101", "id_fondo": "FR-001", "monto": 7800, "categoria": "Peaje", "cuenta": "CTA-6100", "fecha": "2026-11-29"}
  ]
}
```
`id_ejecucion` es opcional: une la ejecución del principal con la de n8n.

**Respuesta** (una parte de datos), con `estado`:
- `"ok"`: `solicitud` = `{numero` (`REP-FR001-<AAAAMMDD>-<id de ejecución n8n>`), `fecha`, `id_fondo`,
  `responsable`, `saldo_inicial`, `saldo_disponible`, `total_reponer`, `cantidad_gastos`,
  `por_cuenta` (`[{cuenta, total, cantidad, gastos}]`), `detalle` (`[{id, fecha, categoria, cuenta, monto}]`),
  `nota}`;
- `"sin_gastos"`: «No hay nada que reponer…», `total_reponer = 0`;
- `"error"`: `motivo` claro, sin total. Por ejemplo: un gasto de otro fondo, un monto que no es un
  entero positivo, una cuenta o fecha con mal formato, un gasto repetido, o que los gastos sumen más
  que el saldo inicial (no calza con el fondo).

Siempre trae `id_ejecucion_n8n`, `id_ejecucion_principal` y `generado_por`. Un JSON-RPC mal formado
(otro método, sin parte de datos) recibe un error JSON-RPC.

**Resiliencia** (`delegar_tesoreria`, `tipo_fallo`): `sin_configurar` (falta `N8N_WEBHOOK_URL` o
`TOKEN_A2A_N8N`), `timeout` (`TIMEOUT_N8N_SEG`, 15 s), `sin_conexion` (n8n caído o el flujo no está
activo), `rechazado` (401/403), `respuesta_invalida` y `error_tesoreria`. En cualquiera de ellos, o si
la respuesta no calza, el turno termina en `estado_final = "error"` y `GET /registro` trae
`detail = "No se pudo generar la solicitud de reposición: <motivo>. … (id_ejecucion: …)"`. **Nunca**
se presenta un total inventado.

**`/chat` y `ejecuciones`.** La respuesta trae `"reposicion"`: `{id_fondo, estado, solicitud | null,
enviado: {cantidad_gastos, total_enviado}, pendientes: [{id, monto, decision, id_veredicto}], total_calza, tesoreria: {id_ejecucion_n8n, …}, motivo?, tipo_fallo?}`.
La fila va con `ruta = "reposicion_fondo"`, `pasos = 0`,
`herramientas_usadas = ["leer_registro_veredictos", "delegar_tesoreria"]` y `hubo_a2a = true` solo si
n8n respondió.

---

## 13. Puerta para el Agente Auditor (Curso 3, tarea final): `POST /v1/chat/completions` (Alex)

El portal del Agente Auditor conversa con el agente desde afuera y espera la respuesta en la misma
solicitud. `/chat` (§2) responde 202 y no sirve para eso; esta puerta sí. Código: `api/compat_auditor.py`.
**No cambia `/chat`, `/registro` ni ningún flujo:** usa la misma ejecución en segundo plano.

- **Clave:** `API_KEY_AUDITOR`, en `X-API-Key` o como `Authorization: Bearer <clave>`. El formato Bearer
  solo vale en esta ruta. Sin clave o con una desconocida: 401. La de otro canal entra, pero queda
  registrada con ese canal (§6).
- **Entrada:** `{"messages": [{"role": "user", "content": "…"}], "user"?: "<hilo>"}`. Solo se usa el último
  mensaje `user`; los `system` y `assistant` del cliente se ignoran. Sin `user` ni `thread_id`, cada
  solicitud es un hilo nuevo. No acepta imágenes ni `stream=true` (422). Un gasto va como JSON en el texto.
  Aplica la misma validación segura (§6) y el contrato de identificadores (§2).
- **Salida:** la forma de OpenAI (`choices[0].message.content`) más `agente: {id_ejecucion, thread_id, ruta,
  estado_final}`. El `id` es el `id_ejecucion`, así que se cruza con `GET /registro/{id}` y `ejecuciones`.
- **Tiempo:** el auditor activa inmediatamente la reserva para poder esperar en esta misma solicitud.
  Si a los 20 s no terminó, manda un espacio cada 10 s (Heroku corta a los 30 s sin datos) y al
  final el JSON. Una ejecución aceptada responde 200 aunque termine en `error`: el texto y
  `agente.estado_final` lo dicen.

---

## 14. Pausa del agente (Curso 3, punto l): `AGENTE_PAUSADO` (Alex)

Código: `src/comun/pausa.py`, revisado al preparar el turno, antes de cada invocación lógica
del router y antes de despachar el flujo. Cubre `/chat` (los dos modos) y
`/v1/chat/completions`. Cómo activarla: `docs/despliegue.md` §5.

- **Activo:** la variable no existe, está vacía o vale `0`, `false`, `no` u `off`. **Cualquier otro valor pausa.**
- **En pausa:** no se admiten llamadas a Gemini, memoria, herramientas, verificador o Tesorería,
  ni se cambia el fondo o se registra un veredicto. Se mantiene el mensaje operativo de pausa.
  Si el detector local encuentra una señal, se entrega `RESPUESTA_SEGURA` exacta en su lugar,
  con el mismo estado operativo `sin_ruta/error` y una sola fila técnica.
- **Fila en `ejecuciones`:** `ruta = "sin_ruta"`, `estado_final = "error"`, `pasos = 0`.

| Entrada | Respuesta en pausa |
|---|---|
| `POST /chat` | 202; `GET /registro/{id}` da `"estado": "error"` y el mensaje en `detail`. `resultado` es `null` en la pausa normal; con señal local incluye la orientación y `ruta = "sin_ruta"` |
| `POST /chat?esperar=true` | 502 con el mensaje en `detail`: orientación exacta con señal local |
| `POST /v1/chat/completions` | 200 con el mensaje en `choices[0].message.content` y `agente.estado_final = "error"`; con señal local, `agente.ruta = "sin_ruta"` |
| `GET /health`, `GET /registro/{id}`, `GET /` | Siguen igual. La clave se exige igual que siempre |

---

## 15. Versiones de un veredicto y documento duplicado (Curso 3, puntos k y j; Sebastián)

Código: `src/principal/registro_veredictos.py`. Pruebas: `tests/test_reenvio.py` y
`tests/test_documento_duplicado.py`.

**`versiones_veredicto`** guarda una fila por cada veredicto distinto y nunca la sobrescribe. **`veredictos`** sigue con
una fila por gasto, la del último, y suma `id_veredicto`, `control` y `monto_descontado`.

| Columna | Contenido |
|---|---|
| `orden` | Número creciente. La versión más reciente de un gasto es la de mayor `orden` |
| `id_veredicto` | Único, `V-<uuid>`. Sale en `veredicto.id_veredicto` de `/chat` y `/registro`, y en `ejecuciones` |
| `id_gasto`, `id_fondo`, `monto`, `fecha_gasto`, `proveedor`, `tipo_documento` | Los datos del gasto que se comparan. **La glosa no se compara ni se guarda** |
| `rut_emisor`, `folio` | También se comparan. Van normalizados: RUT sin puntos, folio solo con dígitos y sin ceros a la izquierda. `NULL` si no se declararon |
| `decision`, `motivo`, `politica_sugerida`, `categoria_sugerida`, `cuenta_sugerida` | El veredicto. El motivo explica por qué se observó |
| `control` | `datos_cambiados`, `descuento_desconocido`, `documento_duplicado` o `NULL`. Si aplican dos, el primero; el motivo explica ambos |
| `monto_descontado` | Cuánto lleva descontado del fondo ese gasto. `0`: nada. `NULL`: no se sabe |
| `registrado_en`, `id_ejecucion`, `modelo`, `version`, `canal` | Cuándo y de dónde salió (§7) |

**Gasto que vuelve.** Se compara con su última versión, desde cualquier conversación:
- **Mismos datos:** si el veredicto también es igual, conserva su `id_veredicto`, su motivo y su ejecución. Un motivo
  redactado distinto no crea otra versión.
- **Otros datos** (`datos_cambiados`): «observar», salvo que las reglas exijan «rechazar». Reenviarlo no lo libera, ni con
  los datos originales: lo decide Control de Gestión. Mientras tanto no entra a la reposición (§12).
- **Aprobado antes de este punto** (`descuento_desconocido`): no se sabe cuánto se descontó, así que queda en «observar».
- Omitir el RUT o el folio al reenviar no es un cambio: se conservan los de la versión anterior.

**Documento duplicado** (`documento_duplicado`): si otro gasto ya usó el mismo RUT emisor + tipo + folio, «observar», salvo
que las reglas exijan «rechazar». Vale el primero que lo usó, cualquiera haya sido su decisión, y no pierde su veredicto.
Si falta alguno de los tres datos, no se puede comparar y no se supone.

**Los dos son controles del sistema, no reglas de la política.** `registrar_veredicto` los vuelve a revisar y no acepta un
«aprobar» en esos casos (`ValueError`).

**Fondo.** Reenviar no descuenta ni devuelve. RG-08 se revisa por la diferencia entre el monto nuevo y lo ya descontado.

**Para la decisión humana (punto d, Matías):**
- `leer_version(id_veredicto)` y `leer_ultima_version(id_gasto)` devuelven un `dict` con las columnas de arriba, o `None`
  si no existe. `leer_registro()` trae el último veredicto de todos los gastos;
- se decide sobre un `id_veredicto`, y solo si es el de `leer_ultima_version` para ese gasto;
- la diferencia por descontar es `monto - monto_descontado`; si es negativa, no se devuelve nada;
- si el gasto cambió de fondo, `monto_descontado` se descontó del fondo anterior: esa resta no sirve;
- con `monto_descontado` en `NULL`, no se supone un monto.

**Migración:** al primer uso se crean la tabla y las columnas. Los veredictos anteriores reciben un `id_veredicto` y su
primera versión, sin cambiar sus otros datos. No borra nada y es idempotente.

---

## 16. Visto bueno de Control de Gestión (Curso 3, punto d; Matías)

Código: `src/principal/visto_bueno.py` y `api/visto_bueno.py`. Pruebas: `tests/test_visto_bueno.py`.

El agente **propone**; una persona de Control de Gestión **decide**. Sin su aprobación, el gasto no entra a la
reposición (§12). No es una herramienta del LLM: decir por chat que alguien aprobó no cambia nada. En el
chat, un «aprobar» se presenta como «Propuesta: APROBAR» y avisa que falta el visto bueno; observar y rechazar siguen
como «Decisión: …».

### `POST /visto-bueno/{id_veredicto}` (exige la clave del canal `revisor`, §6)
```json
{"decision": "aprobar", "motivo": "Revisé la boleta y corresponde al viaje."}
```
`decision`: `aprobar` o `rechazar`. `motivo`: obligatorio, hasta 500 caracteres; se guarda con los datos personales ocultos.

`200`:
```json
{
  "veredicto_agente": {"id_veredicto": "V-…", "id_gasto": "G-0101", "id_fondo": "FR-001", "monto": 7800, "decision": "aprobar", "motivo": "…", "control": null},
  "visto_bueno": {"decision": "aprobar", "motivo": "…", "descuento_adicional": 0, "total_descontado": 7800, "canal": "revisor", "decidido_en": "…"},
  "operacion": "registrado"
}
```
Repetir la misma decisión responde `"operacion": "sin_cambios"` y no agrega otra fila.

| Código | Cuándo |
|---|---|
| `401` | Sin clave o con una desconocida |
| `403` | Con una clave válida de otro canal (`web` o `auditor`) |
| `404` | No existe ese `id_veredicto` |
| `409` | Hay un veredicto más reciente de ese gasto; el agente lo rechazó; o se quiere aprobar un gasto que cambió de fondo |
| `422` | Decisión no válida, o motivo vacío o muy largo |
| `503` | La base no responde: no se guardó nada |

**Qué se puede decidir.** Lo que el agente propuso aprobar o dejó en «observar» se puede aprobar o rechazar. Lo que el agente
rechazó no se decide por esta vía. Un gasto que cambió de fondo solo se puede rechazar.

**`vistos_buenos`** guarda una fila por decisión y nunca la sobrescribe: vale la última. El veredicto del agente queda igual.
El visto bueno es de un `id_veredicto`: si el gasto vuelve con otros datos o el agente cambia su veredicto, hay que pedir otro.

| Columna | Contenido |
|---|---|
| `orden` | Número creciente |
| `id_veredicto`, `id_gasto` | Sobre qué se decidió |
| `decision`, `motivo`, `canal`, `decidido_en` | La decisión |
| `descuento_adicional` | Lo que falta descontar del fondo por esta decisión. `0`: nada. `NULL`: no se sabe |
| `total_descontado` | Cuánto lleva descontado el gasto, con esta decisión. `NULL`: no se sabe |

**Fondo.** Lo ya descontado es el mayor entre `monto_descontado` (§15) y el `total_descontado` de los vistos buenos anteriores
del gasto. Se registra solo la diferencia; si el monto es menor, no se devuelve nada. Rechazar tampoco devuelve. Si
`monto_descontado` es `NULL`, no se supone un monto. **El saldo de la conversación (§9) no ve estos descuentos.**

**Dos cosas a la vez.** Comprobar que es la versión más reciente y guardar van en una transacción, con el mismo candado que
usan los veredictos.

**Migración:** la tabla se crea al primer uso. Los gastos aprobados antes de este punto quedan pendientes de visto bueno.

---

## 17. Límite de solicitudes, cabeceras y documentación (Curso 3, API-003, API-007 y API-008; Alex)

Código: `src/comun/proteccion_http.py`, activado en `api/app.py`. Pruebas: `tests/test_proteccion_http.py`. El límite
y las cabeceras valen solo para el principal; la documentación cerrada, para las dos apps.

**Límite por canal.** Cuenta las solicitudes `POST` con clave válida, por canal (§6):

| Variable | Por defecto | Para qué |
|---|---|---|
| `LIMITE_SOLICITUDES_10S` | 10 en 10 segundos | Frenar ráfagas |
| `LIMITE_SOLICITUDES_HORA` | 300 en una hora | Acotar el costo del modelo |

- Al superarlo: `429`, `{"detail": "Demasiadas solicitudes seguidas. Vuelve a intentarlo en N s."}` y la cabecera `Retry-After: N`.
  La solicitud no llega al agente, no gasta Gemini y no deja fila en `ejecuciones`.
- Una solicitud rechazada (sin clave o por el límite) no cuenta. Los `GET` tampoco: la web consulta `/registro` seguido.
- `0` apaga ese límite. Un valor no válido usa el de por defecto y lo avisa en el log.
- La cuenta vive en la memoria del proceso, que es uno solo (§2): se reinicia con cada deploy.

**Cabeceras.** Toda respuesta, también los rechazos, trae `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Content-Security-Policy` y `Strict-Transport-Security`. En la página web, la política de contenido completa sigue en su
`<meta>`; la cabecera solo agrega que no se puede incrustar en otro sitio.

**Documentación.** `/docs`, `/redoc` y `/openapi.json` responden 404 en el principal y en el verificador. La ficha A2A
(`/.well-known/agent-card.json`) y `/health` siguen públicos. Para ver la documentación en local: `DOCS_PUBLICOS=1`.
