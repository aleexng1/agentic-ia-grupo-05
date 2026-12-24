"""/chat asíncrono: corre el grafo en segundo plano y guarda su estado para GET /registro/{id}.

Dueño: Alex (c2tf/alex-chat-async). Contrato en docs/contratos.md §11.1 («/chat asíncrono»).

Por qué: Heroku corta una solicitud a los 30 s y `revisar_gasto` tarda hoy 31–52 s
(docs/medicion-tiempos.md). POST /chat responde 202 de inmediato con el id_ejecucion, y el
cliente consulta GET /registro/{id} hasta que el estado deje de ser "en_proceso".

- Todo corre dentro del mismo proceso, con un grupo de hilos (MAX_EJECUCIONES_SIMULTANEAS, 4 por
  defecto). No hay servicios nuevos.
- El estado y la respuesta completa se guardan **en la memoria del proceso**, porque la tabla
  `ejecuciones` (Sebastián) no admite `en_proceso` ni guarda la respuesta. Se conservan las últimas
  MAX_GUARDADAS. Si el proceso se reinicia, de una ejecución vieja solo queda su fila en Postgres.
- Tope global, TIEMPO_MAX_EJECUCION_SEG (90 s): si una ejecución no termina a tiempo, queda en
  "error" con un mensaje claro y su fila se registra como "error" en ese momento. Python no
  permite matar un hilo: si el turno termina después, su resultado se descarta (nunca reemplaza
  al error) y su propio registro se ignora (mismo id_ejecucion).
- Si la ejecución termina en "error" sin veredicto, GET /registro/{id} trae un `detail` para la
  persona que dice qué pasó (detalle_sin_veredicto y detalle_de_falla). Nunca inventa un veredicto
  ni copia trazas internas o claves (docs/contratos.md §2).
"""

import os
import re
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from src.comun.errores import ocultar_secretos, traducir_error
from src.comun.pausa import MENSAJE_PAUSA
from src.comun.registro import obtener_registro
from src.principal import grafo as modulo_grafo
from src.principal import router

ESTADOS = ("en_proceso", "ok", "bloqueado", "fallback", "error")
MAX_GUARDADAS = 500
MAX_SIMULTANEAS_POR_DEFECTO = 4

_REGISTRO = obtener_registro()
_EJECUCIONES: "OrderedDict[str, dict]" = OrderedDict()
_CANDADO = threading.Lock()
_GRUPO: ThreadPoolExecutor | None = None


def _max_simultaneas() -> int:
    valor = os.getenv("MAX_EJECUCIONES_SIMULTANEAS", "").strip()
    try:
        return max(1, int(valor)) if valor else MAX_SIMULTANEAS_POR_DEFECTO
    except ValueError:
        raise ValueError(f"MAX_EJECUCIONES_SIMULTANEAS debe ser un entero positivo; vale «{valor}».") from None


def _grupo() -> ThreadPoolExecutor:
    global _GRUPO
    with _CANDADO:
        if _GRUPO is None:
            _GRUPO = ThreadPoolExecutor(max_workers=_max_simultaneas(), thread_name_prefix="chat")
        return _GRUPO


# ---------------------------------------------------------------------------
# El `detail` de una ejecución que terminó sin veredicto
# ---------------------------------------------------------------------------

REVISION = "No se pudo completar la revisión"
NO_REGISTRADO = "El gasto no fue registrado."
# Textos que ya devuelven el ReAct (Matías) y el grafo; se reconocen sin cambiar esas piezas.
_MAX_PASOS = re.compile(r"Me detuve: alcancé el máximo de (\d+) pasos")
_HORA_LIMITE = "Me detuve: se acabó el tiempo máximo de la ejecución"
_TOPE_GLOBAL = "La ejecución superó el tiempo máximo de"
_NO_IMPLEMENTADO = re.compile(r"Flujo (\w+) todavía no implementado")


def _con_id(texto: str, id_ejecucion: str, orientar_revision: bool = False) -> str:
    if orientar_revision:
        texto = modulo_grafo.presentar_falla_revision(texto)
    return f"{texto} (id_ejecucion: {id_ejecucion})"


