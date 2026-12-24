"""Punto j (AUD-09): el mismo documento (RUT emisor + tipo + folio) en otro gasto queda en «observar».

Dueño: Sebastián. Sin Gemini: el modelo está guionado y SIEMPRE propone aprobar. Entra por el grafo, como
/chat, y registra de verdad en la base de TEST_DATABASE_URL (sin ella se omiten).
"""

import copy
import json

import pytest

from src.principal import grafo as modulo_grafo
from src.principal import registro_veredictos
from src.principal.flujos import reposicion_fondo
from tests.test_grafo import filas, ruta_fija  # noqa: F401
from tests.test_persistencia import base_limpia, requiere_postgres  # noqa: F401
from tests.test_react_mcp import revisar_gasto  # noqa: F401
from tests.test_reenvio import _versiones
from tests.test_revisar_gasto_c2 import _guion_aprobar_gs01
from tests.test_seguridad import LLMFalso

DOCUMENTO = {"rut_emisor": "76.123.456-7", "folio": "000123"}
SIN_DOCUMENTO = {"rut_emisor": None, "folio": None}


@pytest.fixture
def enviar(revisar_gasto, base_limpia, ruta_fija, filas, monkeypatch):  # noqa: F811
    """enviar(id, **cambios) manda GS-01 con el documento de prueba, cada vez en otra conversación."""
    ruta_fija("revisar_gasto")
    monkeypatch.setattr(revisar_gasto, "registrar_veredicto", registro_veredictos.registrar_veredicto)
    monkeypatch.setattr(revisar_gasto, "revisar_controles", registro_veredictos.revisar_controles)

    def _enviar(id_gasto, en_texto=False, **cambios):
        turno, pasos = copy.deepcopy(_guion_aprobar_gs01())
        gasto = {**turno["gasto"], **DOCUMENTO, "id": id_gasto, **cambios}
        pasos[0].tool_calls[0]["args"]["gasto"] = {c: v for c, v in gasto.items() if c not in DOCUMENTO}
        monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: LLMFalso(pasos))
        monkeypatch.setattr(modulo_grafo, "_AGENTE_REACT", None)
        texto = "Revisa este gasto" + (": " + json.dumps(gasto, ensure_ascii=False) if en_texto else "")
        return modulo_grafo.ejecutar(None, texto, gasto=None if en_texto else gasto,
                                     grafo=modulo_grafo.construir_grafo())["veredicto"]

    return _enviar


@requiere_postgres
@pytest.mark.parametrize("otro", [
    {}, {"en_texto": True}, {"monto": 9_000, "fecha_gasto": "2026-10-07"},
    {"rut_emisor": "76123456-7", "folio": "123"}, {"rut_emisor": " 76.123.456-7 ", "folio": "N° 123"},
])
def test_el_mismo_documento_en_otro_gasto_queda_en_observar(enviar, otro):
    primero, segundo = enviar("G-1"), enviar("G-2", **otro)
    assert (primero["decision"], segundo["decision"]) == ("aprobar", "observar")
    assert "G-1" in segundo["motivo"] and "Control de Gestión" in segundo["motivo"] and "RG-11" not in segundo["motivo"]
    assert [v["control"] for v in _versiones()] == [None, "documento_duplicado"]
    _, pendientes = reposicion_fondo.leer_gastos("FR-001")  # sin visto bueno, ninguno entra a la reposición
    assert [(g["id"], g["decision"]) for g in pendientes] == [("G-1", "aprobar"), ("G-2", "observar")]


@requiere_postgres
@pytest.mark.parametrize("otro", [{"rut_emisor": "77.123.456-7"}, {"folio": "000124"}, {"tipo_documento": "factura"}])
def test_otro_documento_no_se_observa(enviar, otro):
    assert [enviar("G-1")["decision"], enviar("G-2", **otro)["decision"]] == ["aprobar", "aprobar"]


@requiere_postgres
@pytest.mark.parametrize("falta", [{"rut_emisor": None}, {"folio": None}, {"folio": ""}, {"folio": "[CUENTA]"}, SIN_DOCUMENTO])
def test_sin_todos_los_datos_del_documento_no_se_supone_un_duplicado(enviar, falta):
    assert [enviar("G-1", **falta)["decision"], enviar("G-2", **falta)["decision"]] == ["aprobar", "aprobar"]


@requiere_postgres
def test_el_primero_no_pierde_su_aprobacion(enviar):
    primero = enviar("G-1")
    segundo = enviar("G-2")
    assert enviar("G-1")["id_veredicto"] == primero["id_veredicto"]
    repetido = enviar("G-2")
    assert (repetido["decision"], repetido["id_veredicto"]) == ("observar", segundo["id_veredicto"])


@requiere_postgres
def test_cambiar_el_folio_del_mismo_gasto_es_volver_con_otros_datos(enviar):
    enviar("G-1")
    enviar("G-2")
    corregido = enviar("G-2", folio="000999")  # cambiar el folio no salta el control
    assert corregido["decision"] == "observar" and "folio" in corregido["motivo"]
    assert _versiones()[-1]["control"] == "datos_cambiados"


@requiere_postgres
def test_omitir_el_documento_al_reenviar_no_salta_el_control(enviar):
    primero = enviar("G-1")
    assert enviar("G-1", **SIN_DOCUMENTO)["id_veredicto"] == primero["id_veredicto"]
    enviar("G-2")
    assert enviar("G-2", **SIN_DOCUMENTO)["decision"] == "observar"


@requiere_postgres
def test_un_gasto_sin_documento_que_lo_agrega_se_compara(enviar):
    enviar("G-1", **SIN_DOCUMENTO)
    assert enviar("G-2")["decision"] == "aprobar"
    assert enviar("G-1")["decision"] == "observar"


@requiere_postgres
def test_el_registro_no_acepta_aprobar_un_documento_repetido(enviar):
    """Dos envíos a la vez: aunque la revisión previa no lo haya visto, el registro lo impide."""
    enviar("G-1")
    gasto = {**_guion_aprobar_gs01()[0]["gasto"], "id": "G-2"}
    veredicto = {"decision": "aprobar", "motivo": "Cumple.", "politica_sugerida": "P02",
                 "categoria_sugerida": "Peaje", "cuenta_sugerida": "CTA-6100"}
    with pytest.raises(ValueError, match="mismo documento"):
        registro_veredictos.registrar_veredicto(gasto, veredicto, None, DOCUMENTO)
    assert [f["id_gasto"] for f in registro_veredictos.leer_registro()] == ["G-1"]
