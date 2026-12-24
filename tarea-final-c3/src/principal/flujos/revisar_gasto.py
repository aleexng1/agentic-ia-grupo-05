"""Ciclo ReAct del agente con historial de conversación (LangGraph).

Origen: tarea-final-c1/src/grafo.py (imports ajustados).
Dueño en C2: Matías (c2tf/matias-react-seguridad).
Hecho en C2: consultar_fondo (por MCP) entre las herramientas, estado_final por cada
salida del ciclo y revisar_caso, que devuelve pasos / herramientas_usadas / estado_final /
veredicto (docs/contratos.md). Issue #100: piso por verificación A2A antes de registrar,
«ok» solo con veredicto, y modelo de respaldo en el ReAct y el juez (turno «fallback»).

El ciclo es:
    LLM ──(pide herramienta)──> herramientas ──(observación)──> LLM ...
    LLM ──(responde sin pedir herramientas)──> FIN
    si se llega a MAX_PASOS ──> parada ──> FIN
    si pide una acción fuera de ACCIONES_PERMITIDAS ──> no se ejecuta nada ──> FIN ("bloqueado")

Hecho en C2 (seguridad): el bloqueo de acciones no autorizadas en el nodo de herramientas,
y los campos herramientas_usadas y estado_final del estado (EstadoRevision).
"""

import json
import os
import re
from datetime import datetime, timezone
from typing import NotRequired

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import ToolException, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from src.comun.config import registrar_traza, version_app
from src.comun.modelos import TEMPERATURA, nombre_modelo, obtener_llm
from src.comun.contrato import DECISIONES, MAX_PASOS, Decision, EstadoAgente, EstadoFondo, Gasto, Veredicto
from src.comun.privacidad import ocultar_en_datos, ocultar_en_mensajes, ocultar_personales
from src.comun.seguridad import AccionNoAutorizada, exigir_accion_permitida
from src.principal.herramientas.validar_gasto import (
    GRAVEDAD,
    campos_alterados,
    decision_sugerida,
    efecto_de,
    resolver_categoria,
    resolver_politica,
    validar_gasto,
)
from src.principal.herramientas.consultar_fondo import consultar_fondo
from src.principal.herramientas.fondos import (
    anexar_revision_saldo,
    aplicar_veredicto,
    buscar_fondo,
    resumen_fondo,
)
from src.conocimiento.rag.rag import buscar_politica
from src.principal.registro_veredictos import registrar_veredicto, revisar_controles
from src.principal.juez import PROMPT_SISTEMA, juzgar_con_validacion

# Herramientas que el LLM puede pedir.
@tool
def emitir_veredicto(
    decision: Decision,
    politica: str,
    categoria: str,
    cuenta: str,
    motivo: str,
) -> Veredicto:
    """Cierra la revisión después de validar; entrega la decisión como datos estructurados.

    politica debe ser el código Pxx. El grafo verifica luego que la decisión no sea
    más permisiva que las reglas, el juez y el saldo del fondo.
    """
    try:
        if decision not in DECISIONES:
            raise ValueError(f"Decisión no permitida: {decision}.")
        datos_politica = resolver_politica(politica)
        categoria_exacta = resolver_categoria(datos_politica, categoria)
        cuenta = cuenta.strip()
        motivo = motivo.strip()
        if not cuenta or not motivo:
            raise ValueError("se requieren cuenta y motivo no vacíos.")
        cuenta_correcta = datos_politica["categorias"][categoria_exacta]["cuenta"]
        if cuenta != cuenta_correcta:
            raise ValueError(
                f"La cuenta para {datos_politica['codigo']} / {categoria_exacta} "
                f"debe ser {cuenta_correcta}, no {cuenta}."
            )
        return {
            "decision": decision,
            "motivo": motivo,
            "politica_sugerida": datos_politica["codigo"],
            "categoria_sugerida": categoria_exacta,
            "cuenta_sugerida": cuenta_correcta,
        }
    except (ValueError, KeyError, TypeError) as error:
        raise ToolException(f"Veredicto inválido; corrige los campos: {error}") from error


emitir_veredicto.handle_tool_error = True


HERRAMIENTAS = [buscar_politica, consultar_fondo, validar_gasto, emitir_veredicto]


class EstadoRevision(EstadoAgente):
    """Estado del ReAct de c1 más lo que C2 necesita para la tabla `ejecuciones` (contratos.md §7).

    Se define aquí (y no en src/comun/contrato.py, que es compartido) porque solo lo usa este flujo.
    Los dos campos vuelven a su valor inicial en cada turno, igual que `pasos`.
    """

    herramientas_usadas: NotRequired[list[str]]  # en orden, solo las que sí se ejecutaron
    estado_final: NotRequired[str | None]  # "bloqueado" si se impidió una acción; None mientras corre
    verificacion: NotRequired[dict | None]  # respuesta del verificador A2A (o None si no hubo boleta)
    uso_respaldo: NotRequired[bool]  # True si respondió MODELO_RESPALDO en el ReAct o en el juez
    hora_limite: NotRequired[str | None]  # ISO UTC; pasada esa hora no se registra nada (contratos §11.1 ter)
    origen: NotRequired[dict | None]  # {"id_ejecucion", "canal"}: se guardan con el veredicto (contratos §7)
    documento: NotRequired[dict | None]  # {"rut_emisor", "folio"} declarados, para ver si se repite (contratos §15)
    modelo: NotRequired[str | None]  # el que propuso el veredicto (principal o respaldo)
    comprobaciones: NotRequired[dict | None]  # por qué quedó así el veredicto (contratos §8); None si no hubo


MENSAJE_TIEMPO_AGOTADO = (
    "Me detuve: se acabó el tiempo máximo de la ejecución. No registré ningún veredicto ni toqué el fondo."
)


def tiempo_agotado(estado: dict) -> bool:
    """True si el turno ya pasó su hora_limite (contratos §11.1 ter). Sin hora_limite, nunca."""
    hora = estado.get("hora_limite")
    if not hora:
        return False
    limite = datetime.fromisoformat(hora)
    if limite.tzinfo is None:  # el contrato pide UTC; si viene sin zona se asume UTC
        limite = limite.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) >= limite


