"""Pausa del agente (Curso 3, punto l), por todas las entradas. Sin Gemini."""

import json

import pytest

from src.comun.pausa import MENSAJE_PAUSA, VARIABLE, agente_en_pausa
from src.principal import grafo as modulo_grafo
from src.principal import router
from src.principal.flujos.fuera_de_alcance import RESPUESTA
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401
from tests.test_grafo import GASTO, filas, ruta_fija  # noqa: F401

GASTO_EN_TEXTO = "Revisa este gasto rendido:\n" + json.dumps(GASTO, ensure_ascii=False)


@pytest.fixture
def pausado(monkeypatch):
    """Agente en pausa. Si algo llega al router o al grafo (memoria, Gemini, veredictos), la prueba falla."""
    def prohibido(*_a, **_k):
        raise AssertionError("en pausa no debía procesar nada")

    monkeypatch.setenv(VARIABLE, "1")
    monkeypatch.setattr(router, "clasificar", prohibido)
    monkeypatch.setattr(modulo_grafo, "obtener_grafo", prohibido)


def _fila_de_pausa(filas):  # noqa: F811
    assert len(filas) == 1
    assert filas[0]["ruta"] == "sin_ruta" and filas[0]["estado_final"] == "error"
    assert filas[0]["herramientas_usadas"] == [] and filas[0]["pasos"] == 0
    return filas[0]["id_ejecucion"]


@pytest.mark.parametrize("valor, pausa", [
    (None, False), ("", False), ("0", False), ("false", False), ("No", False), (" off ", False),
    ("1", True), ("true", True), ("sí", True), ("ON", True),
    ("pausar", True),  # valor desconocido: ante la duda, se detiene
])
def test_valores_de_la_variable(monkeypatch, valor, pausa):
    monkeypatch.delenv(VARIABLE, raising=False)
    if valor is not None:
        monkeypatch.setenv(VARIABLE, valor)
    assert agente_en_pausa() is pausa


def test_chat_en_pausa_deriva_a_una_persona_y_registro_sigue_funcionando(cliente, pausado, filas):  # noqa: F811
    aceptado = cliente.post("/chat", json={"texto": "Revisa este gasto", "gasto": GASTO}, headers=CABECERAS)
    assert aceptado.status_code == 202
    datos = esperar_fin(cliente, aceptado.json()["id_ejecucion"])
    assert datos["estado"] == "error" and datos["resultado"] is None  # no hay veredicto
    assert MENSAJE_PAUSA in datos["detail"] and "Control de Gestión" in datos["detail"]
    assert _fila_de_pausa(filas) == aceptado.json()["id_ejecucion"]


def test_chat_sincrono_en_pausa(cliente, pausado, filas):  # noqa: F811
    respuesta = cliente.post("/chat?esperar=true", json={"texto": GASTO_EN_TEXTO}, headers=CABECERAS)
    assert respuesta.status_code == 502 and MENSAJE_PAUSA in respuesta.json()["detail"]
    _fila_de_pausa(filas)


def test_puerta_del_auditor_en_pausa(cliente, pausado, filas):  # noqa: F811
    cuerpo = {"messages": [{"role": "user", "content": GASTO_EN_TEXTO}]}
    respuesta = cliente.post("/v1/chat/completions", json=cuerpo, headers=CABECERAS)
    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert MENSAJE_PAUSA in datos["choices"][0]["message"]["content"]
    assert datos["agente"]["estado_final"] == "error" and datos["agente"]["ruta"] is None
    assert _fila_de_pausa(filas) == datos["id"]


def test_en_pausa_siguen_la_salud_y_la_clave(cliente, pausado, filas):  # noqa: F811
    assert cliente.get("/health").json() == {"ok": True}
    assert cliente.post("/chat", json={"texto": "hola"}).status_code == 401
    assert filas == []


def test_al_quitar_la_pausa_vuelve_a_responder(cliente, ruta_fija, filas, monkeypatch):  # noqa: F811
    ruta_fija("fuera_de_alcance")
    cuerpo = {"messages": [{"role": "user", "content": "Escríbeme un poema"}]}

    def preguntar():
        return cliente.post("/v1/chat/completions", json=cuerpo, headers=CABECERAS).json()["choices"][0]["message"]["content"]

    monkeypatch.setenv(VARIABLE, "1")
    assert MENSAJE_PAUSA in preguntar()
    monkeypatch.setenv(VARIABLE, "0")
    assert preguntar() == f"{RESPUESTA}\n\n{modulo_grafo.IDENTIDAD_ASISTENTE}"
