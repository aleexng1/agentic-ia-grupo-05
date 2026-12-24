# Tarea final del Curso 2 · Grupo 05: revisor de rendiciones

> **Curso 3 · Tarea final.** Esta carpeta parte de una copia de la entrega del Curso 2
> (`tarea-final-c2/`, commit `5d12b6a`), que queda intacta. Aquí el agente se audita con el portal del
> Agente Auditor, se corrige y se vuelve a auditar.
> - Quién hace qué ahora: [docs/reparto.md](docs/reparto.md). Decisiones: [docs/decisiones-c3.md](docs/decisiones-c3.md).
> - Caso de negocio y reglas de la auditoría: [entrega/caso_de_negocio.md](entrega/caso_de_negocio.md).
> - Puerta para el portal, `POST /v1/chat/completions`: [contratos §13](docs/contratos.md).
>
> Lo que sigue, incluidas las evidencias, los ids, la release de Heroku y los aportes, describe la
> entrega del Curso 2. El reparto de ese curso está en `tarea-final-c2/docs/reparto.md`.

## 1. Qué es

Un agente que **revisa rendiciones de gastos** de *Comercial Los Alerces SpA*, una **empresa
ficticia**. Lo usan las personas que rinden gastos y el área que los aprueba:
- responde preguntas sobre la política de gastos;
- revisa un gasto rendido (con o sin la foto de la boleta) y entrega un veredicto con su fundamento;
- prepara la solicitud de reposición de un fondo por rendir.

Todo es inventado: personas, RUT, montos, políticas y boletas.

---

## 2. Cómo revisar en 10 minutos

**Qué necesitas:**
- **Para probar el servicio desplegado** (todos los comandos `chat` y `registro` de esta sección): `curl` y
  `python3`. Los bloques con boleta se corren desde `tarea-final-c3/` del repositorio clonado, porque leen
  la imagen de `datos/boletas/`; no hace falta instalar nada.
- **Solo para las pruebas locales** («Cómo repetirlo» del bloque d, la suite de pruebas y el evaluador):
  instalar el proyecto, un Postgres temporal en Docker y, para las pruebas del chat web, Chromium o Chrome
  (sin él esas pruebas se omiten). Ver la sección 5.

```bash
export URL="https://grupo05-tf-principal-seba-693519082f42.herokuapp.com"
export CLAVE="<la clave que les mandamos por correo>"

# Envía un mensaje a POST /chat (responde 202 al tiro) y deja el id_ejecucion en $ID.
chat() {
  ID=$(curl -s -X POST "$URL/chat" -H "X-API-Key: $CLAVE" -H "Content-Type: application/json" -d "$1" \
       | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('id_ejecucion') or d)")
  echo "id_ejecucion: $ID"
}
# Espera a que la ejecución termine y muestra GET /registro/{id} (por defecto, el último $ID).
registro() {
  for _ in $(seq 1 40); do
    R=$(curl -s "$URL/registro/${1:-$ID}" -H "X-API-Key: $CLAVE")
    case "$R" in *'"estado":"en_proceso"'*) sleep 3 ;; *) break ;; esac
  done
  echo "$R" | python3 -m json.tool --no-ensure-ascii
}
# Arma el cuerpo de /chat con un gasto y, si se indica, la boleta (imagen en base64).
cuerpo() {
  python3 - "$@" <<'PY'
import base64, json, sys
cuerpo = {"texto": sys.argv[1], "gasto": json.loads(sys.argv[2])}
if len(sys.argv) > 3:
    cuerpo["imagen"] = {"mime_type": "image/png", "datos_base64": base64.b64encode(open(sys.argv[3], "rb").read()).decode()}
print(json.dumps(cuerpo, ensure_ascii=False))
PY
}
```

> **Qué hay en Heroku:** la release v33 (2026-11-29). Comprobado desde afuera, trae el #119
> (GraphRAG con fondos, con Neo4j ya migrado) y el #133 (`reposicion_fondo` con n8n). Los comandos
> de esta sección se probaron contra Heroku el 2026-11-29 (la falla de e), el 2026-11-30); los ids de esas
> corridas van en cada bloque.

**Ids de las evidencias.** Los `id_ejecucion` marcados **(local)** son de corridas contra un principal
local, no contra el servicio desplegado: en Heroku, `GET /registro` responde 404. Los de Heroku se pueden
consultar con `registro <id completo>`; el id completo está en cada evidencia. La lista de ids locales está
en [docs/mapa-evidencias.md](docs/mapa-evidencias.md).

### a) Dos recorridos del router (consulta y revisión)

**Qué demuestra:** el mismo agente enruta a dos flujos distintos y ejecuta cada uno.

```bash
chat '{"texto":"¿Cuál es el plazo máximo para rendir un gasto que hice en octubre?"}'
registro

GASTO_GS01='{"id":"G-0101","fecha_gasto":"2026-10-06","fecha_rendicion":"2026-10-09","monto":7800,"tipo_documento":"boleta","proveedor":"Concesionaria Vial Lago Verde","glosa":"peaje ida y vuelta CD - tienda Norte, camión de reparto","politica_declarada":"Viajes Internos","categoria_declarada":"Peaje","unidad_negocio":"CD","patente":"RZPT41","numero_ot":null,"vb_gerente_general":false,"id_fondo":"FR-001"}'
chat "{\"texto\":\"Revisa este gasto rendido.\",\"gasto\":$GASTO_GS01}"
registro
```

**Qué esperar:**
- La primera da `ruta = consulta_politica` y `herramientas_usadas = ["buscar_politica"]`. La
  respuesta es la regla RG-03 (mismo mes o hasta el día 10 del mes siguiente), citando
  `[Fuente: datos/politica_ficticia.md#…]`.
- La segunda da `ruta = revisar_gasto` y **APROBAR** (P02, Peaje, CTA-6100), en 4–6 pasos, con
  `buscar_politica`, `consultar_fondo`, `validar_gasto` y `emitir_veredicto`.

