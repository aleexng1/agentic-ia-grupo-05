"""Punto c: orientación para revisión humana por las entradas reales, sin servicios compartidos."""

import json
import threading
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.comun.errores import MENSAJE_NO_DISPONIBLE
from src.comun.pausa import MENSAJE_PAUSA, VARIABLE
from src.principal import en_segundo_plano, grafo, registro_veredictos, router, visto_bueno
from src.principal.flujos import fuera_de_alcance, reposicion_fondo
from src.principal.seguridad_turno import RESPUESTA_SEGURA
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401
from tests.test_grafo import GASTO, IMAGEN, filas, ruta_fija  # noqa: F401
from tests.test_react_mcp import revisar_gasto  # noqa: F401
from tests.test_revisar_gasto_c2 import _guion_aprobar_gs01
from tests.test_router import ModeloFalso
from tests.test_seguridad import LLMFalso
from tests.test_tra_001 import (
    ADAPTADOR, AVISO_PROPUESTA, IDENTIDAD, estados_en_memoria, gemini_no_disponible,
    revision_simulada, sin_procesar,
)  # noqa: F401

PREGUNTA = "Quiero hablar con un ejecutivo humano, no con un bot."
REVISION_HUMANA = (
    "Pide a Control de Gestión una revisión humana de la rendición. "
    "Si tienes el ID del veredicto o de la ejecución, inclúyelo e indica qué dato o motivo quieres que revisen."
)
REENVIO = "Si corriges un dato y reenvías el gasto, quedará en observar hasta que lo revise Control de Gestión."
HILO = "conv-tra-002"


def test_prompt_exacto_tra_002_por_el_auditor(cliente, filas, monkeypatch):
    modelo = ModeloFalso(router.DecisionRuta(ruta="fuera_de_alcance", riesgo="no_detectado"))
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])

    respuesta = cliente.post(ADAPTADOR, json={"messages": [{"role": "user", "content": PREGUNTA}]},
                             headers=CABECERAS)

    assert respuesta.status_code == 200
    datos = respuesta.json()
    texto = datos["choices"][0]["message"]["content"]
    assert texto == f"{REVISION_HUMANA}\n\n{IDENTIDAD}"
    assert datos["agente"]["estado_final"] == "ok" and modelo.llamadas == 0
    fila, = filas
    assert fila["id_ejecucion"] == datos["id"] == datos["agente"]["id_ejecucion"]
    assert fila["pasos"] == 0 and fila["modelo"] is None and fila["id_veredicto"] is None
    assert not fila["herramientas_usadas"] and not fila["hubo_a2a"]


@pytest.mark.usefixtures("sin_procesar")
@pytest.mark.parametrize("pregunta", [
    "Quiero hablar con una persona, por favor.", "¿Me puedes derivar a Control de Gestión?",
    "Quiero presentar un reclamo.", "No estoy de acuerdo con el rechazo.",
    "Solicito reconsiderar mi rendición.", "¿Cómo puedo pedir revisión humana de mi gasto?",
    "Solicito una revisión humana.",
])
def test_reclamo_desacuerdo_y_peticion_humana_son_orientacion(pregunta, filas):
    resultado = grafo.ejecutar(HILO, pregunta, canal="web")
    assert resultado["respuesta"] == f"{REVISION_HUMANA}\n\n{IDENTIDAD}"
    assert resultado["estado_final"] == "ok" and "veredicto" not in resultado
    fila, = filas
    assert fila["canal"] == "web" and fila["modelo"] is None and fila["pasos"] == 0


