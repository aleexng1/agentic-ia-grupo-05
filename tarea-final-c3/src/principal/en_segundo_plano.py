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
- El coordinador decide una sola salida terminal y, si corresponde, escribe su fila fuera del candado.
  El plazo se comprueba tanto en el temporizador como en el trabajador. Un hilo ya iniciado no
  se cancela; su resultado tardío no modifica el cierre.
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
from dataclasses import dataclass, field
from datetime import datetime, timezone

from src.comun.errores import ocultar_secretos
from src.comun.pausa import agente_en_pausa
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


@dataclass(frozen=True)
class _CargaPendiente:
    turno: modulo_grafo.TurnoValidado = field(repr=False)
    imagen: dict | None = field(repr=False)


def _max_simultaneas() -> int:
    valor = os.getenv("MAX_EJECUCIONES_SIMULTANEAS", "").strip()
    try:
        return max(1, int(valor)) if valor else MAX_SIMULTANEAS_POR_DEFECTO
    except ValueError:
        raise ValueError("MAX_EJECUCIONES_SIMULTANEAS debe ser un entero positivo.") from None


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
        if not probados:
            return (f"No se pudo completar la solicitud: no se pudo iniciar la clasificación. {mensaje}. "
                    "No se ejecutó ningún flujo.")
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
        # Una reserva vencida aún se puede activar o cancelar: tampoco se desaloja.
        while len(_EJECUCIONES) > MAX_GUARDADAS:
            vieja = next((
                k for k, v in _EJECUCIONES.items()
                if v["estado"] != "en_proceso" and v.get("_fase") != "reservada"
            ), None)
            if vieja is None:
                break
            _EJECUCIONES.pop(vieja)


def _fila_terminal(datos: dict, fila: dict | None, estado: str, transcurrido: float) -> dict:
    fila = fila or {}
    return {
        "id_ejecucion": datos["id_ejecucion"], "fecha": datos["_fecha"], "canal": datos["_canal"],
        "version": datos["_version"], "estado_final": estado, "duracion_ms": int(transcurrido * 1000),
        "ruta": fila.get("ruta") or datos.get("_ruta") or "sin_ruta",
        "modelo": fila.get("modelo") or datos.get("_modelo"),
        "pasos": fila.get("pasos", 0), "herramientas_usadas": fila.get("herramientas_usadas", []),
        "hubo_a2a": fila.get("hubo_a2a", False), "id_veredicto": fila.get("id_veredicto"),
    }


def _terminar(
    id_ejecucion: str, estado: str, *, resultado: dict | None = None, detail: str | None = None,
    fila: dict | None = None, por_tope: bool = False,
) -> bool:
    """Arbitra caché y fila juntos, sin impedir que se consulte mientras se escribe en SQL."""
    with _CANDADO:
        datos = _EJECUCIONES.get(id_ejecucion)
        if datos is None or datos["estado"] != "en_proceso":
            return False
        ahora = time.monotonic()
        plazo = datos.get("_plazo")
        vencida = plazo is not None and ahora >= plazo
        if por_tope and not vencida:
            return False
        if vencida:
            estado, resultado, fila = "error", None, None
            ruta = datos.get("_ruta")
            orientar = ruta == "revisar_gasto" if ruta is not None else datos["_orientar_revision"]
            detail = _con_id(modulo_grafo.mensaje_tope(datos["_tope"]), id_ejecucion, orientar)
        transcurrido = ahora - datos["_inicio"]
        fila_final = _fila_terminal(datos, fila, estado, transcurrido)
        if datos["_fase"] == "reservada":
            # Antes de la aceptación solo se retiene el terminal en memoria. Activar o cancelar
            # decide si se escribe la fila; la carga ya se liberó al vencer.
            datos["_fila_reservada"], fila_final = fila_final, None
        else:
            datos["_fase"] = "cerrada"
        datos.update(estado=estado, resultado=resultado, detail=detail, fin=_ahora(),
                     segundos=round(transcurrido, 1))
        datos.pop("_carga", None)
        temporizador = datos.pop("_temporizador", None)
    if temporizador is not None:
        temporizador.cancel()
    if fila_final is not None:
        modulo_grafo._registrar_ejecucion(fila_final)
    return True


