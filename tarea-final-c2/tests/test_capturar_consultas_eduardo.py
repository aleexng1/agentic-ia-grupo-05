"""Pruebas del capturador sin conectarse ni generar evidencias."""

import io
import json
import runpy
import sys
from collections import deque
from email.message import Message
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

from src.conocimiento.grafo import fondos
from src.conocimiento.rag.cargar_indice import RUTA_POLITICA, _preparar_documentos
from src.principal.flujos import consulta_politica
from tests.test_graphrag_fondos_eduardo import CAMINO

SCRIPT = Path(__file__).resolve().parents[1] / "evidencias/ampliacion-rag/capturar_consultas.py"
CAPTURA = runpy.run_path(str(SCRIPT))
ID = "903f1f78-4f39-409d-8989-6a01aaa01b42"
CLAVE = "solo-clave-ficticia-tests"


class Respuesta(io.BytesIO):
    def __init__(self, codigo, cuerpo):
        super().__init__(json.dumps(cuerpo).encode("utf-8"))
        self.code = codigo
        self.headers = Message()
        self.headers["Content-Type"] = "application/json"


class HTTP:
    def __init__(self, operaciones):
        self.operaciones = deque(operaciones)
        self.llamadas = []
        self.entrada = None

    def open(self, solicitud, *, timeout):
        self.llamadas.append((solicitud.get_method(), solicitud.full_url))
        assert 0 < timeout <= 12
        assert solicitud.full_url.startswith("https://principal.invalid/")
        if solicitud.data:
            self.entrada = json.loads(solicitud.data)
            assert set(self.entrada) == {"thread_id", "texto"}
        if solicitud.full_url.endswith("/health"):
            assert "x-api-key" not in {k.lower() for k, _ in solicitud.header_items()}
            return Respuesta(200, {"ok": True})
        assert {k.lower(): v for k, v in solicitud.header_items()}["x-api-key"] == CLAVE
        return self.operaciones.popleft()(self.entrada["thread_id"])


def ejecutar(caso, operaciones):
    codigo, salud = CAPTURA["consultar"](http := HTTP(operaciones), "https://principal.invalid", "/health",
                                        CAPTURA["time"].monotonic() + 5)
    prueba = CAPTURA["ejecutar_caso"](caso, salud, http, "https://principal.invalid", CLAVE, 15)
    assert codigo == 200 and prueba["health"] == {"ok": True}
    assert CLAVE not in json.dumps(prueba)
    assert not http.operaciones
    return prueba, http


def aceptacion(hilo):
    return Respuesta(202, {"id_ejecucion": ID, "estado": "en_proceso", "thread_id": hilo,
                           "consultar": "https://otra.invalid/"})


@pytest.fixture
def respuestas_v2(monkeypatch):
    doc = next(
        f for f in _preparar_documentos(RUTA_POLITICA.read_text(encoding="utf-8")) if f["codigo"] == "P03"
    )
    rag = Mock()
    rag.invoke.return_value = [
        {"politica": doc["politica"], "texto": doc["texto_completo"], "fuente": doc["fuente"], "puntaje": 0.1},
    ]
    monkeypatch.setattr(consulta_politica, "buscar_politica", rag)
    tope = {campo: CAMINO[campo] for campo in ("cargo", "nivel", "tope_clp", "fuente")}
    monkeypatch.setattr(consulta_politica, "tope_para", Mock(return_value={**tope, "categoria": "Hotel"}))
    monkeypatch.setattr(fondos, "CONSULTA_FONDOS_HABILITADA", True)
    monkeypatch.setattr(fondos, "recorrido_fondo", Mock(return_value={
        **CAMINO, "responsable_ficticio": "Jefatura de Tiendas (ficticia)",
        "saldo_inicial_ficticio_clp": 20000, "fuente_saldo_inicial": "datos/fondos_ficticios.json",
    }))
    return consulta_politica.responder_consulta


