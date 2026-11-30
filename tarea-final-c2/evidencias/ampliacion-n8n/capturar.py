"""Evidencia de la ampliación «flujo adicional A2A con n8n» (reposición de fondo). Alex.

Corre contra el principal LOCAL (con Postgres) y el n8n real donde está activo c2tf-tesoreria-a2a.
Nunca escribe claves, tokens, el host de n8n ni IPs: todo pasa por `limpio`.

Uso (desde tarea-final-c2/, con el principal levantado y su log en un archivo):
    PYTHONUNBUFFERED=1 MOSTRAR_TRAZAS=1 uvicorn api.app:app --port 8000 > /tmp/principal.log 2>&1
    python evidencias/ampliacion-n8n/capturar.py aprobar                        # GS-01 y GS-02 (Gemini)
    python evidencias/ampliacion-n8n/capturar.py reposicion /tmp/principal.log  # 01, 02 y 03
    python evidencias/ampliacion-n8n/capturar.py seguridad                      # 04 (sin Gemini)
    # principal reiniciado con N8N_WEBHOOK_URL a un puerto cerrado, o con TIMEOUT_N8N_SEG muy bajo:
    python evidencias/ampliacion-n8n/capturar.py falla <caido|timeout> /tmp/principal.log   # 05
    # contra Heroku (URL_PRINCIPAL_REMOTO y REMOTO_API_KEY_SERVICIO), con una ejecución ya hecha:
    python evidencias/ampliacion-n8n/capturar.py heroku <id_ejecucion>                     # 06

Variables (.env): API_KEY_SERVICIO (principal local), DATABASE_URL, N8N_BASE_URL, N8N_API_KEY,
N8N_WEBHOOK_URL y TOKEN_A2A_N8N. URL_PRINCIPAL_LOCAL opcional (por defecto http://127.0.0.1:8000).
"""

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
import psycopg
from psycopg.rows import dict_row

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[1]
PREGUNTA = "¿Cuánto hay que reponer al fondo FR-001?"
CASOS_A_APROBAR = ("GS-01", "GS-02")