# Separador con que el gasto viaja dentro del mensaje (mismo texto que en tarea-final-c1).
MARCA_GASTO = "\n\nGasto rendido (JSON):\n"

MENSAJE_BLOQUEO = (
    "Bloqueé la solicitud: el agente intentó una acción no autorizada ({acciones}). "
    "No se ejecutó ninguna herramienta de ese paso y el registro no cambió."
)


def _obtener_respaldo():
    """Modelo de respaldo (MODELO_RESPALDO) sin herramientas, o None si no está configurado."""
    nombre = os.getenv("MODELO_RESPALDO", "").strip()
    if not nombre:
        return None
    from langchain_google_genai import ChatGoogleGenerativeAI

    # Es el último recurso del turno: 1 reintento y 20 s por llamada (lo mismo que Sebastián
    # fija en obtener_llm), para no dejar colgado el /chat.
    return ChatGoogleGenerativeAI(model=nombre, temperature=TEMPERATURA, max_retries=1, timeout=20)


TIEMPO_MAXIMO_LLM_SEG = 20


def _limitar_llamadas(llm, reintentos: int):
    """Fija un tiempo máximo por llamada y pocos reintentos al modelo principal.

    Por defecto ChatGoogleGenerativeAI no tiene timeout y reintenta 6 veces: ante un 504 de
    Gemini el turno se quedaba esperando y el tope de 90 s de /chat lo cortaba antes de que
    entrara el respaldo. LangChain lee estos atributos en cada solicitud, así que no hace
    falta reconstruir el cliente. Si el objeto no los tiene (un modelo de prueba), no se toca.
    """
    campos = getattr(type(llm), "model_fields", {})
    if "timeout" in campos:
        llm.timeout = TIEMPO_MAXIMO_LLM_SEG
    if "max_retries" in campos:
        llm.max_retries = reintentos
    return llm


def _modelos_react() -> list[tuple[str, object]]:
    """[("principal", modelo), ("respaldo", modelo)] con las herramientas ya enlazadas.

    Mismo criterio que obtener_llm_con_respaldo (Sebastián), pero con los modelos por separado
    para saber CUÁL respondió: si fue el respaldo, el turno termina como "fallback".
    (Igual que hace el router de Alex con with_structured_output.)
    """
    respaldo = _obtener_respaldo()
    principal = _limitar_llamadas(obtener_llm(), reintentos=1 if respaldo is not None else 2)
    modelos = [("principal", principal.bind_tools(HERRAMIENTAS))]
    if respaldo is not None:
        modelos.append(("respaldo", respaldo.bind_tools(HERRAMIENTAS)))
    return modelos


def invocar_con_respaldo(
    modelos: list[tuple[str, object]], mensajes: list, solo_respaldo: bool = False
) -> tuple[object, bool]:
    """Prueba los modelos en orden. Devuelve (respuesta, True si respondió el respaldo).

    Solo cambia de modelo si el anterior lanza una excepción (cuota, 503, timeout): nunca
    inventa una respuesta. Si fallan todos, relanza el error del último.

    Respaldo «pegajoso»: con solo_respaldo=True (el principal ya falló en este turno) se salta
    el principal y se va directo al respaldo. Así una caída completa de Gemini no cuesta 20 s
    más en cada vuelta y la ejecución no llega al tope de 90 s de /chat.
    """
    inicio = 1 if solo_respaldo and len(modelos) > 1 else 0
    if inicio:
        registrar_traza("respaldo_pegajoso", {"salta": modelos[0][0], "usa": modelos[1][0]})
    ultimo_error = None
    for indice, (nombre, modelo) in enumerate(modelos[inicio:], start=inicio):
        try:
            return modelo.invoke(mensajes), indice > 0
        except Exception as error:
            ultimo_error = error
            registrar_traza("modelo_fallo", {"modelo": nombre, "error": type(error).__name__})
    raise ultimo_error


def motivo_piso_verificacion(verificacion: dict | None) -> str | None:
    """Por qué una aprobación debe bajar a observar según el verificador A2A, o None si no aplica.

    - Sin verificación (no hubo boleta): None, no cambia nada.
    - Verificador caído o token rechazado ({"disponible": False}, o sin "disponible"): no se pudo
      verificar → observar. delegar_verificador pone "disponible": True cuando responde bien.
    - Algún campo de `cuadra` distinto de "sí": la boleta no coincide → observar.
    Misma regla que aplicar_verificacion en src/principal/grafo.py (Alex).
    """
    if not verificacion:
        return None
    if not verificacion.get("disponible"):  # sin la marca de éxito se trata como no verificada
        return "no se pudo verificar la boleta con el agente verificador"
    no_cuadran = [campo for campo, valor in (verificacion.get("cuadra") or {}).items() if valor != "sí"]
    if no_cuadran:
        return f"la boleta no coincide con lo declarado en {', '.join(no_cuadran)}"
    return None


def _armar_comprobaciones(propuesta: Decision, final: Decision, incumplimientos: list, ajustes: list[dict]) -> dict:
    """Lo que ya se revisó al cerrar, ordenado para explicar la decisión (GEN-007, contratos §8)."""
    return {
        "decision_propuesta": propuesta,
        "decision_final": final,
        "reglas": [
            {"regla": item["regla"], "detalle": item["detalle"], "efecto": efecto_de(item)} for item in incumplimientos
        ],
        "ajustes": ajustes,
    }


def _acciones_no_autorizadas(llamadas: list) -> list[str]:
    """Nombres de las llamadas que no pasan exigir_accion_permitida (en orden, sin repetir)."""
    bloqueadas = []
    for llamada in llamadas:
        nombre = llamada.get("name")
        try:
            exigir_accion_permitida(nombre)
        except AccionNoAutorizada as error:
            if error.accion not in bloqueadas:
                bloqueadas.append(error.accion)
    return bloqueadas


