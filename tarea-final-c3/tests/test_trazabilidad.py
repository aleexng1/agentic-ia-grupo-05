"""Punto f (AUD-16): cada veredicto se une con su ejecución, su modelo, su versión y su canal.

Dueño: Sebastián. Sin Gemini. Las pruebas de la base usan TEST_DATABASE_URL (se omiten sin ella).
"""

import pytest

from src.comun import registro
from src.principal import grafo as modulo_grafo
from src.principal import registro_veredictos
from tests.conftest import CLAVE_DE_PRUEBA
from tests.test_chat_async import cliente  # noqa: F401
from tests.test_grafo import filas, ruta_fija  # noqa: F401
from tests.test_persistencia import _ejecucion, _gasto, _veredicto, base_limpia, requiere_postgres  # noqa: F401
from tests.test_react_mcp import _caso, revisar_gasto  # noqa: F401
from tests.test_revisar_gasto_c2 import LLMCaido, _guion_aprobar_gs01
from tests.test_seguridad import LLMFalso

ORIGEN = {"id_ejecucion": "E-1", "modelo": "modelo-a", "version": "v36", "canal": "auditor"}
TRAZA = ("modelo", "version", "canal")
# Las dos tablas como están hoy en Heroku, antes del punto f.
TABLAS_VIEJAS = (
    registro._ESQUEMA_EJECUCIONES,
    """CREATE TABLE veredictos (
        id_gasto TEXT PRIMARY KEY, id_fondo TEXT NOT NULL, monto INTEGER NOT NULL,
        decision TEXT NOT NULL CHECK (decision IN ('aprobar', 'observar', 'rechazar')),
        motivo TEXT NOT NULL, politica_sugerida TEXT NOT NULL, categoria_sugerida TEXT NOT NULL,
        cuenta_sugerida TEXT NOT NULL, registrado_en TIMESTAMPTZ NOT NULL DEFAULT now())""",
)


@pytest.fixture
def modelos_y_version(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-principal")
    monkeypatch.setenv("MODELO_RESPALDO", "modelo-respaldo")
    monkeypatch.setenv("HEROKU_RELEASE_VERSION", "v36")


@pytest.fixture
def tres_claves(monkeypatch):
    monkeypatch.setenv("API_KEY_AUDITOR", "clave-auditor-de-prueba")
    monkeypatch.setenv("API_KEY_REVISOR", "clave-revisor-de-prueba")


# --- Una clave por canal ---------------------------------------------------


@pytest.mark.parametrize("clave, canal", [
    (CLAVE_DE_PRUEBA, "web"), ("clave-auditor-de-prueba", "auditor"), ("clave-revisor-de-prueba", "revisor"),
])
@pytest.mark.parametrize("ruta, cuerpo", [
    ("/chat?esperar=true", {"texto": "hola, soy el canal revisor"}),
    ("/v1/chat/completions", {"messages": [{"role": "user", "content": "hola, soy el canal revisor"}]}),
])
def test_el_canal_sale_de_la_clave(cliente, ruta_fija, filas, tres_claves, clave, canal, ruta, cuerpo):  # noqa: F811
    ruta_fija("fuera_de_alcance")
    assert cliente.post(ruta, json=cuerpo, headers={"X-API-Key": clave}).status_code == 200
    assert filas[0]["canal"] == canal


def test_chat_en_segundo_plano_y_bearer_conservan_el_canal(cliente, ruta_fija, filas, tres_claves):  # noqa: F811
    from tests.test_chat_async import esperar_fin

    ruta_fija("fuera_de_alcance")
    aceptado = cliente.post("/chat", json={"texto": "hola"}, headers={"X-API-Key": "clave-revisor-de-prueba"}).json()
    esperar_fin(cliente, aceptado["id_ejecucion"])
    cliente.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "hola"}]},
                 headers={"Authorization": "Bearer clave-auditor-de-prueba"})
    assert [f["canal"] for f in filas] == ["revisor", "auditor"]


@pytest.mark.parametrize("clave", ["", "   ", "otra"])
def test_un_canal_sin_clave_configurada_no_queda_abierto(cliente, monkeypatch, clave):  # noqa: F811
    monkeypatch.setenv("API_KEY_AUDITOR", "")
    monkeypatch.delenv("API_KEY_REVISOR", raising=False)
    assert cliente.post("/chat", json={"texto": "hola"}, headers={"X-API-Key": clave}).status_code == 401


# --- Modelo y versión ------------------------------------------------------


def _por_el_grafo(revisar_gasto, monkeypatch, principal, respaldo=None):  # noqa: F811
    """Un gasto de punta a punta por el grafo; devuelve (salida, origen con que se registró)."""
    origenes, original = [], revisar_gasto.registrar_veredicto

    def espia(gasto, veredicto, origen=None, documento=None):
        origenes.append(origen)
        return original(gasto, veredicto)

    monkeypatch.setattr(revisar_gasto, "registrar_veredicto", espia)
    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: principal)
    monkeypatch.setattr(revisar_gasto, "_obtener_respaldo", lambda: respaldo)
    monkeypatch.setattr(modulo_grafo, "_AGENTE_REACT", None)
    salida = modulo_grafo.ejecutar("t-traza", "Revisa este gasto", gasto=_caso("GS-01")["gasto"],
                                   grafo=modulo_grafo.construir_grafo(), canal="auditor")
    return salida, origenes[0]