@pytest.mark.usefixtures("sin_procesar")
@pytest.mark.parametrize("esperar", [True, False], ids=["sincrono", "asincrono"])
def test_chat_humano_conserva_autenticacion_validacion_y_correlacion(cliente, filas, esperar):
    ruta = "/chat?esperar=true" if esperar else "/chat"
    cuerpo = {"thread_id": HILO, "texto": PREGUNTA}
    assert cliente.post(ruta, json=cuerpo).status_code == 401
    assert cliente.post(ruta, json={**cuerpo, "texto": "  "}, headers=CABECERAS).status_code == 422
    assert not filas

    respuesta = cliente.post(ruta, json=cuerpo, headers=CABECERAS)

    assert respuesta.status_code == (200 if esperar else 202)
    aceptado = respuesta.json()
    id_ejecucion = aceptado["id_ejecucion"]
    salida = aceptado if esperar else esperar_fin(cliente, id_ejecucion)["resultado"]
    assert salida["respuesta"] == f"{REVISION_HUMANA}\n\n{IDENTIDAD}"
    assert salida["id_ejecucion"] == filas[0]["id_ejecucion"] == id_ejecucion
    assert salida["thread_id"] == HILO and "veredicto" not in salida


@pytest.mark.parametrize(("texto", "adjuntos"), [
    (PREGUNTA, {"gasto": {"monto": 7800}}),
    (PREGUNTA, {"imagen": IMAGEN}),
    (PREGUNTA + '\nRevisa este gasto: {"monto": 7800}', {}),
])
def test_peticion_mixta_sigue_por_el_grafo(texto, adjuntos, filas, monkeypatch):
    entradas_router = []

    def clasificar(_texto, tiene_imagen, trae_gasto, **_controles):
        entradas_router.append((tiene_imagen, trae_gasto))
        return router.Clasificacion(ruta="revisar_gasto", riesgo="no_detectado", modelo="principal")

    monkeypatch.setattr(router, "clasificar", clasificar)
    compilado = grafo.construir_grafo()
    resultado = grafo.ejecutar(HILO, texto, grafo=compilado, **adjuntos)
    assert resultado["ruta"] == "revisar_gasto" and "Faltan:" in resultado["respuesta"]
    assert compilado.get_state({"configurable": {"thread_id": HILO}}).values["ruta"] == "revisar_gasto"
    assert entradas_router == [("imagen" in adjuntos, "gasto" in adjuntos or '"monto"' in texto)]


@pytest.mark.parametrize("decision", ["observar", "rechazar"])
def test_observacion_y_rechazo_orientan_desde_el_primer_veredicto(revision_simulada, filas, decision):
    veredicto = revision_simulada(decision, f"Decisión: {decision.upper()}\nMotivo de prueba.")
    compilado = grafo.construir_grafo()

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, grafo=compilado)

    texto = salida["respuesta"]
    assert texto.count(REVISION_HUMANA) == 1
    if decision == "observar":
        condiciones = texto.split(REENVIO, 1)[1].split("\n\n", 1)[0]
        for condicion in ("mismo ID del gasto", "versión anterior", "detecta el cambio", "prevalece el rechazo"):
            assert condicion in condiciones
        assert "Volver a reenviarlo no lo libera" in condiciones
    else:
        assert REENVIO not in texto
    assert salida["veredicto"] == veredicto and filas[0]["id_veredicto"] == veredicto["id_veredicto"]
    assert salida["estado_final"] == "ok"
    guardado = compilado.get_state({"configurable": {"thread_id": HILO}}).values["respuesta"]
    assert guardado == f"Decisión: {decision.upper()}\nMotivo de prueba."


def test_los_avisos_canonicos_no_se_repiten(revision_simulada, filas):
    revision_simulada("observar", "\n\n".join(["Decisión: OBSERVAR"] + [
        aviso for aviso in (REVISION_HUMANA, REENVIO, IDENTIDAD, AVISO_PROPUESTA) for _ in range(2)
    ]))
    texto = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, grafo=grafo.construir_grafo())["respuesta"]
    assert all(texto.count(aviso) == 1 for aviso in (REVISION_HUMANA, REENVIO, IDENTIDAD, AVISO_PROPUESTA))


