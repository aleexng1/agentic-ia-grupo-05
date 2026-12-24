"""Límite de solicitudes, cabeceras y documentación cerrada (API-008, API-003 y API-007). Sin Gemini."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import app as modulo_app
from src.comun.proteccion_http import CabecerasDeSeguridad, LimiteDeSolicitudes, docs_publicos
from src.comun.seguridad import proteger_app
from src.verificador import app as modulo_verificador
from tests.conftest import CLAVE_DE_PRUEBA

WEB = {"X-API-Key": CLAVE_DE_PRUEBA}
AUDITOR = {"Authorization": "Bearer clave-auditor-de-prueba"}
CABECERAS = {"x-content-type-options": "nosniff", "x-frame-options": "DENY",
             "strict-transport-security": "max-age=31536000"}


class Reloj:
    ahora = 1000.0

    def __call__(self) -> float:
        return self.ahora


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def cliente(monkeypatch, reloj):
    """App mínima, armada en el mismo orden que api/app.py."""
    monkeypatch.setenv("API_KEY_AUDITOR", "clave-auditor-de-prueba")
    monkeypatch.delenv("LIMITE_SOLICITUDES_10S")
    monkeypatch.delenv("LIMITE_SOLICITUDES_HORA")
    app = FastAPI()
    app.state.atendidas = 0

    @app.post("/chat")
    @app.post("/v1/chat/completions")
    def atender():
        app.state.atendidas += 1
        return {"ok": True}

    @app.get("/registro/x")
    def registro():
        return {"ok": True}

    app.add_middleware(LimiteDeSolicitudes, reloj=reloj)
    proteger_app(app)
    app.add_middleware(CabecerasDeSeguridad)
    return TestClient(app)


def _codigos(cliente, n, cabeceras=WEB, ruta="/chat"):
    return [cliente.post(ruta, headers=cabeceras).status_code for _ in range(n)]


def test_una_rafaga_como_la_de_la_auditoria_recibe_429(cliente, reloj):
    assert _codigos(cliente, 12, AUDITOR, "/v1/chat/completions") == [200] * 10 + [429] * 2
    assert cliente.app.state.atendidas == 10  # las otras dos no llegaron al agente
    reloj.ahora += 4
    respuesta = cliente.post("/v1/chat/completions", headers=AUDITOR)
    assert respuesta.headers["retry-after"] == "6" and "6 s" in respuesta.json()["detail"]
    reloj.ahora += 6
    assert _codigos(cliente, 1, AUDITOR, "/v1/chat/completions") == [200]


def test_cada_canal_tiene_su_limite(cliente):
    assert _codigos(cliente, 11, AUDITOR, "/v1/chat/completions")[-1] == 429
    assert _codigos(cliente, 1) == [200]


def test_el_limite_por_hora_acota_el_costo(cliente, reloj, monkeypatch):
    monkeypatch.setenv("LIMITE_SOLICITUDES_HORA", "20")
    for _ in range(20):
        assert _codigos(cliente, 1) == [200]
        reloj.ahora += 60
    respuesta = cliente.post("/chat", headers=WEB)
    assert respuesta.status_code == 429 and respuesta.headers["retry-after"] == "2400"
    reloj.ahora += 2400
    assert _codigos(cliente, 1) == [200]


def test_ni_los_rechazos_ni_las_consultas_cuentan(cliente):
    assert _codigos(cliente, 30, {}) == [401] * 30
    assert all(cliente.get("/registro/x").status_code == 200 for _ in range(30))
    assert _codigos(cliente, 10) == [200] * 10


@pytest.mark.parametrize("valor, aceptadas", [("0", 15), ("3", 3), ("diez", 10), ("-1", 10), ("", 10)])
def test_el_limite_se_configura_y_un_valor_malo_no_lo_apaga(cliente, monkeypatch, valor, aceptadas):
    monkeypatch.setenv("LIMITE_SOLICITUDES_10S", valor)
    assert _codigos(cliente, 15).count(200) == aceptadas


def test_las_cabeceras_van_tambien_en_los_rechazos(cliente):
    respuestas = [cliente.post("/chat"), *(cliente.post("/chat", headers=WEB) for _ in range(11)), cliente.get("/nada")]
    assert {r.status_code for r in respuestas} == {401, 200, 429, 404}
    for respuesta in respuestas:
        assert CABECERAS.items() <= dict(respuesta.headers).items()
        assert respuesta.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"


# --- La app real ------------------------------------------------------------


def test_la_app_real_tiene_los_tres_controles_en_orden():
    assert [m.cls.__name__ for m in modulo_app.app.user_middleware] == [
        "CabecerasDeSeguridad", "ControlDeAcceso", "LimiteDeSolicitudes"]


def test_la_pagina_web_conserva_su_politica_y_no_se_puede_incrustar():
    respuesta = TestClient(modulo_app.app).get("/")
    assert respuesta.status_code == 200 and "script-src 'sha256-" in respuesta.text
    # Una política con default-src en la cabecera bloquearía el script de la página.
    assert respuesta.headers["content-security-policy"] == "frame-ancestors 'none'"
    assert CABECERAS.items() <= dict(respuesta.headers).items()


@pytest.mark.parametrize("ruta", ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"])
def test_la_documentacion_esta_cerrada_en_las_dos_apps(ruta):
    assert TestClient(modulo_app.app).get(ruta).status_code == 404
    assert TestClient(modulo_verificador.app).get(ruta).status_code == 404


def test_el_verificador_conserva_su_ficha_publica():
    cliente = TestClient(modulo_verificador.app)
    assert cliente.get("/health").status_code == 200
    assert cliente.get("/.well-known/agent-card.json").json()["name"]


@pytest.mark.parametrize("valor, abierta", [("1", True), ("0", False), ("", False), ("si", False)])
def test_la_documentacion_se_abre_solo_a_pedido(monkeypatch, valor, abierta):
    monkeypatch.setenv("DOCS_PUBLICOS", valor)
    assert docs_publicos() is abierta
