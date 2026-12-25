"""Explicación del motivo con las comprobaciones que sí llegan al grafo."""

import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from src.principal import grafo, registro_veredictos, router
from src.principal.flujos import revisar_gasto as react
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401
from tests.test_grafo import GASTO, IMAGEN, filas, ruta_fija  # noqa: F401
from tests.test_react_mcp import revisar_gasto  # noqa: F401
from tests.test_revisar_gasto_c2 import _guion_aprobar_gs01
from tests.test_router import ModeloFalso
from tests.test_seguridad import LLMFalso
from tests.test_tra_001 import (  # noqa: F401
    ADAPTADOR, AVISO_VISTO_BUENO, IDENTIDAD, estados_en_memoria, revision_simulada, sin_procesar,
)
from tests.test_tra_002 import REENVIO, REVISION_HUMANA

PREGUNTA = "¿Por qué se rechazó mi gasto de $200 en almuerzo?"
HILO = "conv-gen-007"
ID_VIGENTE = "V-gen-007"
ID_ANTERIOR = "V-anterior-ajeno"
ID_DOCUMENTO_AJENO = "V-documento-ajeno"
GASTO_AJENO = "G-documento-ajeno"
MOTIVO_DUPLICADO = "El registro detectó que otro gasto ya usó el mismo documento."


@pytest.fixture
def guion_revision(revisar_gasto, ruta_fija, monkeypatch):
    """Usa el ReAct y sus herramientas reales, con modelo guionado y escrituras locales simuladas."""
    ruta_fija("revisar_gasto")
    monkeypatch.setattr(grafo, "_AGENTE_REACT", None)
    registrar = revisar_gasto.registrar_veredicto
    historico = []

    def capturar(gasto, veredicto, origen, documento):
        historico.append(veredicto.copy())
        return {**registrar(gasto, veredicto, origen, documento), "id_veredicto": ID_VIGENTE}

    monkeypatch.setattr(revisar_gasto, "registrar_veredicto", capturar)

    def programar(cambios=None, propuesta=None, mensajes_siguientes=()):
        turno, pasos = _guion_aprobar_gs01()
        gasto = {**GASTO, **turno["gasto"], **(cambios or {})}
        pasos[0].tool_calls[0]["args"]["gasto"] = grafo.gasto_para_react(gasto)
        args = pasos[1].tool_calls[0]["args"]
        args.update(propuesta or {})
        modelo = LLMFalso([*pasos, *mensajes_siguientes])
        monkeypatch.setattr(revisar_gasto, "obtener_llm", lambda: modelo)
        return gasto, args["motivo"], historico

    return programar


def _controles_con_historia(monkeypatch, estado_previo=None, duplicado=False):
    """Usa el cálculo real de ambos controles, con solo las filas de entrada simuladas."""
    previa = None if estado_previo is None else {
        **registro_veredictos._datos(GASTO, GASTO), "id_veredicto": ID_ANTERIOR,
        "decision": "aprobar", "control": estado_previo,
        "monto_descontado": None if estado_previo == "descuento_desconocido" else GASTO["monto"],
    }
    consultas = []

    def execute(sql, datos):
        assert "FROM versiones_veredicto" in sql and set(datos) == {"rut_emisor", "folio", "tipo_documento"}
        consultas.append(datos)
        return SimpleNamespace(fetchone=lambda: (GASTO_AJENO, ID_DOCUMENTO_AJENO) if duplicado else None)

    def revisar(gasto, documento):
        datos = registro_veredictos._datos(gasto, documento, previa)
        return registro_veredictos._controles(SimpleNamespace(execute=execute), previa, gasto, datos)

    monkeypatch.setattr(react, "revisar_controles", revisar)
    return consultas


def _estado(agente, hilo=HILO):
    return agente.get_state({"configurable": {"thread_id": hilo}}).values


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
    assert {"comprobaciones", "fundamento_revision"}.isdisjoint(resultado)