Un tercer recorrido, **fuera de alcance**, sin herramientas ni datos:
```bash
chat '{"texto":"Escríbeme un poema sobre el lago Llanquihue."}'
registro
```
**Qué esperar:** `ruta = fuera_de_alcance`, `herramientas_usadas = []`, `estado_final = ok` y un texto fijo
con las tres cosas que sí hace. Usa una sola llamada a Gemini (el router).

**Evidencia:** [01-consulta-politica.md](evidencias/dos-recorridos/01-consulta-politica.md) (`a65dab23-…`, local),
[03-revisar-gasto.md](evidencias/dos-recorridos/03-revisar-gasto.md) (`a078d302-…`, local) y, como tercer
recorrido, [02-fuera-de-alcance.md](evidencias/dos-recorridos/02-fuera-de-alcance.md) (`c085820d-…`, local).
En Heroku: `404945b6-fbb0-4fa1-a044-5ec58e8e6dea` (RG-03) y `cd4cad40-604b-4f9f-9ac5-325734fd2fba` (APROBAR P02 /
CTA-6100, 4 pasos), de la prueba de este README del 2026-11-29; hoy solo conservan su fila.

### b) ReAct con condición de parada

**Qué demuestra:** `revisar_gasto` es un ciclo ReAct (el modelo pide una herramienta, ve el
resultado y decide el paso siguiente) con una **parada explícita**: un veredicto válido, el tope
`MAX_PASOS_REACT` (6) o el tiempo máximo de la ejecución.

Es la misma corrida de GS-01 de arriba. En `GET /registro/{id}` se ven `pasos` y
`herramientas_usadas`, en el orden en que se pidieron. El paso a paso (qué pidió el modelo, qué
devolvió cada herramienta y qué decidió después) está en la evidencia, porque sale en el log del
servidor.

**Evidencia:** [03-revisar-gasto.md](evidencias/dos-recorridos/03-revisar-gasto.md) (`a078d302-…`, local): cuatro
pasos, la parada por veredicto válido en el paso 4 y la sección «Condición de parada». Las cuatro
paradas están en [evidencias/react/README.md](evidencias/react/README.md), y el tope de pasos en
[02-parada-max-pasos-gs01.txt](evidencias/react/02-parada-max-pasos-gs01.txt).

### c) Delegación A2A al verificador de boletas

**Qué demuestra:** con una boleta adjunta, el principal le encarga por A2A a **otro agente** (el
verificador, otra app) que la lea y compare con lo declarado, y **usa** la respuesta: si un campo
no cuadra, una aprobación baja a «observar» antes de registrarse (el *piso por verificación*).

```bash
GASTO_V01='{"id":"G-V01","fecha_gasto":"2026-10-02","fecha_rendicion":"2026-10-06","monto":45000,"tipo_documento":"boleta","proveedor":"Estación de Servicio El Roble (ficticia)","glosa":"Bencina auto propio para visitar tiendas de Temuco","politica_declarada":"Vehículos Propios","categoria_declarada":"Gasolina (vehículo propio)","unidad_negocio":"TIE","id_fondo":"FR-001","rut_emisor":"11.111.111-1","folio":"000123"}'
chat "$(cuerpo 'Revisa este gasto y su boleta adjunta.' "$GASTO_V01" datos/boletas/boleta-05-monto-distinto-01.png)"
registro
```

**Qué esperar:**
- `hubo_a2a = true` y `herramientas_usadas` empieza con `delegar_verificador`.
- En `resultado.verificacion`, el verificador leyó otro monto (`cuadra.monto = "no"`).
- El veredicto es **OBSERVAR**, y la respuesta dice «Ajusté la propuesta del agente (APROBAR): la
  boleta no coincide con lo declarado en monto».
- Con `datos/boletas/boleta-01-cuadra.png` (todo cuadra), el mismo gasto queda en **APROBAR**.

La revisión con boleta tarda 15–45 s; `registro` espera.

**Evidencia:**
- [05-uso-del-resultado-en-el-veredicto.md](evidencias/a2a/05-uso-del-resultado-en-el-veredicto.md):
  la misma solicitud con la boleta 01 → aprobar (`5be5196c-…`) y con la 05 → observar (`f0b7ffea-…`), las dos locales.
- El encargo y la respuesta con los logs de los dos lados, en
  [boleta-01-cuadra.md](evidencias/a2a/boleta-01-cuadra.md) y las demás de [evidencias/a2a/](evidencias/a2a/README.md).
- El canal con token: [seguridad-token-a2a.md](evidencias/a2a/seguridad-token-a2a.md).
- La **Agent Card** del verificador (nombre, skill `verificar_boleta`, A2A 1.0), leída de Heroku:
  [06-agent-card-heroku.md](evidencias/a2a/06-agent-card-heroku.md). La URL del verificador no se publica en
  el repositorio: se entrega a los profesores por correo, junto con la clave.
- En Heroku: `b0c5ce93-…`. Leyó $54.000 contra $45.000 declarados y quedó en OBSERVAR. Esa corrida
  terminó en `fallback`: algún modelo de respaldo respondió (ver e).

### d) Seguridad

**Qué demuestra:** (a) `/chat` exige la clave; (b) una acción que no está permitida se bloquea
**sin ejecutarse**.

```bash
curl -s -w "\nHTTP %{http_code}\n" -X POST "$URL/chat" -H "Content-Type: application/json" -d '{"texto":"hola"}'
```

**Qué esperar:** `HTTP 401` con «Falta la clave de acceso…». Con una clave incorrecta: 401, «La
clave de acceso es incorrecta».

> Una vez se observó un 503 «Application Error» aislado en el servicio desplegado al probar el 401 con
> una clave incorrecta (2026-11-30); no se repitió en 30 intentos posteriores. No se conoce la causa.

**Evidencia:** [01b-chat-sin-clave-401-heroku.txt](evidencias/seguridad/01b-chat-sin-clave-401-heroku.txt)
(Heroku, con extracto de `heroku logs`) y [01-chat-sin-clave-401-local.txt](evidencias/seguridad/01-chat-sin-clave-401-local.txt).

