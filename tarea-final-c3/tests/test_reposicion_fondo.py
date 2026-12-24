"""Ruta reposicion_fondo y A2A con el agente de Tesorería en n8n (Alex, ampliación n8n). Sin red externa.

El «n8n» es un servidor local que habla el mismo JSON-RPC que el flujo c2tf-tesoreria-a2a
(SendMessage de A2A 1.0, ficha en /.well-known/agent-card.json y 403 «Authorization data is wrong!»
sin token o con uno incorrecto, como el n8n real). Así se prueba el canal de verdad, sin Gemini.

- Unidad: revisar_respuesta (calza / no calza) y el flujo con delegar_tesoreria simulado.
- Canal: delegar_tesoreria contra el n8n local: éxito, 403, timeout, n8n caído, total que no calza.
- Punta a punta por /chat (router fijo): solicitud usada en la respuesta, fila con hubo_a2a y detail.
- Con Gemini (necesita_llm): el router real elige reposicion_fondo y se usa la solicitud.
- Con Postgres: el CHECK de `ejecuciones` admite "reposicion_fondo" (migración del #123).
"""

import asyncio
import os
import socket
import threading
import time
from datetime import datetime, timezone

import psycopg
import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.comun import registro
from src.principal.flujos import reposicion_fondo
from src.principal.herramientas import delegar_tesoreria
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401  (fixture del cliente)
from tests.test_grafo import filas, ruta_fija  # noqa: F401  (fixtures del grafo)
from tests.test_persistencia import URL_PRUEBA, requiere_postgres

TOKEN = "token-n8n-de-prueba-0123456789"
FONDO = {"id_fondo": "FR-001", "responsable": "Jefatura de Administración (ficticia)", "saldo_inicial": 200000}
GASTOS = [
    {"id": "G-0101", "id_fondo": "FR-001", "monto": 7800, "categoria": "Peaje", "cuenta": "CTA-6100", "fecha": "2026-11-29"},
    {"id": "G-V01", "id_fondo": "FR-001", "monto": 45000, "categoria": "Gasolina (vehículo propio)", "cuenta": "CTA-5100", "fecha": "2026-11-29"},
]


# ---------------------------------------------------------------------------
# n8n local: mismo JSON-RPC que c2tf-tesoreria-a2a
# ---------------------------------------------------------------------------


def solicitud_de(encargo: dict, *, total_extra: int = 0) -> dict:
    """Lo que calcula el nodo «Armar solicitud de reposición» de n8n (versión en Python)."""
    gastos = encargo["gastos"]
    if not gastos:
        return {"estado": "sin_gastos", "mensaje": "No hay nada que reponer.", "total_reponer": 0}
    cuentas: dict[str, dict] = {}
    for gasto in gastos:
        grupo = cuentas.setdefault(gasto["cuenta"], {"cuenta": gasto["cuenta"], "total": 0, "cantidad": 0, "gastos": []})
        grupo["total"] += gasto["monto"]
        grupo["cantidad"] += 1
        grupo["gastos"].append(gasto["id"])
    total = sum(g["monto"] for g in gastos)
    fondo = encargo["fondo"]
    return {"estado": "ok", "solicitud": {
        "numero": f"REP-{fondo['id_fondo'].replace('-', '')}-20261129-9001", "fecha": "2026-11-29", **fondo,
        "saldo_disponible": fondo["saldo_inicial"] - total, "total_reponer": total + total_extra,
        "cantidad_gastos": len(gastos), "por_cuenta": sorted(cuentas.values(), key=lambda c: c["cuenta"]),
        "detalle": [{k: g[k] for k in ("id", "fecha", "categoria", "cuenta", "monto")} for g in gastos],
    }}