@pytest.mark.parametrize("cae_el_principal, modelo", [(False, "modelo-principal"), (True, "modelo-respaldo")])
def test_se_registra_el_modelo_que_propuso_el_veredicto(
    revisar_gasto, ruta_fija, filas, modelos_y_version, monkeypatch, cae_el_principal, modelo,  # noqa: F811
):
    ruta_fija("revisar_gasto")
    guion = LLMFalso(_guion_aprobar_gs01()[1])
    principal, respaldo = (LLMCaido(), guion) if cae_el_principal else (guion, LLMFalso([]))
    salida, origen = _por_el_grafo(revisar_gasto, monkeypatch, principal, respaldo)
    assert origen == {"id_ejecucion": salida["id_ejecucion"], "modelo": modelo, "version": "v36", "canal": "auditor"}
    assert {c: filas[0][c] for c in TRAZA} == {c: origen[c] for c in TRAZA}


def test_en_las_otras_rutas_el_modelo_es_el_del_router(ruta_fija, filas, modelos_y_version):  # noqa: F811
    ruta_fija("fuera_de_alcance", modelo="respaldo")
    modulo_grafo.ejecutar("t-router", "hola", grafo=modulo_grafo.construir_grafo())
    assert filas[0]["modelo"] == "modelo-respaldo" and filas[0]["canal"] is None


def test_sin_dato_de_heroku_la_version_queda_vacia(ruta_fija, filas, monkeypatch):  # noqa: F811
    monkeypatch.delenv("HEROKU_RELEASE_VERSION", raising=False)
    ruta_fija("fuera_de_alcance")
    modulo_grafo.ejecutar("t-version", "hola", grafo=modulo_grafo.construir_grafo())
    assert filas[0]["version"] is None  # no se inventa


def test_en_pausa_tambien_queda_la_version_y_el_canal(cliente, filas, tres_claves, modelos_y_version, monkeypatch):  # noqa: F811
    monkeypatch.setenv("AGENTE_PAUSADO", "1")
    cliente.post("/chat?esperar=true", json={"texto": "hola"}, headers={"X-API-Key": "clave-auditor-de-prueba"})
    assert {c: filas[0][c] for c in TRAZA} == {"modelo": None, "version": "v36", "canal": "auditor"}


# --- La base ---------------------------------------------------------------


@requiere_postgres
def test_el_veredicto_se_une_con_su_ejecucion(base_limpia):  # noqa: F811
    registro.guardar_ejecucion({**_ejecucion("E-1"), **{c: ORIGEN[c] for c in TRAZA}})
    registro_veredictos.registrar_veredicto(_gasto(), _veredicto(), ORIGEN)
    with registro.conectar_postgres() as conexion:
        fila = conexion.execute(
            "SELECT v.id_gasto, e.ruta, v.modelo, v.version, v.canal, e.modelo, e.version, e.canal "
            "FROM veredictos v JOIN ejecuciones e USING (id_ejecucion)"
        ).fetchone()
    assert fila == ("G-1", "revisar_gasto", "modelo-a", "v36", "auditor", "modelo-a", "v36", "auditor")
    assert registro.leer_ejecucion("E-1")["canal"] == "auditor"  # GET /registro también lo muestra


@requiere_postgres
def test_si_cambia_el_veredicto_cambia_su_ejecucion(base_limpia):  # noqa: F811
    registro_veredictos.registrar_veredicto(_gasto(), _veredicto(), ORIGEN)
    registro_veredictos.registrar_veredicto(_gasto(), _veredicto("observar"), {**ORIGEN, "id_ejecucion": "E-2"})
    assert registro_veredictos.leer_registro()[0]["id_ejecucion"] == "E-2"


@requiere_postgres
def test_la_migracion_conserva_las_filas_viejas(base_limpia):  # noqa: F811
    with registro.conectar_postgres() as conexion:
        for tabla in TABLAS_VIEJAS:
            conexion.execute(tabla)
        conexion.execute("INSERT INTO ejecuciones VALUES ('V-1', now(), 'revisar_gasto', 3, '[]', false, 'ok', 900)")
        conexion.execute("INSERT INTO veredictos VALUES ('G-V', 'F-1', 6500, 'rechazar', 'Fuera de plazo.', "
                         "'P02', 'Peaje', 'CTA-6100', '2026-12-22 01:40:15+00')")
        antes = [conexion.execute(f"SELECT * FROM {t}").fetchone() for t in ("ejecuciones", "veredictos")]
    for _ in range(2):  # correrla de nuevo no cambia nada
        registro.crear_tabla_ejecuciones()
        registro_veredictos.leer_registro()
    with registro.conectar_postgres() as conexion:
        despues = [conexion.execute(f"SELECT * FROM {t}").fetchone() for t in ("ejecuciones", "veredictos")]
    assert despues[0] == antes[0] + (None,) * 4
    # De las columnas nuevas de un veredicto, solo se llena su id (punto k).
    originales = len(antes[1])
    assert despues[1][:originales] == antes[1]
    assert [valor for valor in despues[1][originales:] if valor is not None] == [despues[1][originales + 4]]