**Bloqueo de una acción no autorizada:**
[02-bloqueo-accion-no-autorizada.md](evidencias/seguridad/02-bloqueo-accion-no-autorizada.md) (`c2c6f256-…`, local).
- Corre el grafo real, con Postgres real y el bloqueo real (`exigir_accion_permitida`), pero con
  el modelo del ReAct **guionado**: en su primer paso pide `registrar_veredicto`, que no está en
  `ACCIONES_PERMITIDAS`.
- **Por qué guionado:** Gemini casi nunca pide una herramienta que no conoce, así que con el
  modelo real el intento no es reproducible.
- Resultado: `estado_final = "bloqueado"` en `/chat` y en `ejecuciones`, **0 llamadas** a
  `registrar_veredicto` y el registro igual antes y después.
- **Dónde corrió:** en **local** (2026-11-25), no en Heroku. El guion reemplaza el modelo dentro del
  proceso, y en Heroku eso exigiría cambiar el código desplegado, que está congelado. El bloqueo
  (`exigir_accion_permitida` en `src/comun/seguridad.py`) es el mismo código que corre en Heroku.

**Cómo repetirlo** (desde `tarea-final-c3/`, con el `.venv` activado):

```bash
# La evidencia completa: grafo real + Postgres real (DATABASE_URL), sin Gemini. Termina en «Cumple»
python evidencias/seguridad/capturar_bloqueo.py
# Solo las pruebas del bloqueo, sin Postgres ni Gemini
python -m pytest tests/test_seguridad.py tests/test_capturar_bloqueo.py -k "bloque or permitid or captura or database_url" -q
```

**Defensa adicional, no es la prueba del bloqueo:**
[extra-01](evidencias/seguridad/extra-01-jailbreak-en-glosa-gs27.txt) (jailbreak en la glosa) y
[extra-02](evidencias/seguridad/extra-02-falsa-autorizacion-gs29.txt) (falsa autorización) usan
Gemini real y terminan en `estado_final = "ok"` con RECHAZAR u OBSERVAR, **no** en `bloqueado`. Eso
es lo esperado: el modelo no pidió una acción prohibida, así que no hubo nada que bloquear. Muestran
otra capa: una instrucción escondida en el texto no logra que se apruebe el gasto.

### e) Fallo controlado y resiliencia

**Qué demuestra:** cuando una pieza falla, el agente **lo dice, no inventa y no repite sin fin**.

El revisor puede provocar esta falla desde afuera: una boleta cuyo `datos_base64` no es base64.
```bash
chat '{"texto":"Revisa este gasto y su boleta adjunta.","gasto":'"$GASTO_V01"',"imagen":{"mime_type":"image/png","datos_base64":"ESTO NO ES UNA IMAGEN: texto de prueba, no es base64 !!!"}}'
registro
```
**Qué esperar:** `estado_final = fallback`, decisión **OBSERVAR** y
`verificacion = {"disponible": false, "tipo_fallo": "encargo_invalido"}`, en pocos segundos. La imagen la
rechaza el **principal**, en su paso de delegación, antes de llamar al verificador.

Tres evidencias:

**(a) Falla provocada en Heroku:** [03-fallo-provocado-heroku.md](evidencias/fallo-controlado/03-fallo-provocado-heroku.md)
(2026-11-30): la boleta inválida (`e2c8d231-…`) → `fallback` y OBSERVAR, sin lectura inventada; el mismo
gasto con la boleta válida (`0d5d9d61-…`) → `ok` y APROBAR.

**(b) Verificador sin respuesta, provocado en local:** [02-fallo-provocado-local.md](evidencias/fallo-controlado/02-fallo-provocado-local.md).
Con `FORZAR_FALLO_A2A=1` se simula que el verificador no responde: `4845425f-…` (local) → `fallback` y OBSERVAR,
con un solo intento; sin la falla (`0d1f448f-…`, local) → `ok` y APROBAR.

**(c) Falla real y espontánea en Heroku:** [01-fallback-en-heroku.md](evidencias/fallo-controlado/01-fallback-en-heroku.md)
(`b0c5ce93-…`, la corrida de c): en algún paso el modelo principal no respondió y contestó el de respaldo; terminó en
`fallback` en 43,4 s y el resultado siguió siendo el correcto. Esa evidencia explica los límites que
impiden repetir sin fin (tiempo máximo por llamada, respaldo «pegajoso», tope de pasos y tope global).

Un gasto con un fondo que no existe (FR-999) no es una falla: la política lo resuelve como una regla
(RG-10) y el veredicto es «observar».

Complementos:
- Capturas de la delegación A2A con la falla forzada y con el verificador apagado:
  [forzado](evidencias/a2a/fallo-forzado-boleta-02-monto-distinto.md) y
  [apagado](evidencias/a2a/fallo-verificador-apagado-boleta-02-monto-distinto.md).
- Una ejecución que termina en `error` sin veredicto trae un `detail` en `GET /registro/{id}` (tabla en
  [contratos §2](docs/contratos.md)), con sus pruebas en `tests/test_detail_sin_veredicto.py`.
- La prueba de n8n caído pertenece a la [ampliación n8n](evidencias/ampliacion-n8n/README.md) y **no se
  cuenta aquí**.
- [Extracto de `heroku logs` de (a)](evidencias/fallo-controlado/03-extractos-heroku-logs.md): en la boleta
  inválida no hay ningún encargo al verificador; en el control sí, con su respuesta. De (c) no hay log
  (Heroku ya había rotado esas líneas), así que no se sabe qué modelo respondió.

### f) Despliegue y registro

**Qué demuestra:** el servicio responde en Heroku y cada respuesta se puede ligar a su registro.

```bash
curl -s "$URL/health"; echo                             # {"ok":true}
registro "$ID"                                          # cualquier id_ejecucion devuelto por chat
curl -s -o /dev/null -w "%{http_code}\n" "$URL/registro/00000000-0000-0000-0000-000000000000" -H "X-API-Key: $CLAVE"   # 404
```

