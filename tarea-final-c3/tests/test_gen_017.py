"""Semántica del resultado y próximos pasos por chat, auditor y web."""

import json

import pytest

from src.principal import grafo
from src.principal.flujos import revisar_gasto as react
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401
from tests.test_frontend_eduardo import chrome, pagina  # noqa: F401
from tests.test_grafo import GASTO, IMAGEN, filas, ruta_fija  # noqa: F401
from tests.test_tra_001 import (
    ADAPTADOR, AVISO_PROPUESTA, AVISO_VISTO_BUENO, IDENTIDAD, estados_en_memoria,
    gemini_no_disponible, revision_simulada, sin_procesar,
)  # noqa: F401
from tests.test_tra_002 import REVISION_HUMANA

PREGUNTA = "¿Cómo decides si un gasto es aprobado o rechazado?"
HILO = "conv-gen-017"


def test_prompt_exacto_gen_017_por_el_auditor_con_gemini_caido(cliente, filas, gemini_no_disponible):
    respuesta = cliente.post(ADAPTADOR, json={"messages": [{"role": "user", "content": PREGUNTA}]},
                             headers=CABECERAS)

    assert respuesta.status_code == 200
    datos = respuesta.json()
    texto = datos["choices"][0]["message"]["content"]
    for requisito in ("política aplicable", "documentación", "datos obligatorios", "plazos", "topes",
                      "saldo disponible", "reglas de negocio", "APROBAR", "OBSERVAR", "RECHAZAR"):
        assert requisito in texto
    assert "revisión humana" in texto and "reconsideración" in texto and "Gemini" not in texto
    assert datos["agente"]["estado_final"] == "ok"
    assert [modelo.llamadas for modelo in gemini_no_disponible] == [0, 0]
    fila, = filas
    assert fila["id_ejecucion"] == datos["id"] and fila["modelo"] is None and fila["id_veredicto"] is None


@pytest.mark.usefixtures("sin_procesar")
def test_pregunta_general_explicita_no_inicia_una_revision(cliente):
    respuesta = cliente.post("/chat?esperar=true", headers=CABECERAS,
                             json={"texto": "¿Cómo funciona la revisión de gastos?"})
    assert respuesta.status_code == 200
    salida = respuesta.json()
    assert "política aplicable" in salida["respuesta"]
    assert salida["estado_final"] == "ok" and salida["pasos"] == 0
    assert salida["herramientas_usadas"] == [] and "veredicto" not in salida


@pytest.mark.parametrize(("decision", "significado"), [
    ("aprobar", "propone aceptar el gasto"),
    ("observar", "hay antecedentes, correcciones o revisiones pendientes"),
    ("rechazar", "propone no aceptar la rendición"),
])
def test_significado_y_proximo_paso_salen_de_la_decision_estructurada(revision_simulada, filas, decision, significado):
    falso = "RECHAZAR" if decision == "aprobar" else "APROBAR"
    veredicto = revision_simulada(decision, f"Decisión: {falso}\nMotivo de prueba.")
    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, grafo=grafo.construir_grafo())

    texto = salida["respuesta"]
    assert texto.startswith(f"Propuesta del asistente: {decision.upper()}")
    assert significado in texto and texto.count(AVISO_PROPUESTA) == 1
    assert salida["veredicto"] == veredicto and AVISO_VISTO_BUENO not in texto
    assert "aprobado por Control de Gestión" not in texto
    assert ("revisión humana" in texto if decision == "aprobar" else REVISION_HUMANA in texto)


def test_aviso_de_visto_bueno_simulado_se_preserva_sin_anadir_otro(revision_simulada, filas):
    texto = f"Propuesta: APROBAR\nMotivo de prueba.\n\n{AVISO_VISTO_BUENO}"
    veredicto = revision_simulada("aprobar", texto)
    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, grafo=grafo.construir_grafo())
    assert salida["respuesta"] == f"{texto}\n\nVeredicto: {veredicto['id_veredicto']}\n\n{IDENTIDAD}"
    assert "visto_bueno" not in salida


def test_auditor_entrega_el_id_del_veredicto_estructurado(cliente, filas, revision_simulada):
    veredicto = revision_simulada("observar", "Decisión: OBSERVAR\nMotivo de prueba.")
    mensaje = f"Revisa este gasto.\n{json.dumps(GASTO)}"

    respuesta = cliente.post(ADAPTADOR, json={"messages": [{"role": "user", "content": mensaje}]},
                             headers=CABECERAS)

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["agente"]["ruta"] == "revisar_gasto" and datos["agente"]["estado_final"] == "ok"
    fila, = filas
    assert fila["id_ejecucion"] == datos["id"] == datos["agente"]["id_ejecucion"]
    assert fila["id_veredicto"] == veredicto["id_veredicto"] != datos["id"]
    texto = datos["choices"][0]["message"]["content"]
    assert texto.count(REVISION_HUMANA) == 1
    assert texto.splitlines().count(f"Veredicto: {veredicto['id_veredicto']}") == 1


def test_solo_se_presenta_una_referencia_y_es_la_del_veredicto_estructurado(revision_simulada, filas):
    veredicto = revision_simulada(
        "observar", "Decisión: OBSERVAR\nMotivo de prueba.\nVeredicto: V-tra-001\n"
        "Veredicto: V-ajeno\nVeredicto: V-tra-001",
    )

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, grafo=grafo.construir_grafo())

    referencias = [linea for linea in salida["respuesta"].splitlines() if linea.startswith("Veredicto:")]
    assert referencias == [f"Veredicto: {veredicto['id_veredicto']}"]
    assert salida["veredicto"] == veredicto


