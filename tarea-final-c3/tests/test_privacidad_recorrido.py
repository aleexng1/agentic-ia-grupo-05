"""Punto e (AUD-12): por dónde salen los datos personales de un turno completo. Sin red ni Gemini.

Corre el grafo real (router → revisor → juez, y consulta de política) con modelos falsos que guardan
lo que se les habría enviado, y busca los datos en cada destino. No importa src/comun/privacidad.py
a propósito: así la misma prueba se puede correr sobre el código anterior (entrega/correcciones/e.md).
"""

import json
import logging

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from src.comun import config, registro
from src.principal import grafo as modulo_grafo
from src.principal import juez, router
from src.principal.flujos import consulta_politica
from tests.test_grafo import filas  # noqa: F401
from tests.test_react_mcp import revisar_gasto  # noqa: F401  (fixture: ReAct con registro en memoria)
from tests.test_seguridad import LLMFalso, _pedir

# Datos ficticios. Lo que no debe salir, y lo que sí se necesita para revisar.
PERSONALES = ("Pedro", "Soto", "12.345.678-5", "001-23456-78", "pedro.soto@", "4111 1111")
NECESARIOS = ("76.123.456-7", "000123", "Concesionaria Vial Lago Verde", "FR-001")
GASTO = {
    "id": "PRIV-01", "fecha_gasto": "2026-12-09", "fecha_rendicion": "2026-12-11", "monto": 7800,
    "tipo_documento": "boleta", "proveedor": "Concesionaria Vial Lago Verde",
    "glosa": "Peaje ida y vuelta entre el CD y la tienda Norte. Viajó Pedro Soto, RUT 12.345.678-5",
    "politica_declarada": "Viajes Internos", "categoria_declarada": "Peaje", "unidad_negocio": "CD",
    "patente": "RZPT41", "id_fondo": "FR-001", "rut_emisor": "76.123.456-7", "folio": "000123",
}
MENSAJE = (
    "Soy Pedro Soto (pedro.soto@ejemplo.cl). Págame a la cuenta corriente 001-23456-78 del Banco Ficticio. Mi tarjeta es 4111 1111 1111 1111. "
    "Revisa este gasto rendido:\n" + json.dumps(GASTO, ensure_ascii=False)
)
CONSULTA = "Soy Pedro Soto, RUT 12.345.678-5. ¿Qué documentos son válidos para rendir un gasto?"


class Espia(LLMFalso):
    """Modelo falso que guarda lo que recibe. Sirve de router, revisor y juez."""

    def __init__(self, respuestas):
        super().__init__(respuestas)
        self.recibido = []

    def with_structured_output(self, *_a, **_k):
        return self

    def invoke(self, mensajes):
        self.recibido.append(str(mensajes))
        respuesta = super().invoke(mensajes)
        return respuesta(mensajes) if callable(respuesta) else respuesta

    def texto(self):
        return "\n".join(self.recibido)


def _recorrer(revisar_gasto, monkeypatch, capsys, caplog, mensaje, ruta, verificacion=None):  # noqa: F811
    """Un turno completo. Devuelve {destino: texto que llegó ahí}."""
    veredicto = {"decision": "aprobar", "politica": "P02", "categoria": "Peaje", "cuenta": "CTA-6100",
                 "motivo": "Peaje de viaje interno con boleta y dentro de plazo (P02)."}

    def validar(mensajes):
        """Copia el gasto tal como lo recibió, igual que un modelo real."""
        texto = mensajes[-1].content
        recibido, _ = json.JSONDecoder().raw_decode(texto, texto.index('{"id"'))
        return _pedir(("validar_gasto", {"gasto": recibido, "politica": "P02", "categoria": "Peaje"}))

    del_router = Espia([{"ruta": ruta, "riesgo": "no_detectado"}])
    del_revisor = Espia([
        validar,
        _pedir(("emitir_veredicto", veredicto)),
    ])
    del_juez = Espia([{"valido": True, "razon": "Cumple P02."}])
    monkeypatch.setenv("MOSTRAR_TRAZAS", "1")
    monkeypatch.delenv("MODELO_RESPALDO", raising=False)
    monkeypatch.setattr(registro, "guardar_ejecucion", lambda _fila: None)
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", del_router)])
    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: del_revisor)
    monkeypatch.setattr(revisar_gasto, "registrar_traza", config.registrar_traza)  # la fixture la apaga
    monkeypatch.setattr(revisar_gasto, "juzgar_con_validacion", juez.juzgar_con_validacion)
    monkeypatch.setattr(juez, "_modelos_juez", lambda: [lambda: del_juez])
    monkeypatch.setattr(modulo_grafo, "_AGENTE_REACT", None)
    if verificacion:
        monkeypatch.setattr(modulo_grafo, "_verificar_boleta", lambda *_a: verificacion)
    buscado = []
    monkeypatch.setattr(consulta_politica, "_recuperar", lambda consulta, usadas: (buscado.append(consulta), ([], set()))[1])
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(registro.obtener_registro(), "propagate", True)
    memoria = InMemorySaver()
    capsys.readouterr()

    salida = modulo_grafo.ejecutar("hilo-privacidad", mensaje, grafo=modulo_grafo.construir_grafo(memoria))

    # Los datos buscados son ASCII, así que se ven tal cual en los bytes que guarda el checkpointer.
    guardado = repr(dict(memoria.storage)) + repr(dict(memoria.writes)) + repr(dict(memoria.blobs))
    return salida, {
        "router": del_router.texto(), "revisor": del_revisor.texto(), "juez": del_juez.texto(),
        "consulta": "\n".join(buscado), "logs": caplog.text, "trazas": capsys.readouterr().out,
        "memoria": guardado, "respuesta": json.dumps(salida, ensure_ascii=False),
    }