def _herramientas_fallidas(resultado: dict) -> str | None:
    """«la herramienta X falló (motivo)» o «las herramientas X e Y fallaron», o None."""
    fallidas = [h for h in resultado.get("herramientas_con_error") or [] if isinstance(h, dict) and h.get("herramienta")]
    if not fallidas:
        return None
    if len(fallidas) == 1:
        motivo = fallidas[0].get("motivo")
        return f"la herramienta {fallidas[0]['herramienta']} falló" + (f" ({motivo})" if motivo else "")
    nombres = [h["herramienta"] for h in fallidas]
    return f"las herramientas {', '.join(nombres[:-1])} y {nombres[-1]} fallaron"


def detalle_sin_veredicto(
    resultado: dict, id_ejecucion: str, tope_seg: float, *, orientar_revision: bool = False,
) -> str | None:
    """Mensaje para la persona cuando la ejecución terminó en "error" sin veredicto; None si no aplica.

    Usa solo lo que ya devuelve el grafo: `respuesta` (los mensajes fijos del ReAct y del grafo),
    `ruta`, `veredicto` y `herramientas_con_error`. En revisar_gasto, un "error" sin veredicto
    nunca registra el gasto (contratos §8), por eso se puede decir. Con el tope global no: el
    ReAct pudo alcanzar a registrar antes de que venciera.
    """
    if resultado.get("estado_final") != "error" or resultado.get("veredicto"):
        return None
    respuesta = str(resultado.get("respuesta") or "")
    ruta = resultado.get("ruta")
    if _TOPE_GLOBAL in respuesta:
        return _con_id(f"La ejecución superó el tiempo máximo de {tope_seg:g} s y se dio por terminada sin resultado."
                       " No se entrega ningún veredicto; vuelve a intentarlo.", id_ejecucion, orientar_revision)
    if (encontrado := _NO_IMPLEMENTADO.search(respuesta)):
        texto = f"No se pudo completar: el flujo {encontrado.group(1)} todavía no está implementado."
        return _con_id(texto, id_ejecucion, orientar_revision)
    if ruta == "reposicion_fondo":
        # El flujo ya escribe «No se pudo generar la solicitud de reposición: …» (contratos §12).
        primera = ocultar_secretos(respuesta.strip().splitlines()[0][:300]) if respuesta.strip() else ""
        return _con_id(primera or "No se pudo generar la solicitud de reposición.", id_ejecucion)
    if ruta != "revisar_gasto":
        primera = ocultar_secretos(respuesta.strip().splitlines()[0][:200]) if respuesta.strip() else ""
        return _con_id("No se pudo completar la solicitud" + (f": {primera}" if primera else "."), id_ejecucion)
    herramienta = _herramientas_fallidas(resultado)
    antes = f" Antes, {herramienta}." if herramienta else ""
    if (encontrado := _MAX_PASOS.search(respuesta)):
        texto = (f"{REVISION}: el agente llegó al máximo de {encontrado.group(1)} pasos sin emitir un veredicto."
                 f"{antes} {NO_REGISTRADO}")
    elif _HORA_LIMITE in respuesta:
        texto = (f"{REVISION}: se acabó el tiempo máximo de la ejecución ({tope_seg:g} s) antes de terminar."
                 f"{antes} {NO_REGISTRADO} El fondo no cambió.")
    elif herramienta:
        texto = f"{REVISION}: {herramienta}. {NO_REGISTRADO}"
    else:
        texto = f"{REVISION}: el modelo terminó sin emitir un veredicto. {NO_REGISTRADO}"
    return _con_id(texto, id_ejecucion, orientar_revision)


def detalle_de_falla(error: Exception, id_ejecucion: str) -> str:
    """Mensaje para una ejecución que falló sin salida (ErrorDeEjecucion del grafo)."""
    return _con_id(_diagnostico_de_falla(error), id_ejecucion)