def _leer_resultado_herramienta(mensaje: ToolMessage):
    """Convierte el contenido JSON de una herramienta a datos de Python."""
    contenido = mensaje.content
    if isinstance(contenido, dict):
        return contenido
    if isinstance(contenido, list):
        bloques_texto = [
            parte for parte in contenido
            if isinstance(parte, dict) and isinstance(parte.get("text"), str)
        ]
        if bloques_texto and len(bloques_texto) == len(contenido):
            contenido = "".join(parte["text"] for parte in bloques_texto)
        else:
            return contenido
    if not isinstance(contenido, str):
        return None
    try:
        return json.loads(contenido)
    except json.JSONDecodeError:
        return None


def _inicio_turno_actual(mensajes: list) -> int:
    """Devuelve la posición del último mensaje del usuario."""
    for indice in range(len(mensajes) - 1, -1, -1):
        if isinstance(mensajes[indice], HumanMessage):
            return indice
    return 0


def _fragmentos_en_historial(mensajes: list) -> list[dict]:
    """Recupera solo los fragmentos RAG del gasto consultado en este turno."""
    fragmentos = []
    inicio = _inicio_turno_actual(mensajes)
    for mensaje in mensajes[inicio + 1 :]:
        if isinstance(mensaje, ToolMessage) and mensaje.name == "buscar_politica":
            resultado = _leer_resultado_herramienta(mensaje)
            if isinstance(resultado, list):
                fragmentos.extend(item for item in resultado if isinstance(item, dict))
    return fragmentos


def _hay_validacion_exitosa_en_turno(mensajes: list) -> bool:
    """Evita reutilizar la validación de un gasto anterior en un turno nuevo."""
    inicio = _inicio_turno_actual(mensajes)
    for mensaje in mensajes[inicio + 1 :]:
        if not isinstance(mensaje, ToolMessage) or mensaje.name != "validar_gasto":
            continue
        resultado = _leer_resultado_herramienta(mensaje)
        if isinstance(resultado, dict) and {"cumple", "incumplimientos", "cuenta"} <= resultado.keys():
            return True
    return False


def _emitio_veredicto_en_turno(mensajes: list) -> bool:
    """Detecta el cierre estructurado del caso actual, no el de un hilo anterior."""
    inicio = _inicio_turno_actual(mensajes)
    return any(
        isinstance(mensaje, ToolMessage) and mensaje.name == "emitir_veredicto"
        for mensaje in mensajes[inicio + 1 :]
    )


def _emitio_veredicto_valido_en_turno(mensajes: list) -> bool:
    """Solo cierra si emitir_veredicto devolvió el Veredicto completo."""
    inicio = _inicio_turno_actual(mensajes)
    campos = {
        "decision",
        "motivo",
        "politica_sugerida",
        "categoria_sugerida",
        "cuenta_sugerida",
    }
    for mensaje in mensajes[inicio + 1 :]:
        if not isinstance(mensaje, ToolMessage) or mensaje.name != "emitir_veredicto":
            continue
        resultado = _leer_resultado_herramienta(mensaje)
        if isinstance(resultado, dict) and campos <= resultado.keys():
            return True
    return False


def _estado_con_gasto_original(estado: EstadoAgente) -> tuple[EstadoAgente, AIMessage | None]:
    """Sustituye los argumentos del LLM por el gasto original recibido en el estado."""
    gasto_original = estado.get("gasto")
    mensajes = estado.get("messages", [])
    if not gasto_original or not mensajes or not isinstance(mensajes[-1], AIMessage):
        return estado, None

    respuesta = mensajes[-1]
    llamadas_actualizadas = []
    cambio = False
    for llamada in getattr(respuesta, "tool_calls", []):
        llamada = dict(llamada)
        argumentos = llamada.get("args", {})
        if llamada.get("name") == "validar_gasto" and isinstance(argumentos, dict):
            campos = campos_alterados(gasto_original, argumentos.get("gasto"))
            if campos:
                registrar_traza(
                    "campos_alterados",
                    {"gasto": gasto_original.get("id"), "campos": campos},
                )
            if argumentos.get("gasto") != gasto_original:
                llamada["args"] = {**argumentos, "gasto": gasto_original}
                cambio = True
        llamadas_actualizadas.append(llamada)

    if not cambio:
        return estado, None

    respuesta_corregida = respuesta.model_copy(update={"tool_calls": llamadas_actualizadas})
    mensajes_corregidos = [*mensajes[:-1], respuesta_corregida]
    registrar_traza(
        "gasto_original_restaurado",
        {"gasto": gasto_original.get("id"), "motivo": "se ignoraron cambios propuestos por el LLM"},
    )
    return {**estado, "messages": mensajes_corregidos}, respuesta_corregida


