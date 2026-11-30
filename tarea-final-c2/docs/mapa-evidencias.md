# Mapa de evidencias (estado al 2026-11-30: Heroku en v33, código congelado)

Revisión de Alex sobre los archivos que hay de verdad en `evidencias/` (`main` después del #141).
Puntos según [pauta.md](pauta.md). La pauta pide que **cada prueba muestre tres cosas**:

- la **entrada**;
- la **ejecución observada**, con su `id_ejecucion` (traza, log o registro);
- el **resultado**.

Columnas E / O / R / id: ✅ está · ⚠️ a medias · ❌ falta.

Estados:
- **lista:** la evidencia cubre lo que pide la pauta.
- **parcial:** hay evidencia, pero le falta algo.
- **pendiente:** no hay evidencia.

## Base (obligatoria: los extras solo cuentan con la base completa)

| Criterio | Puntos | Archivo(s) de evidencia | E | O | R | id | Estado | Qué falta | Dueño |
|---|---|---|---|---|---|---|---|---|---|
| Router + worker (dos recorridos) | parte del 1,0 | `dos-recorridos/01-consulta-politica.md`, `02-fuera-de-alcance.md`, `03-revisar-gasto.md` | ✅ | ✅ | ✅ | ✅ | **lista** | 01 y 03 recapturados el 2026-11-26 con Redis y Postgres: `consulta_politica` responde RG-03 con su fuente; `revisar_gasto` da APROBAR P02 / Peaje (03 recapturado otra vez con la traza paso a paso del ReAct). Los dos con `id_ejecucion` y `GET /registro/{id}` | Alex |
| ReAct con parada explícita | parte del 1,0 | `react/README.md` (#115: las cuatro paradas) · veredicto válido por `/chat` en `dos-recorridos/03-revisar-gasto.md` · `react/02-parada-max-pasos-gs01.txt` (`MAX_PASOS_REACT=2`) + `test_se_detiene_por_max_pasos_con_estado_error` | ✅ | ✅ | ✅ | ✅ | **lista** | 03 muestra, con su `id_ejecucion`, cada paso (herramienta y argumentos, resultado, decisión siguiente), la parada por veredicto válido en el paso 4 y el cierre (juez, fondo, registro), más una sección «Condición de parada» con las dos paradas. El tope de pasos va por terminal y prueba automática | Matías (03: Alex) |
| Delegación A2A | 0,5 | `a2a/05-uso-del-resultado-en-el-veredicto.md` (por `/chat`, con `id_ejecucion`: cómo cambia el veredicto) · `a2a/boleta-01…04-*.md` (encargo, respuesta y logs de los dos lados) · `a2a/seguridad-token-a2a.md` (canal con `TOKEN_A2A`) | ✅ | ✅ | ✅ | ✅ | **lista** (local) | Misma solicitud con la boleta 01 → **aprobar** y con la 05 (solo el monto distinto) → **observar** por el piso por verificación de `nodo_cerrar`, en `/chat` y en el registro. Si alcanza, repetirla contra Heroku | Alex |
| Seguridad (a) sin clave → 401 | parte del 0,5 | `seguridad/01-chat-sin-clave-401-local.txt` · `seguridad/01b-chat-sin-clave-401-heroku.txt` (#112, con extracto de `heroku logs`) | ✅ | ✅ | ✅ | — (un 401 no crea ejecución) | **lista** (local y Heroku) | — | Matías |
| Seguridad (b) acción no autorizada bloqueada sin ejecutarse | parte del 0,5 | `seguridad/02-bloqueo-accion-no-autorizada.md` (#109; modelo guionado, bloqueo real de `exigir_accion_permitida`, Postgres real) | ✅ | ✅ | ✅ | ✅ | **lista** (local) | Cumple los 5 controles: `bloqueado` en `/chat` y en `ejecuciones`, 0 llamadas a `registrar_veredicto`, registro igual antes y después | Matías |
| Resiliencia | 0,5 | **(a) Provocada en Heroku:** `fallo-controlado/03-fallo-provocado-heroku.md` (boleta con base64 inválido: `e2c8d231-…` → `fallback` / OBSERVAR; control `0d5d9d61-…` → `ok` / APROBAR; la rechaza el principal antes de llamar al verificador) con `fallo-controlado/03-extractos-heroku-logs.md` (extracto de `heroku logs` de las dos) · **(b) Provocada en local:** `fallo-controlado/02-fallo-provocado-local.md` (`FORZAR_FALLO_A2A=1`: `4845425f-…` → `fallback`; control `0d1f448f-…`) · **(c) Espontánea en Heroku:** `fallo-controlado/01-fallback-en-heroku.md` (`b0c5ce93-…`) · complementos de la delegación: `a2a/fallo-forzado-boleta-02-*.md`, `a2a/fallo-verificador-apagado-boleta-02-*.md`. La prueba de n8n caído es de la ampliación n8n y **no se cuenta aquí** | ✅ | ✅ | ✅ | ✅ | **lista** | Nada. De `b0c5ce93` no hay log (Heroku ya lo había rotado): no se sabe qué modelo respondió | Alex (capturas) · Sebastián (logs) |
| Despliegue con registro | 0,5 | **`despliegue/01-servicio-desplegado.md`** (Heroku: `/health` 200; `consulta_politica` `4bca456f-…` y `revisar_gasto` GS-01 `a7880a87-…`, cada una con su 202 y su `GET /registro/{id}`; la versión v33, comprobada e informada) · complemento: `docs/diagnostico-heroku-2026-11-29.md` | ✅ | ✅ | ✅ | ✅ | **lista** | — | Alex (captura) · Sebastián (despliegue) |

## Ampliaciones declaradas (+3,0 como tope)

| Ampliación | Puntos | Archivo(s) de evidencia | E | O | R | id | Estado | Qué falta | Dueño |
|---|---|---|---|---|---|---|---|---|---|
| RAG documental | 0,5 | **`ampliacion-rag/captura-20261130T150932639027Z-rag-documental.json`** (Heroku, por `/chat`, `d1147fc6-…`, 11/11: tope de hotel P03 con `[Fuente: …#P03]`, `buscar_politica`, fila guardada) · anterior: `captura-20261128T215855Z.json` (`b1ddbaee-…`) · `dos-recorridos/01-consulta-politica.md` | ✅ | ✅ | ✅ | ✅ | **lista** | No acreditado: la verificación específica de Redis por TLS ni el texto bruto de los fragmentos | Eduardo |
| Evaluación con golden set | 0,5 | `ampliacion-evaluacion/informe-20261126T193234.md` / `.json` (corrida final) | ✅ | ✅ | ✅ | ✅ (por turno) | **lista** | **57/57 casos (100 %)**, router 59/59, 0 fallos, con todo unido, Redis y verificador; armada en 3 corridas con `gemini-3.5-flash-lite` (respaldo `gemini-3.5-flash`). `MAX_PASOS_REACT=6` no cortó ningún caso | Alex |
| Memoria persistente | 0,5 | **`ampliacion-memoria/01-memoria-persistente.md`** (Heroku v33, Sebastián, #137): `c186395d-…` aprobar ($20.000 → $5.000) · reinicio comprobado · `0c553b16-…` observar por RG-08 ($5.000 guardados) · control `e7669b05-…` aprobar ($20.000 → $12.000) · script `capturar_memoria.py` y prueba local `00-prueba-local.md` | ✅ | ✅ | ✅ | ✅ | **lista** | «Cumple» | Sebastián |
| MCP | 0,5 | **`ampliacion-mcp/03-consultar-fondo-heroku-traza.md`** (+ `.log.txt`): en Heroku, por `/chat`, con `id_ejecucion` `227cd0a2-…`, la observación de `consultar_fondo(FR-001)` y el fondo antes y después (#129) · `ampliacion-mcp/02-consultar-fondo-heroku.md` (Heroku, `31d95d09-…`) · `ampliacion-mcp/01-servidor-y-herramientas.txt` (servidor y lista de herramientas) · `react/01-veredicto-gs01.txt` y `dos-recorridos/03-revisar-gasto.md` (local) | ✅ | ✅ | ✅ | ✅ | **lista** | Nada. La evidencia principal es la de Heroku con traza. El saldo «antes» parte de $200.000 porque el fondo es por hilo (contratos §9) | Matías |
| GraphRAG | 1,0 | **`ampliacion-graphrag/`** (#141): captura por cargo (`ea94c3f5-…`, `tope_para`) y de fondos FR-020 (`87af96b8-…`, `recorrido_fondo`), Heroku, por `/chat`, 11/11 cada una · `09-migracion-v2-real.md` (24/27 → 25/33 y cuatro consultas directas, informado por Eduardo) · `matriz-cumplimiento.md` · visualizaciones, CSV y validación v1 | ✅ | ✅ | ✅ | ✅ | **lista** | La reversión y la idempotencia de escritura en v2 solo están probadas por simulación | Eduardo |
| **De respaldo:** n8n A2A | 1,0 | **`ampliacion-n8n/06-heroku.md`** (Heroku v33: `8042dfd9-…`, ejecución n8n `3633` por la API, encargo y resultado usado) · **`ampliacion-n8n/`** (local): `01-encargo-a2a.md` (encargo A2A con `id_ejecucion` `0047100e-…`) · `02-ejecucion-n8n.md` (ejecución n8n `3630`, `success`, nodos y salida, por la API) · `03-respuesta-chat-y-registro.md` (solicitud `REP-FR001-20261129-3630` usada en `/chat`, `total_calza`, fila con `reposicion_fondo` y `hubo_a2a = true`) · `04-seguridad-webhook.md` (403 sin token y con token incorrecto, 0 ejecuciones) · `05-falla-n8n.md` (n8n caído: `detail` sin total) · flujo exportado en `n8n/c2tf-tesoreria-a2a.json` | ✅ | ✅ | ✅ | ✅ | **lista** (evidencia en local contra el n8n del grupo; también responde en Heroku v33: `8042dfd9-…`, ejecución n8n `3633`) | Caso distinto de la verificación de boletas: reposición de fondo (contratos §12). En Heroku ya están `N8N_WEBHOOK_URL` y `TOKEN_A2A_N8N` | Alex |

## Suma de puntos

Se cuenta como **demostrado** solo lo que está *lista*; lo *parcial* cuenta como «depende de algo
pendiente» si lo que falta está en manos del grupo, y como «en riesgo» si depende de un acceso
externo que todavía no existe o de algo que no se empezó.

| Grupo | Criterios | Puntos |
|---|---|---|
| **Demostrado** | **Base completa:** router + ReAct (1,0) + seguridad (a) y (b) (0,5) + A2A (0,5) + resiliencia (0,5) + despliegue (0,5). **Ampliación:** RAG (0,5) + MCP (0,5) + evaluación (0,5) + memoria (0,5) + GraphRAG (1,0), y n8n de respaldo (1,0) | **≈ 6,0** (3,0 de base + 3,0 de ampliación, el tope; hay 4,0 de ampliación demostrados) |
| **Depende de algo pendiente** (trabajo conocido, en manos del grupo) | — | **0** |
| **En riesgo** (no está empezado) | — | **0** |

Lectura:
- **Código congelado** desde el 2026-11-29: solo se agregan evidencias y documentación. Heroku (v33)
  tiene todo: n8n, GraphRAG con fondos y Neo4j migrado (`docs/decisiones-alex.md`, «Cierre»).
- **Base completa** (2026-11-29): router + ReAct, seguridad (a) y (b), A2A, resiliencia y despliegue,
  con evidencia en Heroku las dos últimas: `fallo-controlado/01-fallback-en-heroku.md` y
  `despliegue/01-servicio-desplegado.md`.
- **Ampliaciones:** RAG, MCP, evaluación, memoria y GraphRAG suman 3,0, el tope. n8n (1,0) queda de
  respaldo por si alguna no se acredita.
- **Ids locales:** estos `id_ejecucion` son de corridas contra un principal local y dan 404 en Heroku:
  `a65dab23`, `a078d302`, `c085820d` (dos recorridos) · `5be5196c`, `f0b7ffea` (A2A) · `c2c6f256` (bloqueo) ·
  `4845425f`, `0d1f448f` (falla provocada local) · `2398e7b6`, `e136c9c0`, `a199e0a1` (prueba local de
  memoria) · `0047100e`, `6c4065d4` (n8n local). Los demás ids de las evidencias son de Heroku.
- **Resiliencia:** el extracto de `heroku logs` de la falla provocada está en
  `fallo-controlado/03-extractos-heroku-logs.md`; de `b0c5ce93` ya no se puede obtener.

## Cómo se revisó

Se listaron los archivos de cada carpeta de `evidencias/` y se buscó en cada uno la entrada,
la ejecución observada (log o traza), el resultado y el `id_ejecucion`. Las carpetas que solo
tienen `.gitkeep` cuentan como vacías.