def _diagnostico_de_falla(error: Exception) -> str:
    mensaje = str(error).rstrip(".")
    ruta = getattr(error, "ruta", None)
    if getattr(error, "etapa", None) == "router":
        # Ningún modelo del router respondió (TIMEOUT_ROUTER_SEG por intento): no corrió ningún flujo.
        probados = getattr(error, "modelos", [])
        quienes = ("ni el modelo principal ni el de respaldo respondieron" if "respaldo" in probados
                   else "el modelo principal no respondió y no hay MODELO_RESPALDO")
        return (f"No se pudo completar la solicitud: el router no pudo clasificar el mensaje porque "
                f"{quienes}. {mensaje}. No se ejecutó ningún flujo ni se registró ningún gasto.")
    if getattr(error, "del_modelo", False):
        # Falló Gemini (router, ReAct o lectura): ningún paso llegó a registrar.
        if ruta == "revisar_gasto":
            return f"{REVISION}: el modelo no respondió. {mensaje}. {NO_REGISTRADO}"
        return f"No se pudo completar la solicitud: el modelo no respondió. {mensaje}."
    if ruta == "revisar_gasto":
        mensaje = mensaje.removeprefix("No se pudo completar la consulta: ")
        return f"{REVISION}: {mensaje}. No se entregó ningún veredicto."
    return f"{mensaje}."


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _guardar(id_ejecucion: str, datos: dict) -> None:
    with _CANDADO:
        _EJECUCIONES[id_ejecucion] = datos
        # Se descartan primero las más antiguas ya terminadas (nunca una en proceso).
        while len(_EJECUCIONES) > MAX_GUARDADAS:
            vieja = next((k for k, v in _EJECUCIONES.items() if v["estado"] != "en_proceso"), None)
            if vieja is None:
                break
            _EJECUCIONES.pop(vieja)


def _terminar(id_ejecucion: str, estado: str, *, resultado: dict | None = None, detail: str | None = None) -> bool:
    """Cierra una ejecución en proceso. False si ya estaba cerrada (por ejemplo, por el tope)."""
    with _CANDADO:
        datos = _EJECUCIONES.get(id_ejecucion)
        if datos is None or datos["estado"] != "en_proceso":
            return False
        datos.update(estado=estado, resultado=resultado, detail=detail, fin=_ahora(),
                     segundos=round(time.monotonic() - datos["_inicio"], 1))
        return True


def _vencer(id_ejecucion: str, segundos: float, orientar_revision: bool) -> None:
    """Lo llama el temporizador del tope: si sigue en proceso, queda en "error" sin resultado."""
    mensaje = _con_id(modulo_grafo.mensaje_tope(segundos), id_ejecucion, orientar_revision)
    if _terminar(id_ejecucion, "error", detail=mensaje):
        datos = _EJECUCIONES.get(id_ejecucion, {})
        try:
            modulo_grafo.registrar_vencida(id_ejecucion, datos.get("thread_id", ""), datos["_fecha"], int(segundos * 1000),
                                           canal=datos.get("_canal"))
        except Exception as error:  # noqa: BLE001 (el registro nunca rompe la respuesta)
            _REGISTRO.error("ejecución %s · no se pudo registrar el tope · %s", id_ejecucion, traducir_error(error))