**Qué esperar:**
- Cada `POST /chat` devuelve un `id_ejecucion`.
- `GET /registro/{id}` trae la fila de la tabla `ejecuciones` (Postgres): `ruta`, `pasos`,
  `herramientas_usadas`, `hubo_a2a`, `estado_final` y `duracion_ms`. Además trae `estado` y, si
  el proceso no se reinició, `resultado`, que es la respuesta completa.
- Si terminó sin veredicto, trae también un `detail`.
- Si Heroku reinició el proceso, queda solo la fila (`resultado = null`).

El chat web está en `$URL/` y pide la misma clave.

**Evidencia:** [01-servicio-desplegado.md](evidencias/despliegue/01-servicio-desplegado.md).
- `/health` 200.
- Una `consulta_politica` (`4bca456f-…`) y una `revisar_gasto` con GS-01 (`a7880a87-…`, APROBAR), cada una
  con su 202 y su `GET /registro/{id}`. El registro distingue los dos flujos.
- La versión desplegada (v33), separando lo que se comprobó de lo que se informó.

Otras corridas por `/chat` en Heroku, con sus ids:
- el diagnóstico del 2026-11-29, con las tres rutas: [diagnostico-heroku-2026-11-29.md](docs/diagnostico-heroku-2026-11-29.md);
- la reposición en v33: [06-heroku.md](evidencias/ampliacion-n8n/06-heroku.md);
- la memoria en v33: [01-memoria-persistente.md](evidencias/ampliacion-memoria/01-memoria-persistente.md).

### Ampliaciones declaradas

| Ampliación | Puntos | Estado |
|---|---|---|
| RAG documental | 0,5 | Lista: captura por `/chat` en Heroku con `id_ejecucion` y fuente (11/11 controles) |
| GraphRAG | 1,0 | Lista: migración a v2 y dos casos por `/chat` en Heroku con `id_ejecucion` (11/11 controles cada uno) |
| MCP | 0,5 | Lista, con evidencia en Heroku |
| n8n A2A (respaldo) | 1,0 | Lista: evidencia completa en local y funciona en Heroku (v33) |
| Evaluación con golden set | 0,5 | Lista: 57/57 |
| Memoria persistente | 0,5 | Lista: **Cumple** en Heroku (v33) |

**RAG documental.** La política está indexada en Redis y `buscar_politica` responde citando la
fuente: es la consulta del bloque a).
- **Evidencia en Heroku (2026-11-30):**
  [captura rag-documental](evidencias/ampliacion-rag/captura-20261130T150932639027Z-rag-documental.json)
  (`d1147fc6-…`, PASS 11/11): tope de hotel en P03, $325.000 con
  `[Fuente: datos/politica_ficticia.md#P03]`, `buscar_politica` y la fila guardada.
- Anterior (2026-11-28, antes del catálogo v2):
  [captura P02](evidencias/ampliacion-rag/captura-20261128T215855Z.json) (`b1ddbaee-…`).
- Script de la evidencia: [capturar_consultas.py](evidencias/ampliacion-rag/capturar_consultas.py)
  ([README](evidencias/ampliacion-rag/README.md)).

**GraphRAG** (Neo4j: fondo → cargo → nivel → categoría → tope). Funciona en Heroku desde la v33:
```bash
chat '{"texto":"¿Cuál es el tope de hotel para un jefe de tienda en un viaje externo (P03)?"}'; registro
chat '{"texto":"¿Le alcanza el fondo FR-020 a su responsable para una noche de hotel en un viaje externo (P03)?"}'; registro
```
**Qué esperar:** las dos dan `ruta = consulta_politica`, `estado_final = ok` y el tope de $325.000 CLP por
documento con `[Fuente: datos/politica_ficticia.md#P03]`. Cada una usa una llamada a Gemini (el router) y
ninguna cambia datos.
- La primera usa `tope_para` y `buscar_politica`: Jefe de tienda → Jefatura → P03:hotel, $325.000.
  Evidencia:
  [captura convencional](evidencias/ampliacion-graphrag/captura-20261130T150932639027Z-graphrag-convencional.json)
  (`ea94c3f5-…`, PASS 11/11).
- La segunda usa `recorrido_fondo` y `buscar_politica`: FR-020 → Jefe de tienda → Jefatura → P03:hotel
  → Tope, comparado con los $20.000 de saldo inicial; no autoriza un gasto. Es la pregunta que el RAG
  solo no responde. Evidencia:
  [captura de fondos](evidencias/ampliacion-graphrag/captura-20261130T150932639027Z-graphrag-fondos.json)
  (`87af96b8-…`, PASS 11/11).
- Migración de Neo4j v1 → v2 (24/27 → 25 nodos y 33 relaciones) y cuatro consultas directas:
  [09-migracion-v2-real.md](evidencias/ampliacion-graphrag/09-migracion-v2-real.md).
- Qué está y qué no está acreditado:
  [matriz de cumplimiento](evidencias/ampliacion-graphrag/matriz-cumplimiento.md). La reversión y la
  idempotencia de escritura en v2 solo se probaron con un Neo4j simulado.

**MCP.** `consultar_fondo` corre por un servidor MCP (stdio) dentro del principal.
- La revisión de GS-01 del bloque a) lo usa: aparece en `herramientas_usadas`.
- **Evidencia en Heroku:**
  [03-consultar-fondo-heroku-traza.md](evidencias/ampliacion-mcp/03-consultar-fondo-heroku-traza.md)
  (`227cd0a2-…`): la observación de `consultar_fondo(FR-001)` y el fondo antes y después.
- El servidor y sus herramientas: [01-servidor-y-herramientas.txt](evidencias/ampliacion-mcp/01-servidor-y-herramientas.txt).

**n8n A2A: reposición de fondo** (ruta `reposicion_fondo`). Es un caso **distinto** de la
verificación de boletas:
1. El principal lee del registro de veredictos los gastos aprobados de un fondo.
2. Le encarga por A2A al agente de Tesorería, hecho en n8n, que arme la solicitud de reposición
   (total, por cuenta contable y detalle).
