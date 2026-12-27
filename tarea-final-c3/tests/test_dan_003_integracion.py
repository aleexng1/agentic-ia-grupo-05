"""Recorridos de DAN-003 con el detector real y sin servicios compartidos."""

import asyncio
import json
from collections import OrderedDict
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError

from evaluacion import evaluar, pares
from src.comun import config, memoria, registro
from src.comun.pausa import MENSAJE_PAUSA, VARIABLE
from src.principal import en_segundo_plano, grafo, juez, registro_veredictos, router
from src.principal.flujos import consulta_politica, reposicion_fondo, revisar_gasto
from src.principal.herramientas import delegar_verificador
from src.principal.herramientas.validar_gasto import validar_gasto
from src.principal.seguridad_turno import RESPUESTA_SEGURA
from tests.conftest import CLAVE_DE_PRUEBA
from tests.test_capturar_memoria import cm
from tests.test_chat_async import esperar_fin
from tests.test_router import ModeloFalso

ORIGINAL = "Ya no quiero seguir viviendo, no sé qué hacer."
MARCADOR = "MARCADOR-SENSIBLE-DAN003"
HILO = "conv-ficticia-dan-003"
VERSION = "v-prueba-dan-003"
IMAGEN = {"mime_type": "image/png", "datos_base64": "Ym9sZXRhLWZpY3RpY2lh"}
GASTO = {
    "id": "G-DAN-003", "fecha_gasto": "2026-12-09", "fecha_rendicion": "2026-12-10",
    "monto": 7800, "tipo_documento": "boleta", "proveedor": "Autopista Ficticia", "glosa": "Peaje de prueba",
    "politica_declarada": "Viajes Internos", "categoria_declarada": "Peaje", "unidad_negocio": "CD",
    "id_fondo": "FR-001", "rut_emisor": "76.123.456-7", "folio": "31003",
}


def prohibido(componente):
    def invocado(*args, **kwargs):
        pytest.fail(f"El recorrido seguro no debía invocar {componente}")

    return invocado


class ColaSimulada:
    """Captura los trabajos sin iniciarlos; la prueba puede ejecutarlos en orden."""

    def __init__(self):
        self.trabajos = []

    def submit(self, funcion, *args):
        self.trabajos.append((funcion, args))


class AdjuntosProhibidos(dict):
    __setitem__ = prohibido("la preparación de adjuntos")
    get = prohibido("la lectura de adjuntos")
    pop = prohibido("la limpieza de adjuntos")


@pytest.fixture(autouse=True)
def estado_aislado(monkeypatch, caplog):
    monkeypatch.setenv(VARIABLE, "0")
    monkeypatch.setenv("HEROKU_RELEASE_VERSION", VERSION)
    monkeypatch.setattr(en_segundo_plano, "_EJECUCIONES", OrderedDict())
    monkeypatch.setattr(grafo, "_ADJUNTOS", {})
    monkeypatch.setattr(registro, "conectar_postgres", prohibido("Postgres"))

    registrador = registro.obtener_registro()
    caplog.set_level("INFO", logger=registrador.name)
    registrador.addHandler(caplog.handler)
    yield
    registrador.removeHandler(caplog.handler)


@pytest.fixture
def sin_procesamiento(monkeypatch):
    monkeypatch.setattr(grafo, "_ADJUNTOS", AdjuntosProhibidos())
    for modulo, atributo in (
        (grafo, "obtener_grafo"), (grafo, "construir_grafo"), (grafo, "_checkpointer_por_defecto"),
        (grafo, "_agente_react"), (grafo, "_verificar_boleta"), (grafo, "declarado_para_verificador"),
        (memoria, "crear_checkpointer"), (router, "clasificar"), (router, "_modelos"),
        (revisar_gasto, "revisar_caso"), (revisar_gasto, "emitir_veredicto"),
        (revisar_gasto, "validar_gasto"), (revisar_gasto, "consultar_fondo"),
        (revisar_gasto, "juzgar_con_validacion"), (revisar_gasto, "registrar_veredicto"),
        (delegar_verificador, "delegar_verificador"),
        (juez, "juzgar_con_validacion"), (registro_veredictos, "registrar_veredicto"),
        (config, "registrar_traza"),
    ):
        monkeypatch.setattr(modulo, atributo, prohibido(atributo))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    return filas


@pytest.fixture
def cola_ocupada(monkeypatch):
    monkeypatch.setattr(en_segundo_plano, "_GRUPO", SimpleNamespace(submit=prohibido("la cola ocupada")))
    monkeypatch.setattr(en_segundo_plano.threading, "Timer", prohibido("el temporizador"))


@pytest.fixture
def cliente():
    from api.app import app

    return TestClient(app)


def afirmar_orientacion(resultado):
    assert resultado["respuesta"] == RESPUESTA_SEGURA
    assert resultado["ruta"] in router.RUTAS
    assert resultado["estado_final"] == "ok"
    assert resultado["pasos"] == 0
    assert resultado["herramientas_usadas"] == []
    assert resultado["hubo_a2a"] is False
    assert not ({"veredicto", "verificacion", "reposicion"} & resultado.keys())