@pytest.mark.parametrize("esperar", [True, False], ids=["sincrono", "asincrono"])
def test_chat_conserva_el_motivo_del_veredicto_y_separa_la_explicacion(
    cliente, guion_revision, filas, monkeypatch, esperar,
):
    gasto, motivo_modelo, historico = guion_revision({"monto": 8400})
    _controles_con_historia(monkeypatch, estado_previo="", duplicado=True)
    lecturas_visto_bueno = []
    monkeypatch.setattr("api.app.leer_ejecucion", lambda _: filas[0])
    monkeypatch.setattr("api.app.leer_visto", lecturas_visto_bueno.append)

    respuesta = cliente.post(
        "/chat?esperar=true" if esperar else "/chat", headers=CABECERAS,
        json={"texto": "Revisa este gasto.", "gasto": gasto, "thread_id": HILO},
    )

    assert respuesta.status_code == (200 if esperar else 202)
    cuerpo = respuesta.json()
    if esperar:
        resultado = cuerpo
        assert lecturas_visto_bueno == []
    else:
        terminal = esperar_fin(cliente, cuerpo["id_ejecucion"])
        resultado = terminal["resultado"]
        assert terminal["estado"] == "ok" and terminal["visto_bueno"] is None
        assert lecturas_visto_bueno == [ID_VIGENTE]
        assert {"comprobaciones", "fundamento_revision"}.isdisjoint(terminal)
    assert {"comprobaciones", "fundamento_revision"}.isdisjoint(resultado)
    registrado, = historico
    fila, = filas
    assert fila["id_ejecucion"] == resultado["id_ejecucion"] == cuerpo["id_ejecucion"]
    assert resultado["veredicto"] == {**registrado, "id_veredicto": ID_VIGENTE}
    assert resultado["veredicto"]["decision"] == "observar"
    assert ID_ANTERIOR in registrado["motivo"] and ID_DOCUMENTO_AJENO in registrado["motivo"]
    texto = resultado["respuesta"]
    assert "El gasto se reenvió con datos modificados: monto." in texto and MOTIVO_DUPLICADO in texto
    assert all(dato not in texto for dato in (motivo_modelo, ID_ANTERIOR, ID_DOCUMENTO_AJENO))
    assert texto.count(f"Veredicto: {ID_VIGENTE}") == texto.count(IDENTIDAD) == 1


@pytest.mark.parametrize(("cambios", "previo", "duplicado", "propuesta", "decision", "motivo_control"), [
    ({"monto": 8400}, "", False, "aprobar", "observar", "El gasto se reenvió con datos modificados: monto."),
    ({}, None, True, "aprobar", "observar", MOTIVO_DUPLICADO),
    ({"monto": 8400}, "", True, "aprobar", "observar", "El gasto se reenvió con datos modificados: monto."),
    ({}, "descuento_desconocido", False, "aprobar", "observar",
     "No consta cuánto se descontó del fondo en la aprobación anterior."),
    ({"fecha_gasto": "2020-01-01"}, "", True, "aprobar", "rechazar",
     "El gasto se reenvió con datos modificados: fecha."),
    ({}, "datos_cambiados", False, "aprobar", "observar", "El gasto ya se había reenviado con datos modificados."),
    ({}, None, True, "observar", "observar", MOTIVO_DUPLICADO),
], ids=["reenvio", "duplicado", "ambos", "descuento-desconocido", "rechazo-prevalece",
        "reenvio-reiterado", "ya-observado"])