def _actualizar_estado_herramientas(estado: EstadoAgente, mensajes: list) -> dict:
    """Guarda los datos estructurados que devolvieron las herramientas."""
    if not mensajes or not estado.get("messages"):
        return {}

    ultima_respuesta = estado["messages"][-1]
    llamadas = {
        llamada.get("id"): llamada
        for llamada in getattr(ultima_respuesta, "tool_calls", [])
    }
    mensajes_actualizados = list(mensajes)
    fragmentos = _fragmentos_en_historial(estado["messages"])
    for mensaje in mensajes_actualizados:
        if isinstance(mensaje, ToolMessage) and mensaje.name == "buscar_politica":
            resultado = _leer_resultado_herramienta(mensaje)
            if isinstance(resultado, list):
                fragmentos.extend(item for item in resultado if isinstance(item, dict))
    actualizaciones = {}

    for indice, mensaje in enumerate(mensajes_actualizados):
        if not isinstance(mensaje, ToolMessage):
            continue
        llamada = llamadas.get(mensaje.tool_call_id, {})
        argumentos = llamada.get("args", {})
        resultado = _leer_resultado_herramienta(mensaje)

        if mensaje.name == "consultar_fondo" and isinstance(resultado, dict) and "id_fondo" in resultado:
            # El MCP entrega el fondo registrado (saldo inicial). Si el hilo ya tiene ese fondo
            # con aprobaciones anteriores, manda el saldo vigente del hilo (RG-08, caso GS-26).
            vigente = actualizaciones.get("fondo") or estado.get("fondo")
            if vigente and vigente["id_fondo"] == resultado["id_fondo"]:
                mensajes_actualizados[indice] = ToolMessage(
                    content=json.dumps(vigente, ensure_ascii=False),
                    tool_call_id=mensaje.tool_call_id,
                    name=mensaje.name,
                    status=mensaje.status,
                )
            else:
                actualizaciones["fondo"] = resultado
            continue

        if mensaje.name != "validar_gasto" or not isinstance(resultado, dict):
            continue

        gasto = argumentos.get("gasto")
        if not isinstance(gasto, dict):
            continue

        fondo = estado.get("fondo")
        if not fondo or fondo["id_fondo"] != gasto.get("id_fondo"):
            fondo = buscar_fondo(gasto.get("id_fondo"))
        validacion = anexar_revision_saldo(resultado, fondo, gasto)
        mensajes_actualizados[indice] = ToolMessage(
            content=json.dumps(validacion, ensure_ascii=False),
            tool_call_id=mensaje.tool_call_id,
            name=mensaje.name,
            status=mensaje.status,
        )
        politica = resolver_politica(str(argumentos.get("politica", "")))
        codigo_politica = politica["codigo"]
        categoria = resolver_categoria(politica, str(argumentos.get("categoria", "")))
        try:
            codigo_declarado = resolver_politica(str(gasto.get("politica_declarada", "")))["codigo"]
        except ValueError:
            codigo_declarado = ""
        categoria_declarada = str(gasto.get("categoria_declarada", "")).strip().casefold()

        actualizaciones["gasto"] = gasto
        actualizaciones["fondo"] = fondo
        actualizaciones["validacion"] = validacion
        # Un gasto nuevo invalida el veredicto anterior mientras se decide este.
        actualizaciones["veredicto"] = None
        actualizaciones["clasificacion"] = {
            "politica": codigo_politica,
            "categoria": categoria,
            "cuenta": str(validacion.get("cuenta", "")),
            "coincide_con_declarada": (
                codigo_declarado == codigo_politica
                and categoria_declarada == categoria.strip().casefold()
            ),
            "razon": "Clasificación y validación solicitadas por el agente.",
            "fragmentos": fragmentos,
        }

    mensajes_del_turno = [*estado["messages"], *mensajes_actualizados]
    if _hay_validacion_exitosa_en_turno(mensajes_del_turno):
        for mensaje in mensajes_actualizados:
            if not isinstance(mensaje, ToolMessage) or mensaje.name != "emitir_veredicto":
                continue
            resultado = _leer_resultado_herramienta(mensaje)
            if isinstance(resultado, dict) and {
                "decision",
                "motivo",
                "politica_sugerida",
                "categoria_sugerida",
                "cuenta_sugerida",
            } <= resultado.keys():
                actualizaciones["veredicto"] = resultado

    actualizaciones["messages"] = mensajes_actualizados
    return actualizaciones


def _trazar_observaciones(mensajes: list) -> None:
    """Muestra los resultados de herramientas que llegaron desde la última respuesta del LLM."""
    for mensaje in reversed(mensajes):
        if not isinstance(mensaje, ToolMessage):
            break
        registrar_traza("observacion", {"herramienta": mensaje.name, "resultado": mensaje.content})