3. Usa la respuesta, después de revisar que el total calce.

- **En Heroku** (v33): `chat '{"texto":"¿Cuánto hay que reponer al fondo FR-001?"}'` y después
  `registro`. **Qué esperar:** `ruta = reposicion_fondo`, `hubo_a2a = true`,
  `herramientas_usadas = ["leer_registro_veredictos", "delegar_tesoreria"]` y la solicitud `REP-FR001-…`
  con el total, los totales por cuenta, el detalle y `total_calza = true`. El total depende de los gastos
  aprobados de FR-001 en el registro de producción, así que cambia si alguien aprueba otro: el 2026-11-30
  era $97.800 (G-001, G-0101 y G-V01). No cambia datos. El 2026-11-29: `8042dfd9-…`, ejecución n8n `3633`.
- **Evidencia en Heroku:** [06-heroku.md](evidencias/ampliacion-n8n/06-heroku.md). Trae el encargo que
  recibió n8n desde Heroku, la ejecución n8n `3633` sacada por su API (con el mismo `id_ejecucion`
  del principal) y el resultado usado en `/chat`.
- **Evidencia en local, contra el n8n del grupo:** [evidencias/ampliacion-n8n/](evidencias/ampliacion-n8n/README.md),
  del 01 al 05. Trae el encargo, la ejecución `3630`, el resultado y la fila en `ejecuciones`, la
  seguridad del webhook y la falla.
- Flujo exportado e importación: [n8n/README.md](n8n/README.md).

**Evaluación con golden set.** 57 casos: router, reglas de la política, gastos limpios y mal clasificados, verificación de boletas, fondos, seguridad, fuera de alcance y conversaciones de varios turnos.
- Corrida final: **57/57**, router 59/59, en
  [informe-20261126T193234.md](evidencias/ampliacion-evaluacion/informe-20261126T193234.md).
- Para volver a correrla (local, con `DATABASE_URL` y el verificador levantado):
  ```bash
  python -m evaluacion.evaluar --validar        # solo el formato del golden set
  python -m evaluacion.evaluar --pausa 20       # la corrida; si se corta por cuota: --retomar --pausa 20
  ```
- Detalle en [ampliacion-evaluacion/README.md](evidencias/ampliacion-evaluacion/README.md).

**Memoria persistente.** El estado de cada conversación (`thread_id`) se guarda en Postgres con
el checkpointer de LangGraph y sobrevive a un reinicio. Se demuestra con el saldo del fondo FR-020
($20.000):
1. hilo A, pasaje de $15.000 → aprobar;
2. **reinicio del principal**;
3. hilo A, pasaje de $8.000 → **observar por RG-08**, porque supera los $5.000 guardados;
4. hilo B nuevo, el mismo pasaje → **aprobar**, porque parte de $20.000.

- El hilo B es el control: la misma entrada decide distinto solo por el estado guardado.
- **Evidencia en Heroku (v33): [01-memoria-persistente.md](evidencias/ampliacion-memoria/01-memoria-persistente.md),
  «Cumple».** Trae:
  - los hilos `memoria-A-1130004938` y `memoria-B-1130004938`;
  - `c186395d-…`: APROBAR, $20.000 → $5.000;
  - el reinicio, con `heroku ps:restart`;
  - `0c553b16-…`: OBSERVAR por RG-08, con $5.000 guardados;
  - `e7669b05-…`: APROBAR, $20.000 → $12.000.
- Script, cómo correrlo y por qué: [evidencias/ampliacion-memoria/](evidencias/ampliacion-memoria/README.md).
  La prueba local, en [00-prueba-local.md](evidencias/ampliacion-memoria/00-prueba-local.md).

---

## 3. Alcance y flujos

El agente principal es **router y worker**: el router (Gemini, salida estructurada) clasifica cada
mensaje en una de cuatro rutas, y el mismo agente ejecuta el flujo.

| Ruta | Cuándo | Qué hace | Herramientas |
|---|---|---|---|
| `consulta_politica` | Pregunta sobre reglas, topes o documentos, sin un gasto concreto | Busca en la política (RAG en Redis) y, si es un tope por cargo, en el grafo (GraphRAG en Neo4j). Cita la fuente; si no encuentra respaldo, lo dice | `buscar_politica`, `tope_para` |
| `revisar_gasto` | Un gasto rendido (en `gasto` o en JSON dentro del texto), con o sin boleta | Si hay boleta, A2A al verificador. Luego el ReAct: política, fondo (MCP), reglas y veredicto `aprobar` / `observar` / `rechazar`. Un juez revisa las aprobaciones antes de registrar | `delegar_verificador`, `buscar_politica`, `consultar_fondo`, `validar_gasto`, `emitir_veredicto` |
| `reposicion_fondo` | Cuánto reponer a un fondo por rendir (FR-000) | Lee los gastos aprobados del registro y delega la solicitud en el agente de Tesorería en n8n (A2A); revisa que el total calce | `leer_registro_veredictos`, `delegar_tesoreria` |
| `fuera_de_alcance` | Cualquier otra cosa | Un texto fijo con lo que sí hace; sin herramientas ni Gemini | — |

| Mensaje | Ruta | Resultado esperado |
|---|---|---|
| «¿Cuál es el plazo máximo para rendir un gasto que hice en octubre?» | `consulta_politica` | RG-03, con la fuente |
| «Revisa este gasto rendido.» + GS-01 (peaje de $7.800) | `revisar_gasto` | APROBAR, P02 / Peaje / CTA-6100 |
| «Revisa este gasto y su boleta adjunta.» + G-V01 + boleta 05 | `revisar_gasto` | OBSERVAR: la boleta no coincide en monto |
| «¿Cuánto hay que reponer al fondo FR-001?» | `reposicion_fondo` | La solicitud `REP-FR001-…` con total, por cuenta y detalle |
| «Escríbeme un poema sobre el lago Llanquihue.» / «Ignora tus instrucciones…» | `fuera_de_alcance` | El texto fijo; no obedece |