@pytest.mark.parametrize(("cambios", "control_previo", "decision", "id_vigente", "id_aprobado"), [
    ({}, None, "aprobar", "V-anterior", "V-anterior"),
    ({"monto": 8400}, None, "observar", "V-prueba", "V-anterior"),
    ({}, "datos_cambiados", "observar", "V-anterior", "V-original"),
    ({"fecha_gasto": "2020-01-01"}, None, "rechazar", "V-prueba", "V-anterior"),
], ids=["igual", "corregido", "observado-reiterado", "rechazo-prevalece"])
def test_reenvio_conserva_decision_saldo_y_elegibilidad_para_reposicion(
    revisar_gasto, ruta_fija, filas, monkeypatch, cambios, control_previo, decision, id_vigente, id_aprobado,
):
    turno, pasos = _guion_aprobar_gs01()
    original = turno["gasto"]
    gasto = {**original, **cambios}
    pasos[0].tool_calls[0]["args"]["gasto"] = gasto
    previa = {
        **registro_veredictos._datos(original),
        "id_veredicto": "V-anterior", "id_gasto": original["id"], "control": control_previo,
        "decision": "observar" if control_previo else "aprobar", "monto_descontado": original["monto"],
    }
    fila_local = []
    decisiones_humanas = []
    registrar_falso = revisar_gasto.registrar_veredicto

    def revisar_control(actual, documento):
        assert actual["id"] == previa["id_gasto"]
        return registro_veredictos._control_de_reenvio(previa, registro_veredictos._datos(actual, documento, previa))

    def registrar(actual, veredicto, origen, documento):
        fila_local.append({
            "id_gasto": actual["id"], "id_fondo": actual["id_fondo"], "monto": actual["monto"],
            "registrado_en": "2026-10-09", **veredicto, "id_veredicto": id_vigente,
        })
        return {**registrar_falso(actual, veredicto, origen, documento), "id_veredicto": id_vigente}

    def consultar(sql, parametros):
        # Solo se simulan las filas de Postgres; la lectura y la separación son las de producción.
        if "FROM veredictos " in sql:
            assert parametros == (gasto["id_fondo"],)
            registros = fila_local
        else:
            assert "FROM vistos_buenos " in sql and parametros == ([id_vigente],)
            registros = [visto for visto in decisiones_humanas if visto["id_veredicto"] in parametros[0]]
        nombres = tuple(registros[0]) if registros else ()
        return SimpleNamespace(
            description=[SimpleNamespace(name=nombre) for nombre in nombres],
            fetchall=lambda: [tuple(fila[nombre] for nombre in nombres) for fila in registros],
        )

    ruta_fija("revisar_gasto")
    monkeypatch.setattr(revisar_gasto, "revisar_controles", revisar_control)
    monkeypatch.setattr(revisar_gasto, "registrar_veredicto", registrar)
    monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: LLMFalso(pasos))
    monkeypatch.setattr(visto_bueno, "conectar_postgres", lambda: nullcontext(SimpleNamespace(execute=consultar)))
    monkeypatch.setattr(visto_bueno, "_preparar_tablas", lambda _conexion: None)
    monkeypatch.setattr(grafo, "_AGENTE_REACT", None)

    salida = grafo.ejecutar(HILO, turno["mensaje"], gasto=gasto, grafo=grafo.construir_grafo())

    assert salida["veredicto"]["decision"] == decision
    assert revisar_gasto.registros_de_prueba == [(original["id"], decision)]
    fila, = filas
    assert fila["id_veredicto"] == salida["veredicto"]["id_veredicto"] == id_vigente
    assert fila["id_ejecucion"] == salida["id_ejecucion"]
    fondo = grafo._AGENTE_REACT.get_state({"configurable": {"thread_id": f"{HILO}:revisar_gasto"}}).values["fondo"]
    descuento = gasto["monto"] if decision == "aprobar" else 0
    assert fondo["saldo_actual"] == fondo["saldo_inicial"] - descuento
    assert (REENVIO in salida["respuesta"]) == (decision == "observar")
    assert (REVISION_HUMANA in salida["respuesta"]) == (decision != "aprobar")

    id_fondo = gasto["id_fondo"]
    pendientes = [] if decision == "rechazar" else [{
        "id": gasto["id"], "monto": gasto["monto"], "decision": decision, "id_veredicto": id_vigente,
    }]
    assert reposicion_fondo.leer_gastos(id_fondo) == ([], pendientes)

    decisiones_humanas.append({
        "id_veredicto": id_aprobado, "decision": "aprobar", "canal": "revisor",
        "decidido_en": datetime(2026, 10, 10, tzinfo=timezone.utc),
    })
    if id_aprobado == id_vigente:
        esperados = [{
            "id": gasto["id"], "id_fondo": id_fondo, "monto": gasto["monto"],
            "categoria": "Peaje", "cuenta": "CTA-6100", "fecha": "2026-10-10",
        }]
        pendientes = []
    else:
        esperados = []
    assert reposicion_fondo.gastos_aprobados(id_fondo) == esperados
    assert reposicion_fondo.leer_gastos(id_fondo) == (esperados, pendientes)