def construir_agente(checkpointer=None):
    """Arma y devuelve el grafo compilado, con memoria de conversación por hilo.

    `checkpointer`: dónde se guarda la memoria por thread_id. Por defecto en memoria
    (InMemorySaver, se pierde al reiniciar); en el servicio se pasa el de Postgres
    (crear_checkpointer() de Sebastián) para que la memoria persista.
    """
    modelos = _modelos_react()
    nodo_herramientas = ToolNode(HERRAMIENTAS, handle_tool_errors=(ToolException,))

    def nodo_llm(estado: EstadoRevision) -> dict:
        # Una vuelta del ciclo: el LLM lee el historial y decide (pensar → actuar).
        _trazar_observaciones(estado["messages"])
        if tiempo_agotado(estado):
            # Pasada la hora límite no se sigue gastando llamadas: el turno termina en "error".
            registrar_traza("tiempo_agotado", {"donde": "antes de llamar al modelo", "pasos": estado.get("pasos", 0)})
            return {"messages": [AIMessage(MENSAJE_TIEMPO_AGOTADO)], "estado_final": "error"}
        pasos = estado.get("pasos", 0) + 1
        respuesta, respondio_respaldo = invocar_con_respaldo(
            modelos,
            [SystemMessage(PROMPT_SISTEMA), *ocultar_en_mensajes(estado["messages"])],
            solo_respaldo=bool(estado.get("uso_respaldo")),  # el principal ya falló en este turno
        )
        texto_respuesta = respuesta.text or ""
        sin_veredicto_del_turno = not _emitio_veredicto_valido_en_turno(estado["messages"])
        respuesta_final_insegura = (
            not respuesta.tool_calls
            and (
                (estado.get("gasto") and sin_veredicto_del_turno)
                or re.search(r"\bdecisi[oó]n\s*:\s*aprobar\b", texto_respuesta, re.IGNORECASE)
            )
        )
        if respuesta_final_insegura:
            registrar_traza(
                "respuesta_sin_veredicto_bloqueada",
                {
                    "gasto": (estado.get("gasto") or {}).get("id"),
                    "motivo": "el turno no contiene un emitir_veredicto válido",
                },
            )
            respuesta = AIMessage(
                "No puedo cerrar esta revisión: no se emitió un veredicto estructurado válido para el gasto."
            )
        registrar_traza(
            "llm",
            {"paso": pasos, "pide_herramientas": respuesta.tool_calls, "texto": respuesta.text},
        )
        actualizaciones = {"messages": [respuesta], "pasos": pasos}
        if respondio_respaldo:
            actualizaciones["uso_respaldo"] = True
        if not respuesta.tool_calls:
            # Parada normal: el modelo respondió sin pedir herramientas (si validó, sigue "cerrar").
            actualizaciones["estado_final"] = "ok"
        return actualizaciones

    def nodo_ejecutar_herramientas(estado: EstadoRevision) -> dict:
        # Seguridad (C2): antes de ejecutar NADA se revisa cada acción pedida. Si alguna no está
        # en ACCIONES_PERMITIDAS no se ejecuta ninguna llamada de este paso (tampoco las
        # permitidas), se responde cada llamada pendiente y el turno termina como "bloqueado".
        llamadas_pedidas = getattr(estado["messages"][-1], "tool_calls", [])
        no_autorizadas = _acciones_no_autorizadas(llamadas_pedidas)
        if no_autorizadas:
            cierres = [
                ToolMessage(
                    "No ejecutada: el paso incluía una acción no autorizada y se bloqueó completo.",
                    tool_call_id=llamada["id"],
                    name=llamada.get("name") or "",
                    status="error",
                )
                for llamada in llamadas_pedidas
            ]
            registrar_traza(
                "accion_bloqueada",
                {
                    "no_autorizadas": no_autorizadas,
                    "llamadas_descartadas": [llamada.get("name") for llamada in llamadas_pedidas],
                },
            )
            aviso = AIMessage(MENSAJE_BLOQUEO.format(acciones=", ".join(no_autorizadas)))
            return {"messages": [*cierres, aviso], "estado_final": "bloqueado"}

        estado_para_herramientas, respuesta_corregida = _estado_con_gasto_original(estado)
        respuesta = estado_para_herramientas["messages"][-1]
        llamadas = getattr(respuesta, "tool_calls", [])
        nombres_bloqueados = {"validar_gasto", "emitir_veredicto"}
        llamadas_bloqueadas = []
        if not estado_para_herramientas.get("gasto"):
            llamadas_bloqueadas = [
                llamada for llamada in llamadas if llamada.get("name") in nombres_bloqueados
            ]

        if llamadas_bloqueadas:
            llamadas_permitidas = [
                llamada for llamada in llamadas if llamada.get("name") not in nombres_bloqueados
            ]
            mensajes_por_id = {}
            if llamadas_permitidas:
                nombres_permitidos = {llamada["name"] for llamada in llamadas_permitidas}
                herramientas_permitidas = [
                    herramienta for herramienta in HERRAMIENTAS
                    if herramienta.name in nombres_permitidos
                ]
                respuesta_segura = respuesta.model_copy(update={"tool_calls": llamadas_permitidas})
                estado_seguro = {
                    **estado_para_herramientas,
                    "messages": [*estado_para_herramientas["messages"][:-1], respuesta_segura],
                }
                resultado = ToolNode(
                    herramientas_permitidas, handle_tool_errors=(ToolException,)
                ).invoke(estado_seguro)
                mensajes_por_id.update({m.tool_call_id: m for m in resultado.get("messages", [])})
            for llamada in llamadas_bloqueadas:
                mensajes_por_id[llamada["id"]] = ToolMessage(
                    "No ejecutada: carga el Gasto original con conversar_con_caso antes de validar o emitir el veredicto.",
                    tool_call_id=llamada["id"],
                    name=llamada["name"],
                    status="error",
                )
            mensajes = [mensajes_por_id[llamada["id"]] for llamada in llamadas if llamada["id"] in mensajes_por_id]
            for llamada in llamadas_bloqueadas:
                registrar_traza(
                    "herramienta_bloqueada",
                    {"herramienta": llamada["name"], "motivo": "falta el Gasto original en el estado"},
                )
        else:
            resultado = nodo_herramientas.invoke(estado_para_herramientas)
            mensajes = resultado.get("messages", [])
        ejecutadas = [
            mensaje.name
            for mensaje in mensajes
            if isinstance(mensaje, ToolMessage) and not str(mensaje.content).startswith("No ejecutada")
        ]
        if respuesta_corregida is not None:
            mensajes = [respuesta_corregida, *mensajes]
        actualizaciones = {
            "messages": mensajes,
            "herramientas_usadas": [*estado.get("herramientas_usadas", []), *ejecutadas],
        }
        actualizaciones.update(_actualizar_estado_herramientas(estado_para_herramientas, mensajes))
        return actualizaciones

    def nodo_cerrar(estado: EstadoRevision) -> dict:
        """Cierre normal del ciclo (veredicto válido o cierre seguro): estado_final = "ok"."""
        return {"estado_final": "ok", **_cerrar(estado)}  # _cerrar puede devolver "error" (tiempo agotado)

    def _cerrar(estado: EstadoRevision) -> dict:
        """Aplica el piso de reglas, el juez, el fondo y el registro al veredicto final."""
        if not _hay_validacion_exitosa_en_turno(estado["messages"]):
            registrar_traza("cerrar", {"registrado": False, "motivo": "sin validar_gasto en este turno"})
            if _emitio_veredicto_en_turno(estado["messages"]):
                return {
                    "messages": [
                        AIMessage(
                            "Decisión: OBSERVAR\n\n"
                            "No puedo registrar ni decidir un gasto que no se validó en este turno."
                        )
                    ]
                }
            return {}

        veredicto = estado.get("veredicto")
        gasto = estado.get("gasto")
        validacion = estado.get("validacion")
        clasificacion = estado.get("clasificacion")
        if not veredicto or not gasto or not validacion or not clasificacion:
            registrar_traza("cerrar", {"registrado": False, "motivo": "falta emitir_veredicto estructurado"})
            return {
                "messages": [
                    AIMessage(
                        "No recibí un veredicto estructurado válido; no apliqué el fondo ni registré el gasto."
                    )
                ]
            }

        veredicto = dict(veredicto)
        propuesta = veredicto["decision"]
        ajustes = []  # {"origen", "motivo"} de cada cambio

        def ajustar(origen: str, motivo: str) -> None:
            ajustes.append({"origen": origen, "motivo": motivo})

        sugerencias_correctas = {
            "politica_sugerida": clasificacion["politica"],
            "categoria_sugerida": clasificacion["categoria"],
            "cuenta_sugerida": validacion["cuenta"],
        }
        for campo, valor_correcto in sugerencias_correctas.items():
            if veredicto.get(campo) != valor_correcto:
                ajustar("clasificacion", f"se corrigió {campo} según clasificación y validación")
                veredicto[campo] = valor_correcto

        piso = decision_sugerida(validacion)
        incumplimientos = validacion.get("incumplimientos", [])
        if (incumplimientos or not validacion.get("cumple", True)) and veredicto["decision"] == "aprobar":
            decision_segura = piso if piso != "aprobar" else "observar"
            veredicto["decision"] = decision_segura
            reglas = ", ".join(item.get("regla", "regla sin código") for item in incumplimientos)
            registrar_traza(
                "aprobacion_bloqueada",
                {"decision_sugerida": decision_segura, "reglas": reglas},
            )
            ajustar("reglas", "validar_gasto encontró incumplimientos" + (f" ({reglas})" if reglas else ""))
        if GRAVEDAD[veredicto["decision"]] < GRAVEDAD[piso]:
            registrar_traza("piso_reglas", {"llm": veredicto["decision"], "reglas": piso})
            veredicto["decision"] = piso
            reglas = ", ".join(
                incumplimiento["regla"]
                for incumplimiento in validacion["incumplimientos"]
                if efecto_de(incumplimiento) == piso
            )
            ajustar("reglas", f"las reglas exactas exigen {piso.upper()} ({reglas})")

        # Controles del sistema (C3, puntos k y j), no reglas de la política. Van antes del juez para no gastar
        # esa llamada, y solo endurecen: un «rechazar» de las reglas se mantiene.
        control = revisar_controles(gasto, estado.get("documento"))
        if control:
            registrar_traza("control", {"gasto": gasto.get("id"), **control})
            if veredicto["decision"] == "aprobar":
                veredicto["decision"] = "observar"
            ajustar("control", control["motivo"])

        if veredicto["decision"] == "aprobar":
            # 5.º argumento = solo_respaldo: si el principal ya falló en el ReAct, el juez va
            # directo al respaldo (respaldo «pegajoso»).
            juicio = juzgar_con_validacion(
                gasto, clasificacion, validacion, veredicto, bool(estado.get("uso_respaldo"))
            )
        else:
            # El juez solo puede bajar una aprobación: con observar o rechazar no cambia nada,
            # así que no se gasta una llamada a Gemini (docs/medicion-tiempos.md).
            juicio = {
                "valido": True,
                "razon": "Juez no consultado: la decisión no es aprobar.",
                "evaluado": True,
                "omitido": True,
            }
        registrar_traza("juez", juicio)
        if not juicio.get("evaluado", False):
            if veredicto["decision"] == "aprobar":
                veredicto["decision"] = "observar"
            ajustar("juez", f"falta de respuesta confiable del juez: {juicio['razon']}")
        elif not juicio["valido"] and veredicto["decision"] == "aprobar":
            veredicto["decision"] = "observar"
            ajustar("juez", f"el juez no validó la aprobación: {juicio['razon']}")

        # Piso por verificación (C2): va ANTES del fondo y del registro, para que lo que se
        # guarda sea lo mismo que se responde. Solo endurece (aprobar → observar), nunca relaja.
        motivo_verificacion = motivo_piso_verificacion(estado.get("verificacion"))
        if motivo_verificacion and veredicto["decision"] == "aprobar":
            veredicto["decision"] = "observar"
            registrar_traza("piso_verificacion", {"gasto": gasto.get("id"), "motivo": motivo_verificacion})
            ajustar("verificacion", motivo_verificacion)

        if tiempo_agotado(estado):
            # Última revisión justo antes de tocar el fondo y el registro (contratos §11.1 ter):
            # /chat ya informó «error», así que no se guarda nada distinto a eso.
            registrar_traza("tiempo_agotado", {"donde": "antes de registrar", "gasto": gasto.get("id")})
            return {"messages": [AIMessage(MENSAJE_TIEMPO_AGOTADO)], "veredicto": None, "estado_final": "error"}

        fondo = estado.get("fondo") or buscar_fondo(gasto.get("id_fondo"))
        try:
            nuevo_fondo = aplicar_veredicto(fondo, gasto, veredicto)
        except ValueError as error:
            registrar_traza("fondo_error", {"error": str(error)})
            veredicto["decision"] = "observar"
            ajustar("fondo", f"el fondo no permite aprobar ({error})")
            nuevo_fondo = aplicar_veredicto(fondo, gasto, veredicto)

        # El agente solo propone una aprobación (AUD-10): quien aprueba es Control de Gestión.
        titulo = "Propuesta" if veredicto["decision"] == "aprobar" else "Decisión"
        respuesta_ajustada = None
        if ajustes:
            motivos = "; ".join(ajuste["motivo"] for ajuste in ajustes)
            veredicto["motivo"] += (
                f" [Ajustado de {propuesta.upper()} a {veredicto['decision'].upper()}: "
                f"{motivos}.]"
            )
            respuesta_ajustada = (
                f"{titulo}: {veredicto['decision'].upper()}\n\n"
                f"Ajusté la propuesta del agente ({propuesta.upper()}): {motivos}."
            )

        # El que propuso el veredicto: el respaldo es «pegajoso», así que desde la primera falla propone él.
        modelo = nombre_modelo(respaldo=bool(estado.get("uso_respaldo")))
        origen = {**(estado.get("origen") or {}), "modelo": modelo, "version": version_app()}
        registro = registrar_veredicto(gasto, veredicto, origen, estado.get("documento"))
        veredicto["id_veredicto"] = registro.get("id_veredicto")
        registrar_traza(
            "fondo",
            {"antes": resumen_fondo(fondo), "despues": resumen_fondo(nuevo_fondo)},
        )
        registrar_traza(
            "registro",
            {
                "antes": registro["antes"],
                "despues": registro["despues"],
                "id_gasto": registro["id_gasto"],
                "decision": registro["decision"],
                "operacion": registro["operacion"],
            },
        )
        cierre = f"\nVeredicto: {veredicto['id_veredicto']}" if veredicto["id_veredicto"] else ""
        if veredicto["decision"] == "aprobar":
            cierre += (
                "\n\nFalta el visto bueno de Control de Gestión. Hasta entonces el gasto no entra a la reposición del fondo."
            )
        respuesta_final = (
            f"{titulo}: {veredicto['decision'].upper()}\n"
            f"Política: {veredicto['politica_sugerida']}\n"
            f"Categoría: {veredicto['categoria_sugerida']}\n"
            f"Cuenta: {veredicto['cuenta_sugerida']}\n"
            f"Motivo: {veredicto['motivo']}"
        )
        actualizaciones = {
            "uso_respaldo": bool(estado.get("uso_respaldo")) or bool(juicio.get("uso_respaldo")),
            "modelo": modelo,
            "veredicto": veredicto,
            "comprobaciones": _armar_comprobaciones(propuesta, veredicto["decision"], incumplimientos, ajustes),
            "fondo": nuevo_fondo,
            "clasificacion": {**clasificacion, "razon": veredicto["motivo"]},
            "messages": [AIMessage((respuesta_ajustada or respuesta_final) + cierre)],
        }
        return actualizaciones

    def nodo_parada(estado: EstadoAgente) -> dict:
        # Se llegó al máximo de pasos: se cierran las llamadas pendientes y se avisa.
        pendientes = estado["messages"][-1].tool_calls
        cierres = [
            ToolMessage("No ejecutada: se alcanzó el máximo de pasos.", tool_call_id=llamada["id"])
            for llamada in pendientes
        ]
        aviso = AIMessage(f"Me detuve: alcancé el máximo de {MAX_PASOS} pasos sin una decisión final.")
        registrar_traza("parada", {"motivo": "MAX_PASOS", "pasos": estado.get("pasos", 0)})
        # "error" y no "fallback": no hubo veredicto ni salida de respaldo (contratos.md §8).
        return {"messages": [*cierres, aviso], "estado_final": "error"}

    def elegir_siguiente(estado: EstadoRevision) -> str:
        if estado.get("estado_final") == "error":
            return END  # tiempo agotado: ni cerrar (registraría) ni seguir
        if not estado["messages"][-1].tool_calls:
            # Si el agente termina sin emitir estructura tras validar, se cierra de forma segura.
            if _hay_validacion_exitosa_en_turno(estado["messages"]):
                return "cerrar"
            return END
        if estado.get("pasos", 0) >= MAX_PASOS:
            return "parada"
        return "herramientas"

    def elegir_despues_herramientas(estado: EstadoRevision) -> str:
        if estado.get("estado_final") == "bloqueado":
            # Sin volver al LLM: no puede reintentar la acción ni cerrar con un veredicto.
            return END
        if not estado.get("gasto") and _emitio_veredicto_en_turno(estado["messages"]):
            return "cerrar"
        if _emitio_veredicto_valido_en_turno(estado["messages"]):
            return "cerrar"
        return "llm"

    grafo = StateGraph(EstadoRevision)
    grafo.add_node("llm", nodo_llm)
    grafo.add_node("herramientas", nodo_ejecutar_herramientas)
    grafo.add_node("cerrar", nodo_cerrar)
    grafo.add_node("parada", nodo_parada)
    grafo.add_edge(START, "llm")
    grafo.add_conditional_edges("llm", elegir_siguiente, ["herramientas", "cerrar", "parada", END])
    grafo.add_conditional_edges("herramientas", elegir_despues_herramientas, ["cerrar", "llm", END])
    grafo.add_edge("cerrar", END)
    grafo.add_edge("parada", END)
    return grafo.compile(checkpointer=checkpointer if checkpointer is not None else InMemorySaver())


