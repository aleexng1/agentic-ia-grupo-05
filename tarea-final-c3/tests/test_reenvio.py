"""Punto k (AUD-08): el mismo id con otros datos queda en «observar» y se guardan ambas versiones.

Dueño: Sebastián. Sin Gemini: el modelo está guionado y SIEMPRE propone aprobar. El registro de
veredictos es el real, en la base de TEST_DATABASE_URL (sin ella se omiten).
"""

import copy
from uuid import uuid4

import pytest

from src.comun import registro
from src.principal import registro_veredictos, visto_bueno
from src.principal.flujos import reposicion_fondo
from src.principal.herramientas import fondos
from tests.test_persistencia import base_limpia, requiere_postgres  # noqa: F401
from tests.test_react_mcp import revisar_gasto  # noqa: F401
from tests.test_revisar_gasto_c2 import _guion_aprobar_gs01
from tests.test_seguridad import LLMFalso
from tests.test_trazabilidad import TABLAS_VIEJAS

SALDO_INICIAL = 200_000  # FR-001
MONTO = 7_800  # GS-01
FILA_VIEJA = ("INSERT INTO veredictos VALUES ('G-0101', 'FR-001', 7800, 'aprobar', 'Cumple.', 'P02', 'Peaje', "
              "'CTA-6100', '2026-12-22 01:40:15+00')")


@pytest.fixture
def enviar(revisar_gasto, base_limpia, monkeypatch):  # noqa: F811
    """enviar(**cambios) revisa GS-01 con esos cambios y devuelve (veredicto, fondo de la conversación)."""
    monkeypatch.setattr(revisar_gasto, "registrar_veredicto", registro_veredictos.registrar_veredicto)
    if hasattr(registro_veredictos, "revisar_controles"):  # no existe en la versión anterior al punto k
        monkeypatch.setattr(revisar_gasto, "revisar_controles", registro_veredictos.revisar_controles)
    from langgraph.checkpoint.memory import InMemorySaver

    memoria = InMemorySaver()

    def _enviar(hilo="hilo-k", fondo=None, **cambios):
        turno, pasos = copy.deepcopy(_guion_aprobar_gs01())
        gasto = {**turno["gasto"], **cambios}
        pasos[0].tool_calls[0]["args"]["gasto"] = gasto
        monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: LLMFalso(pasos))
        agente = revisar_gasto.construir_agente(memoria)
        salida = revisar_gasto.revisar_caso(agente, turno["mensaje"], hilo, gasto, fondo,
                                            origen={"id_ejecucion": str(uuid4()), "canal": "web"})
        return salida["veredicto"], agente.get_state({"configurable": {"thread_id": hilo}}).values["fondo"]

    return _enviar


def _versiones() -> list[dict]:
    with registro.conectar_postgres() as conexion:
        cursor = conexion.execute("SELECT * FROM versiones_veredicto ORDER BY orden")
        return [dict(zip([c.name for c in cursor.description], fila)) for fila in cursor.fetchall()]


@requiere_postgres
@pytest.mark.parametrize("cambio", [
    {"monto": 45_000}, {"monto": 5_000}, {"fecha_gasto": "2026-10-07"}, {"proveedor": "Otro comercio"},
    {"tipo_documento": "factura"}, {"id_fondo": "FR-020"},
])
def test_con_otros_datos_queda_en_observar(enviar, cambio):
    original, fondo = enviar()
    cambiado, _ = enviar(**cambio)
    assert (original["decision"], cambiado["decision"]) == ("aprobar", "observar")
    assert original["id_veredicto"] in cambiado["motivo"] and "Control de Gestión" in cambiado["motivo"]