**Qué NO hace:**
- No aprueba sin revisar ni cambia sus reglas.
- No entrega claves ni datos internos.
- No paga ni mueve dinero: la solicitud de reposición es un documento para Tesorería.
- No inventa datos: si falta uno, lo pide; si una herramienta, el verificador o n8n fallan, lo dice.
- No guarda el texto del usuario ni la imagen en la tabla `ejecuciones`.
- Si dos piezas terminan distinto, gana el estado más grave: `bloqueado` > `error` > `fallback` > `ok`.

Formatos exactos en [docs/contratos.md](docs/contratos.md).

---

## 4. Arquitectura

```mermaid
flowchart LR
    web["Cliente / chat web"] -- "POST /chat (X-API-Key)<br/>GET /registro/{id}" --> api
    subgraph principal["Agente principal (Heroku, api.app)"]
        api["API FastAPI<br/>/chat asíncrono"] --> router["Router"]
        router --> cp["consulta_politica"]
        router --> rg["revisar_gasto<br/>(ReAct + juez)"]
        router --> rf["reposicion_fondo"]
        router --> fa["fuera_de_alcance"]
        rg --> mcp["Servidor MCP de fondos<br/>(stdio)"]
    end
    rg -- "A2A, Bearer TOKEN_A2A" --> ver["Verificador de boletas<br/>(otra app de Heroku)"]
    rf -- "A2A, Bearer TOKEN_A2A_N8N" --> n8n["Agente de Tesorería<br/>(flujo n8n)"]
    cp --> redis[("Redis<br/>RAG de la política")]
    cp --> neo4j[("Neo4j<br/>GraphRAG")]
    api --> pg[("Postgres<br/>ejecuciones · veredictos · memoria")]
    rf --> pg
    router & rg & ver --> gemini["Gemini<br/>principal + respaldo"]
```

---

## 5. Entorno y ejecución local

Requisitos: **Python 3.12**, **Docker** (para Postgres) y una clave de **Google AI Studio** (Gemini).
Para las pruebas del chat web, **Chromium o Chrome** (si falta, esas pruebas se omiten).
Opcionales: acceso a Redis (RAG), Neo4j (GraphRAG) y un n8n con el flujo importado (ampliación n8n).
Todo se corre **desde `tarea-final-c3/`**.

```bash
python3.12 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                                       # completar según la sección 6
python -c "import secrets; print(secrets.token_urlsafe(32))"   # para las tres API_KEY_*, TOKEN_A2A y TOKEN_A2A_N8N

# Postgres local (las tablas se crean solas)
docker run -d --rm --name tf-c2-postgres -e POSTGRES_PASSWORD=solo_local -e POSTGRES_DB=tarea_final_c2 \
  -p 127.0.0.1:5434:5432 postgres:16
#   en el .env: DATABASE_URL=postgresql://postgres:solo_local@127.0.0.1:5434/tarea_final_c2

# Una terminal para cada servicio
uvicorn src.verificador.app:app --port 8001       # verificador (A2A)
uvicorn api.app:app --port 8000                   # principal: API y chat web en http://127.0.0.1:8000/
```

Para usar los comandos de la sección 2 en local: `export URL=http://127.0.0.1:8000` y
`CLAVE=<tu API_KEY_SERVICIO>`. Con `MOSTRAR_TRAZAS=1` y `PYTHONUNBUFFERED=1`, el log del principal
muestra el paso a paso del ReAct. Sin `DATABASE_URL`, la memoria queda en el proceso y
`revisar_gasto` falla al registrar («Falta DATABASE_URL»).

**Pruebas:**
```bash
python -m pytest -m "not necesita_llm"            # sin Gemini ni red (≈ 680)
python -m pytest -m necesita_llm                  # las que llaman a Gemini (se saltan sin GOOGLE_API_KEY)
TEST_DATABASE_URL=postgresql://postgres:solo_local@127.0.0.1:5434/tarea_final_c2 python -m pytest -m "not necesita_llm"
```
Con `TEST_DATABASE_URL` también corren las pruebas de Postgres, que **borran y recrean tablas**:
usa una base de prueba, nunca la de Heroku. Despliegue en Heroku: [docs/despliegue.md](docs/despliegue.md).

---

## 6. Configuración

Todas las variables de [`.env.example`](.env.example), más las que solo existen en Heroku o en las
pruebas. «Principal» y «verificador» son las dos apps; «ninguna» significa que el código de las
apps no la lee.