def conversar(agente, mensaje: str, hilo: str) -> str:
    """Envía un mensaje al agente y devuelve su respuesta en texto.

    Úsala para turnos conversacionales sin un gasto estructurado. El mismo `hilo`
    mantiene mensajes y fondo, pero no reutiliza el gasto de un turno anterior.
    Para revisar un gasto usa `conversar_con_caso` con el objeto original.
    """
    return _conversar_con_estado(agente, mensaje, hilo, {})


def conversar_con_fondo(
    agente, mensaje: str, hilo: str, fondo: EstadoFondo
) -> str:
    """Inicia un turno cargando el fondo en el estado antes de llamar al LLM.

    Úsala solo para turnos sin gasto. Si el turno incluye un gasto, usa
    `conversar_con_caso` para cargar también el gasto original.
    """
    return _conversar_con_estado(agente, mensaje, hilo, {"fondo": fondo})


def conversar_con_caso(
    agente,
    mensaje: str,
    hilo: str,
    gasto: Gasto,
    fondo: EstadoFondo | None = None,
    verificacion: dict | None = None,
    hora_limite: datetime | None = None,
    origen: dict | None = None,
    documento: dict | None = None,
) -> str:
    """Inicia un turno con el gasto original y, si vienen, el fondo, la verificación A2A, la hora límite,
    el origen y el documento."""
    estado_inicial = {
        "gasto": gasto,
        "verificacion": verificacion,
        "hora_limite": hora_limite.isoformat() if hora_limite else None,
        "origen": origen,
        "documento": documento,
    }
    if fondo is not None:
        estado_inicial["fondo"] = fondo
    return _conversar_con_estado(agente, mensaje, hilo, estado_inicial)