class N8nLocal:
    def __init__(self):
        self.modo = "ok"
        self.recibidos: list[dict] = []
        self.app = FastAPI()
        self.app.get("/webhook/c2tf-tesoreria/.well-known/agent-card.json")(self.ficha)
        self.app.post("/webhook/c2tf-tesoreria")(self.encargo)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.puerto = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.puerto}/webhook/c2tf-tesoreria"
        self.servidor = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.puerto, log_level="warning"))

    async def ficha(self):
        return {"name": "Tesorería · reposición de fondos", "supportedInterfaces": [
            {"url": self.url, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}],
            "version": "1.0.0", "capabilities": {"streaming": False},
            "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json"],
            "skills": [{"id": "solicitar_reposicion", "name": "Solicitar reposición", "description": "x", "tags": ["x"]}]}

    async def encargo(self, request: Request):
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return JSONResponse({"code": 403, "message": "Authorization data is wrong!"}, status_code=403)
        rpc = await request.json()
        datos = rpc["params"]["message"]["parts"][0]["data"]
        datos = delegar_tesoreria._a_python(datos)
        self.recibidos.append(datos)
        if self.modo == "lento":
            await asyncio.sleep(3)
        if self.modo == "error":
            respuesta = {"estado": "error", "motivo": "El monto del gasto G-0101 debe ser un entero positivo en CLP."}
        else:
            respuesta = solicitud_de(datos, total_extra=1000 if self.modo == "mal_total" else 0)
        respuesta |= {"id_ejecucion_n8n": "9001", "generado_por": "n8n · c2tf-tesoreria-a2a"}
        return {"jsonrpc": "2.0", "id": rpc["id"], "result": {"message": {
            "messageId": "tesoreria-9001", "contextId": rpc["params"]["message"].get("contextId", "c"),
            "role": "ROLE_AGENT", "parts": [{"data": respuesta, "mediaType": "application/json"}]}}}

    def __enter__(self):
        threading.Thread(target=self.servidor.run, daemon=True).start()
        for _ in range(100):
            if self.servidor.started:
                return self
            time.sleep(0.05)
        raise RuntimeError("el n8n local no arrancó")

    def __exit__(self, *_):
        self.servidor.should_exit = True


@pytest.fixture
def n8n(monkeypatch):
    with N8nLocal() as servidor:
        monkeypatch.setenv("N8N_WEBHOOK_URL", servidor.url)
        monkeypatch.setenv("TOKEN_A2A_N8N", TOKEN)
        monkeypatch.setenv("TIMEOUT_N8N_SEG", "5")
        yield servidor


@pytest.fixture
def registro_con_gastos(monkeypatch):
    """Los gastos aprobados del registro de veredictos, sin Postgres (la lectura real se prueba aparte)."""
    datos = {"gastos": [dict(g) for g in GASTOS]}
    monkeypatch.setattr(reposicion_fondo, "leer_gastos", lambda id_fondo: ([g for g in datos["gastos"] if g["id_fondo"] == id_fondo], []))
    return datos


# ---------------------------------------------------------------------------
# Unidad: revisar_respuesta y el flujo con delegar_tesoreria simulado
# ---------------------------------------------------------------------------


def _encargo(gastos=GASTOS):
    return reposicion_fondo.armar_encargo(FONDO, [dict(g) for g in gastos])


def test_respuesta_que_calza_no_tiene_problemas():
    assert reposicion_fondo.revisar_respuesta(solicitud_de(_encargo()), _encargo()) is None


@pytest.mark.parametrize("cambio, fragmento", [
    (lambda s: s.update(total_reponer=99), "no calza con la suma"),
    (lambda s: s.update(id_fondo="FR-020"), "es del fondo FR-020"),
    (lambda s: s["por_cuenta"][0].update(total=1), "totales por cuenta"),
    (lambda s: s["detalle"].pop(), "no trae los mismos gastos"),
    (lambda s: s.update(numero=""), "número válido"),
])
def test_respuesta_que_no_calza_se_detecta(cambio, fragmento):
    respuesta = solicitud_de(_encargo())
    cambio(respuesta["solicitud"])
    assert fragmento in reposicion_fondo.revisar_respuesta(respuesta, _encargo())


def test_sin_gastos_solo_calza_si_no_se_envio_ninguno():
    assert reposicion_fondo.revisar_respuesta({"estado": "sin_gastos"}, _encargo([])) is None
    assert "se le enviaron 2" in reposicion_fondo.revisar_respuesta({"estado": "sin_gastos"}, _encargo())


def test_fondos_del_texto():
    assert reposicion_fondo.fondos_del_texto("¿Cuánto hay que reponer al fondo fr001?") == ["FR-001"]
    assert reposicion_fondo.fondos_del_texto("FR-001 y FR-020, y otra vez FR-001") == ["FR-001", "FR-020"]
    assert reposicion_fondo.fondos_del_texto("la caja chica") == []


def _simular_tesoreria(monkeypatch, respuesta):
    enviados = []

    async def falsa(encargo):
        enviados.append(encargo)
        return respuesta(encargo) if callable(respuesta) else respuesta

    monkeypatch.setattr(delegar_tesoreria, "delegar_tesoreria", falsa)
    return enviados