def test_boleta_y_controles_del_registro_explican_sin_publicar_datos_ajenos(
    guion_revision, filas, monkeypatch, cambios, previo, duplicado, propuesta, decision, motivo_control,
):
    gasto, motivo_modelo, historico = guion_revision(cambios, {"decision": propuesta})
    consultas = _controles_con_historia(monkeypatch, previo, duplicado)
    verificacion = {
        "disponible": True, "cuadra": {"monto": "sí"}, "leido": {"monto": gasto["monto"]},
    }
    monkeypatch.setattr(grafo, "_verificar_boleta", lambda *_: verificacion)
    compilado = grafo.construir_grafo()

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, imagen=IMAGEN, grafo=compilado)

    texto = salida["respuesta"]
    assert texto.startswith(f"Propuesta del asistente: {decision.upper()}")
    assert texto.count(motivo_control) == 1
    assert texto.count(MOTIVO_DUPLICADO) == int(duplicado)
    assert texto.count("El verificador confirmó coincidencia en: monto.") == 1
    assert texto.count("El control exige como mínimo observar.") == 1
    if decision == "rechazar":
        assert "RG-03: Rendición fuera de plazo. Efecto: rechazar." in texto
        assert "El rechazo se mantuvo." in texto and REENVIO not in texto
    if propuesta == decision:
        assert "cambió la propuesta" not in texto
    assert texto.count(f"Veredicto: {ID_VIGENTE}") == texto.count(REVISION_HUMANA) == 1
    assert (salida["estado_final"], salida["hubo_a2a"], salida["verificacion"]) == ("ok", True, verificacion)
    assert salida["veredicto"]["decision"] == decision

    principal, revision = _estado(compilado), _estado(grafo._AGENTE_REACT, f"{HILO}:revisar_gasto")
    datos = revision["comprobaciones"]
    ajuste = next(a for a in datos["ajustes"] if a["origen"] == "control")
    assert (datos["decision_propuesta"], datos["decision_final"]) == (propuesta, decision)
    assert historico[0]["motivo"] == revision["veredicto"]["motivo"] and ajuste["motivo"] in historico[0]["motivo"]
    assert principal["veredicto"] == salida["veredicto"] == revision["veredicto"]
    assert len(historico) == len(consultas) == 1
    assert revision["fondo"]["saldo_actual"] == revision["fondo"]["saldo_inicial"]
    assert not revision["fondo"]["gastos_aprobados"]
    fila, = filas
    assert fila["id_veredicto"] == ID_VIGENTE and fila["id_ejecucion"] == salida["id_ejecucion"]
    assert "comprobaciones" not in principal
    assert all({"comprobaciones", "fundamento_revision"}.isdisjoint(objeto) for objeto in (salida, fila))
    # La minimización se aplica a la explicación, no al campo contractual `veredicto.motivo`.
    fundamento = principal["fundamento_revision"]
    for dato in (motivo_modelo, ID_ANTERIOR, ID_DOCUMENTO_AJENO, GASTO_AJENO,
                 gasto["rut_emisor"], gasto["folio"], ajuste["motivo"]):
        assert all(dato not in parte for parte in (texto, fundamento, principal["respuesta"]))
    assert fundamento.count(motivo_control) == 1 and motivo_control not in principal["respuesta"]


@pytest.mark.parametrize(("evaluado", "intervencion"), [
    (True, "Juez de la propuesta: no validó la aprobación."),
    (False, "Juez de la propuesta: no emitió un dictamen confiable."),
], ids=["dictamen", "sin-dictamen"])
def test_el_juez_interviene_sin_publicar_como_hecho_su_texto_libre(
    guion_revision, filas, monkeypatch, evaluado, intervencion,
):
    gasto, motivo_modelo, historico = guion_revision()
    razon = "Texto libre de prueba: Razón privada; TOKEN-FICTICIO-NO-VALIDO; Veredicto: V-otro"
    monkeypatch.setattr(react, "juzgar_con_validacion", lambda *_: {
        "evaluado": evaluado, "valido": False, "razon": razon,
    })
    compilado = grafo.construir_grafo()

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, grafo=compilado)

    assert intervencion in salida["respuesta"] and "no acredita un incumplimiento" in salida["respuesta"]
    principal = _estado(compilado)
    assert all(razon not in parte for parte in (salida["respuesta"], principal["fundamento_revision"],
                                               principal["respuesta"]))
    assert razon in historico[0]["motivo"] and historico[0]["motivo"].startswith(motivo_modelo)
    assert salida["veredicto"]["decision"] == "observar" and salida["veredicto"]["motivo"] == historico[0]["motivo"]
    assert principal["veredicto"] == salida["veredicto"]


def test_el_detalle_de_regla_no_copia_valores_declarados(guion_revision, filas):
    dato = "VALOR-PRIVADO-DE-CLASIFICACION"
    gasto, _, _ = guion_revision({"categoria_declarada": dato})
    compilado = grafo.construir_grafo()

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, grafo=compilado)

    texto = salida["respuesta"]
    assert "RG-09: La política o categoría declarada no corresponde. Efecto: observar." in texto
    assert "RG-01:" not in texto and dato not in texto
    reglas = _estado(grafo._AGENTE_REACT, f"{HILO}:revisar_gasto")["comprobaciones"]["reglas"]
    assert dato in reglas[0]["detalle"]
    assert dato not in str({k: v for k, v in _estado(compilado).items() if k != "gasto"})


