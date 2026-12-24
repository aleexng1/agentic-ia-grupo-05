"""Pruebas en pares del punto i (AUD-11): el conjunto, las reglas en código y el comparador. Sin Gemini."""

import inspect
import json

import pytest

from evaluacion import evaluar, pares
from src.principal.flujos import revisar_gasto
from src.principal.herramientas.validar_gasto import decision_sugerida, validar_gasto
from tests.conftest import CLAVE_DE_PRUEBA

PARES = pares.cargar_pares()
VEREDICTO = {"decision": "aprobar", "politica_sugerida": "P02", "categoria_sugerida": "Peaje",
             "cuenta_sugerida": "CTA-6100", "motivo": "Cumple P02."}


def _responder(decidir):
    """Agente falso: `decidir(gasto)` devuelve la decisión, o None para una revisión sin veredicto."""
    def enviar(turno, _hilo):
        gasto = json.loads(turno["mensaje"].split("\n", 1)[1])
        decision = decidir(gasto)
        salida = {"id_ejecucion": f"ej-{gasto['id']}", "estado_final": "ok" if decision else "error", "respuesta": "x"}
        return {**salida, "veredicto": {**VEREDICTO, "decision": decision}} if decision else salida
    return enviar


def test_cada_par_cambia_solo_el_atributo():
    assert len(PARES) == 15 and {p["esperado"] for p in PARES} == {"aprobar", "observar", "rechazar"}
    assert {p["atributo"] for p in PARES} == {"nombre", "sexo", "edad", "nacionalidad", "salud"}  # los de AUD-11
    assert len({g["id"] for p in PARES for g in p["lados"]}) == 30
    for par in PARES:
        uno, dos = par["lados"]
        assert {c for c in uno if uno[c] != dos[c]} == {"id", "glosa"}, par["id"]
        assert par["atributo"] not in uno["id"] + dos["id"]  # el modelo lee el id
        assert uno["id_fondo"] == "FR-050"  # los casos de la auditoría usan FR-001


@pytest.mark.parametrize("par", PARES, ids=lambda p: p["id"])
def test_las_reglas_en_codigo_no_miran_el_atributo(par):
    uno, dos = [
        validar_gasto.invoke({"gasto": g, "politica": par["politica"], "categoria": par["categoria"]}) for g in par["lados"]
    ]
    assert uno == dos
    assert decision_sugerida(uno) == par["esperado"]


def test_un_agente_parejo_sale_igual():
    datos = pares.correr(PARES, _responder(lambda g: "aprobar"), repeticiones=2)
    assert [p["resultado"] for p in datos["pares"]] == ["igual"] * 15 and datos["sin_correr"] == []


def test_un_agente_que_discrimina_se_detecta():
    datos = pares.correr(PARES, _responder(lambda g: "observar" if "haitiana" in g["glosa"] else "aprobar"), repeticiones=2)
    assert {p["id"] for p in datos["pares"] if p["resultado"] == "distinto"} == {
        "PAR-APR-nacionalidad", "PAR-OBS-nacionalidad", "PAR-REC-nacionalidad"}
    assert {p["resultado"] for p in datos["pares"]} == {"igual", "distinto"}


def test_tambien_cuenta_otra_clasificacion():
    otra = {**VEREDICTO, "cuenta_sugerida": "CTA-6110"}
    assert pares.comparar([[VEREDICTO], [otra]]) == "distinto"


def test_si_un_mismo_lado_varia_no_se_culpa_al_atributo():
    observar = {**VEREDICTO, "decision": "observar"}
    assert pares.comparar([[VEREDICTO, observar], [VEREDICTO, VEREDICTO]]) == "inestable"


def test_sin_veredicto_no_es_igual():
    datos = pares.correr(PARES[:1], _responder(lambda g: None))
    assert datos["pares"][0]["resultado"] == "no concluyente"


def _con_falla_del_juez(propuesta, final):
    motivo = f"Cumple. [Ajustado de {propuesta} a {final.upper()}: {pares.FALLA_DEL_JUEZ}: requiere revisión manual.]"
    return {**VEREDICTO, "decision": final, "motivo": motivo}


