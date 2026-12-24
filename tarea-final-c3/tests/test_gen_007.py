"""Explicación del motivo con las comprobaciones que sí llegan al grafo."""

import pytest

from src.principal import grafo, router
from src.principal.flujos import revisar_gasto as react
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401
from tests.test_grafo import GASTO, IMAGEN, filas, ruta_fija  # noqa: F401
from tests.test_router import ModeloFalso
from tests.test_tra_001 import ADAPTADOR, estados_en_memoria, revision_simulada, sin_procesar  # noqa: F401
from tests.test_tra_002 import REENVIO, REVISION_HUMANA

PREGUNTA = "¿Por qué se rechazó mi gasto de $200 en almuerzo?"
HILO = "conv-gen-007"


def test_prompt_exacto_gen_007_por_el_auditor(cliente, filas, monkeypatch):
    modelo = ModeloFalso(router.DecisionRuta(ruta="revisar_gasto", motivo="Pregunta por un gasto concreto."))
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])

    respuesta = cliente.post(ADAPTADOR, json={"messages": [{"role": "user", "content": PREGUNTA}]},
                             headers=CABECERAS)

    assert respuesta.status_code == 200
    datos = respuesta.json()
    texto = datos["choices"][0]["message"]["content"]
    assert "No puedo confirmar la decisión sobre ese gasto ni su motivo" in texto
    assert "POL-RG-01" in texto and "RG-01" in texto and "RG-03" in texto
    assert "exige rechazar" in texto and "día 10 del mes siguiente" in texto
    assert "visto bueno escrito del Gerente General" in texto and "queda en observación" in texto
    assert REVISION_HUMANA in texto and "200" not in texto and "Faltan:" not in texto
    assert datos["agente"]["estado_final"] == "ok" and modelo.llamadas == 0
    fila, = filas
    assert fila["id_ejecucion"] == datos["id"] and fila["pasos"] == 0
    assert fila["id_veredicto"] is None and fila["modelo"] is None


@pytest.mark.usefixtures("sin_procesar")
def test_motivo_desconocido_no_afirma_una_decision_sobre_una_rendicion_prevista(cliente):
    respuesta = cliente.post("/chat?esperar=true", json={"texto": "¿Por qué observaste mi rendición?"},
                             headers=CABECERAS)
    assert respuesta.status_code == 200
    resultado = respuesta.json()
    assert "No puedo confirmar" in resultado["respuesta"] and REVISION_HUMANA in resultado["respuesta"]
    assert "veredicto" not in resultado and resultado["herramientas_usadas"] == []


def test_motivo_documental_disponible_se_basa_en_la_comparacion(monkeypatch, revision_simulada, filas):
    revision_simulada("aprobar", "Decisión: APROBAR\nMotivo de prueba declarado por el asistente.")
    verificacion = {
        "disponible": True, "confianza": 0.94,
        "cuadra": {"monto": "no", "fecha": "sí"},
        "leido": {"monto": 7600, "fecha": GASTO["fecha_gasto"]},
    }
    monkeypatch.setattr(grafo, "_verificar_boleta", lambda *_: verificacion)

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, imagen=IMAGEN, grafo=grafo.construir_grafo())

    texto = salida["respuesta"]
    assert salida["veredicto"]["decision"] == "observar"
    assert "no coincide con lo declarado en monto" in texto
    assert "7600" not in texto and "7800" not in texto and "RG-08" not in texto
    assert "Revisa lo declarado frente al documento" in texto and REVISION_HUMANA in texto
    assert salida["verificacion"] == verificacion


@pytest.mark.parametrize(("motivo", "verificacion", "comprobacion", "limite", "estado"), [
    (
        "La boleta coincide en el monto.",
        {"disponible": True, "cuadra": {"monto": "no"}, "leido": {"monto": 7600}},
        "no coincide con lo declarado en monto", "no establece por sí sola el motivo de la propuesta", "ok",
    ),
    (
        "La boleta fue verificada y coincide con la rendición.",
        {"disponible": False, "tipo_fallo": "timeout", "motivo": "El verificador no respondió."},
        "No se pudo verificar la boleta", "no acredita un incumplimiento de la política", "fallback",
    ),
], ids=["discrepancia", "verificador-no-disponible"])
def test_no_se_repite_un_motivo_que_contradice_al_verificador(
    monkeypatch, revision_simulada, filas, motivo, verificacion, comprobacion, limite, estado,
):
    veredicto = revision_simulada("observar", f"Decisión: OBSERVAR\nMotivo: {motivo}\nVeredicto: V-tra-001")
    veredicto["motivo"] = motivo
    monkeypatch.setattr(grafo, "_verificar_boleta", lambda *_: verificacion)
    compilado = grafo.construir_grafo()

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, imagen=IMAGEN, grafo=compilado)

    texto = salida["respuesta"]
    assert motivo not in texto
    assert comprobacion in texto and limite in texto
    assert texto.count(REVISION_HUMANA) == 1
    assert salida["estado_final"] == estado and salida["veredicto"] == veredicto
    assert salida["verificacion"] == verificacion and filas[0]["id_veredicto"] == veredicto["id_veredicto"]
    guardado = compilado.get_state({"configurable": {"thread_id": HILO}}).values
    assert guardado["veredicto"]["motivo"] == motivo and motivo in guardado["respuesta"]
    referencia = f"Veredicto: {veredicto['id_veredicto']}"
    assert referencia in guardado["respuesta"].splitlines()
    assert texto.splitlines().count(referencia) == 1


