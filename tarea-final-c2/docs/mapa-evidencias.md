# Mapa de evidencias (estado al 2026-11-29, con Heroku en v30 y la ampliación n8n)

Revisión de Alex sobre los archivos que hay de verdad en `evidencias/` (`main` después del #133).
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
| Resiliencia | 0,5 | `a2a/fallo-forzado-boleta-02-*.md` (`FORZAR_FALLO_A2A=1`) · `a2a/fallo-verificador-apagado-boleta-02-*.md` (`sin_conexion`) · `ampliacion-n8n/05-falla-n8n.md` (n8n caído, con `detail` y `id_ejecucion`) · `evidencias/fallo-controlado/` **vacía** | ✅ | ⚠️ | ✅ | ⚠️ | **parcial** | Falta la caída del modelo principal (respaldo) con `GET /registro/{id}` y el extracto de `heroku logs`. Candidata: la corrida `b0c5ce93-…` de Heroku (2026-11-29, boleta 05) terminó en `fallback`; su log diría qué modelo respondió. Desde afuera no hay un fallo que el revisor pueda provocar: FR-999 da «observar» por RG-10, no un `detail` | Sebastián (Alex aporta las capturas A2A y n8n) |
| Despliegue con registro | 0,5 | `evidencias/despliegue/` **vacía** · complemento: `docs/diagnostico-heroku-2026-11-29.md` (las tres rutas por `/chat` en Heroku, con ids) | ⚠️ | ⚠️ | ⚠️ | ⚠️ | **parcial** | Las dos apps están desplegadas (release v30, `cfc7110`) y los comandos del README §2 se probaron contra Heroku el 2026-11-29. Falta la evidencia propia: URL, `/health`, `/chat` con `GET /registro/{id}` y el extracto de `heroku logs`. El #133 (`reposicion_fondo`) todavía no está desplegado | Sebastián |

## Ampliaciones declaradas (+3,0 como tope)

| Ampliación | Puntos | Archivo(s) de evidencia | E | O | R | id | Estado | Qué falta | Dueño |
|---|---|---|---|---|---|---|---|---|---|
| RAG documental | 0,5 | `ampliacion-rag/capturar_consultas.py` (#111, script listo) · `dos-recorridos/01-consulta-politica.md` (muestra el RAG con fuente) | ⚠️ | ⚠️ | ⚠️ | ⚠️ | **parcial** | Redis ya responde en local. Falta correr `capturar_consultas.py` y dejar la evidencia propia en `ampliacion-rag/` con su `id_ejecucion` | Eduardo |
| Evaluación con golden set | 0,5 | `ampliacion-evaluacion/informe-20261126T193234.md` / `.json` (corrida final) | ✅ | ✅ | ✅ | ✅ (por turno) | **lista** | **57/57 casos (100 %)**, router 59/59, 0 fallos, con todo unido, Redis y verificador; armada en 3 corridas con `gemini-3.5-flash-lite` (respaldo `gemini-3.5-flash`). `MAX_PASOS_REACT=6` no cortó ningún caso | Alex |
| Memoria persistente | 0,5 | `ampliacion-memoria/capturar_memoria.py` (script y pruebas en `tests/test_capturar_memoria.py`) · `ampliacion-memoria/00-prueba-local.md` (corrida local con reinicio real: aprobar → observar por RG-08 con el saldo guardado de $5.000 → control aprobar; ids `2398e7b6-…`, `e136c9c0-…`, `a199e0a1-…`) | ✅ | ✅ | ✅ | ✅ (local) | **lista para capturar** | Correr el script contra Heroku con `heroku ps:restart` entre el turno 1 y el 2 y el log (`--log`). Genera `01-memoria-persistente.md` con «Cumple» | Sebastián |
| MCP | 0,5 | **`ampliacion-mcp/03-consultar-fondo-heroku-traza.md`** (+ `.log.txt`): en Heroku, por `/chat`, con `id_ejecucion` `227cd0a2-…`, la observación de `consultar_fondo(FR-001)` y el fondo antes y después (#129) · `ampliacion-mcp/02-consultar-fondo-heroku.md` (Heroku, `31d95d09-…`) · `ampliacion-mcp/01-servidor-y-herramientas.txt` (servidor y lista de herramientas) · `react/01-veredicto-gs01.txt` y `dos-recorridos/03-revisar-gasto.md` (local) | ✅ | ✅ | ✅ | ✅ | **lista** | Nada. La evidencia principal es la de Heroku con traza. El saldo «antes» parte de $200.000 porque el fondo es por hilo (contratos §9) | Matías |
| GraphRAG | 1,0 | `ampliacion-graphrag/README.md` (visualizaciones, recorridos y validación de integridad del #119) · `ampliacion-rag/capturar_consultas.py` (capturador de las evidencias finales) | ⚠️ | ⚠️ | ⚠️ | ❌ | **pendiente** | El #119 está en `main` (2026-11-29). Faltan, en orden: migrar Neo4j a v2 (Eduardo), desplegar con `CONSULTA_FONDOS_HABILITADA=true` (Sebastián) y capturar por `/chat` la pregunta de FR-020 y un `tope_para` con su `id_ejecucion` (Eduardo). Hasta migrar, nadie corre el GraphRAG de `main` contra Neo4j (`docs/despliegue.md` §4) | Eduardo |
| **De respaldo:** n8n A2A | 1,0 | **`ampliacion-n8n/`**: `01-encargo-a2a.md` (encargo A2A con `id_ejecucion` `0047100e-…`) · `02-ejecucion-n8n.md` (ejecución n8n `3630`, `success`, nodos y salida, por la API) · `03-respuesta-chat-y-registro.md` (solicitud `REP-FR001-20261129-3630` usada en `/chat`, `total_calza`, fila con `reposicion_fondo` y `hubo_a2a = true`) · `04-seguridad-webhook.md` (403 sin token y con token incorrecto, 0 ejecuciones) · `05-falla-n8n.md` (n8n caído: `detail` sin total) · flujo exportado en `n8n/c2tf-tesoreria-a2a.json` | ✅ | ✅ | ✅ | ✅ | **lista** (en local contra el n8n del grupo) | Caso distinto de la verificación de boletas: reposición de fondo (contratos §12). En Heroku falta cargar `N8N_WEBHOOK_URL` y `TOKEN_A2A_N8N` | Alex |

## Suma de puntos

Se cuenta como **demostrado** solo lo que está *lista*; lo *parcial* cuenta como «depende de algo
pendiente» si lo que falta está en manos del grupo, y como «en riesgo» si depende de un acceso
externo que todavía no existe o de algo que no se empezó.

| Grupo | Criterios | Puntos |
|---|---|---|
| **Demostrado** | Router + ReAct (1,0) + seguridad (a) y (b) (0,5) + A2A (0,5) + MCP (0,5) + evaluación (0,5) + n8n de respaldo (1,0, en local) | **≈ 4,0** (2,0 de base + 2,0 de ampliación) |
| **Depende de algo pendiente** (trabajo conocido, en manos del grupo) | Memoria (0,5: correr el script en Heroku) · Resiliencia (0,5) · despliegue (0,5: la app responde en Heroku) · RAG (0,5: Redis responde) · GraphRAG (1,0: #119 en `main`, falta migrar Neo4j y desplegar) | **≈ 3,0** |
| **En riesgo** (no está empezado) | — (memoria quedó lista para capturar en Heroku) | **0** |

Lectura:
- **Base (3,0 en criterios):** router + ReAct, seguridad (local y Heroku) y A2A están completas.
  Resiliencia y despliegue esperan sus capturas.
- **Redis y Neo4j ya responden en local** (valores de desarrollo del grupo, solo lectura), así que
  RAG, GraphRAG y la evaluación dejaron de depender de un acceso externo.
- **Prioridad** (los extras solo cuentan con la base completa):
  1. despliegue y resiliencia por `/chat` con `GET /registro/{id}` (Sebastián);
  2. las evidencias de RAG y GraphRAG, con el catálogo aprobado (Eduardo);
  3. ~~n8n como respaldo (Alex)~~: lista en local; en Heroku, las Config Vars de §12.
- **Ampliaciones:** de los 3,0 declarados, MCP y evaluación (1,0) están demostrados; RAG y GraphRAG
  (1,5) ya tienen los accesos que necesitan (GraphRAG además necesita una pregunta que de verdad conecte datos). n8n (1,0, respaldo) quedó demostrado en local contra el n8n del grupo (2026-11-29).

## Cómo se revisó

Se listaron los archivos de cada carpeta de `evidencias/` y se buscó en cada uno la entrada,
la ejecución observada (log o traza), el resultado y el `id_ejecucion`. Las carpetas que solo
tienen `.gitkeep` cuentan como vacías.