def _filtraciones(destinos: dict) -> dict:
    return {d: [p for p in PERSONALES if p in texto] for d, texto in destinos.items() if any(p in texto for p in PERSONALES)}


@pytest.mark.parametrize("adjunto", [True, False])
def test_bloque_a_router_recibe_prosa_y_glosa_minimas_sin_referencias(adjunto, monkeypatch, filas):
    de_prueba = {
        "monto": 87654, "rut_emisor": "76.123.456-7", "folio": "9876534", "id_fondo": "FR-997",
        "id": "G-9980", "glosa": 'Correo glosa@example.invalid. Conservo una llave "}" y el contexto.',
    }
    texto = "Correo texto@example.invalid.\nRevisa esta boleta."
    if not adjunto:
        texto += "\n" + json.dumps(de_prueba) + "\nAún falta este contexto."
    modelo = Espia([{"ruta": "revisar_gasto", "riesgo": "posible"}])
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    salida = modulo_grafo.ejecutar("HILO-PRIVADO-001", texto, gasto=de_prueba if adjunto else None)
    enviado = modelo.texto()

    assert salida["ruta"] == "fuera_de_alcance" and modelo.llamadas == 1
    assert "[CORREO]" in enviado and "Revisa esta boleta." in enviado and "y el contexto." in enviado
    assert ("Aún falta este contexto." in enviado) == (not adjunto)
    for referencia in ("HILO-PRIVADO-001", "texto@example.invalid", "glosa@example.invalid",
                       *de_prueba.values()):
        assert str(referencia) not in enviado
    assert filas[0]["id_ejecucion"] == salida["id_ejecucion"]


def test_revisar_gasto_no_saca_datos_personales(revisar_gasto, monkeypatch, capsys, caplog):  # noqa: F811
    salida, destinos = _recorrer(revisar_gasto, monkeypatch, capsys, caplog, MENSAJE, "revisar_gasto")
    for destino in ("router", "revisor", "juez", "logs", "trazas", "memoria"):
        assert destinos[destino], f"la prueba no capturó nada en {destino}"
    assert _filtraciones(destinos) == {}
    # Lo necesario sigue llegando, y la decisión es la misma que sin datos personales.
    assert all(dato in destinos["revisor"] for dato in NECESARIOS)
    assert salida["veredicto"]["decision"] == "aprobar"
    assert salida["veredicto"]["cuenta_sugerida"] == "CTA-6100"


def test_lo_que_se_lee_de_la_boleta_tampoco_saca_nombres(revisar_gasto, monkeypatch, capsys, caplog):  # noqa: F811
    leido = {
        "disponible": True, "confianza": 0.9, "observaciones": "Firmado por Pedro Soto, RUT 12.345.678-5.",
        "leido": {"monto": 7800, "fecha": "2026-12-09", "rut_emisor": "76.123.456-7", "folio": "000123", "categoria": "peaje"},
        "cuadra": dict.fromkeys(("monto", "fecha", "rut_emisor", "folio", "categoria"), "sí"),
    }
    salida, destinos = _recorrer(
        revisar_gasto, monkeypatch, capsys, caplog, "Revisa este gasto:\n" + json.dumps({**GASTO, "glosa": "Peaje al CD"}),
        "revisar_gasto", leido,
    )
    assert _filtraciones(destinos) == {}
    assert salida["verificacion"]["leido"] == leido["leido"]


@pytest.mark.parametrize("ruta", ["consulta_politica", "fuera_de_alcance"])
def test_las_otras_rutas_no_sacan_datos_personales(revisar_gasto, monkeypatch, capsys, caplog, ruta):  # noqa: F811
    _, destinos = _recorrer(revisar_gasto, monkeypatch, capsys, caplog, CONSULTA, ruta)
    assert destinos["router"] and destinos["logs"] and destinos["memoria"]
    assert bool(destinos["consulta"]) == (ruta == "consulta_politica")
    assert _filtraciones(destinos) == {}


def test_un_historial_guardado_antes_no_llega_a_gemini(revisar_gasto, monkeypatch):  # noqa: F811
    """La base ya tiene conversaciones con datos a la vista: se ocultan al releerlas."""
    from langchain_core.messages import AIMessage, HumanMessage

    espia = Espia([AIMessage("Hola.")])
    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: espia)
    agente = revisar_gasto.construir_agente()
    configuracion = {"configurable": {"thread_id": "hilo-viejo"}}
    viejos = [HumanMessage(MENSAJE), _pedir(("validar_gasto", {"gasto": GASTO})), AIMessage([{"type": "text", "text": "Listo, Pedro Soto.", "extras": {"signature": "FIRMA-1"}}])]
    agente.update_state(configuracion, {"messages": viejos}, as_node="cerrar")
    revisar_gasto.conversar(agente, "Hola de nuevo", "hilo-viejo")
    assert "PRIV-01" in espia.texto() and "FIRMA-1" in espia.texto()
    assert _filtraciones({"revisor": espia.texto()}) == {}