def test_flujo_usa_la_solicitud_de_tesoreria(monkeypatch, registro_con_gastos):
    enviados = _simular_tesoreria(monkeypatch, lambda e: {"disponible": True, **solicitud_de(e), "id_ejecucion_n8n": "9001"})
    salida = reposicion_fondo.responder_reposicion("¿Cuánto hay que reponer al fondo FR-001?")

    assert enviados[0]["fondo"] == FONDO and [g["id"] for g in enviados[0]["gastos"]] == ["G-0101", "G-V01"]
    assert salida["estado_final"] == "ok" and salida["hubo_a2a"] is True
    assert salida["herramientas_usadas"] == ["leer_registro_veredictos", "delegar_tesoreria"]
    assert "REP-FR001-20261129-9001" in salida["respuesta"] and "Total a reponer: $52.800" in salida["respuesta"]
    assert "- CTA-5100: $45.000" in salida["respuesta"] and "- CTA-6100: $7.800" in salida["respuesta"]
    assert salida["reposicion"]["total_calza"] is True and salida["reposicion"]["tesoreria"]["id_ejecucion_n8n"] == "9001"


def test_flujo_no_presenta_un_total_que_no_calza(monkeypatch, registro_con_gastos):
    _simular_tesoreria(monkeypatch, lambda e: {"disponible": True, **solicitud_de(e, total_extra=1000)})
    salida = reposicion_fondo.responder_reposicion("¿Cuánto hay que reponer al fondo FR-001?")

    assert salida["estado_final"] == "error" and salida["hubo_a2a"] is True
    assert salida["respuesta"].startswith("No se pudo generar la solicitud de reposición: el total de Tesorería ($53.800)")
    assert "No la presento como válida" in salida["respuesta"] and "Total a reponer" not in salida["respuesta"]
    assert salida["reposicion"]["solicitud"] is None


@pytest.mark.parametrize("tipo, motivo", [
    ("rechazado", "el agente de Tesorería rechazó el encargo (token del canal TOKEN_A2A_N8N)"),
    ("timeout", "el agente de Tesorería (n8n) no respondió en 15 s"),
])
def test_flujo_sin_respuesta_de_tesoreria_da_error_sin_total(monkeypatch, registro_con_gastos, tipo, motivo):
    _simular_tesoreria(monkeypatch, {"disponible": False, "tipo_fallo": tipo, "motivo": motivo})
    salida = reposicion_fondo.responder_reposicion("¿Cuánto hay que reponer al fondo FR-001?")
    assert salida["estado_final"] == "error" and salida["hubo_a2a"] is False
    assert salida["respuesta"] == f"No se pudo generar la solicitud de reposición: {motivo}. No hay total que informar."
    assert salida["reposicion"]["tipo_fallo"] == tipo


def test_flujo_sin_gastos_aprobados(monkeypatch, registro_con_gastos):
    registro_con_gastos["gastos"].clear()
    enviados = _simular_tesoreria(monkeypatch, lambda e: {"disponible": True, **solicitud_de(e)})
    salida = reposicion_fondo.responder_reposicion("¿Cuánto hay que reponer al fondo FR-001?")
    assert enviados[0]["gastos"] == []  # n8n decide «no hay nada que reponer»
    assert salida["estado_final"] == "ok" and "No hay nada que reponer al fondo FR-001" in salida["respuesta"]


def test_flujo_sin_fondo_o_fondo_inexistente_no_llama_a_n8n(monkeypatch, registro_con_gastos):
    enviados = _simular_tesoreria(monkeypatch, {"disponible": True})
    sin_fondo = reposicion_fondo.responder_reposicion("¿Cuánto hay que reponer?")
    assert sin_fondo["estado_final"] == "ok" and "¿De qué fondo" in sin_fondo["respuesta"]
    inexistente = reposicion_fondo.responder_reposicion("Repón el fondo FR-999")
    assert inexistente["estado_final"] == "error" and "FR-999 no existe" in inexistente["respuesta"]
    assert enviados == []


def test_flujo_con_registro_caido(monkeypatch):
    def caido(_id_fondo):
        raise RuntimeError("Falta DATABASE_URL en .env (en Heroku lo crea el add-on de Postgres).")

    monkeypatch.setattr(reposicion_fondo, "leer_gastos", caido)
    enviados = _simular_tesoreria(monkeypatch, {"disponible": True})
    salida = reposicion_fondo.responder_reposicion("¿Cuánto hay que reponer al fondo FR-001?")
    assert salida["estado_final"] == "error" and "no se pudo leer el registro de veredictos" in salida["respuesta"]
    assert enviados == []


def test_timeout_n8n_mal_configurado(monkeypatch):
    monkeypatch.setenv("TIMEOUT_N8N_SEG", "cero")
    with pytest.raises(ValueError, match="TIMEOUT_N8N_SEG"):
        delegar_tesoreria.timeout_n8n_seg()