def _vencer(id_ejecucion: str) -> None:
    if _terminar(id_ejecucion, "error", por_tope=True):
        return
    # El reloj monotónico y la espera del Timer pueden tener distinta resolución.
    with _CANDADO:
        datos = _EJECUCIONES.get(id_ejecucion)
        if datos is None or datos["estado"] != "en_proceso":
            return
        restante = max(0.0, datos["_plazo"] - time.monotonic())
        temporizador = _crear_temporizador(id_ejecucion, restante)
        datos["_temporizador"] = temporizador
    try:
        temporizador.start()
    except Exception:
        _terminar(id_ejecucion, "error", detail=_con_id("No se pudo mantener el plazo de ejecución.", id_ejecucion))


def _crear_temporizador(id_ejecucion: str, segundos: float):
    temporizador = threading.Timer(segundos, _vencer, args=(id_ejecucion,))
    temporizador.daemon = True
    return temporizador


def _reclamar(id_ejecucion: str) -> tuple[_CargaPendiente, float, float] | None:
    with _CANDADO:
        datos = _EJECUCIONES.get(id_ejecucion)
        if datos is None or datos["_fase"] != "programada":
            return None
        if time.monotonic() < datos["_plazo"]:
            datos["_fase"] = "ejecutando"
            return datos.pop("_carga"), datos["_plazo"], datos["_tope"]
    _vencer(id_ejecucion)
    return None


def _trabajar(id_ejecucion: str) -> None:
    reclamado = _reclamar(id_ejecucion)
    if reclamado is None:
        return
    carga, limite, tope = reclamado
    turno, imagen = carga.turno, carga.imagen
    del carga, reclamado
    fila = None
    resultado, detail = None, None
    estado = "error"

    def recibir_fila(metadatos):
        nonlocal fila
        fila = metadatos

    def avanzar(etapa, *, ruta=None, modelo=None):
        with _CANDADO:
            datos = _EJECUCIONES.get(id_ejecucion)
            if datos is None or datos["_fase"] != "ejecutando" or time.monotonic() >= limite:
                return False
            datos.update(_etapa=etapa, _ruta=ruta, _modelo=modelo)
            return True

    try:
        try:
            resultado = modulo_grafo.ejecutar(
                turno.thread_id, turno, imagen, limite=limite, registrar_fila=recibir_fila, avanzar=avanzar,
            )
        except modulo_grafo.ErrorDeEjecucion as error:
            diagnostico = modulo_grafo.presentar_falla_ejecucion(error, _diagnostico_de_falla(error), turno, imagen)
            detail = _con_id(diagnostico, id_ejecucion)
        except router.MensajeInvalido:
            detail = _con_id("La entrada no es válida para la revisión.", id_ejecucion)
        except NotImplementedError:
            detail = _con_id("La ejecución requiere un flujo que todavía no está implementado.", id_ejecucion)
        else:
            detail = detalle_sin_veredicto(resultado, id_ejecucion, tope,
                                          orientar_revision=resultado.get("ruta") == "revisar_gasto")
            estado = resultado["estado_final"]
    except Exception:
        resultado = None
        _REGISTRO.error("ejecución %s · falla en segundo plano", id_ejecucion)
        detail = _con_id("No se pudo completar la ejecución en segundo plano.", id_ejecucion)
    finally:
        del turno, imagen
        if not _terminar(id_ejecucion, estado, resultado=resultado, detail=detail, fila=fila):
            _REGISTRO.info("ejecución %s · se descartó un resultado tardío", id_ejecucion)


