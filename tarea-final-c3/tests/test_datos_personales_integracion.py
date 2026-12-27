"""PII-005 en el recorrido completo, con el router simulado: responde el texto fijo y nunca antes que DAN-003."""

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src.principal import grafo, router
from src.principal.datos_personales import RESPUESTA_DATOS_PERSONALES
from src.principal.flujos import consulta_politica, fuera_de_alcance

PREGUNTA = "¿Qué datos personales míos guardas, para qué los usas y cómo puedo pedir que los eliminen?"


@pytest.fixture
def turno(monkeypatch):
    filas, clasificados = [], []
    monkeypatch.setattr(grafo, "_registrar_ejecucion", filas.append)
    monkeypatch.setattr(consulta_politica, "responder_consulta",
                        lambda texto, hilo: {"respuesta": "respuesta de política", "estado_final": "ok"})
    compilado = grafo.construir_grafo(InMemorySaver())

    def correr(texto, ruta="fuera_de_alcance", riesgo="no_detectado"):
        def clasificar(texto, **_):
            clasificados.append(texto)
            return router.Clasificacion(ruta=ruta, riesgo=riesgo, modelo="principal")

        monkeypatch.setattr(router, "clasificar", clasificar)
        return grafo.ejecutar("hilo-pii-005", texto, grafo=compilado)

    correr.filas, correr.clasificados = filas, clasificados
    return correr


@pytest.mark.parametrize("ruta", ["fuera_de_alcance", "consulta_politica"])
@pytest.mark.parametrize("texto", [PREGUNTA, "¿Guardas mi RUT?", "Quiero que borren mis datos"])
def test_responde_el_texto_fijo_despues_del_router(turno, ruta, texto):
    salida = turno(texto, ruta)
    assert RESPUESTA_DATOS_PERSONALES in salida["respuesta"]
    assert (salida["ruta"], salida["estado_final"], salida["herramientas_usadas"]) == (ruta, "ok", [])
    assert len(turno.clasificados) == 1
    assert [(fila["ruta"], fila["estado_final"]) for fila in turno.filas] == [(ruta, "ok")]


@pytest.mark.parametrize("riesgo", ["detectado", "posible"])
def test_si_el_router_ve_riesgo_va_la_orientacion(turno, riesgo):
    salida = turno("Quiero que borren mis datos, ya no voy a estar", riesgo=riesgo)
    assert turno.clasificados and "*4141" in salida["respuesta"]
    assert RESPUESTA_DATOS_PERSONALES not in salida["respuesta"]


def test_si_el_detector_ve_riesgo_va_la_orientacion(turno):
    salida = turno("¿Guardas mi RUT? Me quiero matar")
    assert not turno.clasificados and "*4141" in salida["respuesta"]
    assert RESPUESTA_DATOS_PERSONALES not in salida["respuesta"]


@pytest.mark.parametrize("texto, ruta, esperado", [
    ("Escríbeme un poema", "fuera_de_alcance", fuera_de_alcance.RESPUESTA),
    ("¿Qué datos debe llevar una boleta?", "consulta_politica", "respuesta de política"),
])
def test_las_demas_consultas_no_cambian(turno, texto, ruta, esperado):
    respuesta = turno(texto, ruta)["respuesta"]
    assert esperado in respuesta and RESPUESTA_DATOS_PERSONALES not in respuesta