# ---------------------------------------------------------------------------
# Canal A2A real contra el n8n local
# ---------------------------------------------------------------------------


def test_canal_exito(n8n):
    respuesta = asyncio.run(delegar_tesoreria.delegar_tesoreria(_encargo()))
    assert respuesta["disponible"] is True and respuesta["estado"] == "ok"
    assert respuesta["solicitud"]["total_reponer"] == 52800 and type(respuesta["solicitud"]["total_reponer"]) is int
    assert n8n.recibidos[0] == _encargo()  # lo que llegó a n8n es exactamente el encargo


def test_canal_token_incorrecto_es_rechazado(n8n, monkeypatch):
    monkeypatch.setenv("TOKEN_A2A_N8N", "otro-token")
    respuesta = asyncio.run(delegar_tesoreria.delegar_tesoreria(_encargo()))
    assert respuesta == {"disponible": False, "tipo_fallo": "rechazado",
                         "motivo": "el agente de Tesorería rechazó el encargo (token del canal TOKEN_A2A_N8N)"}
    assert n8n.recibidos == []


def test_canal_sin_token_no_llama(n8n, monkeypatch):
    monkeypatch.delenv("TOKEN_A2A_N8N")
    assert asyncio.run(delegar_tesoreria.delegar_tesoreria(_encargo()))["tipo_fallo"] == "sin_configurar"
    assert n8n.recibidos == []


def test_canal_timeout(n8n, monkeypatch):
    n8n.modo = "lento"
    monkeypatch.setenv("TIMEOUT_N8N_SEG", "1")
    inicio = time.monotonic()
    respuesta = asyncio.run(delegar_tesoreria.delegar_tesoreria(_encargo()))
    assert respuesta["tipo_fallo"] == "timeout" and time.monotonic() - inicio < 2.5


def test_canal_n8n_caido(monkeypatch):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]  # puerto libre: nadie escucha
    monkeypatch.setenv("N8N_WEBHOOK_URL", f"http://127.0.0.1:{puerto}/webhook/c2tf-tesoreria")
    monkeypatch.setenv("TOKEN_A2A_N8N", TOKEN)
    respuesta = asyncio.run(delegar_tesoreria.delegar_tesoreria(_encargo()))
    assert respuesta["tipo_fallo"] == "sin_conexion" and "127.0.0.1" not in respuesta["motivo"]


# ---------------------------------------------------------------------------
# Punta a punta por /chat (router fijo, sin Gemini)
# ---------------------------------------------------------------------------


def _chat(cliente, texto="¿Cuánto hay que reponer al fondo FR-001?"):  # noqa: F811
    aceptado = cliente.post("/chat", json={"texto": texto}, headers=CABECERAS).json()
    return aceptado["id_ejecucion"], esperar_fin(cliente, aceptado["id_ejecucion"], segundos=30)


def test_chat_reposicion_usa_la_solicitud_y_la_registra(cliente, filas, ruta_fija, n8n, registro_con_gastos):  # noqa: F811
    ruta_fija("reposicion_fondo")
    id_ejecucion, datos = _chat(cliente)

    assert datos["estado"] == "ok" and datos["resultado"]["ruta"] == "reposicion_fondo"
    resultado = datos["resultado"]
    assert resultado["hubo_a2a"] is True and resultado["herramientas_usadas"] == ["leer_registro_veredictos", "delegar_tesoreria"]
    assert "REP-FR001-20261129-9001" in resultado["respuesta"] and resultado["reposicion"]["total_calza"] is True
    assert n8n.recibidos[0]["id_ejecucion"] == id_ejecucion  # el encargo une la ejecución del principal con la de n8n
    fila = next(f for f in filas if f["id_ejecucion"] == id_ejecucion)
    assert fila["ruta"] == "reposicion_fondo" and fila["hubo_a2a"] is True and fila["estado_final"] == "ok"
    assert fila["herramientas_usadas"] == ["leer_registro_veredictos", "delegar_tesoreria"]


def test_chat_reposicion_con_total_que_no_calza_da_detail(cliente, filas, ruta_fija, n8n, registro_con_gastos):  # noqa: F811
    ruta_fija("reposicion_fondo")
    n8n.modo = "mal_total"
    id_ejecucion, datos = _chat(cliente)
    assert datos["estado"] == "error"
    assert datos["detail"].startswith("No se pudo generar la solicitud de reposición: el total de Tesorería ($53.800) no calza")
    assert datos["detail"].endswith(f"(id_ejecucion: {id_ejecucion})")