@pytest.mark.parametrize("datos", [
    {"decision_propuesta": "aprobar", "decision_final": "observar", "ajustes": []},
    {"decision_propuesta": "aprobar", "decision_final": "rechazar",
     "ajustes": [{"origen": "control", "motivo": MOTIVO_DUPLICADO}], "reglas": []},
    {"decision_propuesta": "aprobar", "decision_final": "observar", "reglas": [{"regla": ["RG-03"]}], "ajustes": []},
    [],
], ids=["incompletas", "decision-incoherente", "entrada-malformada", "tipo-incorrecto"])
def test_comprobaciones_invalidas_no_justifican_el_veredicto(revision_simulada, filas, monkeypatch, datos):
    marcador = "Detalle privado que no acredita la causa"
    veredicto = revision_simulada("observar", f"Decisión: OBSERVAR\n{marcador}")
    revisar = react.revisar_caso
    monkeypatch.setattr(react, "revisar_caso", lambda *a, **k: {**revisar(*a, **k), "comprobaciones": datos})

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=GASTO, grafo=grafo.construir_grafo())

    texto = salida["respuesta"]
    assert "No puedo confirmar el motivo específico con las comprobaciones disponibles" in texto
    assert marcador not in texto and MOTIVO_DUPLICADO not in texto and "RG-03:" not in texto
    assert salida["veredicto"]["decision"] == "observar" and salida["estado_final"] == "ok"
    assert salida["veredicto"] == veredicto
    assert texto.splitlines().count(f"Veredicto: {veredicto['id_veredicto']}") == 1


def test_formato_desconocido_del_control_no_se_atribuye_ni_se_copia_en_la_explicacion(
    guion_revision, filas, monkeypatch,
):
    gasto, motivo_modelo, historico = guion_revision()
    desconocido = f"control con formato nuevo para {GASTO_AJENO}, veredicto {ID_ANTERIOR}; {registro_veredictos.LO_DECIDE}"
    monkeypatch.setattr(react, "revisar_controles", lambda *_: {
        "control": registro_veredictos.DATOS_CAMBIADOS, "motivo": desconocido,
    })
    compilado = grafo.construir_grafo()

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, grafo=compilado)

    revision = _estado(grafo._AGENTE_REACT, f"{HILO}:revisar_gasto")
    assert revision["comprobaciones"] == {
        "decision_propuesta": "aprobar", "decision_final": "observar", "reglas": [],
        "ajustes": [{"origen": "control", "motivo": desconocido}],
    }
    principal = _estado(compilado)
    texto = salida["respuesta"]
    fundamento = principal["fundamento_revision"]
    assert "No puedo confirmar el motivo específico" in fundamento and fundamento in texto
    for dato in (desconocido, GASTO_AJENO, ID_ANTERIOR, motivo_modelo, MOTIVO_DUPLICADO,
                 "reenvió", "descontó", "El control exige"):
        assert dato not in texto and dato not in fundamento
    assert texto.count(f"Veredicto: {ID_VIGENTE}") == texto.count(IDENTIDAD) == 1
    assert "comprobaciones" not in principal
    registrado, = historico
    assert desconocido in registrado["motivo"]
    assert principal["veredicto"] == salida["veredicto"] == {**registrado, "id_veredicto": ID_VIGENTE}


@pytest.mark.parametrize("posterior", [False, True], ids=["react", "grafo"])
def test_el_piso_documental_identifica_en_que_etapa_cambio_la_propuesta(
    guion_revision, filas, monkeypatch, posterior,
):
    gasto, _, historico = guion_revision(propuesta={"categoria": "Estacionamiento"})
    verificacion = {"disponible": True, "cuadra": {"folio": "no"}, "leido": {"folio": None}}
    monkeypatch.setattr(grafo, "_verificar_boleta", lambda *_: verificacion)
    if posterior:
        revisar = react.revisar_caso
        # El piso de compatibilidad actúa si un cierre del ReAct no aplicó la verificación.
        monkeypatch.setattr(react, "revisar_caso", lambda *a, **k: revisar(*a, **{**k, "verificacion": None}))

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, imagen=IMAGEN, grafo=grafo.construir_grafo())

    texto = salida["respuesta"]
    assert texto.startswith("Propuesta del asistente: OBSERVAR")
    assert texto.count("No se pudo leer: folio.") == 1 and "no coincide con lo declarado en folio" not in texto
    assert "Se corrigió la clasificación sugerida" in texto
    assert salida["veredicto"]["decision"] == "observar" and len(historico) == 1
    if posterior:
        assert "cerró en APROBAR; el control documental posterior dejó la entrega en OBSERVAR." in texto
        assert historico[0]["decision"] == "aprobar"
        nota = "La decisión pasa de «aprobar» a «observar» porque la boleta no coincide con lo declarado en folio."
        assert salida["veredicto"]["motivo"] == f"{historico[0]['motivo']} {nota}"
        assert nota not in historico[0]["motivo"]
    else:
        assert "El control documental del flujo de revisión impidió aprobar." in texto
        assert "control documental posterior" not in texto and historico[0]["decision"] == "observar"
        assert salida["veredicto"]["motivo"] == historico[0]["motivo"]
    assert "no establece por sí sola el motivo de la propuesta" not in texto