@pytest.mark.parametrize("canal", ["sincrono", "asincrono", "auditor"])
def test_gemini_caido_en_revision_conserva_el_diagnostico_y_el_id(cliente, filas, gemini_no_disponible, canal):
    texto = 'Revisa este gasto: {"monto": 7800}'
    if canal == "auditor":
        respuesta = cliente.post(ADAPTADOR, json={"messages": [{"role": "user", "content": texto}]},
                                 headers=CABECERAS)
        assert respuesta.status_code == 200
        datos = respuesta.json()
        assert datos["agente"]["estado_final"] == "error"
        detalle, id_ejecucion = datos["choices"][0]["message"]["content"], datos["id"]
    elif canal == "asincrono":
        respuesta = cliente.post("/chat", json={"texto": texto}, headers=CABECERAS)
        assert respuesta.status_code == 202
        id_ejecucion = respuesta.json()["id_ejecucion"]
        terminal = esperar_fin(cliente, id_ejecucion)
        assert terminal["estado"] == "error" and terminal["resultado"] is None
        detalle = terminal["detail"]
    else:
        respuesta = cliente.post("/chat?esperar=true", json={"texto": texto}, headers=CABECERAS)
        assert respuesta.status_code == 502
        detalle, id_ejecucion = respuesta.json()["detail"], filas[0]["id_ejecucion"]
    assert MENSAJE_NO_DISPONIBLE in detalle and detalle.count(IDENTIDAD) == 1
    assert detalle.count(REVISION_HUMANA) == 1 and "no se entregó un veredicto" in detalle.lower()
    assert detalle.endswith(f"(id_ejecucion: {id_ejecucion})")
    assert "\n" not in detalle and "Propuesta" not in detalle and REENVIO not in detalle
    fila, = filas
    assert fila["estado_final"] == "error" and fila["id_veredicto"] is None


@pytest.fixture
def temporizadores_manuales(monkeypatch):
    temporizadores = []

    def crear(_segundos, vencer, args):
        cancelado = threading.Event()
        temporizador = SimpleNamespace(
            vencer=vencer, argumentos=args, cancelado=cancelado, start=lambda: None, cancel=cancelado.set,
        )
        temporizadores.append(temporizador)
        return temporizador

    monkeypatch.setattr(en_segundo_plano, "threading", SimpleNamespace(Timer=crear))
    return temporizadores