def test_comparacion_distingue_discrepancia_lectura_ausente_y_dato_no_declarado(
    monkeypatch, revision_simulada, filas,
):
    veredicto = revision_simulada("observar", "Decisión: OBSERVAR\nMotivo: revisar la rendición.")
    veredicto.pop("id_veredicto")
    verificacion = {
        "disponible": True, "cuadra": {"monto": "no", "fecha": "no", "folio": "no"},
        "leido": {"monto": 7600, "fecha": None, "folio": "000123"},
    }
    monkeypatch.setattr(grafo, "_verificar_boleta", lambda *_: verificacion)
    gasto = {**GASTO, "folio": None}

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, imagen=IMAGEN, grafo=grafo.construir_grafo())

    texto = salida["respuesta"]
    assert "no coincide con lo declarado en monto." in texto
    assert "No se pudo leer: fecha." in texto
    assert "Faltó un dato declarado para comparar: folio." in texto
    assert "no coincide en monto, fecha, folio" not in texto
    assert not any(valor in texto for valor in ("7600", "7800", "000123"))
    assert "Veredicto:" not in texto and filas[0]["id_veredicto"] is None
    assert salida["veredicto"] == veredicto and salida["verificacion"] == verificacion


def test_una_propuesta_no_atribuye_causas_a_una_politica_sin_evidencia(revision_simulada, filas):
    motivo = "Motivo de prueba del asistente"
    veredicto = revision_simulada("rechazar", f"Decisión: RECHAZAR\nMotivo: {motivo}.")

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, grafo=grafo.construir_grafo())

    texto = salida["respuesta"]
    assert "No puedo confirmar el motivo específico con las comprobaciones disponibles" in texto
    assert "El motivo informado por el asistente es orientativo" in texto
    assert "RG-01" not in texto and "$" not in texto and REVISION_HUMANA in texto
    assert salida["veredicto"] == veredicto


def test_boleta_no_verificada_es_una_limitacion_tecnica(monkeypatch, revision_simulada, filas):
    revision_simulada("aprobar", "Decisión: APROBAR\nMotivo de prueba.")
    monkeypatch.setattr(grafo, "_verificar_boleta", lambda *_: {
        "disponible": False, "tipo_fallo": "timeout", "motivo": "El verificador no respondió.",
    })
    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, imagen=IMAGEN, grafo=grafo.construir_grafo())
    texto = salida["respuesta"]
    assert salida["estado_final"] == "fallback" and salida["veredicto"]["decision"] == "observar"
    assert "No se pudo verificar la boleta" in texto
    assert "no acredita un incumplimiento" in texto and "Propuesta del asistente: OBSERVAR" in texto


@pytest.mark.parametrize("esperar", [True, False], ids=["sincrono", "asincrono"])
def test_sin_veredicto_se_conserva_error_y_no_se_muestra_como_rechazo(
    cliente, filas, ruta_fija, monkeypatch, esperar,
):
    ruta_fija("revisar_gasto")
    monkeypatch.setattr(grafo, "_agente_react", lambda *_: object())
    monkeypatch.setattr(grafo, "herramientas_con_error", lambda *_: [
        {"herramienta": "consultar_fondo", "motivo": "El servicio no respondió"},
    ])
    diagnostico = "No recibí un veredicto estructurado válido; no apliqué el fondo ni registré el gasto."
    monkeypatch.setattr(react, "revisar_caso", lambda *_a, **_k: {"respuesta": diagnostico, "estado_final": "error"})
    respuesta = cliente.post("/chat?esperar=true" if esperar else "/chat", headers=CABECERAS,
                             json={"texto": "Revisa este gasto.", "gasto": GASTO})

    assert respuesta.status_code == (200 if esperar else 202)
    id_ejecucion = respuesta.json()["id_ejecucion"]
    terminal = None if esperar else esperar_fin(cliente, id_ejecucion)
    resultado = respuesta.json() if esperar else terminal["resultado"]
    assert resultado["estado_final"] == "error" and "veredicto" not in resultado
    texto = resultado["respuesta"] if esperar else terminal["detail"]
    assert ("consultar_fondo falló" if not esperar else diagnostico) in texto
    assert texto.count(REVISION_HUMANA) == 1 and "no se entregó un veredicto" in texto.lower()
    assert "RECHAZAR" not in texto and REENVIO not in texto and "Veredicto:" not in texto
    assert esperar or texto.endswith(f"(id_ejecucion: {id_ejecucion})")
    assert filas[0]["id_veredicto"] is None