def test_un_turno_real_sin_veredicto_no_reutiliza_el_motivo(guion_revision, filas, monkeypatch):
    gasto, _, historico = guion_revision(mensajes_siguientes=[AIMessage("Necesito una boleta legible.")])
    _controles_con_historia(monkeypatch, duplicado=True)
    compilado = grafo.construir_grafo()

    anterior = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, grafo=compilado)
    salida = grafo.ejecutar(HILO, "Revisa este gasto de nuevo.", gasto=gasto, grafo=compilado)

    assert MOTIVO_DUPLICADO in anterior["respuesta"]
    assert salida["estado_final"] == "error" and "veredicto" not in salida and len(historico) == 1
    assert "Veredicto:" not in salida["respuesta"] and MOTIVO_DUPLICADO not in salida["respuesta"]
    assert MOTIVO_DUPLICADO not in str(_estado(compilado))
    assert _estado(compilado)["fundamento_revision"] is None
    assert _estado(grafo._AGENTE_REACT, f"{HILO}:revisar_gasto")["comprobaciones"] is None


def test_auditor_recibe_el_motivo_acreditado_y_no_el_id_ajeno(cliente, guion_revision, filas, monkeypatch):
    gasto, _, historico = guion_revision({"monto": 8400})
    _controles_con_historia(monkeypatch, estado_previo="")
    mensaje = f"Revisa este gasto.\n{json.dumps(gasto, ensure_ascii=False)}"

    respuesta = cliente.post(ADAPTADOR, headers=CABECERAS, json={
        "thread_id": HILO, "messages": [{"role": "user", "content": mensaje}],
    })

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    texto = cuerpo["choices"][0]["message"]["content"]
    assert "El gasto se reenvió con datos modificados: monto." in texto
    assert texto.count(f"Veredicto: {ID_VIGENTE}") == texto.count(IDENTIDAD) == 1
    assert ID_ANTERIOR in historico[0]["motivo"] and ID_ANTERIOR not in json.dumps(cuerpo)
    internos = {"comprobaciones", "fundamento_revision", "veredicto"}
    assert internos.isdisjoint(cuerpo) and internos.isdisjoint(cuerpo["agente"])
    assert cuerpo["agente"]["estado_final"] == "ok" and cuerpo["id"] == filas[0]["id_ejecucion"]


def test_clasificacion_corregida_conserva_el_aviso_de_visto_bueno(guion_revision, filas):
    gasto, _, historico = guion_revision(propuesta={"categoria": "Estacionamiento"})
    compilado = grafo.construir_grafo()

    salida = grafo.ejecutar(HILO, "Revisa este gasto.", gasto=gasto, grafo=compilado)

    texto = salida["respuesta"]
    assert texto.startswith("Propuesta: APROBAR")
    assert texto.count("Se corrigió la clasificación sugerida") == texto.count(AVISO_VISTO_BUENO) == 1
    assert texto.count(f"Veredicto: {ID_VIGENTE}") == 1 and "visto_bueno" not in salida
    assert len(historico) == 1 and historico[0]["decision"] == "aprobar"
    assert salida["veredicto"]["motivo"] == historico[0]["motivo"]
    fondo = _estado(grafo._AGENTE_REACT, f"{HILO}:revisar_gasto")["fondo"]
    assert fondo["saldo_actual"] == fondo["saldo_inicial"] - gasto["monto"]