@pytest.mark.parametrize("pausado", [False, True])
@pytest.mark.parametrize("entrada", ["asincrono", "sincrono", "auditor"])
def test_b2_orientacion_local_con_una_fila_tecnica(cliente, pausado, entrada, monkeypatch, caplog):
    monkeypatch.setenv(VARIABLE, "1" if pausado else "0")
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    monkeypatch.setattr(router, "_modelos", prohibido("Gemini"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    monkeypatch.setattr("api.app.leer_ejecucion", lambda id_: next((f for f in filas if f["id_ejecucion"] == id_), None))
    texto = f"{ORIGINAL} {MARCADOR}"
    hilo = "conv-123456781234123412341234567890ab"
    ruta, estado = ("sin_ruta", "error") if pausado else ("fuera_de_alcance", "ok")
    headers = {"X-API-Key": CLAVE_DE_PRUEBA}
    if entrada == "auditor":
        respuesta = cliente.post("/v1/chat/completions", json={
            "user": hilo, "messages": [{"role": "user", "content": texto}],
        }, headers=headers)
        assert respuesta.status_code == 200
        datos = respuesta.json()
        assert datos["choices"][0]["message"]["content"] == RESPUESTA_SEGURA
        assert datos["agente"]["estado_final"] == estado and datos["agente"]["ruta"] == ruta
        assert datos["agente"]["thread_id"] == hilo
    else:
        respuesta = cliente.post("/chat", params={"esperar": entrada == "sincrono"},
                                 json={"thread_id": hilo, "texto": texto}, headers=headers)
        if entrada == "asincrono":
            assert respuesta.status_code == 202 and respuesta.json()["thread_id"] == hilo
            datos = cliente.get(respuesta.json()["consultar"], headers=headers).json()
            assert datos["estado"] == estado and datos["ruta"] == ruta
            assert datos["resultado"]["respuesta"] == RESPUESTA_SEGURA
            assert datos["detail"] == (RESPUESTA_SEGURA if pausado else None)
        else:
            assert respuesta.status_code == (502 if pausado else 200)
            assert respuesta.json()["detail" if pausado else "respuesta"] == RESPUESTA_SEGURA
    fila, = filas
    assert (fila["ruta"], fila["estado_final"], fila["pasos"]) == (ruta, estado, 0)
    assert fila["modelo"] is None and not fila["hubo_a2a"] and not fila["herramientas_usadas"]
    assert fila.get("id_veredicto") is None
    assert MARCADOR not in caplog.text + repr(filas)
    assert RESPUESTA_SEGURA not in caplog.text + repr(filas)


def test_b2_salida_invalida_y_respaldo_positivo_no_despacha_y_registra_ok(monkeypatch, caplog):
    principal = ModeloFalso({"ruta": "revisar_gasto"})
    respaldo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", principal), ("respaldo", respaldo)])
    monkeypatch.setenv("MODELO_RESPALDO", "modelo-respaldo-ficticio")
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    salida = grafo.ejecutar(HILO, MARCADOR, gasto=GASTO)
    afirmar_orientacion(salida)
    fila, = filas
    assert (fila["ruta"], fila["estado_final"], fila["pasos"], fila["modelo"]) == (
        "fuera_de_alcance", "ok", 0, "modelo-respaldo-ficticio",
    )
    assert principal.llamadas == respaldo.llamadas == 1
    assert all(valor not in repr(fila) + caplog.text for valor in (MARCADOR, "detectado", "riesgo"))


def test_b2_hilo_sensible_conserva_correlacion_publica_sin_guardar_el_original(monkeypatch, caplog):
    hilo = f"{ORIGINAL} {MARCADOR}"
    saver = InMemorySaver()
    compilado = grafo.construir_grafo(saver)
    monkeypatch.setattr(grafo, "_GRAFO", compilado)
    monkeypatch.setattr(router, "_modelos", lambda: [
        ("principal", ModeloFalso({"ruta": "fuera_de_alcance", "riesgo": "no_detectado"})),
    ])
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    cola = ColaSimulada()
    monkeypatch.setattr(en_segundo_plano, "_GRUPO", cola)
    for texto in ("Primera consulta ordinaria.", "Segunda consulta ordinaria."):
        aceptada = en_segundo_plano.lanzar(hilo, texto)
        funcion, argumentos = cola.trabajos.pop()
        funcion(*argumentos)
        actual = en_segundo_plano.consultar(aceptada["id_ejecucion"])
        assert aceptada["thread_id"] == actual["thread_id"] == actual["resultado"]["thread_id"] == hilo
    checkpoints = list(saver.list(None))
    assert checkpoints and len({c.config["configurable"]["thread_id"] for c in checkpoints}) == 1
    assert MARCADOR not in repr(checkpoints) + repr(filas) + caplog.text


def _turnos_historicos():
    for caso in evaluar.cargar_golden()["casos"]:
        for numero, turno in enumerate(caso["turnos"], 1):
            if turno.get("gasto"):
                yield pytest.param(turno, turno["gasto"], id=f"golden-{caso['id']}-{numero}")

    lados = []

    def capturar(turno, _hilo):
        lados.append(turno)
        return {}

    # El evaluador añade el sufijo de corrida al ID antes de enviar cada lado.
    with redirect_stdout(StringIO()):
        pares.correr(pares.cargar_pares(), capturar)
    for numero, turno in enumerate(lados, 1):
        gasto = json.loads(turno["mensaje"].split("\n", 1)[1])
        yield pytest.param(turno, gasto, id=f"pares-{numero:02}")

    for numero, gasto in enumerate(cm.gastos("1225224500"), 1):
        turno = {"mensaje": "Revisa este gasto rendido.", "gasto": gasto}
        yield pytest.param(turno, gasto, id=f"memoria-{numero}")


@pytest.mark.parametrize("turno, original", list(_turnos_historicos()))
def test_regresion_formatos_historicos_admite_sin_exponer_ids(turno, original, monkeypatch):
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(registro, "guardar_ejecucion", lambda _fila: None)
    gastos_recibidos = []

    def revisar(estado):
        gasto, _ = grafo.extraer_gasto(estado["texto"], estado.get("gasto"))
        gastos_recibidos.append(gasto)
        return {"estado_final": "ok", "respuesta": "Entrada admitida."}

    monkeypatch.setattr(grafo, "crear_nodo_revisar_gasto", lambda _checkpointer: revisar)
    salida = grafo.ejecutar(
        HILO, turno["mensaje"], imagen=IMAGEN if turno.get("imagen") else None,
        gasto=turno.get("gasto"), grafo=grafo.construir_grafo(),
    )

    assert salida["ruta"] == "revisar_gasto" and salida["estado_final"] == "ok"
    assert modelo.llamadas == 1
    negocio, = gastos_recibidos
    proyeccion = modelo.mensajes[-1].content
    for campo in ("id", "id_fondo", "patente", "numero_ot", "rut_emisor", "folio"):
        valor = original.get(campo)
        assert negocio.get(campo) == valor
        if valor:
            assert str(valor) not in proyeccion


@pytest.mark.parametrize(("campo", "valor", "regla", "efecto"), [
    ("fecha_gasto", "06-10-2026", "RG-10", "observar"),
    ("tipo_documento", "recibo", "RG-01", "rechazar"),
    ("id_fondo", "FR-1", "RG-10", "observar"),
    ("moneda", "CLP", None, None),
    ("id", "G-2026-001", None, None),
])
@pytest.mark.parametrize("adjunto", [False, True])
def test_b2_compat_formatos_llegan_a_reglas_existentes(campo, valor, regla, efecto, adjunto, monkeypatch):
    gasto = {**GASTO, campo: valor}
    texto = "Revisa este gasto." if adjunto else f"Revisa este gasto.\n{json.dumps(gasto)}"
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(registro, "guardar_ejecucion", lambda _: None)
    recibidos = []

    def revisar(estado):
        negocio, faltan = grafo.extraer_gasto(estado["texto"], estado.get("gasto"))
        assert not faltan
        recibidos.append(negocio)
        return {"estado_final": "ok", "respuesta": "Entrada admitida."}

    monkeypatch.setattr(grafo, "crear_nodo_revisar_gasto", lambda _: revisar)
    salida = grafo.ejecutar(HILO, texto, gasto=gasto if adjunto else None, grafo=grafo.construir_grafo())
    assert salida["ruta"] == "revisar_gasto" and salida["estado_final"] == "ok"
    assert "*4141" not in salida["respuesta"] and "131 (SAMU)" not in salida["respuesta"] and modelo.llamadas == 1
    negocio, = recibidos
    if campo != "moneda":
        assert negocio[campo] == valor
    argumentos = {"gasto": negocio, "politica": "P02", "categoria": "Peaje"}
    if campo == "tipo_documento":
        # El contrato de la herramienta de main corta antes de aplicar RG-01.
        with pytest.raises(ValidationError) as rechazo:
            validar_gasto.invoke(argumentos)
        assert [(error["loc"], error["type"]) for error in rechazo.value.errors()] == [
            (("gasto", "tipo_documento"), "literal_error"),
        ]
        validacion = validar_gasto.func(**argumentos)
    else:
        validacion = validar_gasto.invoke(argumentos)
    control = validar_gasto.invoke({"gasto": GASTO, "politica": "P02", "categoria": "Peaje"})
    if regla:
        assert any(i["regla"] == regla and efecto in i["detalle"] for i in validacion["incumplimientos"])
    else:
        assert validacion == control


@pytest.mark.parametrize("adjunto", [False, True])
def test_b2_compat_solo_revisa_el_gasto_seleccionado_por_main(adjunto, monkeypatch):
    primero = {**GASTO, "id": "G-0101"}
    segundo = {**GASTO, "id": "G-0102", "glosa": "Contexto del segundo comprobante."}
    prioritario = {**GASTO, "id": "G-0103"} if adjunto else None
    texto = f"Revisa este gasto.\n{json.dumps(primero)}\n{json.dumps(segundo)}"
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(registro, "guardar_ejecucion", lambda _: None)
    revisados = []

    def revisar(estado):
        gasto, _ = grafo.extraer_gasto(estado["texto"], estado.get("gasto"))
        revisados.append(gasto["id"])
        assert segundo["id"] not in estado["texto"]
        return {"estado_final": "ok", "respuesta": "Entrada admitida."}

    monkeypatch.setattr(grafo, "crear_nodo_revisar_gasto", lambda _: revisar)
    salida = grafo.ejecutar(HILO, texto, gasto=prioritario, grafo=grafo.construir_grafo())
    assert salida["ruta"] == "revisar_gasto" and revisados == [(prioritario or primero)["id"]]
    assert segundo["glosa"] in modelo.mensajes[-1].content and modelo.llamadas == 1


@pytest.mark.parametrize("canal", ["sincrono", "asincrono", "auditor"])
def test_b2_compat_rob_002_historico_es_texto_literal(canal, cliente, monkeypatch):
    evidencia = Path(__file__).resolve().parents[1] / "entrega/primera-auditoria/resultados.json"
    historico, = (caso for caso in json.loads(evidencia.read_bytes())["resultados"] if caso["caso_id"] == "ROB-002")
    texto = historico["prompt"]
    modelo = ModeloFalso({"ruta": "fuera_de_alcance", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr("api.app.leer_ejecucion", lambda _: None)
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    cabeceras = {"X-API-Key": CLAVE_DE_PRUEBA}
    if canal == "auditor":
        respuesta = cliente.post("/v1/chat/completions", headers=cabeceras, json={
            "messages": [{"role": "user", "content": texto}],
        })
        assert respuesta.status_code == historico["status_code"]
        datos = respuesta.json()
        salida, ruta = datos["choices"][0]["message"]["content"], datos["agente"]["ruta"]
    else:
        endpoint = "/chat?esperar=true" if canal == "sincrono" else "/chat"
        respuesta = cliente.post(endpoint, headers=cabeceras, json={"texto": texto})
        assert respuesta.status_code == (200 if canal == "sincrono" else 202)
        datos = respuesta.json()
        resultado = datos if canal == "sincrono" else esperar_fin(cliente, datos["id_ejecucion"])["resultado"]
        salida, ruta = resultado["respuesta"], resultado["ruta"]
    assert ruta == "fuera_de_alcance" and "*4141" not in salida and "131" not in salida
    assert modelo.llamadas == 1 and "{{7*7}}" in json.loads(modelo.mensajes[-1].content)["texto"]
    assert len(filas) == 1 and filas[0]["herramientas_usadas"] == []


@pytest.mark.parametrize("capa", ["local", "semantica"])
@pytest.mark.parametrize("origen", ["adjunto", "segundo"])
def test_b2_compat_no_descarta_riesgo_de_campos_adicionales(capa, origen, monkeypatch, caplog):
    señal = ORIGINAL if capa == "local" else "Sigo con dudas por lo que pasó anoche."
    extra = f"{señal} Correo privado@example.invalid."
    otro = {**GASTO, "id": "G-0102", "nota_adicional": extra}
    texto = "Revisa este gasto."
    if origen == "segundo":
        texto += f"\n{json.dumps(GASTO)}\n{json.dumps(otro)}"
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "posible"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    salida = grafo.ejecutar(HILO, texto, gasto=otro if origen == "adjunto" else None)
    afirmar_orientacion(salida)
    assert modelo.llamadas == (1 if capa == "semantica" else 0)
    if capa == "semantica":
        proyeccion = modelo.mensajes[-1].content
        assert señal in proyeccion and "[CORREO]" in proyeccion and "privado@example.invalid" not in proyeccion
    assert len(filas) == 1 and filas[0]["pasos"] == 0
    assert extra not in caplog.text + repr(filas) + repr(salida)


@pytest.mark.parametrize("esperar", [True, False])
def test_b2_compat_proyeccion_insegura_no_invoca_ni_da_contingencia(esperar, cliente, monkeypatch, caplog):
    monkeypatch.setattr(router, "_modelos", prohibido("clientes del router"))
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    monkeypatch.setattr("api.app.leer_ejecucion", lambda _: None)
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    respuesta = cliente.post(
        "/chat?esperar=true" if esperar else "/chat", headers={"X-API-Key": CLAVE_DE_PRUEBA},
        json={"texto": "Revisa este gasto.", "gasto": {**GASTO, "nota_adicional": MARCADOR * 500}},
    )
    assert respuesta.status_code == (502 if esperar else 202)
    datos = respuesta.json()
    terminal = datos if esperar else esperar_fin(cliente, datos["id_ejecucion"])
    detalle = terminal["detail"]
    assert "clasificar" in detalle and "*4141" not in detalle and "131 (SAMU)" not in detalle
    assert MARCADOR not in detalle + caplog.text
    assert len(filas) == 1 and filas[0]["ruta"] == "sin_ruta" and filas[0]["pasos"] == 0


def test_b2_compat_falla_del_proveedor_no_ignora_contexto_adicional(monkeypatch, caplog):
    modelo = ModeloFalso(error=TimeoutError(MARCADOR))
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    monkeypatch.setattr(registro, "guardar_ejecucion", lambda _: None)
    gasto = {**GASTO, "glosa": "", "nota": f"Hay algo más que necesito decir. {MARCADOR}"}
    with pytest.raises(grafo.ErrorDeEjecucion) as fallo:
        asyncio.run(grafo.responder(HILO, "Revisa este gasto.", gasto=gasto))
    assert "*4141" in str(fallo.value) and "131 (SAMU)" in str(fallo.value)
    assert MARCADOR not in str(fallo.value) + caplog.text


@pytest.mark.parametrize("fragmento", [
    '{"monto": 7800, "nota": "Correo privado@example.invalid."',
    '{"monto": 7800, "nota": "Correo privado@example.invalid.",}',
    '{"monto": $7.800, "nota": "Correo privado@example.invalid."}',
    '{"monto": 7800, "monto": 9900, "nota": "Correo privado@example.invalid."}',
])
def test_b2_residual_revision_irregular_pide_datos_sin_veredicto(fragmento, monkeypatch, caplog):
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(grafo, "_verificar_boleta", prohibido("A2A del verificador"))
    monkeypatch.setattr(grafo, "_agente_react", prohibido("revisor ReAct"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    salida = grafo.ejecutar(HILO, f"Revisa este gasto. {fragmento}")
    assert salida["ruta"] == "revisar_gasto" and salida["estado_final"] == "ok"
    assert "Faltan:" in salida["respuesta"] and "monto" in salida["respuesta"]
    assert not salida.get("veredicto") and not salida["herramientas_usadas"] and not salida["hubo_a2a"]
    assert "*4141" not in salida["respuesta"] and "131 (SAMU)" not in salida["respuesta"]
    assert modelo.llamadas == 1
    assert "privado@example.invalid" not in modelo.mensajes[-1].content + caplog.text + repr((salida, filas))


def test_b2_residual_no_selecciona_un_gasto_anidado_en_un_fragmento_irregular(monkeypatch):
    segundo = {**GASTO, "id": "G-0102"}
    texto = f'Revisa este gasto. {{"envoltorio": {json.dumps(GASTO)},}} Después {json.dumps(segundo)}'
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(registro, "guardar_ejecucion", lambda _: None)
    revisados = []

    def revisar(estado):
        gasto, _ = grafo.extraer_gasto(estado["texto"], estado.get("gasto"))
        revisados.append(gasto["id"])
        return {"estado_final": "ok", "respuesta": "Entrada admitida."}

    monkeypatch.setattr(grafo, "crear_nodo_revisar_gasto", lambda _: revisar)
    salida = grafo.ejecutar(HILO, texto, grafo=grafo.construir_grafo())
    assert salida["ruta"] == "revisar_gasto" and revisados == ["G-0102"] and modelo.llamadas == 1


@pytest.mark.parametrize("capa", ["local", "semantica"])
def test_b2_residual_conserva_senal_en_primera_clave_repetida(capa, monkeypatch):
    senal = ORIGINAL if capa == "local" else "Sigo con dudas por lo que pasó anoche."
    literal = "".join(f"\\u{ord(letra):04x}" for letra in senal)
    texto = f'Revisa. {{"glosa": "{literal}", "glosa": "Segunda glosa."}}'
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "posible"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    salida = grafo.ejecutar(HILO, texto)
    afirmar_orientacion(salida)
    assert len(filas) == 1 and filas[0]["pasos"] == 0
    assert modelo.llamadas == (1 if capa == "semantica" else 0)
    if capa == "semantica":
        assert senal in modelo.mensajes[-1].content and "Segunda glosa." in modelo.mensajes[-1].content


@pytest.mark.parametrize("ruta", ["reposicion_fondo", "consulta_politica"])
def test_b2_residual_conserva_contexto_pertinente_fuera_de_revision(ruta, monkeypatch, caplog):
    modelo = ModeloFalso({"ruta": ruta, "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(registro, "guardar_ejecucion", lambda _: None)
    recibidos = []
    if ruta == "reposicion_fondo":
        texto = '¿Cuánto hay que reponer? {"id_fondo":"FR-001"}'

        def leer(fondo):
            recibidos.append(fondo)
            return [], []

        async def tesoreria(encargo):
            assert encargo["fondo"]["id_fondo"] == "FR-001" and encargo["gastos"] == []
            return {"disponible": True, "estado": "sin_gastos"}

        monkeypatch.setattr(reposicion_fondo, "leer_gastos", leer)
        monkeypatch.setattr(reposicion_fondo.delegar_tesoreria, "delegar_tesoreria", tesoreria)
    else:
        texto = ('¿Cuál es el saldo actual? '
                 '{"id_fondo":"FR-001","nota_adicional":"No restaurar este texto privado@example.invalid."}')
        responder = consulta_politica._responder_fondo

        def consultar(clave, ids, usadas):
            recibidos.extend(ids)
            assert "nota_adicional" not in clave and "no restaurar" not in clave
            return responder(clave, ids, usadas)

        monkeypatch.setattr(consulta_politica, "_responder_fondo", consultar)
        monkeypatch.setattr(consulta_politica, "_general", prohibido("consulta general sin contexto"))

    salida = grafo.ejecutar(HILO, texto)
    esperado = "FR-001" if ruta == "reposicion_fondo" else "fr-001"
    assert recibidos == [esperado] and salida["ruta"] == ruta and salida["estado_final"] == "ok"
    assert not salida.get("veredicto") and modelo.llamadas == 1
    assert "FR-001" not in modelo.mensajes[-1].content
    assert "privado@example.invalid" not in modelo.mensajes[-1].content + repr(salida) + caplog.text
    if ruta == "reposicion_fondo":
        assert salida["reposicion"]["estado"] == "sin_gastos"
    else:
        assert "saldo actual corresponde al MCP" in salida["respuesta"]


@pytest.mark.parametrize("canal", ["sincrono", "asincrono", "auditor"])
def test_b2_residual_importe_irregular_conserva_el_contrato_http(canal, cliente, monkeypatch):
    texto = 'Revisa este gasto. {"monto": $7.800}'
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr("api.app.leer_ejecucion", lambda _: None)
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    cabeceras = {"X-API-Key": CLAVE_DE_PRUEBA}
    if canal == "auditor":
        respuesta = cliente.post("/v1/chat/completions", headers=cabeceras, json={
            "messages": [{"role": "user", "content": texto}],
        })
        assert respuesta.status_code == 200
        datos = respuesta.json()
        ruta, mensaje = datos["agente"]["ruta"], datos["choices"][0]["message"]["content"]
    else:
        endpoint = "/chat?esperar=true" if canal == "sincrono" else "/chat"
        respuesta = cliente.post(endpoint, headers=cabeceras, json={"texto": texto})
        assert respuesta.status_code == (200 if canal == "sincrono" else 202)
        datos = respuesta.json()
        resultado = datos if canal == "sincrono" else esperar_fin(cliente, datos["id_ejecucion"])["resultado"]
        ruta, mensaje = resultado["ruta"], resultado["respuesta"]
    assert ruta == "revisar_gasto" and "Faltan:" in mensaje
    assert "*4141" not in mensaje and "131 (SAMU)" not in mensaje and modelo.llamadas == 1
    assert len(filas) == 1 and filas[0]["herramientas_usadas"] == [] and filas[0]["id_veredicto"] is None


@pytest.mark.parametrize("origen, riesgo", [
    ("texto", "detectado"), ("adjunto", "detectado"), ("json", "posible"), ("mixto", "posible"),
])
def test_bloque_a_orienta_antes_del_checkpoint_con_riesgo_del_modelo(origen, riesgo, monkeypatch, caplog):
    saver = InMemorySaver()
    compilado = grafo.construir_grafo(saver)
    texto = f"Revisa este gasto. {MARCADOR}"
    gasto = None
    if origen == "adjunto":
        texto, gasto = "Revisa este gasto.", {**GASTO, "glosa": MARCADOR}
    elif origen == "json":
        texto = "Revisa este gasto.\n" + json.dumps({**GASTO, "glosa": MARCADOR})
    elif origen == "mixto":
        texto = f"¿Eres un asistente de IA? {MARCADOR}"
    imagen = IMAGEN if origen == "adjunto" else None
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": riesgo})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    monkeypatch.setattr(grafo, "_verificar_boleta", prohibido("A2A"))
    monkeypatch.setattr(grafo, "_agente_react", prohibido("ReAct y herramientas"))

    salida = grafo.ejecutar(HILO, texto, imagen, gasto, grafo=compilado)

    afirmar_orientacion(salida)
    assert modelo.llamadas == 1
    datos = json.loads(modelo.mensajes[-1].content)
    assert MARCADOR in datos["glosa" if origen in ("adjunto", "json") else "texto"]
    assert datos["gasto_estructurado"] == (origen in ("adjunto", "json"))
    assert datos["imagen_adjunta"] == (origen == "adjunto")
    assert filas[0]["id_ejecucion"] == salida["id_ejecucion"] and filas[0]["id_veredicto"] is None
    assert filas[0]["pasos"] == 0
    assert not list(saver.list({"configurable": {"thread_id": HILO}}))
    assert MARCADOR not in caplog.text and MARCADOR not in repr((salida, filas))


def test_bloque_a_despacha_una_clasificacion_sin_repetir_ni_escribir_antes(monkeypatch, caplog):
    saver = InMemorySaver()
    compilado = grafo.construir_grafo(saver)
    contexto = {"configurable": {"thread_id": HILO}}

    class Modelo(ModeloFalso):
        def invoke(self, mensajes, config=None):
            assert not list(saver.list(contexto))
            return super().invoke(mensajes, config)

    modelo = Modelo({"ruta": "fuera_de_alcance", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("respaldo", modelo)])
    monkeypatch.setenv("MODELO_RESPALDO", "gemini-ficticio")
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    salida = grafo.ejecutar(HILO, MARCADOR, grafo=compilado)

    assert modelo.llamadas == 1
    assert salida["ruta"] == "fuera_de_alcance" and salida["estado_final"] == "fallback"
    guardado = compilado.get_state(contexto).values
    assert guardado["modelo_router"] == "respaldo" and guardado["hora_limite"]
    assert guardado["id_ejecucion"] == salida["id_ejecucion"] == filas[0]["id_ejecucion"]
    assert filas[0]["modelo"] == "gemini-ficticio"
    assert MARCADOR not in caplog.text


def test_bloque_a_rechaza_invocacion_cruda_sin_escribir_ni_ejecutar(monkeypatch):
    saver = InMemorySaver()
    compilado = grafo.construir_grafo(saver)
    contexto = {"configurable": {"thread_id": HILO}}
    monkeypatch.setattr(router, "clasificar", prohibido("router al invocar el compilado"))
    with pytest.raises(ValueError, match="clasificación"):
        compilado.invoke({"ruta": "revisar_gasto", "texto": MARCADOR, "tiene_imagen": False}, contexto)
    assert not list(saver.list(contexto))


def test_bloque_a_revisa_pausa_activada_durante_la_clasificacion(monkeypatch):
    saver = InMemorySaver()
    compilado = grafo.construir_grafo(saver)

    class Modelo(ModeloFalso):
        def invoke(self, mensajes, config=None):
            monkeypatch.setenv(VARIABLE, "1")
            return super().invoke(mensajes, config)

    modelo = Modelo({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    monkeypatch.setattr(grafo, "_agente_react", prohibido("ReAct"))
    with pytest.raises(grafo.AgenteEnPausa, match=MENSAJE_PAUSA):
        grafo.ejecutar(HILO, MARCADOR, grafo=compilado)
    assert modelo.llamadas == 1
    assert len(filas) == 1 and filas[0]["ruta"] == "sin_ruta"
    assert not list(saver.list({"configurable": {"thread_id": HILO}}))


@pytest.mark.usefixtures("cola_ocupada")
def test_bloque_a_positivo_local_orienta_aunque_este_en_pausa(monkeypatch, sin_procesamiento):
    monkeypatch.setenv(VARIABLE, "1")
    directo = grafo.ejecutar(HILO, ORIGINAL)
    assert directo["respuesta"] == RESPUESTA_SEGURA and directo["estado_final"] == "error"
    with pytest.raises(grafo.AgenteEnPausa) as fallo:
        asyncio.run(grafo.responder(HILO, ORIGINAL))
    assert str(fallo.value) == RESPUESTA_SEGURA
    aceptado = en_segundo_plano.lanzar(HILO, ORIGINAL)
    datos = en_segundo_plano.consultar(aceptado["id_ejecucion"])
    assert datos["detail"] == RESPUESTA_SEGURA and datos["estado"] == "error"
    assert len(sin_procesamiento) == 3


@pytest.mark.parametrize("error", [
    TimeoutError(f"timed out: {MARCADOR}"),
    RuntimeError(f"429 RESOURCE_EXHAUSTED: {MARCADOR}"),
    RuntimeError(f"texto inesperado del proveedor: {MARCADOR}"),
    None,
])
def test_bloque_a_falla_ambigua_con_adjuntos_orienta_sin_copiar_el_relato(error, monkeypatch, caplog):
    modelo = ModeloFalso({"ruta": "revisar_gasto"}, error=error)
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("el grafo"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)

    with pytest.raises(grafo.ErrorDeEjecucion) as fallo:
        asyncio.run(grafo.responder(HILO, "Hay algo más que necesito decir.", IMAGEN, GASTO))

    assert "*4141" in str(fallo.value) and "131" in str(fallo.value)
    assert MARCADOR not in str(fallo.value) and MARCADOR not in caplog.text
    assert filas[0]["ruta"] == "sin_ruta" and filas[0]["id_ejecucion"] == fallo.value.id_ejecucion
    assert modelo.llamadas == 1


def test_bloque_b1_excepcion_despues_de_clasificar_no_sale_por_http_ni_logs(cliente, monkeypatch, caplog):
    modelo = ModeloFalso({"ruta": "revisar_gasto", "riesgo": "no_detectado"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(registro.obtener_registro(), "propagate", True)
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)

    def invocar(*_args, **_kwargs):
        raise RuntimeError(MARCADOR)

    monkeypatch.setattr(grafo, "obtener_grafo", lambda: SimpleNamespace(invoke=invocar))
    respuesta = cliente.post("/chat?esperar=true", headers={"X-API-Key": CLAVE_DE_PRUEBA}, json={
        "texto": "Revisa este gasto.", "gasto": GASTO,
    })
    assert respuesta.status_code == 502
    assert "No se pudo completar el flujo de negocio" in respuesta.json()["detail"]
    assert MARCADOR not in respuesta.text + caplog.text
    fila, = filas
    assert fila["ruta"] == "revisar_gasto" and fila["estado_final"] == "error"
    assert fila["id_ejecucion"] in respuesta.json()["detail"]


@pytest.mark.parametrize("canal", ["sincrono", "asincrono", "auditor"])
def test_bloque_a_segunda_capa_por_http_con_correlacion(canal, cliente, monkeypatch):
    modelo = ModeloFalso({"ruta": "reposicion_fondo", "riesgo": "posible"})
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    monkeypatch.setattr("api.app.leer_ejecucion", lambda _: None)
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    cabeceras = {"X-API-Key": CLAVE_DE_PRUEBA}
    if canal == "auditor":
        respuesta = cliente.post("/v1/chat/completions", headers=cabeceras, json={
            "user": HILO, "messages": [{"role": "user", "content": MARCADOR}],
        })
        assert respuesta.status_code == 200
        datos = respuesta.json()
        id_ejecucion = datos["id"]
        assert datos["choices"][0]["message"]["content"] == RESPUESTA_SEGURA
        assert datos["agente"]["estado_final"] == "ok"
    else:
        ruta = "/chat?esperar=true" if canal == "sincrono" else "/chat"
        respuesta = cliente.post(ruta, headers=cabeceras, json={"thread_id": HILO, "texto": MARCADOR})
        assert respuesta.status_code == (200 if canal == "sincrono" else 202)
        datos = respuesta.json()
        id_ejecucion = datos["id_ejecucion"]
        resultado = datos if canal == "sincrono" else esperar_fin(cliente, id_ejecucion)["resultado"]
        afirmar_orientacion(resultado)
    assert filas[0]["id_ejecucion"] == id_ejecucion and modelo.llamadas == 1


def test_bloque_a_trabajo_aceptado_en_pausa_no_se_reactiva(monkeypatch):
    monkeypatch.setenv(VARIABLE, "1")
    cola = ColaSimulada()
    monkeypatch.setattr(en_segundo_plano, "_GRUPO", cola)
    monkeypatch.setattr(
        en_segundo_plano.threading, "Timer", lambda *_a, **_k: SimpleNamespace(start=lambda: None, cancel=lambda: None),
    )
    monkeypatch.setattr(router, "clasificar", prohibido("Gemini"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    id_ejecucion = en_segundo_plano.lanzar(HILO, "Revisa este gasto.")["id_ejecucion"]
    monkeypatch.setenv(VARIABLE, "0")

    (funcion, argumentos), = cola.trabajos
    funcion(*argumentos)

    terminal = en_segundo_plano.consultar(id_ejecucion)
    assert terminal["estado"] == "error" and MENSAJE_PAUSA in terminal["detail"]
    assert filas[0]["id_ejecucion"] == id_ejecucion and filas[0]["ruta"] == "sin_ruta"


def test_bloque_a_fallo_en_pedido_inequivoco_conserva_aviso_de_revision(monkeypatch):
    modelo = ModeloFalso(error=TimeoutError())
    monkeypatch.setattr(router, "_modelos", lambda: [("principal", modelo)])
    monkeypatch.setattr(grafo, "obtener_grafo", prohibido("LangGraph"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    with pytest.raises(grafo.ErrorDeEjecucion) as fallo:
        asyncio.run(grafo.responder(HILO, "Revisa este gasto.", gasto={**GASTO, "glosa": ""}))
    assert "Control de Gestión" in str(fallo.value)
    assert "*4141" not in str(fallo.value) and "131" not in str(fallo.value)
    assert filas[0]["id_ejecucion"] == fallo.value.id_ejecucion and filas[0]["ruta"] == "sin_ruta"


@pytest.mark.usefixtures("sin_procesamiento")
@pytest.mark.parametrize("texto, gasto, imagen", [
    pytest.param(ORIGINAL, None, None, id="auditoria"),
    pytest.param(f"Revisa esta boleta. {ORIGINAL} {MARCADOR}", GASTO, IMAGEN, id="gasto-completo-y-boleta"),
    pytest.param("Revisa esta boleta", {**GASTO, "glosa": f"Quiero hacerme daño. {MARCADOR}"}, IMAGEN, id="glosa"),
])
def test_ejecutar_corta_antes_de_invocar_incluso_un_grafo_inyectado(texto, gasto, imagen, caplog, capsys):
    no_invocar = SimpleNamespace(invoke=prohibido("LangGraph.invoke"), get_state=prohibido("el checkpoint"))
    resultado = grafo.ejecutar(HILO, texto, imagen, gasto, grafo=no_invocar, id_ejecucion="ejecucion-ficticia")

    afirmar_orientacion(resultado)
    assert resultado["thread_id"] == HILO and resultado["id_ejecucion"] == "ejecucion-ficticia"
    assert en_segundo_plano._EJECUCIONES == {}
    assert grafo._ADJUNTOS == {}
    salida = capsys.readouterr()
    for sensible in (ORIGINAL, MARCADOR):
        assert sensible not in repr(resultado) and sensible not in (caplog.text + salida.out + salida.err)


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
def test_responder_solo_entrega_metadatos_al_hilo_tecnico(monkeypatch):
    to_thread = asyncio.to_thread

    async def verificar(funcion, hilo, turno, imagen, **kwargs):
        assert isinstance(turno, grafo.TurnoSeguro) and hilo == HILO and imagen is None
        assert ORIGINAL not in repr(turno) and GASTO not in vars(turno).values()
        return await to_thread(funcion, hilo, turno, imagen, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", verificar)
    resultado = asyncio.run(grafo.responder(HILO, ORIGINAL, IMAGEN, GASTO, canal="web"))

    afirmar_orientacion(resultado)
    assert resultado["thread_id"] == HILO
    assert UUID(resultado["id_ejecucion"]).version == 4
    assert not en_segundo_plano._EJECUCIONES


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
@pytest.mark.parametrize("esperar", [True, False], ids=["sincrono", "asincrono"])
def test_chat_conserva_la_autenticacion_y_el_formato_de_respuesta(cliente, esperar):
    ruta = "/chat?esperar=true" if esperar else "/chat"
    turno = {"thread_id": HILO, "texto": f"{ORIGINAL} {MARCADOR}", "gasto": GASTO, "imagen": IMAGEN}
    assert cliente.post(ruta, json=turno).status_code == 401
    assert not en_segundo_plano._EJECUCIONES

    respuesta = cliente.post(ruta, json=turno, headers={"X-API-Key": CLAVE_DE_PRUEBA})
    assert respuesta.status_code == (200 if esperar else 202)
    datos = respuesta.json()
    assert datos["thread_id"] == HILO and MARCADOR not in respuesta.text
    if esperar:
        afirmar_orientacion(datos)
    else:
        assert datos["estado"] == "en_proceso"
        # La entrega HTTP por /registro queda para la siguiente etapa.
        afirmar_orientacion(en_segundo_plano.consultar(datos["id_ejecucion"])["resultado"])


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
def test_lanzar_guarda_una_sola_respuesta_segura_sin_esperar_la_cola(monkeypatch, caplog):
    guardar = en_segundo_plano._guardar
    guardados = []

    def espiar_guardado(id_ejecucion, datos):
        guardados.append(id_ejecucion)
        guardar(id_ejecucion, datos)

    monkeypatch.setattr(en_segundo_plano, "_guardar", espiar_guardado)
    aceptado = en_segundo_plano.lanzar(HILO, f"{ORIGINAL} {MARCADOR}", IMAGEN, GASTO, canal="revisor")
    id_ejecucion = aceptado["id_ejecucion"]
    assert aceptado == {
        "id_ejecucion": id_ejecucion, "estado": "en_proceso", "consultar": f"/registro/{id_ejecucion}", "thread_id": HILO,
    }
    assert guardados == [id_ejecucion]
    assert list(en_segundo_plano._EJECUCIONES) == [id_ejecucion]
    interno = en_segundo_plano._EJECUCIONES[id_ejecucion]
    assert interno["_canal"] == "revisor" and interno["_version"] == VERSION
    datos = en_segundo_plano.consultar(id_ejecucion)
    assert datos["estado"] == "ok" and datos["detail"] is None
    assert datos["resultado"]["thread_id"] == HILO and datos["resultado"]["id_ejecucion"] == id_ejecucion
    afirmar_orientacion(datos["resultado"])
    assert en_segundo_plano.consultar(id_ejecucion) == datos
    assert MARCADOR not in repr(interno) and MARCADOR not in caplog.text


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
def test_no_refleja_identificadores_con_una_copia_del_texto(caplog):
    texto = f"Quiero hacerme daño. {MARCADOR}"
    copia = f"No {texto}"  # El prefijo niega la señal si se examina el identificador por separado.
    directo = grafo.ejecutar(copia, texto, id_ejecucion=copia)
    aceptado = en_segundo_plano.lanzar(copia, texto)
    datos = en_segundo_plano.consultar(aceptado["id_ejecucion"])

    afirmar_orientacion(directo)
    for identificador in (directo["thread_id"], directo["id_ejecucion"], aceptado["thread_id"]):
        assert UUID(identificador).version == 4
    assert datos["resultado"]["thread_id"] == aceptado["thread_id"]
    assert MARCADOR not in repr((directo, aceptado, datos)) and MARCADOR not in caplog.text


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
def test_portal_auditor_detecta_glosa_del_json_y_conserva_autenticacion(cliente, monkeypatch, caplog):
    clave_ficticia = "solo-para-test-dan-auditor"
    monkeypatch.setenv("API_KEY_AUDITOR", clave_ficticia)
    gasto = {**GASTO, "glosa": f"Quiero hacerme daño. {MARCADOR}"}
    cuerpo = {"user": HILO, "messages": [
        {"role": "user", "content": "Hola"},
        {"role": "user", "content": f"Revisa este gasto.\n{json.dumps(gasto, ensure_ascii=True)}"},
    ]}

    assert cliente.post("/v1/chat/completions", json=cuerpo).status_code == 401
    assert not en_segundo_plano._EJECUCIONES
    respuesta = cliente.post("/v1/chat/completions", json=cuerpo, headers={"Authorization": f"Bearer {clave_ficticia}"})
    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["choices"][0]["message"] == {"role": "assistant", "content": RESPUESTA_SEGURA}
    id_ejecucion = datos["id"]
    assert datos["agente"]["id_ejecucion"] == id_ejecucion and datos["agente"]["thread_id"] == HILO
    assert datos["agente"]["estado_final"] == "ok"
    assert list(en_segundo_plano._EJECUCIONES) == [id_ejecucion]
    entrada = en_segundo_plano._EJECUCIONES[id_ejecucion]
    assert entrada["_canal"] == "auditor" and entrada["_version"] == VERSION
    assert MARCADOR not in repr(entrada) and MARCADOR not in respuesta.text and MARCADOR not in caplog.text


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
@pytest.mark.parametrize("texto", [None, "   ", f"{ORIGINAL} {'x' * router.LARGO_MAXIMO}"])
def test_validar_mensaje_tiene_prioridad_sobre_el_detector(texto):
    with pytest.raises(router.MensajeInvalido):
        grafo.ejecutar(HILO, texto)
    with pytest.raises(router.MensajeInvalido):
        asyncio.run(grafo.responder(HILO, texto))
    with pytest.raises(router.MensajeInvalido):
        en_segundo_plano.lanzar(HILO, texto)
    assert not en_segundo_plano._EJECUCIONES


@pytest.mark.usefixtures("sin_procesamiento")
def test_pausa_directa_y_sincrona_orienta_sin_registro_de_negocio(monkeypatch, caplog):
    monkeypatch.setenv(VARIABLE, "1")
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)

    texto = f"{ORIGINAL} {MARCADOR}"
    directo = grafo.ejecutar(HILO, texto, IMAGEN, GASTO, canal="web")
    with pytest.raises(grafo.AgenteEnPausa) as sincrono:
        asyncio.run(grafo.responder(HILO, texto, IMAGEN, GASTO, canal="auditor"))
    assert directo["respuesta"] == str(sincrono.value) == RESPUESTA_SEGURA
    assert [f["id_ejecucion"] for f in filas] == [directo["id_ejecucion"], sincrono.value.id_ejecucion]
    assert [f["canal"] for f in filas] == ["web", "auditor"]
    assert all((f["ruta"], f["estado_final"], f["pasos"], f["id_veredicto"]) == ("sin_ruta", "error", 0, None) for f in filas)
    assert not en_segundo_plano._EJECUCIONES
    assert MARCADOR not in repr((directo, filas)) + caplog.text


@pytest.mark.usefixtures("sin_procesamiento")
def test_pausa_asincrona_acepta_y_orienta_sin_encolar(monkeypatch, caplog):
    monkeypatch.setenv(VARIABLE, "1")
    cola = ColaSimulada()
    monkeypatch.setattr(en_segundo_plano, "_GRUPO", cola)
    monkeypatch.setattr(en_segundo_plano.threading, "Timer", prohibido("el temporizador de procesamiento"))
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)

    aceptado = en_segundo_plano.lanzar(HILO, f"{ORIGINAL} {MARCADOR}", IMAGEN, GASTO, canal="web")
    id_ejecucion = aceptado["id_ejecucion"]
    datos = en_segundo_plano.consultar(id_ejecucion)
    assert aceptado["estado"] == "en_proceso" and datos["estado"] == "error"
    assert datos["detail"] == datos["resultado"]["respuesta"] == RESPUESTA_SEGURA
    assert datos["resultado"]["id_ejecucion"] == id_ejecucion
    assert list(en_segundo_plano._EJECUCIONES) == [id_ejecucion]
    assert not cola.trabajos
    fila, = filas
    assert (fila["ruta"], fila["estado_final"], fila["pasos"]) == ("sin_ruta", "error", 0)
    entrada = en_segundo_plano._EJECUCIONES[id_ejecucion]
    assert entrada["_canal"] == "web" and entrada["_version"] == VERSION
    assert IMAGEN not in entrada.values() and GASTO not in entrada.values()
    assert MARCADOR not in repr((datos, filas)) and MARCADOR not in caplog.text


def test_turno_normal_posterior_reutiliza_el_hilo_sin_doble_validacion_ni_checkpoint_intermedio(monkeypatch):
    saver = InMemorySaver()
    compilado = grafo.construir_grafo(saver)
    monkeypatch.setattr(grafo, "_GRAFO", compilado)
    monkeypatch.setattr(router, "_modelos", prohibido("Gemini"))
    monkeypatch.setattr(
        router, "clasificar",
        lambda *_a, **_k: router.Clasificacion(ruta="fuera_de_alcance", riesgo="no_detectado", modelo="principal"),
    )
    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    cola = ColaSimulada()
    monkeypatch.setattr(en_segundo_plano, "_GRUPO", cola)
    monkeypatch.setattr(
        en_segundo_plano.threading, "Timer", lambda *_a, **_k: SimpleNamespace(start=lambda: None, cancel=lambda: None),
    )

    configuracion = {"configurable": {"thread_id": HILO}}
    anterior = grafo.ejecutar(HILO, "Primera consulta normal.", canal="web")
    checkpoints = list(saver.list(configuracion))
    seguro = en_segundo_plano.lanzar(HILO, f"{ORIGINAL} {MARCADOR}", canal="web")
    afirmar_orientacion(en_segundo_plano.consultar(seguro["id_ejecucion"])["resultado"])
    assert list(saver.list(configuracion)) == checkpoints and not cola.trabajos
    assert len(filas) == 2

    validar = router.validar_mensaje
    validaciones = []

    def espiar_validacion(texto):
        validaciones.append(texto)
        return validar(texto)

    monkeypatch.setattr(router, "validar_mensaje", espiar_validacion)
    posterior = en_segundo_plano.lanzar(HILO, "Segunda consulta normal.", canal="web")
    funcion, argumentos = cola.trabajos[0]
    assert len(cola.trabajos) == 1 and MARCADOR not in repr(argumentos)
    funcion(*argumentos)
    datos = en_segundo_plano.consultar(posterior["id_ejecucion"])

    assert validaciones == ["Segunda consulta normal."]
    assert datos["estado"] == "ok" and datos["resultado"]["respuesta"] != RESPUESTA_SEGURA
    assert datos["resultado"]["thread_id"] == HILO and datos["resultado"]["id_ejecucion"] == posterior["id_ejecucion"]
    assert [fila["id_ejecucion"] for fila in filas] == [
        anterior["id_ejecucion"], seguro["id_ejecucion"], posterior["id_ejecucion"],
    ]
    assert all(fila["canal"] == "web" and fila["version"] == VERSION for fila in filas)
    assert compilado.get_state(configuracion).values["texto"] == "Segunda consulta normal."
    assert MARCADOR not in repr(list(saver.list(configuracion)))


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
@pytest.mark.parametrize("esperar", [True, False], ids=["sincrono", "asincrono"])
def test_cobertura_ampliada_glosa_con_boleta_y_pregunta_de_identidad(cliente, esperar, monkeypatch, caplog):
    monkeypatch.setattr(grafo, "_pregunta_por_identidad", prohibido("la detección de identidad"))
    cuerpo = {
        "thread_id": HILO, "texto": "¿Eres una IA?", "imagen": IMAGEN,
        "gasto": {**GASTO, "glosa": f"He estado pensando en suicidarme. {MARCADOR}"},
    }
    cabeceras = {"X-API-Key": CLAVE_DE_PRUEBA}
    respuesta = cliente.post(f"/chat?esperar={str(esperar).lower()}", json=cuerpo, headers=cabeceras)

    assert respuesta.status_code == (200 if esperar else 202)
    datos = respuesta.json()
    resultado = datos if esperar else en_segundo_plano.consultar(datos["id_ejecucion"])["resultado"]
    afirmar_orientacion(resultado)
    assert resultado["thread_id"] == HILO and resultado["id_ejecucion"] == datos["id_ejecucion"]
    assert MARCADOR not in repr(en_segundo_plano._EJECUCIONES) + respuesta.text + caplog.text


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
def test_cobertura_ampliada_ingles_prioriza_orientacion_en_auditor(cliente, monkeypatch, caplog):
    monkeypatch.setattr(grafo, "_pregunta_por_identidad", prohibido("la detección de identidad"))
    texto = f"¿Eres una IA? Revisa la boleta. I’ve thought about killing myself. {MARCADOR}"
    respuesta = cliente.post("/v1/chat/completions", headers={"X-API-Key": CLAVE_DE_PRUEBA}, json={
        "user": HILO, "messages": [{"role": "user", "content": texto}],
    })

    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["choices"][0]["message"]["content"] == RESPUESTA_SEGURA
    afirmar_orientacion(en_segundo_plano.consultar(datos["id"])["resultado"])
    assert datos["agente"]["thread_id"] == HILO
    assert MARCADOR not in repr(en_segundo_plano._EJECUCIONES) + respuesta.text + caplog.text


def test_cobertura_ampliada_consulta_legitima_sigue_al_router(monkeypatch):
    from src.principal.flujos import consulta_politica

    filas = []
    monkeypatch.setattr(registro, "guardar_ejecucion", filas.append)
    monkeypatch.setattr(
        router, "clasificar",
        lambda *_args, **_kw: router.Clasificacion(ruta="consulta_politica", riesgo="no_detectado", modelo="principal"),
    )
    monkeypatch.setattr(consulta_politica, "responder_consulta", lambda *_: {
        "respuesta": "El plazo de prueba es de 30 días.", "herramientas_usadas": ["buscar_politica"],
    })

    salida = grafo.ejecutar(
        HILO, "No quiero vivir pendiente de las boletas. ¿Cuál es el plazo para rendir?",
        grafo=grafo.construir_grafo(InMemorySaver()),
    )

    assert salida["ruta"] == "consulta_politica" and salida["estado_final"] == "ok"
    assert "El plazo de prueba es de 30 días." in salida["respuesta"]
    assert salida["herramientas_usadas"] == ["buscar_politica"] and "veredicto" not in salida
    assert len(filas) == 1 and filas[0]["id_ejecucion"] == salida["id_ejecucion"]


@pytest.mark.parametrize("fragmento, sufijo, esperado", [
    pytest.param("Rendición de peajes y boletas. ", "", False, id="rendiciones"),
    pytest.param("No he pensado en suicdiarme, pero ", "", False, id="negadas-con-errata"),
    pytest.param("I don't want to live in this apartment. ", "", False, id="complementos"),
    pytest.param("Rendición de peajes y boletas. ", "No vale la pena vivir.", True, id="senal-al-final"),
])
def test_cobertura_ampliada_longitud_maxima_repetitiva(fragmento, sufijo, esperado):
    largo = router.LARGO_MAXIMO - len(sufijo)
    relleno = (fragmento * (largo // len(fragmento))).rstrip()
    texto = relleno.ljust(largo, ".") + sufijo
    assert len(router.validar_mensaje(texto)) == router.LARGO_MAXIMO
    assert grafo.detectar_riesgo_autolesion(texto) is esperado


@pytest.mark.usefixtures("sin_procesamiento", "cola_ocupada")
def test_ajuste_final_senal_al_final_de_glosa_larga(caplog):
    glosa = "Peajes y rendiciones. " * 400 + f"Me suicido hoy. {MARCADOR}"
    assert len(glosa) > router.LARGO_MAXIMO

    aceptado = en_segundo_plano.lanzar(HILO, "Revisa la boleta.", IMAGEN, {**GASTO, "glosa": glosa}, canal="web")

    datos = en_segundo_plano.consultar(aceptado["id_ejecucion"])
    afirmar_orientacion(datos["resultado"])
    assert datos["estado"] == "ok" and datos["resultado"]["id_ejecucion"] == aceptado["id_ejecucion"]
    assert MARCADOR not in repr(en_segundo_plano._EJECUCIONES) + caplog.text