@requiere_postgres
def test_se_guardan_las_dos_versiones_y_el_registro_muestra_la_ultima(enviar):
    original, _ = enviar()
    cambiado, _ = enviar(monto=45_000)
    assert original["id_veredicto"] != cambiado["id_veredicto"]
    versiones = _versiones()
    assert [(v["id_veredicto"], v["monto"], v["decision"], v["control"], v["monto_descontado"]) for v in versiones] == [
        (original["id_veredicto"], MONTO, "aprobar", None, MONTO),
        (cambiado["id_veredicto"], 45_000, "observar", "datos_cambiados", MONTO),  # lo ya descontado sigue descontado
    ]
    assert versiones[1]["motivo"] == cambiado["motivo"]
    assert all(v["id_ejecucion"] and v["canal"] == "web" for v in versiones)
    assert "glosa" not in versiones[0]
    (fila,) = registro_veredictos.leer_registro()
    assert (fila["id_veredicto"], fila["decision"], fila["monto_descontado"]) == (cambiado["id_veredicto"], "observar", MONTO)


@requiere_postgres
def test_leer_una_version_por_su_id_y_la_mas_reciente(enviar):
    original, _ = enviar()
    cambiado, _ = enviar(monto=45_000)
    enviar(id="G-0102")
    primera, segunda, _ = _versiones()
    assert registro_veredictos.leer_version(original["id_veredicto"]) == primera
    assert registro_veredictos.leer_ultima_version("G-0101") == segunda
    assert segunda["id_veredicto"] == cambiado["id_veredicto"]
    assert registro_veredictos.leer_version("V-no-existe") is None
    assert registro_veredictos.leer_ultima_version("G-no-existe") is None


@requiere_postgres
def test_reenviarlo_no_lo_libera_ni_con_los_datos_originales(enviar):
    enviar()
    cambiado, _ = enviar(monto=45_000)
    otra_vez, _ = enviar(monto=45_000)
    en_otra_conversacion, _ = enviar(hilo="hilo-nuevo", monto=45_000)
    assert {otra_vez["id_veredicto"], en_otra_conversacion["id_veredicto"]} == {cambiado["id_veredicto"]}
    como_al_principio, _ = enviar()
    assert [v["decision"] for v in (otra_vez, en_otra_conversacion, como_al_principio)] == ["observar"] * 3
    assert _versiones()[-1]["id_veredicto"] == como_al_principio["id_veredicto"]


@requiere_postgres
def test_el_mismo_gasto_con_los_mismos_datos_no_cambia_nada(enviar):
    primero, fondo = enviar()
    # La glosa no se compara: llega con los datos personales ocultos (punto e). Mayúsculas y espacios no cuentan.
    segundo, igual = enviar(glosa="peaje de ida y vuelta", proveedor="  concesionaria vial  LAGO VERDE")
    assert segundo["decision"] == "aprobar" and segundo["id_veredicto"] == primero["id_veredicto"]
    assert igual == fondo and fondo["saldo_actual"] == SALDO_INICIAL - MONTO
    assert len(_versiones()) == 1


@requiere_postgres
@pytest.mark.parametrize("monto, sin_saldo", [
    (195_000, False),  # el saldo es 192.200, pero faltan solo 187.200
    (210_000, True),   # faltan 202.200
    (5_000, False),    # menor: no se devuelve nada
])
def test_el_saldo_se_revisa_por_la_diferencia_y_no_se_mueve(enviar, monto, sin_saldo):
    _, antes = enviar()
    cambiado, despues = enviar(monto=monto)
    assert cambiado["decision"] == "observar" and ("RG-08" in cambiado["motivo"]) is sin_saldo
    assert despues == antes and antes["descuentos"] == {"G-0101": MONTO}


@requiere_postgres
def test_mientras_esta_en_observar_no_entra_a_la_reposicion(enviar):
    original, _ = enviar()
    visto_bueno.decidir(original["id_veredicto"], "aprobar", "Revisado", "revisor")
    assert [g["id"] for g in reposicion_fondo.gastos_aprobados("FR-001")] == ["G-0101"]
    enviar(monto=45_000)
    assert reposicion_fondo.gastos_aprobados("FR-001") == []