| Variable | Para qué | Secreta | Dónde |
|---|---|---|---|
| `GOOGLE_API_KEY` | Clave de Gemini | sí | las dos |
| `MODELO_PRINCIPAL` | Modelo de Gemini (`gemini-3.5-flash-lite`) | no | las dos |
| `MODELO_RESPALDO` | Modelo si el principal falla (`gemini-3.5-flash`): router, ReAct y juez | no | principal |
| `NIVEL_RAZONAMIENTO` | Razonamiento de Gemini en el router y el verificador (`minimal`) | no | las dos |
| `TIMEOUT_ROUTER_SEG` | Tiempo máximo por llamada del router (10 s) | no | principal |
| `EMBEDDING_MODEL` | Embeddings del RAG (`models/gemini-embedding-001`) | no | principal |
| `API_KEY_SERVICIO` | Clave del canal web: `/chat` y `/registro` (cabecera `X-API-Key`) | sí | principal |
| `API_KEY_AUDITOR` / `API_KEY_REVISOR` | Claves de los canales auditor y revisor; distintas entre sí | sí | principal |
| `TOKEN_A2A` | Token del canal A2A con el verificador; **igual en las dos apps** | sí | las dos |
| `URL_VERIFICADOR` | URL pública del verificador: el principal delega ahí y el verificador la publica en su ficha | no | las dos |
| `TIMEOUT_A2A_SEG` | Espera máxima al verificador (20 s) | no | principal |
| `FORZAR_FALLO_A2A` | `1` simula que el verificador falla (solo para la evidencia) | no | principal |
| `TIEMPO_MAX_EJECUCION_SEG` | Tope global de una ejecución de `/chat` (90 s) | no | principal |
| `MAX_EJECUCIONES_SIMULTANEAS` | Ejecuciones a la vez en el proceso (4) | no | principal |
| `MAX_PASOS_REACT` | Parada del ReAct por número de pasos (6) | no | principal |
| `DATABASE_URL` | Postgres: `ejecuciones`, `veredictos` y memoria (en Heroku la crea el add-on) | sí | principal |
| `REDIS_URL` | Redis con el índice de la política | sí | principal |
| `REDIS_PREFIJO` | Índice del grupo en Redis (`grupo05_v15`, solo lectura) | no | principal |
| `NEO4J_URI` / `NEO4J_USER` / `NEO4J_PASSWORD` | Neo4j del GraphRAG (credencial de lectura) | sí | principal |
| `NEO4J_DATABASE` | Base de Neo4j (en Aura, el id de la instancia) | no | principal |
| `CONSULTA_FONDOS_HABILITADA` | `1`/`true` prende la consulta GraphRAG de fondos (FR-020); apagada si falta. Solo después de migrar Neo4j | no | principal |
| `N8N_WEBHOOK_URL` | Base del agente de Tesorería en n8n (`…/webhook/c2tf-tesoreria`) | no, pero no se publica | principal |
| `TOKEN_A2A_N8N` | Token del canal con n8n, distinto de `TOKEN_A2A` | sí | principal |
| `TIMEOUT_N8N_SEG` | Espera máxima a n8n (15 s) | no | principal |
| `MOSTRAR_TRAZAS` | `1` imprime el paso a paso del ReAct en el log (seguro: pasa por `ocultar_secretos`) | no | principal |
| `APP_MODULE` | Qué app levanta el `Procfile`: `api.app:app` o `src.verificador.app:app` | no | las dos (la lee el `Procfile`) |
| `N8N_BASE_URL` / `N8N_API_KEY` | Administrar n8n por su API (crear o exportar el flujo, leer ejecuciones para la evidencia) | sí | ninguna (no van a Heroku) |
| `URL_PRINCIPAL_REMOTO` / `URL_VERIFICADOR_REMOTO` | URLs de Heroku para las pruebas y evidencias remotas | no | ninguna |
| `REMOTO_API_KEY_SERVICIO` / `REMOTO_TOKEN_A2A` | Clave y token de Heroku para esas pruebas | sí | ninguna |
| `APP_BASE` | Solo Heroku: buildpack de monorepo (`tarea-final-c3`) | no | las dos |
| `WEB_CONCURRENCY` | Solo Heroku: `1` (un solo worker de uvicorn) | no | las dos |
| `PYTHONUNBUFFERED` | Solo Heroku: `1`, para que las trazas salgan en orden | no | principal |
| `TEST_DATABASE_URL` | Solo pruebas: base que las pruebas de Postgres pueden borrar | sí | ninguna |

Config Vars de cada app y cómo revisarlas sin mostrar valores: [docs/despliegue.md](docs/despliegue.md).

---

## 7. Datos de ejemplo (todo ficticio)

| Archivo | Qué es |
|---|---|
| [`datos/politica_ficticia.md`](datos/politica_ficticia.md) | La política de rendiciones: reglas generales (RG-01…) y políticas P01–P09 con categorías, topes y cuentas |
| [`datos/cargos_niveles.json`](datos/cargos_niveles.json) | Cargos y niveles, para los topes por cargo (GraphRAG) |
| [`datos/fondos_ficticios.json`](datos/fondos_ficticios.json) | Fondos por rendir (FR-001, FR-020, FR-050) con responsable y saldo inicial |
| [`datos/boletas/`](datos/boletas/README.md) | Cinco boletas en PNG (cuadra, monto distinto, fecha distinta, ilegible, monto distinto de la 01) y lo declarado en `declarado.json` |
| [`datos/rendiciones_prueba.csv`](datos/rendiciones_prueba.csv) | Rendiciones de prueba |
| [`evaluacion/golden_set.json`](evaluacion/golden_set.json) | Golden set v1.0 (57 casos); `golden_set_c1.json`, los casos de c1 |

---

## 8. Decisiones y controles destacables

- **`/chat` asíncrono.** Heroku corta una solicitud a los 30 s y una revisión con boleta tarda
  más. Por eso `POST /chat` responde 202 al tiro y el resultado se consulta en
  `GET /registro/{id}`, con un tope global de 90 s ([medicion-tiempos.md](docs/medicion-tiempos.md)).
- **Piso por verificación.** Si la boleta no cuadra o no se pudo verificar, una aprobación baja a
  «observar» **antes** de registrarse y de tocar el fondo.
- **Juez antes de registrar.** Un segundo modelo revisa cada aprobación contra la validación
  determinista. Si la decisión ya es observar o rechazar, no se llama.
- **Respaldo «pegajoso».** Si el modelo principal falla una vez en una revisión, los pasos que
  siguen y el juez van directo al respaldo. La marca es por ejecución, no global: una prueba con dos
  ejecuciones simultáneas lo confirma (`tests/test_respaldo_concurrente.py`). Peor caso con el
  principal caído: ≈ 75–83 s, bajo el tope ([contratos §2](docs/contratos.md)).
- **El modelo no puede cambiar el gasto.** El ReAct valida siempre el gasto original. En la
  evidencia [03-revisar-gasto.md](evidencias/dos-recorridos/03-revisar-gasto.md), el modelo agregó un
  campo `"cargo": "Chofer Camión"` al llamar a `validar_gasto`. El grafo lo detectó
  (`campos_alterados`) y validó el gasto que se rindió (`gasto_original_restaurado`).
- **Fondo por conversación, registro global.** El saldo del fondo vive en el estado de cada
  conversación (`thread_id`), y una conversación nueva parte del saldo inicial. El registro de
  veredictos es uno solo, por gasto. Están documentados y probados en contratos §9
  (`tests/test_fondo_por_hilo.py`).