def _env() -> dict:
    v = {}
    for linea in (RAIZ / ".env").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Z0-9_]+)\s*=\s*(.*)$", linea.strip())
        if m:
            v[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    v.update({k: os.environ[k] for k in v if k in os.environ})
    return v


V = _env()
PRINCIPAL = os.getenv("URL_PRINCIPAL_LOCAL", "http://127.0.0.1:8000").rstrip("/")
N8N = V["N8N_BASE_URL"].rstrip("/")
WEBHOOK = V["N8N_WEBHOOK_URL"].rstrip("/")
SECRETOS = sorted({valor for nombre, valor in V.items()
                   if valor and len(valor) >= 8 and re.search(r"KEY|TOKEN|PASSWORD|DATABASE_URL|REDIS_URL|NEO4J_URI|URL", nombre)},
                  key=len, reverse=True)
HOST_N8N = urlparse(N8N).netloc


def limpio(texto: str) -> str:
    """Sin claves, tokens, el host de n8n, otros hosts ni IPs."""
    for valor, marca in ((WEBHOOK, "<N8N_WEBHOOK_URL>"), (N8N, "<N8N_BASE_URL>")):
        if len(valor) >= 8:  # nunca reemplazar una cadena vacía
            texto = texto.replace(valor, marca)
    if HOST_N8N:
        texto = texto.replace(HOST_N8N, "<host de n8n>")
    for secreto in SECRETOS:
        texto = texto.replace(secreto, "***")
    texto = re.sub(r"https?://(?!127\.0\.0\.1)[^\s\"'<>)]+", "<URL>", texto)
    texto = re.sub(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b", "[ip oculta]", texto)
    texto = re.sub(r"[A-Za-z0-9-]+\.herokuapp\.com", "<host de Heroku>", texto)
    return re.sub(r"Bearer\s+(?!\*\*\*)[A-Za-z0-9_\-.]{8,}", "Bearer ***", texto)


def bloque(obj, lenguaje="json") -> str:
    texto = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    return f"```{lenguaje}\n{limpio(texto)}\n```"


def escribir(nombre: str, lineas: list[str]) -> None:
    (CARPETA / nombre).write_text(limpio("\n".join(lineas)).rstrip() + "\n", encoding="utf-8")
    print("escrito", nombre)


def chat(cuerpo: dict, tope: float = 150.0) -> tuple[dict, dict]:
    with httpx.Client(timeout=40, headers={"X-API-Key": V["API_KEY_SERVICIO"]}) as c:
        aceptado = c.post(f"{PRINCIPAL}/chat", json=cuerpo)
        aceptado.raise_for_status()
        id_ejecucion = aceptado.json()["id_ejecucion"]
        fin = time.monotonic() + tope
        while True:
            time.sleep(1.5)
            datos = c.get(f"{PRINCIPAL}/registro/{id_ejecucion}").json()
            if datos.get("estado") != "en_proceso" or time.monotonic() > fin:
                return {"codigo": aceptado.status_code, **aceptado.json()}, datos


def fila_ejecucion(id_ejecucion: str) -> dict | None:
    with psycopg.connect(V["DATABASE_URL"], row_factory=dict_row) as conexion:
        return conexion.execute("SELECT * FROM ejecuciones WHERE id_ejecucion = %s", (id_ejecucion,)).fetchone()


def veredictos_fr001() -> list[dict]:
    with psycopg.connect(V["DATABASE_URL"], row_factory=dict_row) as conexion:
        return conexion.execute(
            "SELECT id_gasto, id_fondo, monto, decision, categoria_sugerida, cuenta_sugerida, registrado_en "
            "FROM veredictos WHERE id_fondo = 'FR-001' ORDER BY id_gasto").fetchall()


def log_de(ruta_log: str | None, id_ejecucion: str) -> list[str]:
    if not ruta_log:
        return []
    lineas = Path(ruta_log).read_text(encoding="utf-8", errors="replace").splitlines()
    return [linea for linea in lineas if id_ejecucion in linea or "tesorería (n8n)" in linea]


def n8n_api(ruta: str, **params) -> dict:
    r = httpx.get(f"{N8N}/api/v1{ruta}", params=params, headers={"X-N8N-API-KEY": V["N8N_API_KEY"]}, timeout=30)
    r.raise_for_status()
    return r.json()


def id_flujo() -> str:
    flujos = [w for w in n8n_api("/workflows", name="c2tf-tesoreria-a2a", excludePinnedData="true").get("data", [])
              if w.get("name") == "c2tf-tesoreria-a2a"]
    return flujos[0]["id"]


def ejecucion_n8n(id_n8n: str) -> dict:
    e = n8n_api(f"/executions/{id_n8n}", includeData="true")
    if str(e.get("workflowId")) != str(id_flujo()):
        raise SystemExit("esa ejecución de n8n no es del flujo c2tf-tesoreria-a2a")
    return e


# ---------------------------------------------------------------------------


def aprobar() -> None:
    golden = json.loads((RAIZ / "evaluacion" / "golden_set_c1.json").read_text(encoding="utf-8"))
    for caso in golden["casos"]:
        if caso["id"] in CASOS_A_APROBAR:
            turno = caso["turnos"][0]
            aceptado, datos = chat({"texto": turno["mensaje"], "gasto": turno["gasto"]})
            veredicto = (datos.get("resultado") or {}).get("veredicto") or {}
            print(caso["id"], aceptado["id_ejecucion"], datos.get("estado"), veredicto.get("decision"), veredicto.get("cuenta_sugerida"))


def reposicion(ruta_log: str | None) -> None:
    aceptado, datos = chat({"texto": PREGUNTA})
    id_ejecucion = aceptado["id_ejecucion"]
    resultado = datos.get("resultado") or {}
    repo = resultado.get("reposicion") or {}
    id_n8n = (repo.get("tesoreria") or {}).get("id_ejecucion_n8n")
    fila = fila_ejecucion(id_ejecucion)
    e = ejecucion_n8n(id_n8n)
    run = ((e.get("data") or {}).get("resultData") or {}).get("runData", {})
    def salida_de(nodo):
        try:
            return run[nodo][0]["data"]["main"][0][0]["json"]
        except (KeyError, IndexError, TypeError):
            return None
    entrada_webhook = salida_de("Encargo A2A (POST)") or {}
    cabeceras = {k: v for k, v in (entrada_webhook.get("headers") or {}).items()
                 if k.lower() in ("content-type", "a2a-version", "authorization")}
    cuerpo = entrada_webhook.get("body") or {}
    encargo = next((p.get("data") for p in ((cuerpo.get("params") or {}).get("message") or {}).get("parts", []) if "data" in p), None)

    escribir("01-encargo-a2a.md", [
        "# 01 · Encargo A2A del principal al agente de Tesorería (n8n)",
        "",
        f"Capturado el {datetime.now().astimezone().isoformat(timespec='seconds')} con `capturar.py reposicion`.",
        f"Pregunta por `/chat` (principal local con Postgres): «{PREGUNTA}».",
        "",
        f"- `id_ejecucion` (principal): **`{id_ejecucion}`**",
        f"- `id_ejecucion_n8n`: **`{id_n8n}`** (lo devuelve n8n y está en `02-ejecucion-n8n.md`)",
        "",
        "Es un caso **distinto** de la verificación de boletas (§5): no hay imagen ni gasto nuevo. El principal",
        "lee del registro de veredictos (Postgres) los gastos **aprobados** de FR-001 y le pide a Tesorería",
        "que arme la solicitud de reposición (contratos §12).",
        "",
        "## Lo que recibió n8n (salida del nodo «Encargo A2A (POST)»)",
        "Cabeceras del canal (el token queda como `***`):",
        bloque(cabeceras),
        "Cuerpo JSON-RPC (`SendMessage`, A2A 1.0). La parte de datos es el encargo:",
        bloque(cuerpo),
        "",
        "## El mismo encargo, leído del registro de veredictos en ese momento",
        bloque(veredictos_fr001()),
        f"El encargo trae {len((encargo or {}).get('gastos', []))} gasto(s), los aprobados de FR-001, y el "
        f"`id_ejecucion` del principal (`{(encargo or {}).get('id_ejecucion')}`).",
    ])

    nodos = [{"nodo": nombre, "inicio_ms": corridas[0].get("startTime"), "duracion_ms": corridas[0].get("executionTime"),
              "estado": corridas[0].get("executionStatus")} for nombre, corridas in run.items()]
    escribir("02-ejecucion-n8n.md", [
        "# 02 · La ejecución en n8n (sacada por la API pública)",
        "",
        f"`GET /api/v1/executions/{id_n8n}?includeData=true` del flujo `c2tf-tesoreria-a2a` (sin el host ni claves).",
        "",
        f"- id de ejecución n8n: **`{e.get('id')}`** · estado: **`{e.get('status')}`** · modo: `{e.get('mode')}`",
        f"- inicio: `{e.get('startedAt')}` · fin: `{e.get('stoppedAt')}`",
        f"- `id_ejecucion` del principal que la pidió: `{id_ejecucion}`",
        "",
        "## Nodos que corrieron",
        bloque(nodos),
        "",
        "## Salida del nodo «Armar solicitud de reposición» (el trabajo lo hace n8n)",
        bloque(salida_de("Armar solicitud de reposición")),
    ])

    escribir("03-respuesta-chat-y-registro.md", [
        "# 03 · Resultado usado: la respuesta en /chat y la fila del registro",
        "",
        f"`GET /registro/{id_ejecucion}` del principal local.",
        "",
        "## Respuesta al usuario (`resultado.respuesta`)",
        bloque(resultado.get("respuesta", ""), "text"),
        "",
        "**Dónde se usó el resultado de n8n:** el número de solicitud, el total, los totales por cuenta y el",
        "detalle salen de la respuesta de Tesorería (`resultado.reposicion.solicitud`). Antes de mostrarlos,",
        "el principal revisó que el total calce con la suma de lo que envió y con los totales por cuenta",
        f"(`total_calza = {repo.get('total_calza')}`). Si no calzara, respondería «No se pudo generar la",
        "solicitud de reposición: …» y no la presentaría como válida (prueba en `tests/test_reposicion_fondo.py`).",
        "",
        "## `resultado.reposicion`",
        bloque(repo),
        "",
        "## Campos de la ejecución",
        bloque({k: resultado.get(k) for k in ("id_ejecucion", "ruta", "motivo", "estado_final", "hubo_a2a", "herramientas_usadas", "pasos")}),
        "",
        "## Fila de `ejecuciones` (Postgres)",
        bloque(fila),
        "",
        "## Log del principal (esta ejecución)",
        bloque("\n".join(log_de(ruta_log, id_ejecucion)) or "(sin log)", "text"),
    ])


def seguridad() -> None:
    flujo = id_flujo()
    antes = [x["id"] for x in n8n_api("/executions", workflowId=flujo, limit=5).get("data", [])]
    cuerpo = {"jsonrpc": "2.0", "id": "seg-1", "method": "SendMessage", "params": {"message": {
        "messageId": "seg-1", "role": "ROLE_USER", "parts": [{"data": {"tarea": "solicitar_reposicion"}, "mediaType": "application/json"}]}}}
    casos = []
    with httpx.Client(timeout=20) as c:
        for nombre, cabeceras in (("sin token", {}), ("token incorrecto", {"Authorization": "Bearer token-incorrecto-de-prueba"})):
            r = c.post(WEBHOOK, json=cuerpo, headers=cabeceras)
            casos.append({"caso": nombre, "codigo": r.status_code, "respuesta": r.text[:200]})
        time.sleep(2)
        nuevas = [x["id"] for x in n8n_api("/executions", workflowId=flujo, limit=5).get("data", []) if x["id"] not in antes]
        ficha = c.get(f"{WEBHOOK}/.well-known/agent-card.json")
    datos_ficha = ficha.json() if ficha.status_code == 200 else {}
    escribir("04-seguridad-webhook.md", [
        "# 04 · Seguridad del webhook de n8n",
        "",
        f"Capturado el {datetime.now().astimezone().isoformat(timespec='seconds')} con `capturar.py seguridad`, directo contra `<N8N_WEBHOOK_URL>`.",
        "",
        "El webhook usa la autenticación por cabecera de n8n con la credencial `c2tf-tesoreria-token`",
        "(`Authorization: Bearer <TOKEN_A2A_N8N>`, distinto del `TOKEN_A2A` del verificador).",
        "",
        bloque(casos),
        "",
        "- n8n rechaza **antes de ejecutar el flujo**. Su autenticación por cabecera responde **403**",
        "  («Authorization data is wrong!») tanto sin token como con uno incorrecto. El principal trata 401",
        "  y 403 igual: `tipo_fallo = \"rechazado\"`, sin total.",
        f"- Ejecuciones nuevas del flujo después de los dos intentos (consultadas por la API, antes de pedir la ficha): **{len(nuevas)}**.",
        "",
        "## La ficha (pública, GET)",
        bloque({"codigo": ficha.status_code, "name": datos_ficha.get("name"), "skills": [s.get("id") for s in datos_ficha.get("skills", [])],
                "supportedInterfaces": datos_ficha.get("supportedInterfaces")}),
    ])


def falla(tipo: str, ruta_log: str | None) -> None:
    aceptado, datos = chat({"texto": PREGUNTA})
    id_ejecucion = aceptado["id_ejecucion"]
    resultado = datos.get("resultado") or {}
    como = {"caido": "el principal apuntó `N8N_WEBHOOK_URL` a un puerto local sin nadie escuchando (n8n caído)",
            "timeout": "el principal se levantó con `TIMEOUT_N8N_SEG=0.05` contra el n8n real (timeout simulado)"}[tipo]
    escribir("05-falla-n8n.md", [
        "# 05 · Falla controlada: Tesorería (n8n) no responde",
        "",
        f"Capturado el {datetime.now().astimezone().isoformat(timespec='seconds')} con `capturar.py falla {tipo}`: {como}.",
        f"Misma pregunta: «{PREGUNTA}».",
        "",
        f"- `id_ejecucion`: **`{id_ejecucion}`** · `estado`: **`{datos.get('estado')}`**",
        "",
        "## `detail` de GET /registro",
        bloque(datos.get("detail") or "", "text"),
        "",
        "## Lo que se respondió y registró (sin total inventado)",
        bloque({k: resultado.get(k) for k in ("respuesta", "estado_final", "hubo_a2a", "herramientas_usadas", "reposicion")}),
        "## Fila de `ejecuciones`",
        bloque(fila_ejecucion(id_ejecucion)),
        "## Log del principal",
        bloque("\n".join(log_de(ruta_log, id_ejecucion)) or "(sin log)", "text"),
    ])


def heroku(id_ejecucion: str) -> None:
    """06: una ejecución de reposicion_fondo en Heroku, con su ejecución en n8n. Sin Gemini si ya existe."""
    url = V["URL_PRINCIPAL_REMOTO"].rstrip("/")
    datos = httpx.get(f"{url}/registro/{id_ejecucion}", headers={"X-API-Key": V["REMOTO_API_KEY_SERVICIO"]}, timeout=30).json()
    resultado = datos.get("resultado") or {}
    repo = resultado.get("reposicion") or {}
    if datos.get("ruta") != "reposicion_fondo" or not repo:
        raise SystemExit("esa ejecución no es una reposición con su resultado en memoria")
    id_n8n = (repo.get("tesoreria") or {}).get("id_ejecucion_n8n")
    e = ejecucion_n8n(id_n8n)
    run = ((e.get("data") or {}).get("resultData") or {}).get("runData", {})

    def salida_de(nodo):
        try:
            return run[nodo][0]["data"]["main"][0][0]["json"]
        except (KeyError, IndexError, TypeError):
            return None

    entrada = salida_de("Encargo A2A (POST)") or {}
    cabeceras = {k: v for k, v in (entrada.get("headers") or {}).items() if k.lower() in ("content-type", "a2a-version", "authorization")}
    cuerpo = entrada.get("body") or {}
    encargo = next((p.get("data") for p in ((cuerpo.get("params") or {}).get("message") or {}).get("parts", []) if "data" in p), {})
    if encargo.get("id_ejecucion") != id_ejecucion:
        raise SystemExit("la ejecución de n8n no corresponde a ese id_ejecucion del principal")
    nodos = [{"nodo": n, "duracion_ms": c[0].get("executionTime"), "estado": c[0].get("executionStatus")} for n, c in run.items()]
    escribir("06-heroku.md", [
        "# 06 · La reposición en Heroku: encargo, ejecución en n8n y resultado usado",
        "",
        f"Capturado el {datetime.now().astimezone().isoformat(timespec='seconds')} con `capturar.py heroku`, a partir de una",
        "ejecución ya hecha por `/chat` contra el **principal en Heroku (release v33)**. No hizo falta otra llamada a Gemini.",
        f"Pregunta: «{PREGUNTA}».",
        "",
        f"- `id_ejecucion` (principal en Heroku): **`{id_ejecucion}`**",
        f"- `id_ejecucion_n8n`: **`{e.get('id')}`** · estado **`{e.get('status')}`** · modo `{e.get('mode')}` · "
        f"inicio `{e.get('startedAt')}` · fin `{e.get('stoppedAt')}`",
        "- La ejecución de n8n trae el mismo `id_ejecucion` del principal dentro del encargo: es la que corresponde.",
        "",
        "## 1. Encargo (lo que recibió n8n desde Heroku)",
        "Cabeceras del canal (el token queda como `***`):",
        bloque(cabeceras),
        "La parte de datos del JSON-RPC `SendMessage`, con los gastos aprobados de FR-001 en el registro de Heroku:",
        bloque(encargo),
        "",
        "## 2. Ejecución en n8n (API pública, `GET /api/v1/executions/{id}?includeData=true`)",
        bloque(nodos),
        "Salida del nodo «Armar solicitud de reposición»:",
        bloque(salida_de("Armar solicitud de reposición")),
        "",
        "## 3. Resultado usado en `/chat` (`GET /registro/{id}` en Heroku)",
        bloque(resultado.get("respuesta", ""), "text"),
        bloque({k: datos.get(k) for k in ("id_ejecucion", "ruta", "estado_final", "hubo_a2a", "herramientas_usadas", "pasos", "duracion_ms")}),
        f"`resultado.reposicion` (el principal revisó que el total calce con lo enviado: `total_calza = {repo.get('total_calza')}`):",
        bloque(repo),
    ])


if __name__ == "__main__":
    accion, *resto = sys.argv[1:]
    if accion == "aprobar":
        aprobar()
    elif accion == "reposicion":
        reposicion(resto[0] if resto else None)
    elif accion == "seguridad":
        seguridad()
    elif accion == "falla":
        falla(resto[0], resto[1] if len(resto) > 1 else None)
    elif accion == "heroku":
        heroku(resto[0])
    else:
        raise SystemExit(__doc__)