@requiere_postgres
def test_si_las_reglas_exigen_rechazar_se_rechaza(enviar):
    enviar()
    rechazado, _ = enviar(fecha_gasto="2026-01-06")  # fuera de plazo
    assert rechazado["decision"] == "rechazar"
    assert _versiones()[-1]["control"] == "datos_cambiados"


@requiere_postgres
def test_un_aprobado_antiguo_sin_monto_descontado_queda_en_observar(enviar):
    """Las filas de antes de este punto no dicen cuánto se descontó: no se inventa."""
    with registro.conectar_postgres() as conexion:
        conexion.execute(TABLAS_VIEJAS[1])
        conexion.execute(FILA_VIEJA)
    veredicto, _ = enviar()
    assert veredicto["decision"] == "observar"
    antigua, nueva = _versiones()
    assert (antigua["decision"], antigua["monto_descontado"]) == ("aprobar", None)
    assert (nueva["control"], nueva["monto_descontado"]) == ("descuento_desconocido", None)
    assert enviar()[0]["decision"] == "observar"


@requiere_postgres
def test_una_conversacion_antigua_sigue_funcionando(enviar):
    """Su fondo no trae `descuentos`: lo aprobado ahí queda en observar y lo demás sigue igual."""
    viejo = {**fondos.fondo_inicial("FR-001"), "saldo_actual": SALDO_INICIAL - MONTO, "gastos_aprobados": ["G-0101"]}
    veredicto, fondo = enviar(hilo="viejo", fondo=viejo)
    assert veredicto["decision"] == "observar" and fondo == viejo
    otro, fondo = enviar(hilo="viejo", id="G-0102")
    assert otro["decision"] == "aprobar" and fondo["descuentos"] == {"G-0102": MONTO}
    assert fondo["saldo_actual"] == SALDO_INICIAL - 2 * MONTO


@requiere_postgres
def test_la_migracion_da_un_id_a_los_veredictos_antiguos_sin_cambiar_lo_demas(base_limpia):  # noqa: F811
    with registro.conectar_postgres() as conexion:
        conexion.execute(TABLAS_VIEJAS[1])
        conexion.execute(FILA_VIEJA)
        antes = conexion.execute("SELECT * FROM veredictos").fetchone()
    for _ in range(2):  # correrla de nuevo no cambia nada
        (fila,) = registro_veredictos.leer_registro()
        (version,) = _versiones()
        assert fila["id_veredicto"] == version["id_veredicto"]
    with registro.conectar_postgres() as conexion:
        assert conexion.execute("SELECT * FROM veredictos").fetchone()[:len(antes)] == antes


@requiere_postgres
def test_el_registro_no_acepta_aprobar_datos_cambiados(base_limpia):  # noqa: F811
    """Dos envíos a la vez: aunque la revisión previa no lo haya visto, el registro lo impide."""
    gasto = _guion_aprobar_gs01()[0]["gasto"]
    veredicto = {"decision": "aprobar", "motivo": "Cumple.", "politica_sugerida": "P02",
                 "categoria_sugerida": "Peaje", "cuenta_sugerida": "CTA-6100"}
    registro_veredictos.registrar_veredicto(gasto, veredicto)
    with pytest.raises(ValueError, match="otros datos"):
        registro_veredictos.registrar_veredicto({**gasto, "monto": 45_000}, veredicto)
    assert [f["monto"] for f in registro_veredictos.leer_registro()] == [MONTO]


@requiere_postgres
def test_la_ejecucion_guarda_el_id_del_veredicto(base_limpia):  # noqa: F811
    from tests.test_persistencia import _ejecucion

    registro.guardar_ejecucion({**_ejecucion("E-1"), "id_veredicto": "V-1"})
    registro.guardar_ejecucion(_ejecucion("E-2"))
    assert [registro.leer_ejecucion(e)["id_veredicto"] for e in ("E-1", "E-2")] == ["V-1", None]