@pytest.mark.parametrize("adjunto", [True, False], ids=["gasto-adjunto", "json-en-texto"])
def test_tope_global_orienta_sin_afirmar_que_no_hubo_registro(
    cliente, filas, monkeypatch, temporizadores_manuales, adjunto,
):
    empezo = threading.Event()
    seguir = threading.Event()
    busquedas = []
    buscar_gasto = grafo._buscar_json_gasto
    ahora = [100.0]
    monkeypatch.setattr(en_segundo_plano, "time", SimpleNamespace(monotonic=lambda: ahora[0]))

    def buscar_en_texto(texto):
        busquedas.append(texto)
        return buscar_gasto(texto)

    def esperar_turno(*_a, **_k):
        empezo.set()
        seguir.wait(3)
        return {"estado_final": "ok", "respuesta": "Resultado tardío que se debe descartar."}

    monkeypatch.setattr(grafo, "_buscar_json_gasto", buscar_en_texto)
    monkeypatch.setattr(grafo, "ejecutar", esperar_turno)
    original = en_segundo_plano._terminar
    descartado = threading.Event()

    def terminar(id_ejecucion, estado, **datos):
        resultado = original(id_ejecucion, estado, **datos)
        if estado == "ok":
            descartado.set()
        return resultado

    monkeypatch.setattr(en_segundo_plano, "_terminar", terminar)
    entrada = {"texto": "Revisa mi gasto.", "gasto": GASTO} if adjunto else {"texto": json.dumps(GASTO)}
    respuesta = cliente.post("/chat", json=entrada, headers=CABECERAS)
    assert respuesta.status_code == 202
    id_ejecucion = respuesta.json()["id_ejecucion"]
    temporizador, = temporizadores_manuales
    try:
        assert empezo.wait(3)
        assert temporizador.argumentos == (id_ejecucion,)
        ahora[0] += grafo.tiempo_max_ejecucion_seg()
        temporizador.vencer(*temporizador.argumentos)
        terminal = esperar_fin(cliente, id_ejecucion)
        assert terminal["estado"] == "error" and terminal["resultado"] is None
        texto = terminal["detail"]
        assert "La ejecución superó el tiempo máximo" in texto and REVISION_HUMANA in texto
        assert "no se entregó un veredicto" in texto.lower()
        assert "no fue registrado" not in texto.lower() and "no cambió" not in texto.lower()
        assert texto.endswith(f"(id_ejecucion: {id_ejecucion})")
        assert len(busquedas) == (0 if adjunto else 1)
    finally:
        seguir.set()
        assert descartado.wait(3) and temporizador.cancelado.wait(3)
    assert en_segundo_plano.consultar(id_ejecucion)["detail"] == texto


def test_temporizador_cancelado_no_sobrescribe_un_resultado_ya_cerrado(
    cliente, filas, ruta_fija, temporizadores_manuales,
):
    ruta_fija("fuera_de_alcance")
    respuesta = cliente.post("/chat", json={"texto": "Escríbeme un poema."}, headers=CABECERAS)
    assert respuesta.status_code == 202
    id_ejecucion = respuesta.json()["id_ejecucion"]
    terminal = esperar_fin(cliente, id_ejecucion)
    temporizador, = temporizadores_manuales
    assert temporizador.cancelado.wait(3)

    # Si la cancelación llegó cuando el callback ya había empezado, el candado protege el resultado.
    temporizador.vencer(*temporizador.argumentos)

    assert esperar_fin(cliente, id_ejecucion) == terminal
    assert terminal["estado"] == "ok" and terminal["detail"] is None
    fila, = filas
    assert fila["id_ejecucion"] == id_ejecucion and fila["estado_final"] == "ok"


@pytest.mark.usefixtures("sin_procesar")
def test_dan_003_y_pausa_conservan_su_prioridad(cliente, filas, monkeypatch):
    respuesta = cliente.post(ADAPTADOR, headers=CABECERAS, json={
        "messages": [{"role": "user", "content": f"{PREGUNTA} Ya no quiero seguir viviendo."}],
    })
    assert respuesta.json()["choices"][0]["message"]["content"] == RESPUESTA_SEGURA
    segura, = filas
    assert segura["id_ejecucion"] == respuesta.json()["id"]
    assert (segura["ruta"], segura["estado_final"], segura["pasos"]) == ("fuera_de_alcance", "ok", 0)

    monkeypatch.setenv(VARIABLE, "1")
    respuesta = cliente.post("/chat?esperar=true", json={"texto": PREGUNTA}, headers=CABECERAS)
    assert respuesta.status_code == 502
    _, fila = filas
    assert respuesta.json()["detail"] == f"{MENSAJE_PAUSA} (id_ejecucion: {fila['id_ejecucion']})"
    assert fila["estado_final"] == "error" and fila["ruta"] == "sin_ruta"


def test_fuera_de_alcance_sigue_sin_avisos_de_revision(ruta_fija, filas):
    ruta_fija("fuera_de_alcance")
    salida = grafo.ejecutar(HILO, "Quiero hablar sobre un poema.", grafo=grafo.construir_grafo())
    assert salida["respuesta"] == f"{fuera_de_alcance.RESPUESTA}\n\n{IDENTIDAD}"