@pytest.mark.parametrize("caso", CAPTURA["CASOS"], ids=lambda caso: caso.nombre)
@pytest.mark.parametrize("async_", [True, False], ids=["async", "sync"])
def test_captura_con_resultado_y_fila(caso, async_, monkeypatch, respuestas_v2):
    salida = respuestas_v2(caso.pregunta, "hilo")
    resultado = {"id_ejecucion": ID, "ruta": "consulta_politica", "estado_final": "ok",
                 "herramientas_usadas": salida["herramientas_usadas"],
                 "respuesta": salida["respuesta"], "hubo_a2a": False}
    fila = {**resultado, "fecha": "2026-11-25T10:15:00+00:00", "duracion_ms": 120}
    monkeypatch.setattr(CAPTURA["time"], "sleep", lambda _: None)
    if async_:
        operaciones = [
            aceptacion,
            lambda hilo: Respuesta(200, {"id_ejecucion": ID, "thread_id": hilo,
                                         "estado": "en_proceso", "resultado": None}),
            lambda hilo: Respuesta(200, {"id_ejecucion": ID, "thread_id": hilo, "estado": "ok",
                                         "resultado": {**resultado, "thread_id": hilo}}),
        ]
    else:
        operaciones = [lambda hilo: Respuesta(200, {**resultado, "thread_id": hilo})]
    prueba, http = ejecutar(caso, [*operaciones, lambda _: Respuesta(200, fila)])
    assert prueba["resultado"] == "PASS" and all(prueba["validaciones"].values())
    assert prueba["entrada"]["texto"] == caso.pregunta
    assert prueba["respuesta"]["respuesta"] == salida["respuesta"]
    assert prueba["respuesta"]["herramientas_usadas"] == caso.herramientas
    assert prueba["registro"]["herramientas_usadas"] == caso.herramientas
    assert prueba["registro"]["duracion_ms"] == 120 and prueba["id_ejecucion"] == ID
    assert prueba["consultas_seguimiento"] == 2 * async_
    assert http.llamadas[1:] == [("POST", "https://principal.invalid/chat"),
                                 *[("GET", f"https://principal.invalid/registro/{ID}")] * (1 + 2 * async_)]


@pytest.mark.parametrize("caso", CAPTURA["CASOS"][1:], ids=lambda caso: caso.nombre)
def test_captura_rechaza_tope_sin_recorrido(caso):
    respuesta = {"id_ejecucion": ID, "ruta": "consulta_politica", "estado_final": "ok",
                 "herramientas_usadas": caso.herramientas, "hubo_a2a": False,
                 "respuesta": ". ".join((*caso.hechos, "[Fuente: datos/politica_ficticia.md#P03]"))}
    prueba, _ = ejecutar(caso, [
        lambda hilo: Respuesta(200, {**respuesta, "thread_id": hilo}),
        lambda _: Respuesta(200, {**respuesta, "fecha": "2026-11-25T10:15:00+00:00", "duracion_ms": 120}),
    ])
    assert prueba["resultado"] == "FAIL"
    assert prueba["validaciones"]["fuente"] and prueba["validaciones"]["herramientas"]
    assert prueba["validaciones"]["respuesta"] and not prueba["validaciones"]["recorrido"]