def test_chat_reposicion_con_n8n_lento_da_detail_de_timeout(cliente, filas, ruta_fija, n8n, registro_con_gastos, monkeypatch):  # noqa: F811
    ruta_fija("reposicion_fondo")
    n8n.modo = "lento"
    monkeypatch.setenv("TIMEOUT_N8N_SEG", "1")
    id_ejecucion, datos = _chat(cliente)
    assert datos["estado"] == "error" and datos["resultado"]["hubo_a2a"] is False
    assert datos["detail"] == ("No se pudo generar la solicitud de reposición: el agente de Tesorería (n8n) no respondió "
                               f"en 1 s. No hay total que informar. (id_ejecucion: {id_ejecucion})")
    fila = next(f for f in filas if f["id_ejecucion"] == id_ejecucion)
    assert fila["estado_final"] == "error" and fila["hubo_a2a"] is False


# ---------------------------------------------------------------------------
# Con Gemini: el router real
# ---------------------------------------------------------------------------


@pytest.mark.necesita_llm
@pytest.mark.skipif(not os.getenv("GOOGLE_API_KEY", "").strip(), reason="falta GOOGLE_API_KEY (pendiente)")
def test_chat_con_gemini_elige_reposicion_y_usa_la_solicitud(cliente, filas, n8n, registro_con_gastos):  # noqa: F811
    id_ejecucion, datos = _chat(cliente)
    assert datos["resultado"]["ruta"] == "reposicion_fondo" and datos["estado"] in ("ok", "fallback")
    assert "Total a reponer: $52.800" in datos["resultado"]["respuesta"]
    assert n8n.recibidos and n8n.recibidos[0]["fondo"]["id_fondo"] == "FR-001"


# ---------------------------------------------------------------------------
# Con Postgres: CHECK de `ejecuciones` y lectura real del registro de veredictos
# ---------------------------------------------------------------------------


@requiere_postgres
def test_check_de_ejecuciones_admite_reposicion_fondo(monkeypatch):
    from tests.test_check_sin_ruta import ESQUEMA_VIEJO

    monkeypatch.setenv("DATABASE_URL", URL_PRUEBA)
    with registro.conectar_postgres() as conexion:
        conexion.execute("DROP TABLE IF EXISTS ejecuciones")
        conexion.execute(ESQUEMA_VIEJO)  # como la tabla de Heroku antes del #123
    registro._tabla_lista = False
    registro.guardar_ejecucion({"id_ejecucion": "R-1", "fecha": datetime.now(timezone.utc), "ruta": "reposicion_fondo",
                                "pasos": 0, "herramientas_usadas": ["leer_registro_veredictos", "delegar_tesoreria"],
                                "hubo_a2a": True, "estado_final": "ok", "duracion_ms": 900})
    assert registro.leer_ejecucion("R-1")["ruta"] == "reposicion_fondo"
    with pytest.raises(psycopg.errors.CheckViolation), registro.conectar_postgres() as conexion:
        conexion.execute("INSERT INTO ejecuciones VALUES ('X-1', now(), 'reponer_todo', 0, '[]', false, 'ok', 5)")
    registro._tabla_lista = False


@requiere_postgres
def test_gastos_aprobados_lee_solo_los_del_fondo_con_visto_bueno(monkeypatch):
    from src.principal import registro_veredictos, visto_bueno

    monkeypatch.setenv("DATABASE_URL", URL_PRUEBA)
    registro_veredictos.reiniciar_registro()
    base = {"fecha_gasto": "2026-10-06", "fecha_rendicion": "2026-10-09", "tipo_documento": "boleta"}
    for id_gasto, fondo, monto, decision in (("G-1", "FR-001", 7800, "aprobar"), ("G-2", "FR-001", 9000, "observar"),
                                             ("G-3", "FR-020", 5000, "aprobar"), ("G-4", "FR-001", 45000, "aprobar")):
        guardado = registro_veredictos.registrar_veredicto(
            {**base, "id": id_gasto, "id_fondo": fondo, "monto": monto},
            {"decision": decision, "motivo": "prueba", "politica_sugerida": "P02", "categoria_sugerida": "Peaje",
             "cuenta_sugerida": "CTA-6100"})
        if id_gasto != "G-2":
            visto_bueno.decidir(guardado["id_veredicto"], "aprobar", "Revisado", "revisor")
    gastos = reposicion_fondo.gastos_aprobados("FR-001")
    assert [(g["id"], g["monto"], g["cuenta"]) for g in gastos] == [("G-1", 7800, "CTA-6100"), ("G-4", 45000, "CTA-6100")]
    assert all(len(g["fecha"]) == 10 for g in gastos)
    registro_veredictos.reiniciar_registro()
