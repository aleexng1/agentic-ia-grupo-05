"""El respaldo «pegajoso» (#126, Matías) es por ejecución, no global (Alex). Sin Gemini.

Dos /chat a la vez sobre el MISMO agente ReAct compilado (como en Heroku): en una el modelo
principal está caído y en la otra responde. La sana llama al principal justo después de que la
otra ya pasó al respaldo, y aun así usa el principal: la marca vive en el estado de cada hilo
(`uso_respaldo`), no en el módulo. La enferma termina en "fallback" y así queda en el registro.
"""

import threading

from langchain_core.messages import AIMessage, HumanMessage

from src.principal import grafo as modulo_grafo
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401  (fixture del cliente)
from tests.test_grafo import filas, ruta_fija  # noqa: F401  (fixtures del grafo)
from tests.test_react_mcp import _caso, revisar_gasto  # noqa: F401  (fixture: ReAct con registro en memoria)
from tests.test_seguridad import _pedir

ENFERMA, SANA = "G-ENFERMA", "G-SANA"


def _id_gasto(mensajes) -> str:
    texto = " ".join(m.text for m in mensajes if isinstance(m, HumanMessage))
    return ENFERMA if ENFERMA in texto else SANA


def _guion(mensajes) -> AIMessage:
    """Paso 1: validar_gasto. Paso 2: emitir «aprobar». Sin estado: cuenta las respuestas previas."""
    gasto = {**_caso("GS-01")["gasto"], "id": _id_gasto(mensajes)}
    esperado = _caso("GS-01")["esperado"]
    if sum(isinstance(m, AIMessage) for m in mensajes) == 0:
        return _pedir(("validar_gasto", {"gasto": gasto, "politica": esperado["politica"], "categoria": esperado["categoria"]}))
    return _pedir(("emitir_veredicto", {"decision": "aprobar", "politica": esperado["politica"],
                                        "categoria": esperado["categoria"], "cuenta": esperado["cuenta"],
                                        "motivo": "Peaje de viaje interno con boleta y dentro de plazo (P02)."}))


class Modelo:
    """Principal o respaldo compartido por las dos ejecuciones; anota quién lo llamó."""

    def __init__(self, nombre, llamadas, al_llamar=None):
        self.nombre, self.llamadas, self.al_llamar = nombre, llamadas, al_llamar

    def bind_tools(self, _herramientas):
        return self

    def invoke(self, mensajes):
        gasto = _id_gasto(mensajes)
        self.llamadas.append((self.nombre, gasto))
        if self.al_llamar:
            self.al_llamar(gasto)
        if self.nombre == "principal" and gasto == ENFERMA:
            raise RuntimeError("504 DEADLINE_EXCEEDED")
        return _guion(mensajes)


def test_la_falla_del_principal_en_una_ejecucion_no_manda_al_respaldo_a_la_otra(
    cliente, filas, ruta_fija, revisar_gasto, monkeypatch  # noqa: F811
):
    llamadas, jueces = [], []
    enferma_en_respaldo = threading.Event()

    def esperar_a_la_enferma(gasto):
        # La sana pide el principal recién cuando la enferma ya pasó al respaldo.
        if gasto == SANA:
            assert enferma_en_respaldo.wait(10), "la ejecución enferma no llegó al respaldo"

    def respaldo_llamado(gasto):
        if gasto == ENFERMA:
            enferma_en_respaldo.set()

    principal = Modelo("principal", llamadas, esperar_a_la_enferma)
    respaldo = Modelo("respaldo", llamadas, respaldo_llamado)

    def juez(gasto, _clasificacion, _validacion, _veredicto, solo_respaldo=False):
        jueces.append((gasto["id"], solo_respaldo))
        return {"valido": True, "razon": "ok", "evaluado": True, "uso_respaldo": solo_respaldo}

    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: principal)
    monkeypatch.setattr(revisar_gasto, "_obtener_respaldo", lambda: respaldo)
    monkeypatch.setattr(revisar_gasto, "juzgar_con_validacion", juez)
    monkeypatch.setattr(modulo_grafo, "_AGENTE_REACT", None)  # un solo agente compilado, compartido
    ruta_fija("revisar_gasto")

    ids = {}
    for gasto_id in (SANA, ENFERMA):  # la sana parte primero y queda esperando dentro del principal
        gasto = {**_caso("GS-01")["gasto"], "id": gasto_id}
        respuesta = cliente.post("/chat", json={"texto": "Revisa este gasto.", "gasto": gasto}, headers=CABECERAS)
        assert respuesta.status_code == 202
        ids[gasto_id] = respuesta.json()["id_ejecucion"]
    datos = {gasto_id: esperar_fin(cliente, id_ejecucion, segundos=30) for gasto_id, id_ejecucion in ids.items()}

    # La sana: siempre el principal, nunca el respaldo; el juez no salta al respaldo.
    assert datos[SANA]["estado"] == "ok" and datos[SANA]["resultado"]["veredicto"]["decision"] == "aprobar"
    assert [n for n, g in llamadas if g == SANA] == ["principal", "principal"]
    assert (SANA, False) in jueces

    # La enferma: el principal falla una sola vez y el resto va directo al respaldo.
    assert datos[ENFERMA]["estado"] == "fallback" and datos[ENFERMA]["resultado"]["veredicto"]["decision"] == "aprobar"
    assert [n for n, g in llamadas if g == ENFERMA] == ["principal", "respaldo", "respaldo"]
    assert (ENFERMA, True) in jueces

    # Y así quedan en la tabla ejecuciones (lo que lee GET /registro tras un reinicio).
    finales = {f["id_ejecucion"]: f["estado_final"] for f in filas}
    assert finales == {ids[SANA]: "ok", ids[ENFERMA]: "fallback"}