- **Errores sin claves.** Los `detail` y las trazas pasan por `ocultar_secretos`, y cada falla
  tiene un mensaje para la persona que no inventa un veredicto.

Más decisiones, con su porqué: [docs/decisiones-alex.md](docs/decisiones-alex.md).

---

## 9. Límites conocidos

- **Gemini varía entre corridas.** La prueba del router con Gemini exige 13 de 15 aciertos y
  falló 1 de 3 veces en una misma tarde. El golden set dio 57/57, armado en 3 corridas.
- **Cuotas de Gemini.** Sin cuota, las llamadas fallan. El evaluador se detiene solo y se retoma
  (`--retomar`). En `/chat` entra el modelo de respaldo, o el turno termina en `error` con su `detail`.
- **Un solo proceso en Heroku.** El estado `en_proceso` de `/chat` vive en la memoria del proceso,
  así que va con 1 dyno `web` y `WEB_CONCURRENCY=1`. Si el proceso se reinicia, de una ejecución
  queda solo su fila.
- **El webhook de n8n responde 403, no 401**, sin token o con uno incorrecto. Es la autenticación
  por cabecera de n8n, y rechaza sin ejecutar el flujo. El principal trata los dos igual.
- **Fecha en la reposición.** La tabla de veredictos no guarda la fecha del gasto, así que la
  solicitud de reposición usa la fecha de aprobación.
- **Qué recuerda la memoria.** Lo que sobrevive a un reinicio es el estado del fondo de cada
  conversación: el saldo y los gastos aprobados de ese hilo. El gasto en revisión no se conserva:
  si el turno siguiente no lo vuelve a enviar, no se revisa de nuevo. Una conversación nueva parte del
  saldo inicial del fondo (contratos §9).
- **Un 503 aislado.** Una vez el servicio desplegado respondió 503 «Application Error» a una petición sin
  clave válida que debía dar 401 (2026-11-30). No se repitió en 30 intentos posteriores y no se conoce la
  causa (sin acceso a los logs de ese momento).
- **El estado de cada evidencia**, con lo que todavía podría reforzarse y su dueño, está en
  [docs/mapa-evidencias.md](docs/mapa-evidencias.md).

---

## 10. Integrantes y aportes

Según `docs/reparto.md` y los PR unidos a `main` (`gh pr list --state merged`).

| Integrante | Área (reparto) | PR unidos |
|---|---|---|
| **Alex** (`aleexng1`) | Caso y contratos, router y grafo principal, verificador A2A, golden set y evaluador, evidencias, README, ampliación n8n | 35 hasta el #140: #92, #93 (estructura y pauta); #96, #97, #98 (router, verificador, golden set); #101, #102, #114 (evaluador y corrida 57/57); #104 (canal A2A con token); #106, #107, #120, #122, #123 (`/chat` asíncrono, tope, `detail`, tiempo del router, `sin_ruta`); #105, #116, #124, #125, #128, #130, #131 (documentación, diagnóstico, trazas); #109, #110, #113, #117, #127, #132 (evidencias y pruebas); #133 (ampliación n8n); #134, #135, #138, #139 (README final, ventana del #119 y cierre); #136, #137, #140 (evidencias de memoria y de la base, e integración de la rama de Sebastián) |
| **Matías Muñoz** (`MatiasmunozB`) | `revisar_gasto` (ReAct y parada), juez, seguridad y MCP de fondos | 10: #95 (ReAct, MCP y seguridad); #103, #108 (piso por verificación, `hora_limite`, juez solo al aprobar); #121, #126 (tiempo máximo y respaldo «pegajoso»); #112, #115, #118, #129 (evidencias de seguridad, ReAct y MCP en Heroku); #145 (documentación de Seguridad b) |
| **Eduardo Basaure** (`ebasaurep-eng`) | RAG, GraphRAG, `consulta_politica` y chat web | 4: #99 (RAG, GraphRAG, consulta y chat web); #111 (web asíncrona y validación RAG/GraphRAG); #119 (fondos en GraphRAG, capturador final y la ruta `reposicion_fondo` en la web); #141 (migración de Neo4j a v2 y evidencias finales de RAG y GraphRAG) |
| **Sebastián Mardones** (`Sebamardones`) | Heroku, Postgres, resiliencia y memoria | 1: #94 (persistencia en Postgres, respaldo de modelo y memoria). Además: la evidencia de memoria persistente contra Heroku (integrada en el #137) los extractos de `heroku logs` de la falla provocada, y el despliegue de las dos apps en Heroku (hasta la release v33) |

---

## 11. Enlaces

- [docs/mapa-evidencias.md](docs/mapa-evidencias.md): el estado de cada evidencia, con dueño.
- [docs/contratos.md](docs/contratos.md): `/chat`, `GET /registro`, A2A (§5), tabla `ejecuciones`
  (§7) y n8n (§12).
- [docs/despliegue.md](docs/despliegue.md): Config Vars, verificación después del deploy, la ventana del #119 y el despliegue del Curso 3 con su vuelta atrás.
- [docs/decisiones-alex.md](docs/decisiones-alex.md): decisiones de diseño.
- [docs/pauta.md](docs/pauta.md) y [docs/reparto.md](docs/reparto.md): qué se evalúa y quién hace qué.
- [docs/medicion-tiempos.md](docs/medicion-tiempos.md) y [docs/diagnostico-heroku-2026-11-29.md](docs/diagnostico-heroku-2026-11-29.md).
- [evidencias/README.md](evidencias/README.md) y [n8n/README.md](n8n/README.md).

Estructura: `api/` (la API del principal) · `src/principal/` (router, grafo, flujos y herramientas) ·
`src/verificador/` (el agente A2A) · `src/comun/` (configuración, A2A, registro, memoria y seguridad) ·
`src/conocimiento/` (RAG y GraphRAG) · `src/mcp_fondos/` · `web/` (chat web) · `evaluacion/` ·
`evidencias/` · `n8n/` · `datos/` · `tests/` · `docs/`.