def _trabajar(turno: modulo_grafo.TurnoValidado, imagen, limite: float, temporizador) -> None:
    id_ejecucion = turno.id_ejecucion
    try:
        if time.monotonic() > limite:  # esperó en la cola más que el tope: ni siquiera se empieza
            return
        resultado = modulo_grafo.ejecutar(turno.thread_id, turno, imagen, limite=limite)
        detail = detalle_sin_veredicto(
            resultado, id_ejecucion, modulo_grafo.tiempo_max_ejecucion_seg(),
            orientar_revision=resultado.get("ruta") == "revisar_gasto",
        )
        if not _terminar(id_ejecucion, resultado.get("estado_final", "error"), resultado=resultado, detail=detail):
            _REGISTRO.warning("ejecución %s · terminó después del tope: se descarta su resultado", id_ejecucion)
    except modulo_grafo.ErrorDeEjecucion as error:
        diagnostico = modulo_grafo.presentar_falla_ejecucion(error, _diagnostico_de_falla(error), turno, imagen)
        _terminar(id_ejecucion, "error", detail=_con_id(diagnostico, id_ejecucion))
    except router.MensajeInvalido as error:
        _terminar(id_ejecucion, "error", detail=str(error))
    except NotImplementedError as error:
        _terminar(id_ejecucion, "error", detail=f"Todavía no implementado: {error} (id_ejecucion: {id_ejecucion})")
    except Exception as error:  # noqa: BLE001 (cualquier falla queda como error claro, nunca como resultado)
        mensaje = traducir_error(error)
        _REGISTRO.error("ejecución %s · falla en segundo plano · %s", id_ejecucion, mensaje)
        _terminar(id_ejecucion, "error", detail=f"{mensaje} (id_ejecucion: {id_ejecucion})")
    finally:
        temporizador.cancel()


def lanzar(thread_id: str | None, texto: str, imagen: dict | None = None, gasto: dict | None = None,
           canal: str | None = None) -> dict:
    """Valida el turno y lo acepta para consulta; una salida segura queda lista sin esperar la cola.

    `canal`: web, auditor o revisor, según la clave usada; queda en el registro.
    Lanza router.MensajeInvalido antes de aceptar, para que la API responda 422 y no 202.
    Devuelve el cuerpo del 202: {id_ejecucion, estado, consultar, thread_id}.
    """
    turno = modulo_grafo.preparar_turno(thread_id, texto, gasto, canal)
    id_ejecucion, thread_id = turno.id_ejecucion, turno.thread_id
    inicio = time.monotonic()
    aceptado = {"id_ejecucion": id_ejecucion, "estado": "en_proceso", "consultar": f"/registro/{id_ejecucion}",
                "thread_id": thread_id}
    datos = {
        "id_ejecucion": id_ejecucion, "estado": "en_proceso", "thread_id": thread_id, "inicio": _ahora(),
        "fin": None, "segundos": None, "resultado": None, "detail": None,
        "_inicio": inicio, "_fecha": datetime.now(timezone.utc), "_canal": turno.canal,
    }
    if isinstance(turno, modulo_grafo.TurnoSeguro):
        datos.update(fin=_ahora(), segundos=round(time.monotonic() - inicio, 1), _version=turno.version)
        if turno.pausado:
            error = modulo_grafo.AgenteEnPausa(MENSAJE_PAUSA, id_ejecucion)
            datos.update(estado="error", detail=detalle_de_falla(error, id_ejecucion))
            # Se conserva el registro de pausa existente. Al hilo solo van metadatos.
            _grupo().submit(modulo_grafo.registrar_pausa, id_ejecucion, datos["_fecha"], inicio, turno.canal, turno.version)
        else:
            datos.update(estado="ok", resultado=turno.resultado())
        _guardar(id_ejecucion, datos)
        return aceptado

    tope = modulo_grafo.tiempo_max_ejecucion_seg()
    orientar_revision = modulo_grafo.corresponde_orientar_revision(None, turno, imagen is not None)
    _guardar(id_ejecucion, datos)
    temporizador = threading.Timer(tope, _vencer, args=(id_ejecucion, tope, orientar_revision))
    temporizador.daemon = True
    temporizador.start()
    _grupo().submit(_trabajar, turno, imagen, inicio + tope, temporizador)
    _REGISTRO.info("chat · %s · aceptado en segundo plano (tope %g s)", id_ejecucion, tope)
    return aceptado


def consultar(id_ejecucion: str) -> dict | None:
    """Estado de una ejecución de este proceso (sin campos internos), o None si no está."""
    with _CANDADO:
        datos = _EJECUCIONES.get(id_ejecucion)
        if datos is None:
            return None
        copia = {k: v for k, v in datos.items() if not k.startswith("_")}
        if copia["estado"] == "en_proceso":
            copia["segundos"] = round(time.monotonic() - datos["_inicio"], 1)
        return copia