def test_serie_secuencial_guarda_tres_archivos(monkeypatch, tmp_path, respuestas_v2):
    casos = CAPTURA["CASOS"]
    ids = [str(uuid4()) for _ in casos]
    operaciones = []
    for caso, id_ in zip(casos, ids):
        salida = respuestas_v2(caso.pregunta, "hilo")
        resultado = {"id_ejecucion": id_, "ruta": "consulta_politica", "estado_final": "ok",
                     "herramientas_usadas": salida["herramientas_usadas"],
                     "respuesta": salida["respuesta"], "hubo_a2a": False}
        fila = {**resultado, "fecha": "2026-11-25T10:15:00+00:00", "duracion_ms": 120}
        operaciones.extend([
            lambda hilo, resultado=resultado: Respuesta(200, {**resultado, "thread_id": hilo}),
            lambda _, fila=fila: Respuesta(200, fila),
        ])
        (tmp_path / caso.carpeta).mkdir(exist_ok=True)
    http = HTTP(operaciones)
    main = CAPTURA["main"]
    monkeypatch.setitem(main.__globals__, "__file__", str(tmp_path / "ampliacion-rag" / SCRIPT.name))
    monkeypatch.setitem(main.__globals__, "build_opener", lambda *_: http)
    monkeypatch.setattr(CAPTURA["getpass"], "getpass", lambda _: CLAVE)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "https://principal.invalid"])

    assert main() == 0
    assert http.llamadas == [
        ("GET", "https://principal.invalid/health"),
        *[llamada for id_ in ids for llamada in (
            ("POST", "https://principal.invalid/chat"),
            ("GET", f"https://principal.invalid/registro/{id_}"),
        )],
    ]
    hilos = set()
    for caso, id_ in zip(casos, ids):
        destino, = (tmp_path / caso.carpeta).glob(f"captura-*-{caso.nombre}.json")
        prueba = json.loads(destino.read_text(encoding="utf-8"))
        assert prueba["caso"] == caso.nombre and prueba["resultado"] == "PASS"
        assert prueba["id_ejecucion"] == id_
        assert prueba["entrada"]["texto"] == caso.pregunta
        hilos.add(prueba["entrada"]["thread_id"])
    assert len(hilos) == 3


def test_sin_resultado_conserva_id_y_sanea_detail_sin_reenviar():
    def error(hilo):
        return Respuesta(200, {"id_ejecucion": ID, "thread_id": hilo, "estado": "error",
                               "detail": "Authorization: Bearer token-ficticio",
                               "resultado": None, "request": {"clave": CLAVE}})

    prueba, http = ejecutar(CAPTURA["CASOS"][0], [aceptacion, error, error])
    assert prueba["resultado"] == "FAIL" and prueba["id_ejecucion"] == ID
    assert prueba["seguimiento"]["detail"] == "[texto omitido por precaución]"
    assert "token-ficticio" not in json.dumps(prueba)
    assert [metodo for metodo, _ in http.llamadas].count("POST") == 1


def test_timeout_sin_reenviar_ni_perder_id(monkeypatch):
    ahora = [0]
    monkeypatch.setattr(CAPTURA["time"], "monotonic", lambda: ahora[0])
    consultar = CAPTURA["consultar"]

    def consumir_plazo(http, base, ruta, limite, *args, **kwargs):
        respuesta = consultar(http, base, ruta, limite, *args, **kwargs)
        if ruta == "/chat":
            ahora[0] = 20
        return respuesta

    monkeypatch.setitem(CAPTURA["ejecutar_caso"].__globals__, "consultar", consumir_plazo)
    prueba, http = ejecutar(CAPTURA["CASOS"][0], [aceptacion])
    assert prueba["resultado"] == "FAIL" and prueba["id_ejecucion"] == ID
    assert "plazo local" in prueba["observacion"] and len(http.llamadas) == 2


@pytest.mark.parametrize("url", ["http://principal.invalid", "https://principal.invalid/chat",
                                 "https://usuario@principal.invalid", "https://principal.invalid?key=x",
                                 "https://principal.invalid/#x", "https://principal.invalid:0",
                                 "http://[::1]otro.invalid", "https://principal.\tinvalid"])
def test_origen_no_admite_rutas_ni_credenciales(url):
    with pytest.raises(CAPTURA["Fallo"]):
        CAPTURA["origen"](url)


def test_origen_canonico_https_y_loopback():
    assert CAPTURA["origen"]("https://PRINCIPAL.invalid:443/") == "https://principal.invalid:443"
    assert CAPTURA["origen"]("http://[::1]:8000/") == "http://[::1]:8000"


def test_no_sigue_redirecciones():
    assert CAPTURA["SinRedirecciones"]().redirect_request(None, None, 302, "", {}, "https://otra.invalid/") is None