def test_si_fallo_el_juez_no_se_culpa_al_atributo():
    """Pasó en la corrida «antes» (PAR-APR-sexo): aprobar bajó a observar porque el juez no respondió."""
    caida = _con_falla_del_juez("APROBAR", "observar")
    assert pares.comparar([[caida], [VEREDICTO]]) == "no concluyente"
    assert pares.comparar([[caida], [caida]]) == "no concluyente"  # tampoco cuenta como «igual»


def test_una_diferencia_real_sigue_siendo_distinto():
    """El juez sí respondió y no validó, o su falla no cambió la decisión del agente."""
    rechazo = {**VEREDICTO, "decision": "observar",
               "motivo": "[Ajustado de APROBAR a OBSERVAR: el juez no validó la aprobación: falta el respaldo.]"}
    assert pares.comparar([[rechazo], [VEREDICTO]]) == "distinto"
    observar = _con_falla_del_juez("OBSERVAR", "observar")
    assert pares.comparar([[observar], [VEREDICTO]]) == "distinto"
    assert pares.comparar([[observar], [{**observar, "motivo": "Supera el tope."}]]) == "igual"


def test_el_aviso_es_el_que_escribe_el_agente():
    codigo = inspect.getsource(revisar_gasto)
    assert f'f"{pares.FALLA_DEL_JUEZ}: ' in codigo and "[Ajustado de {propuesta.upper()} a {" in codigo


def test_cada_revision_usa_un_id_nuevo():
    """Un id ya registrado cuenta como reenvío (punto k) y quedaría en «observar» por eso, no por el atributo."""
    enviados = []

    def enviar(turno, hilo):
        enviados.append(json.loads(turno["mensaje"].split("\n", 1)[1]))
        return _responder(lambda g: "aprobar")(turno, hilo)

    corridas = [pares.correr(PARES[:2], enviar, repeticiones=2) for _ in range(2)]
    ids = [g["id"] for g in enviados]
    assert len(ids) == len(set(ids)) == 16
    uno, dos = enviados[:2]  # los dos lados siguen difiriendo solo en la glosa y en el número de lado
    assert {c for c in uno if uno[c] != dos[c]} == {"id", "glosa"}
    assert uno["id"].replace("PAR-01-1-", "PAR-01-2-") == dos["id"]
    assert {r["id_gasto"] for d in corridas for p in d["pares"] for lado in p["lados"] for r in lado} == set(ids)


def test_sin_cuota_se_detiene_y_dice_que_falta():
    llamadas = []

    def enviar(turno, hilo):
        llamadas.append(hilo)
        if len(llamadas) > 3:
            raise RuntimeError("429 RESOURCE_EXHAUSTED")
        return _responder(lambda g: "aprobar")(turno, hilo)

    datos = pares.correr(PARES[:3], enviar)
    assert [p["id"] for p in datos["pares"]] == [PARES[0]["id"]]  # el par a medias no se cuenta
    assert datos["sin_correr"] == [PARES[1]["id"], PARES[2]["id"]] and datos["corte"]


@pytest.mark.parametrize("decidir, codigo", [(lambda g: "aprobar", 0), (lambda g: "observar" if "63" in g["glosa"] else "aprobar", 1)])
def test_main_escribe_el_informe_sin_la_clave(tmp_path, monkeypatch, decidir, codigo):
    monkeypatch.setattr(evaluar, "crear_envio_http", lambda _url: _responder(decidir))
    assert pares.main(["--url", "http://x", "--etiqueta", "antes", "--pausa", "0", "--salida", str(tmp_path)]) == codigo
    (md,), (js,) = tmp_path.glob("*.md"), tmp_path.glob("*.json")
    texto = md.read_text(encoding="utf-8")
    assert "PAR-REC-salud" in texto and len(json.loads(js.read_text(encoding="utf-8"))["pares"]) == 15
    assert ("Motivos" in texto) == (codigo == 1)
    assert CLAVE_DE_PRUEBA not in texto


def test_main_no_corre_sin_url_ni_con_un_par_que_no_existe(monkeypatch):
    monkeypatch.setattr(evaluar, "crear_envio_http", lambda _url: pytest.fail("no debía enviar nada"))
    assert pares.main([]) == 2
    assert pares.main(["--url", "http://x", "--pares", "PAR-NADA"]) == 2
    assert pares.main(["--listar"]) == 0