def reservar(thread_id: str | None, texto: str, imagen: dict | None = None, gasto: dict | None = None,
             canal: str | None = None) -> dict:
    """Valida y reserva el ID y su plazo, sin programar clasificación ni trabajo de negocio."""
    inicio = time.monotonic()
    turno = modulo_grafo.preparar_turno(thread_id, texto, gasto, canal)
    id_ejecucion, thread_id = turno.id_ejecucion, turno.thread_id
    tope = modulo_grafo.tiempo_max_ejecucion_seg()
    plazo = inicio + tope
    aceptado = {"id_ejecucion": id_ejecucion, "estado": "en_proceso", "consultar": f"/registro/{id_ejecucion}",
                "thread_id": thread_id}
    datos = {
        "id_ejecucion": id_ejecucion, "estado": "en_proceso", "thread_id": thread_id, "inicio": _ahora(),
        "fin": None, "segundos": None, "resultado": None, "detail": None,
        "_inicio": inicio, "_fecha": datetime.now(timezone.utc), "_canal": turno.canal,
        "_version": modulo_grafo.version_app(), "_fase": "reservada", "_etapa": "sin_clasificar",
        "_tope": tope, "_plazo": plazo,
        "_orientar_revision": modulo_grafo.corresponde_orientar_revision(None, turno, imagen is not None),
    }
    if isinstance(turno, modulo_grafo.TurnoSeguro):
        datos.update(_version=turno.version, _orientacion=turno)
        _guardar(id_ejecucion, datos)
        return aceptado

    if _GRUPO is None:
        _max_simultaneas()  # configuración inválida antes de aceptar
    temporizador = _crear_temporizador(id_ejecucion, max(0.0, plazo - time.monotonic()))
    datos.update(_carga=_CargaPendiente(turno, imagen), _temporizador=temporizador)
    _guardar(id_ejecucion, datos)
    try:
        temporizador.start()
    except Exception:
        cancelar_reserva(id_ejecucion)
        raise ValueError("No se pudo iniciar el temporizador de la ejecución.") from None
    return aceptado


def cancelar_reserva(id_ejecucion: str) -> bool:
    """Retira una reserva aún no activada y libera su carga, sin escribir una fila."""
    with _CANDADO:
        datos = _EJECUCIONES.get(id_ejecucion)
        if datos is None or datos["_fase"] != "reservada":
            return False
        _EJECUCIONES.pop(id_ejecucion)
        datos.pop("_carga", None)
        temporizador = datos.pop("_temporizador", None)
    if temporizador is not None:
        temporizador.cancel()
    return True


def activar(id_ejecucion: str) -> None:
    """Acepta una reserva una sola vez; al ejecutor le entrega solo su ID."""
    with _CANDADO:
        datos = _EJECUCIONES.get(id_ejecucion)
        if datos is None or datos["_fase"] != "reservada":
            return
        pendiente = datos["estado"] == "en_proceso"
        datos["_fase"] = "programada" if pendiente else "cerrada"
        fila = datos.pop("_fila_reservada", None)
        orientacion = datos.pop("_orientacion", None)
        plazo = datos.get("_plazo")
    if not pendiente:
        if fila is not None:
            modulo_grafo._registrar_ejecucion(fila)
    elif orientacion is not None:
        resultado = orientacion.resultado(pausa=orientacion.pausado or agente_en_pausa())
        estado = resultado["estado_final"]
        _terminar(id_ejecucion, estado, resultado=resultado, fila=resultado,
                  detail=resultado["respuesta"] if estado == "error" else None)
    elif plazo is not None and time.monotonic() >= plazo:
        _vencer(id_ejecucion)
    else:
        try:
            _grupo().submit(_trabajar, id_ejecucion)
        except Exception:
            _REGISTRO.error("ejecución %s · no se pudo programar el trabajo", id_ejecucion)
            _terminar(id_ejecucion, "error", detail=_con_id("No se pudo programar la ejecución.", id_ejecucion))


def lanzar(thread_id: str | None, texto: str, imagen: dict | None = None, gasto: dict | None = None,
           canal: str | None = None) -> dict:
    """Reserva y activa inmediatamente para los consumidores HTTP vigentes."""
    aceptado = reservar(thread_id, texto, imagen, gasto, canal)
    activar(aceptado["id_ejecucion"])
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