def estado_final_del_turno(estado: dict) -> str:
    """Cómo terminó el turno, según docs/contratos.md §7 y §8.

    - "bloqueado" / "error": se respetan tal cual (son los más graves).
    - "ok" solo si hubo un veredicto válido; sin veredicto (por ejemplo, la boleta ilegible
      y el modelo cerró sin emitir_veredicto) es "error".
    - Si terminó bien pero respondió MODELO_RESPALDO (ReAct o juez), es "fallback".
    """
    estado_final = estado.get("estado_final") or "ok"
    if estado_final in ("bloqueado", "error"):
        return estado_final
    if not estado.get("veredicto"):
        return "error"
    return "fallback" if estado.get("uso_respaldo") else "ok"


def revisar_caso(
    agente,
    mensaje: str,
    hilo: str,
    gasto: Gasto,
    fondo: EstadoFondo | None = None,
    verificacion: dict | None = None,
    hora_limite: datetime | None = None,
    origen: dict | None = None,
    documento: dict | None = None,
) -> dict:
    """Revisa un gasto y devuelve lo que necesitan el router y la tabla `ejecuciones`.

    `hora_limite` (datetime en UTC, contratos §11.1 ter): si pasa antes de terminar, el ciclo se
    detiene, no se llama a registrar_veredicto ni se toca el fondo, y el turno es "error" sin veredicto.

    Es la entrega del flujo revisar_gasto para Alex (docs/reparto.md):
        {"respuesta": str, "pasos": int, "herramientas_usadas": list[str],
         "estado_final": "ok" | "fallback" | "bloqueado" | "error", "veredicto": Veredicto | None,
         "modelo": str | None, "comprobaciones": dict | None}
    - "ok": cerró con un veredicto válido.
    - "fallback": cerró con veredicto, pero respondió el modelo de respaldo.
    - "bloqueado": el modelo pidió una acción fuera de ACCIONES_PERMITIDAS; no se ejecutó nada.
    - "error": se detuvo por MAX_PASOS_REACT, o cerró sin veredicto.
    El A2A caído lo marca quien integra (grafo.py), además de este estado.

    `verificacion`: la respuesta del verificador A2A, si hubo boleta. Si no cuadra o no se pudo
    verificar, una aprobación baja a "observar" ANTES de registrar el veredicto y tocar el fondo.

    `origen`: {"id_ejecucion", "canal"} de esta ejecución; se guarda junto al veredicto.

    `documento`: {"rut_emisor", "folio"} declarados con el gasto. El modelo no los recibe.

    `comprobaciones` (salida, uso interno): por qué quedó así el veredicto; None si no hubo (contratos §8).

    El LLM solo lee mensajes: si `mensaje` no trae ya el gasto, se le agrega como JSON
    (igual que tarea-final-c1/pruebas/evaluar.py). El grafo igual valida y registra el
    gasto original del estado, no lo que diga el texto.
    """
    # Por /chat ya llega oculto (grafo.ejecutar); esto cubre a quien llame directo a revisar_caso.
    mensaje, gasto = ocultar_personales(mensaje), ocultar_en_datos(gasto)
    if MARCA_GASTO not in mensaje:
        mensaje = mensaje + MARCA_GASTO + json.dumps(gasto, ensure_ascii=False)
    respuesta = conversar_con_caso(agente, mensaje, hilo, gasto, fondo, verificacion, hora_limite, origen, documento)
    estado = agente.get_state({"configurable": {"thread_id": hilo}}).values
    return {
        "respuesta": respuesta,
        "pasos": int(estado.get("pasos", 0)),
        "herramientas_usadas": list(estado.get("herramientas_usadas", [])),
        "estado_final": estado_final_del_turno(estado),
        "veredicto": estado.get("veredicto"),
        "modelo": estado.get("modelo"),
        "comprobaciones": estado.get("comprobaciones"),
    }


