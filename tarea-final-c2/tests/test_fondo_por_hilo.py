"""El fondo por rendir es por conversación (thread_id); el registro de veredictos es global (Alex).

Documenta con pruebas lo que se vio en Heroku con la ejecución 227cd0a2 (#129): G-0101 ya estaba
aprobado en `veredictos` desde otra conversación, pero el fondo de un hilo NUEVO parte del saldo
inicial de datos/fondos_ficticios.json y lo descuenta. No lo causa un reinicio: es el alcance del fondo.

- En el mismo hilo, aprobar dos veces el mismo gasto lo descuenta UNA vez (aplicar_veredicto).
- Un hilo nuevo parte del fondo inicial, aunque el gasto ya esté aprobado en el registro.
- Con el checkpointer en Postgres, el fondo del hilo sobrevive a un reinicio (agente nuevo, mismo
  thread_id): es lo que tiene que mostrar la evidencia de memoria persistente.

Sin Gemini: el LLM está guionado y el registro de veredictos es el falso del fixture.
"""

from uuid import uuid4

from tests.test_persistencia import URL_PRUEBA, requiere_postgres
from tests.test_react_mcp import revisar_gasto  # noqa: F401  (fixture: ReAct con registro en memoria)
from tests.test_revisar_gasto_c2 import _guion_aprobar_gs01
from tests.test_seguridad import LLMFalso

SALDO_INICIAL = 200_000  # FR-001 en datos/fondos_ficticios.json


def _agente(revisar_gasto, monkeypatch, turnos, checkpointer=None):  # noqa: F811
    """Agente compilado con un LLM guionado para `turnos` aprobaciones de GS-01 (toma el LLM al compilar)."""
    pasos = [paso for _ in range(turnos) for paso in _guion_aprobar_gs01()[1]]
    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: LLMFalso(pasos))
    return revisar_gasto.construir_agente(checkpointer)


def _aprobar(revisar_gasto, agente, hilo):  # noqa: F811
    turno, _ = _guion_aprobar_gs01()
    resultado = revisar_gasto.revisar_caso(agente, turno["mensaje"], hilo, turno["gasto"])
    assert resultado["veredicto"]["decision"] == "aprobar"
    return turno["gasto"], agente.get_state({"configurable": {"thread_id": hilo}}).values["fondo"]


def test_mismo_hilo_el_mismo_gasto_aprobado_dos_veces_se_descuenta_una_vez(revisar_gasto, monkeypatch):  # noqa: F811
    agente = _agente(revisar_gasto, monkeypatch, turnos=2)
    gasto, primero = _aprobar(revisar_gasto, agente, "hilo-fondo")
    _, segundo = _aprobar(revisar_gasto, agente, "hilo-fondo")

    assert primero["saldo_actual"] == SALDO_INICIAL - gasto["monto"]
    assert segundo["saldo_actual"] == primero["saldo_actual"], "no se descuenta dos veces"
    assert segundo["gastos_aprobados"] == [gasto["id"]]
    # El registro (global) sí guarda las dos decisiones: insertar y después actualizar.
    assert revisar_gasto.registros_de_prueba == [(gasto["id"], "aprobar"), (gasto["id"], "aprobar")]


def test_hilo_nuevo_parte_del_fondo_inicial_aunque_el_gasto_ya_este_registrado(revisar_gasto, monkeypatch):  # noqa: F811
    agente = _agente(revisar_gasto, monkeypatch, turnos=2)
    gasto, _ = _aprobar(revisar_gasto, agente, "hilo-ayer")   # como 31d95d09 (28-11)
    _, hoy = _aprobar(revisar_gasto, agente, "hilo-hoy")      # como 227cd0a2 (29-11)

    # Lo que mostró el bloque [fondo] en Heroku: parte de $200.000 y descuenta otra vez.
    assert hoy["saldo_actual"] == SALDO_INICIAL - gasto["monto"]
    assert hoy["gastos_aprobados"] == [gasto["id"]]
    assert len(revisar_gasto.registros_de_prueba) == 2  # el registro global ya lo tenía


@requiere_postgres
def test_el_fondo_del_hilo_sobrevive_a_un_reinicio_con_postgres(revisar_gasto, monkeypatch):  # noqa: F811
    from src.comun.memoria import crear_checkpointer

    monkeypatch.setenv("DATABASE_URL", URL_PRUEBA)
    hilo = f"hilo-fondo-reinicio-{uuid4().hex[:8]}"
    antes_del_reinicio = _agente(revisar_gasto, monkeypatch, 1, crear_checkpointer())
    gasto, primero = _aprobar(revisar_gasto, antes_del_reinicio, hilo)

    # «Reinicio»: agente y conexión nuevos, mismo thread_id. El fondo sale de Postgres.
    despues = _agente(revisar_gasto, monkeypatch, 1, crear_checkpointer())
    recuperado = despues.get_state({"configurable": {"thread_id": hilo}}).values["fondo"]
    assert recuperado == primero
    _, segundo = _aprobar(revisar_gasto, despues, hilo)
    assert segundo["saldo_actual"] == SALDO_INICIAL - gasto["monto"], "ni se pierde ni se descuenta dos veces"

