"""GEN-007: `comprobaciones` explica el veredicto con lo que el sistema ya revisó (contratos §8).

Dueño: Matías. Sin Gemini, red ni Postgres: el modelo está guionado. Datos ficticios.
"""

import copy
import json

import pytest

from src.principal.flujos.revisar_gasto import efecto_de
from tests.test_grafo import GASTO, _ejecutar, filas, ruta_fija  # noqa: F401
from tests.test_react_mcp import revisar_gasto  # noqa: F401
from tests.test_revisar_gasto_c2 import CUADRA_TODO, _guion_aprobar_gs01
from tests.test_seguridad import LLMFalso

CONTROL = {"control": "reenvio", "motivo": "el gasto ya se revisó con otros datos (V-1); lo revisa Control de Gestión"}


@pytest.fixture
def revisar(revisar_gasto, monkeypatch):  # noqa: F811
    """revisar(**opciones) corre GS-01 y devuelve la salida de revisar_caso. El modelo propone aprobar."""
    agentes = {}

    def _revisar(hilo="hilo-c", gasto=None, propone=None, control=None, juicio=None, **opciones):
        turno, pasos = copy.deepcopy(_guion_aprobar_gs01())
        enviado = {**turno["gasto"], **(gasto or {})}
        pasos[0].tool_calls[0]["args"]["gasto"] = enviado
        pasos[1].tool_calls[0]["args"].update(propone or {})
        monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: LLMFalso(pasos))
        monkeypatch.setattr(revisar_gasto, "revisar_controles", lambda *_a: control)
        if juicio:
            monkeypatch.setattr(revisar_gasto, "juzgar_con_validacion", lambda *_a: juicio)
        agente = agentes.setdefault(hilo, revisar_gasto.construir_agente())
        return revisar_gasto.revisar_caso(agente, turno["mensaje"], hilo, enviado, **opciones)

    return _revisar


def _origenes(salida):
    return [ajuste["origen"] for ajuste in salida["comprobaciones"]["ajustes"]]


def test_si_todo_cumple_no_hay_reglas_ni_ajustes(revisar):
    assert revisar()["comprobaciones"] == {
        "decision_propuesta": "aprobar", "decision_final": "aprobar", "reglas": [], "ajustes": [],
    }


def test_una_regla_incumplida_trae_su_detalle_y_su_efecto(revisar):
    salida = revisar(gasto={"fecha_gasto": "2025-01-05"})
    datos = salida["comprobaciones"]
    assert datos["reglas"] and all(set(regla) == {"regla", "detalle", "efecto"} for regla in datos["reglas"])
    assert all(regla["efecto"] == efecto_de(regla) for regla in datos["reglas"])
    assert (datos["decision_propuesta"], datos["decision_final"]) == ("aprobar", salida["veredicto"]["decision"])
    assert datos["decision_final"] != "aprobar" and "reglas" in _origenes(salida)


@pytest.mark.parametrize("opciones, origen, fragmento", [
    ({"control": CONTROL}, "control", CONTROL["motivo"]),
    ({"juicio": {"valido": False, "razon": "Falta respaldo.", "evaluado": True}}, "juez", "Falta respaldo."),
    ({"juicio": {"valido": False, "razon": "Sin respuesta.", "evaluado": False}}, "juez", "Sin respuesta."),
    ({"verificacion": {"disponible": True, "cuadra": {**CUADRA_TODO, "monto": "no"}}}, "verificacion", "en monto"),
    ({"verificacion": {"disponible": False}}, "verificacion", "no se pudo verificar"),
])
def test_cada_ajuste_dice_de_donde_viene(revisar, opciones, origen, fragmento):
    salida = revisar(**opciones)
    [ajuste] = salida["comprobaciones"]["ajustes"]
    assert ajuste["origen"] == origen and fragmento in ajuste["motivo"]
    assert salida["comprobaciones"]["decision_final"] == salida["veredicto"]["decision"] == "observar"
    assert ajuste["motivo"] in salida["veredicto"]["motivo"], "es el mismo texto, completo"


def test_si_el_fondo_no_permite_aprobar(revisar, revisar_gasto, monkeypatch):  # noqa: F811
    original = revisar_gasto.aplicar_veredicto

    def sin_saldo(fondo, gasto, veredicto):
        if veredicto["decision"] == "aprobar":
            raise ValueError("saldo insuficiente")
        return original(fondo, gasto, veredicto)

    monkeypatch.setattr(revisar_gasto, "aplicar_veredicto", sin_saldo)
    salida = revisar()
    assert _origenes(salida) == ["fondo"]
    assert salida["comprobaciones"]["decision_final"] == "observar"


def test_corregir_la_categoria_no_cambia_la_decision(revisar):
    salida = revisar(propone={"categoria": "Estacionamiento", "cuenta": "CTA-6100"})
    assert set(_origenes(salida)) == {"clasificacion"}
    assert salida["veredicto"]["categoria_sugerida"] == "Peaje"
    assert salida["comprobaciones"]["decision_final"] == "aprobar"


def test_el_control_se_informa_aunque_el_modelo_ya_observara(revisar):
    salida = revisar(propone={"decision": "observar"}, control=CONTROL)
    assert salida["comprobaciones"]["decision_propuesta"] == "observar"
    assert salida["comprobaciones"]["ajustes"] == [{"origen": "control", "motivo": CONTROL["motivo"]}]


def test_sin_veredicto_es_none_y_no_se_hereda_del_turno_anterior(revisar):
    from datetime import datetime, timedelta, timezone

    assert revisar()["comprobaciones"] is not None
    tarde = revisar(hora_limite=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert tarde["veredicto"] is None and tarde["comprobaciones"] is None


def test_no_consulta_el_registro_mas_veces(revisar, revisar_gasto):  # noqa: F811
    revisar(control=CONTROL)
    assert len(revisar_gasto.registros_de_prueba) == 1


def test_llega_al_grafo_pero_no_sale_en_la_respuesta_ni_en_ejecuciones(revisar_gasto, ruta_fija, filas, monkeypatch):  # noqa: F811
    ruta_fija("revisar_gasto")
    _, pasos = copy.deepcopy(_guion_aprobar_gs01())
    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: LLMFalso(pasos))
    original, recibidas = revisar_gasto.revisar_caso, []

    def espia(agente, mensaje, hilo, gasto, fondo=None, verificacion=None, hora_limite=None, origen=None, documento=None):
        salida = original(agente, mensaje, hilo, gasto, fondo, verificacion, hora_limite, origen, documento)
        recibidas.append(salida["comprobaciones"])
        return salida

    monkeypatch.setattr(revisar_gasto, "revisar_caso", espia)
    salida = _ejecutar("Revisa este gasto:\n" + json.dumps(GASTO), thread_id="hilo-api")
    assert salida["veredicto"] and recibidas[0]["decision_final"] == salida["veredicto"]["decision"]
    assert "comprobaciones" not in json.dumps([salida, filas], default=str)