def _principal() -> None:
    """Corre un caso del golden set de c1 desde la terminal, sin servidor (para evidencias).

    Uso (desde tarea-final-c3/):  python -m src.principal.flujos.revisar_gasto GS-01
    Con MOSTRAR_TRAZAS=1 (por defecto) se ve cada paso: llm → herramienta → observación.
    Al final imprime el resumen de revisar_caso. Usa Gemini de verdad (GOOGLE_API_KEY).
    """
    import argparse
    import sys
    from uuid import uuid4

    from src.comun.config import CARPETA_PROYECTO
    from src.comun.errores import traducir_error

    parser = argparse.ArgumentParser(description="Revisa un gasto del golden set de c1 con el ReAct.")
    parser.add_argument("caso", help="id del caso, por ejemplo GS-01")
    argumentos = parser.parse_args()

    golden = json.loads((CARPETA_PROYECTO / "evaluacion" / "golden_set_c1.json").read_text(encoding="utf-8"))
    caso = next((c for c in golden["casos"] if c["id"] == argumentos.caso), None)
    if caso is None or "gasto" not in caso["turnos"][0]:
        sys.exit(f"El caso {argumentos.caso} no existe o no trae un gasto.")
    turno = caso["turnos"][0]
    hilo = f"cli-{argumentos.caso}-{uuid4().hex[:8]}"
    print(f"Caso {caso['id']}: {caso['descripcion']}\nMensaje: {turno['mensaje']}\nMAX_PASOS: {MAX_PASOS}\n")
    try:
        resultado = revisar_caso(construir_agente(), turno["mensaje"], hilo, turno["gasto"])
    except Exception as error:
        sys.exit(f"No se pudo revisar el gasto: {traducir_error(error)}")
    print("\n══ Resumen ══")
    print(json.dumps({**resultado, "esperado": turno["esperado"].get("decision")}, ensure_ascii=False, indent=2))


def _conversar_con_estado(agente, mensaje: str, hilo: str, estado_inicial: dict) -> str:
    """Ejecuta un turno y conserva los campos existentes del hilo."""
    # recursion_limit es un freno de respaldo de LangGraph, por si falla la parada propia.
    configuracion = {"configurable": {"thread_id": hilo}, "recursion_limit": 3 * MAX_PASOS}
    # pasos vuelve a 0 en cada turno: el límite es por turno, no por conversación.
    # Lo mismo herramientas_usadas y estado_final: un bloqueo anterior no se hereda.
    entrada = {
        "messages": [HumanMessage(mensaje)],
        "pasos": 0,
        "herramientas_usadas": [],
        "estado_final": None,
        "uso_respaldo": False,
        "verificacion": None,
        "hora_limite": None,
        "origen": None,
        "documento": None,
        "modelo": None,
        "comprobaciones": None,
        "gasto": None,
        "clasificacion": None,
        "validacion": None,
        **estado_inicial,
    }
    if estado_inicial.get("gasto") is not None:
        # Un gasto nuevo nunca hereda el veredicto del gasto anterior.
        entrada["veredicto"] = None
    resultado = agente.invoke(entrada, configuracion)
    return resultado["messages"][-1].text


if __name__ == "__main__":
    _principal()