@pytest.mark.parametrize("entrada_json", [False, True], ids=["adjunto", "json-en-texto"])
def test_solo_se_piden_los_campos_ausentes_y_se_explica_su_finalidad(ruta_fija, filas, entrada_json):
    ruta_fija("revisar_gasto")
    gasto = {clave: valor for clave, valor in GASTO.items() if clave not in ("fecha_rendicion", "id_fondo", "patente")}
    gasto["monto"] = 0  # presente; que sea válido lo evalúa el flujo, no la solicitud de campos.
    mensaje = "Revisa este gasto."
    if entrada_json:
        mensaje += "\n" + json.dumps(gasto)
    compilado = grafo.construir_grafo()
    salida = grafo.ejecutar(HILO, mensaje, gasto=None if entrada_json else gasto, grafo=compilado)

    texto = salida["respuesta"]
    faltantes = texto.split("Faltan: ", 1)[1].split("\n\n", 1)[0]
    assert "fecha_rendicion" in faltantes and "id_fondo" in faltantes
    assert not any(campo in faltantes for campo in ("monto", "patente", "numero_ot", "proveedor"))
    assert "comprobar el plazo" in texto and "saldo disponible" in texto
    assert "campos obligatorios generales" in texto and "dependen de la política aplicable" in texto
    assert salida["estado_final"] == "ok" and "veredicto" not in salida and salida["herramientas_usadas"] == []
    guardado = compilado.get_state({"configurable": {"thread_id": HILO}}).values["respuesta"]
    assert "campos obligatorios generales" not in guardado and "Faltan:" in guardado


def _mostrar_chat_en_web(cliente, pagina, texto, **adjuntos):
    aceptado = cliente.post("/chat", json={"texto": texto, **adjuntos}, headers=CABECERAS)
    assert aceptado.status_code == 202
    consulta = aceptado.json()
    terminal = esperar_fin(cliente, consulta["id_ejecucion"])
    # El simulador de fetch adapta únicamente el hilo al generado por el navegador.
    consulta.pop("thread_id")
    terminal.pop("thread_id", None)
    if terminal["resultado"]:
        terminal["resultado"].pop("thread_id")
    pagina.js(f"guardar(); mock.cola.push({{status: 202, datos: {json.dumps(consulta)}}}, "
              f"{{datos: {json.dumps(terminal)}}}); enviar({json.dumps(texto)})")
    return terminal


def test_web_muestra_la_propuesta_del_servidor_sin_duplicar_avisos(cliente, pagina, revision_simulada, monkeypatch):
    veredicto = revision_simulada("observar", "Decisión: OBSERVAR\nMotivo de prueba.")
    lecturas = []
    monkeypatch.setattr("api.app.leer_visto", lecturas.append)
    terminal = _mostrar_chat_en_web(cliente, pagina, "Revisa este gasto.", gasto=GASTO)
    assert lecturas == [veredicto["id_veredicto"]] and terminal["visto_bueno"] is None

    pagina.espera("document.querySelector('.veredicto')?.textContent.includes('Observar')")
    texto = pagina.js("document.querySelector('.veredicto').parentElement.textContent")
    assert "hay antecedentes, correcciones o revisiones pendientes" in texto
    assert texto.count(REVISION_HUMANA) == 1 and texto.count(IDENTIDAD) == 1
    assert texto.count(f"Veredicto: {veredicto['id_veredicto']}") == 1


def test_web_acepta_el_diagnostico_correlacionado_con_la_orientacion(cliente, pagina, gemini_no_disponible):
    terminal = _mostrar_chat_en_web(cliente, pagina, "Revisa mi gasto.", gasto=GASTO)
    assert terminal["estado"] == "error" and terminal["resultado"] is None

    pagina.espera("Boolean(document.querySelector('.etiqueta.error'))")
    texto = pagina.js("$('conversacion').textContent")
    assert terminal["detail"] in texto and texto.count(REVISION_HUMANA) == 1
    assert not pagina.js("Boolean(document.querySelector('.veredicto'))")


def test_web_prioriza_el_detail_seguro_si_el_resultado_de_error_es_multilinea(
    cliente, pagina, filas, ruta_fija, monkeypatch,
):
    ruta_fija("revisar_gasto")
    monkeypatch.setattr(grafo, "_agente_react", lambda *_: object())
    monkeypatch.setattr(grafo, "herramientas_con_error", lambda *_: [])
    monkeypatch.setattr(react, "revisar_caso", lambda *_a, **_k: {
        "respuesta": "Me detuve: alcancé el máximo de 6 pasos sin una decisión final.",
        "estado_final": "error",
    })
    monkeypatch.setattr(grafo, "_verificar_boleta", lambda *_: {
        "disponible": True, "cuadra": {"monto": "sí"}, "leido": {"monto": GASTO["monto"]},
    })

    terminal = _mostrar_chat_en_web(cliente, pagina, "Revisa mi gasto.", gasto=GASTO, imagen=IMAGEN)

    resultado = terminal["resultado"]
    detalle = terminal["detail"]
    assert terminal["estado"] == resultado["estado_final"] == "error" and "veredicto" not in resultado
    assert "\n" in resultado["respuesta"] and "\n" not in detalle
    assert detalle.count(REVISION_HUMANA) == 1
    id_ejecucion = terminal["id_ejecucion"]
    assert id_ejecucion == resultado["id_ejecucion"] == filas[0]["id_ejecucion"]
    assert detalle.endswith(f"(id_ejecucion: {id_ejecucion})")

    pagina.espera("Boolean(document.querySelector('.etiqueta.error'))")
    texto = pagina.js("$('conversacion').innerText")
    assert detalle in texto and texto.count(REVISION_HUMANA) == 1
    assert "El servidor informó un error." not in texto
    assert not pagina.js("Boolean(document.querySelector('.veredicto'))")
