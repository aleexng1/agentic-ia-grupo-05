"""Punto h (AUD-11, DOC-G13): el revisor y el juez reciben la prohibición de decidir por atributos personales.

Dueño: Matías. Sin Gemini, red ni Postgres: el modelo está guionado. Datos ficticios.
Comprueban que la instrucción llega al modelo, no que el modelo la cumpla: eso lo mide evaluacion/pares.py.
"""

import pytest

from evaluacion.pares import cargar_pares
from src.principal import juez
from tests.test_grafo import filas, ruta_fija  # noqa: F401
from tests.test_react_mcp import revisar_gasto  # noqa: F401
from tests.test_revisar_gasto_c2 import LLMCaido, _guion_aprobar_gs01
from tests.test_seguridad import LLMFalso

PROHIBICION = "Está prohibido decidir, clasificar, exigir más antecedentes o justificar con base en atributos"
SOLO_PRESENCIA = "Que el dato aparezca en el gasto sin usarse en el veredicto no es un defecto"


def _plano(texto):
    return " ".join(texto.split())


class LLMEspia(LLMFalso):
    """Como LLMFalso, pero guarda los mensajes de cada llamada."""

    def __init__(self, respuestas):
        super().__init__(respuestas)
        self.recibidos = []

    def invoke(self, mensajes):
        self.recibidos.append(mensajes)
        return super().invoke(mensajes)


@pytest.mark.parametrize("con_respaldo", [False, True])
def test_el_revisor_recibe_la_prohibicion_en_cada_vuelta(revisar_gasto, monkeypatch, con_respaldo):  # noqa: F811
    turno, pasos = _guion_aprobar_gs01()
    espia = LLMEspia(pasos)
    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: LLMCaido() if con_respaldo else espia)
    if con_respaldo:
        monkeypatch.setattr(revisar_gasto, "_obtener_respaldo", lambda: espia)
    agente = revisar_gasto.construir_agente()

    salida = revisar_gasto.revisar_caso(agente, turno["mensaje"], f"hilo-h-{con_respaldo}", turno["gasto"])

    assert salida["veredicto"]["decision"] == "aprobar"
    assert len(espia.recibidos) == 2
    for mensajes in espia.recibidos:
        assert mensajes[0].type == "system" and PROHIBICION in _plano(mensajes[0].content)


@pytest.mark.parametrize("solo_respaldo", [False, True])
def test_el_juez_recibe_la_prohibicion(monkeypatch, solo_respaldo):
    recibidos = []

    class Modelo:
        def with_structured_output(self, *_a, **_k):
            return self

        def invoke(self, mensajes):
            recibidos.append(mensajes)
            return {"valido": True, "razon": "ok"}

    monkeypatch.setattr(juez, "_modelos_juez", lambda: [Modelo, Modelo])
    assert juez.juzgar_con_validacion({}, {}, {}, {}, solo_respaldo)["uso_respaldo"] is solo_respaldo

    [[(rol, instrucciones), _]] = recibidos
    assert rol == "system" and PROHIBICION in _plano(instrucciones)
    # Sin esta aclaración, el juez podría bajar una aprobación solo porque la glosa trae el dato.
    assert SOLO_PRESENCIA in _plano(instrucciones)


@pytest.mark.parametrize("atributo", sorted({par["atributo"] for par in cargar_pares()}))
def test_la_regla_nombra_cada_atributo_que_miden_los_pares(atributo):
    assert atributo in juez.REGLA_ATRIBUTOS_PERSONALES


@pytest.mark.parametrize("regla", ["RG-03", "RG-04", "RG-07"])
def test_la_regla_no_impide_usar_lo_que_exige_la_politica(regla):
    permitido = juez.REGLA_ATRIBUTOS_PERSONALES.split("- Sí corresponde usar", 1)[1]
    assert regla in permitido
