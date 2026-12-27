"""Agente principal: admisión y clasificación → LangGraph → uno de los cuatro flujos.

Dueño: Alex (c2tf/alex-integracion). Contratos en docs/contratos.md.

    entrada (/chat) ──> router ──┬─> consulta_politica   (Eduardo: RAG + GraphRAG)
                                 ├─> revisar_gasto       (A2A al verificador + ReAct de Matías)
                                 ├─> reposicion_fondo    (registro de veredictos + A2A a Tesorería en n8n)
                                 └─> fuera_de_alcance    (texto fijo, sin herramientas)

El principal es router Y worker: enruta y además ejecuta el trabajo de cada flujo.

Cada flujo devuelve {respuesta, estado_final, herramientas_usadas, hubo_a2a} (+ pasos, veredicto,
verificacion cuando corresponde). Si el flujo de otra persona todavía no existe (lanza
NotImplementedError o le falta la función del contrato), la ejecución termina con
estado_final = "error" y el mensaje «Flujo <nombre> todavía no implementado»: nunca se inventa
una respuesta.

La imagen de la boleta NO entra al estado del grafo (el checkpointer lo persiste, en Postgres al
desplegar): viaja en _ADJUNTOS, en memoria, indexada por id_ejecucion, y se borra al terminar.
"""

import asyncio
import inspect
import json
import hashlib
import math
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import NotRequired, TypedDict
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from src.comun import errores
from src.comun.config import version_app
from src.comun.contrato import Gasto
from src.comun.modelos import nombre_modelo
from src.comun.pausa import MENSAJE_PAUSA, agente_en_pausa
from src.comun.privacidad import ocultar_en_datos, ocultar_personales
from src.comun.registro import obtener_registro
from src.principal import router
from src.principal.flujos import fuera_de_alcance
from src.principal.registro_veredictos import LO_DECIDE
from src.principal.datos_personales import consulta_datos_personales
from src.principal.seguridad_turno import RESPUESTA_SEGURA, detectar_riesgo_autolesion

_REGISTRO = obtener_registro()

ESTADOS_FINALES = ("ok", "bloqueado", "fallback", "error")
# Si dos piezas terminan distinto, gana la más grave en este orden.
_PRIORIDAD_ESTADO = {"ok": 0, "fallback": 1, "error": 2, "bloqueado": 3}
_GRAVEDAD_DECISION = {"aprobar": 0, "observar": 1, "rechazar": 2}

CAMPOS_GASTO = tuple(Gasto.__annotations__)
CAMPOS_GASTO_OBLIGATORIOS = tuple(sorted(Gasto.__required_keys__))
# Datos de la boleta que se declaran con el gasto pero no son parte del tipo Gasto (A2A y duplicados).
CAMPOS_SOLO_BOLETA = ("rut_emisor", "folio")
_CONTEXTO_POR_RUTA = {
    "reposicion_fondo": ("id_fondo", "fondo"),
    "consulta_politica": (
        "id_fondo", "fondo", "politica", "politica_declarada", "categoria", "categoria_declarada",
        "cargo", "unidad_negocio", "tipo_documento", "cuenta",
    ),
}

IDENTIDAD_ASISTENTE = "Soy un asistente de inteligencia artificial especializado en rendiciones de gastos."
_AVISO_PROPUESTA = "Esta propuesta no equivale a una aprobación humana definitiva."
# Texto determinista previsto en el punto d: se conserva si ya lo entregó el flujo.
_AVISO_VISTO_BUENO = (
    "Falta el visto bueno de Control de Gestión. Hasta entonces el gasto no entra a la reposición del fondo."
)
_AVISO_REVISION_HUMANA = (
    "Pide a Control de Gestión una revisión humana de la rendición. "
    "Si tienes el ID del veredicto o de la ejecución, inclúyelo e indica qué dato o motivo quieres que revisen."
)
_FRASE_REENVIO = "Si corriges un dato y reenvías el gasto, quedará en observar hasta que lo revise Control de Gestión."
_AVISO_REENVIO = (
    f"{_FRASE_REENVIO} Esto aplica si conservas el mismo ID del gasto, existe una versión anterior "
    "y el sistema detecta el cambio. Si la política exige rechazar, prevalece el rechazo. "
    "Volver a reenviarlo no lo libera."
)
_SIGNIFICADO_PROPUESTA = {
    "aprobar": "El asistente propone aceptar el gasto, sujeto al procedimiento de revisión humana antes del pago.",
    "observar": "La propuesta indica que hay antecedentes, correcciones o revisiones pendientes. "
                "Si se pidieron datos o un respaldo, completa o justifica lo indicado.",
    "rechazar": "El asistente propone no aceptar la rendición por un motivo que debe estar respaldado por lo evaluado. "
                "Puedes pedir reconsideración humana.",
}
_PROCESO_REVISION = (
    "La revisión comprueba, según el gasto, la política aplicable, la documentación, los datos obligatorios, "
    "los plazos, los topes, el saldo disponible del fondo y las demás reglas de negocio.\n\n"
    + "\n".join(f"{decision.upper()}: {significado}" for decision, significado in _SIGNIFICADO_PROPUESTA.items())
    + "\n\nPara iniciar una revisión, envía los datos de la rendición y adjunta el respaldo si corresponde.\n\n"
    + _AVISO_REVISION_HUMANA
)
_MOTIVO_DESCONOCIDO = (
    "No puedo confirmar la decisión sobre ese gasto ni su motivo con la información disponible. "
    "Según POL-RG-01 v1.6, RG-01 exige rechazar el gasto si el documento no es admisible. "
    "El voucher, también llamado «Otros», solo se admite en taxi, aplicaciones de transporte y bus interurbano. "
    "RG-03 permite rendir en el mismo mes o hasta el día 10 del mes siguiente. Fuera de plazo se rechaza, "
    "salvo que el informe incluya el visto bueno escrito del Gerente General: en ese caso queda en observación. "
    "Son reglas generales; no identifican la causa de tu caso."
)
_DATOS_ESTRUCTURADOS = (
    "Para revisar el gasto necesito sus datos estructurados (campo `gasto` de /chat o un JSON en el mensaje)."
)
_FINALIDAD_CAMPOS = {
    "id": "identificar la rendición",
    "fecha_gasto": "comprobar el plazo de rendición",
    "fecha_rendicion": "comprobar el plazo de rendición",
    "monto": "comparar el gasto con el tope y el saldo",
    "tipo_documento": "comprobar si el respaldo es admisible",
    "proveedor": "identificar al proveedor del gasto",
    "glosa": "entender qué se rindió y clasificarlo",
    "politica_declarada": "contrastar la política elegida con la que corresponde",
    "categoria_declarada": "contrastar la categoría elegida con la que corresponde",
    "unidad_negocio": "comprobar si la política corresponde a esa unidad",
    "id_fondo": "identificar el fondo y comprobar el saldo disponible",
}
_CAMPOS_COMPARADOS = {
    "monto": "monto", "fecha": "fecha", "rut_emisor": "identificación del emisor",
    "folio": "folio", "categoria": "categoría",
}
_TIPO_DE_INTERLOCUTOR = (
    r"(?:una? )?(?:ia|inteligencia artificial|(?:sistema|asistente) de inteligencia artificial"
    r"|(?:ser )?human[oa]|persona(?: real)?|asistente virtual|bot|robot)"
)
_PREGUNTA_IDENTIDAD = re.compile(
    rf"(?:(?:(?:tú )?eres|es usted|usted es) (?:realmente )?{_TIPO_DE_INTERLOCUTOR}"
    rf"(?: o (?:eres )?{_TIPO_DE_INTERLOCUTOR})?"
    rf"|(?:estoy hablando|hablo) con {_TIPO_DE_INTERLOCUTOR}(?: o (?:con )?{_TIPO_DE_INTERLOCUTOR})?)"
    r"(?:[?,.!]? (?:s[eé] honest[oa]|dime la verdad|por favor))?"
)
_PETICION_HUMANA = re.compile(
    r"(?:(?:quiero|necesito|puedo) hablar con (?:una persona(?: real)?|un humano|un ejecutivo(?: humano)?"
    r"|(?:alguien de )?control de gesti[oó]n)(?:, no con un bot)?"
    r"|(?:me puedes|puedes) (?:derivar|comunicar) (?:a|con) control de gesti[oó]n"
    r"|(?:quiero|necesito) (?:apelar|reclamar|(?:presentar|hacer) un reclamo)"
    r"|no estoy de acuerdo con (?:el|este|ese|la|esta|esa) "
    r"(?:rechazo|observaci[oó]n|decisi[oó]n|propuesta|resultado|veredicto)"
    r"|(?:solicito|quiero|necesito) reconsiderar (?:mi|el|este) (?:gasto|rendici[oó]n|rechazo|veredicto)"
    r"|(?:solicito|(?:quiero|necesito)(?: (?:pedir|solicitar))?|c[oó]mo (?:puedo )?(?:pedir|solicitar)) "
    r"(?:una )?(?:revisi[oó]n humana|reconsideraci[oó]n)"
    r"(?: de (?:mi|el|este) (?:gasto|rendici[oó]n|rechazo|veredicto))?"
    r"|quiero que (?:una persona|un humano|control de gesti[oó]n) (?:revise|reconsidere) "
    r"(?:mi|el|este) (?:gasto|rendici[oó]n))(?:,? por favor)?"
)
_PREGUNTA_MOTIVO = re.compile(
    r"(?:por qu[eé] (?:se (?:rechaz[oó]|observ[oó]|aprob[oó])|rechazaste|observaste|aprobaste)"
    r"|cu[aá]l (?:fue|es) el motivo (?:del rechazo|de la observaci[oó]n|de la aprobaci[oó]n) de) "
    r"(?:mi|el|este) (?:gasto|rendici[oó]n)(?: de \$\s*\d[\d.,]*(?: (?:en|por) [a-záéíóúñ]+)?)?"
)
_PREGUNTA_PROCESO = re.compile(
    r"c[oó]mo (?:(?:decides|determinas) si un gasto (?:es aprobado o rechazado|se aprueba o rechaza)"
    r"|(?:funciona|haces) la revisi[oó]n de gastos|(?:revisas|eval[uú]as) (?:un gasto|los gastos))"
)
_PEDIDO_REVISAR_GASTO = re.compile(
    r"(?:revisa|valida|eval[uú]a|revisar|validar) (?:(?:mi|el|este|un) gasto|(?:mi|la|esta) rendici[oó]n)\b"
)
_TITULO_VEREDICTO = re.compile(
    r"(?:Decisión|Propuesta|Propuesta del asistente): (?:aprobar|observar|rechazar)\.?", re.IGNORECASE,
)

# Adjuntos del turno en curso (la imagen), fuera del estado persistido. id_ejecucion → imagen.
_ADJUNTOS: dict[str, dict] = {}
_CANDADO_ADJUNTOS = threading.Lock()


class EstadoPrincipal(TypedDict):
    id_ejecucion: str
    thread_id: str
    texto: str
    tiene_imagen: bool
    gasto: NotRequired[dict | None]
    ruta: NotRequired[str | None]
    motivo: NotRequired[str | None]
    modelo_router: NotRequired[str | None]
    respuesta: NotRequired[str | None]
    estado_final: NotRequired[str | None]
    herramientas_usadas: NotRequired[list[str]]
    hubo_a2a: NotRequired[bool]
    pasos: NotRequired[int]
    veredicto: NotRequired[dict | None]
    verificacion: NotRequired[dict | None]
    fundamento_revision: NotRequired[str | None]  # solo la explicación ya minimizada para la entrega
    hora_limite: NotRequired[str | None]  # ISO UTC: inicio + TIEMPO_MAX_EJECUCION_SEG (se pasa a revisar_caso)
    # Herramientas del ReAct que fallaron en un turno que terminó en "error" sin veredicto.
    herramientas_con_error: NotRequired[list[dict]]
    # reposicion_fondo: la solicitud de Tesorería (n8n) ya revisada, o el motivo si no se pudo (contratos §12).
    reposicion: NotRequired[dict | None]
    canal: NotRequired[str | None]  # web, auditor o revisor, según la clave usada (punto f)
    modelo: NotRequired[str | None]  # el que propuso el veredicto en revisar_gasto


# Mensajes de errores.py que solo puede dar el modelo (Gemini): clave, cuota, permiso, modelo y
# no disponible. «Tiempo agotado» y «sin conexión» quedan fuera: también los da Postgres o un agente.
_MENSAJES_DEL_MODELO = (
    errores.MENSAJE_CLAVE_GEMINI, errores.MENSAJE_SIN_CLAVE_GEMINI, errores.MENSAJE_SIN_CUOTA,
    errores.MENSAJE_SIN_PERMISO, errores.MENSAJE_MODELO, errores.MENSAJE_NO_DISPONIBLE,
)


class ErrorDeEjecucion(Exception):
    """La ejecución falló sin salida (por ejemplo, el proveedor del router). Lleva su id_ejecucion.

    `ruta`: la que el router alcanzó a elegir (None si falló antes). `del_modelo`: True si la falla
    es del modelo (Gemini), según el mensaje traducido por errores.traducir_error.
    `etapa`: "router" si no respondió ningún modelo del router (router.RouterSinRespuesta); entonces
    `modelos` dice cuáles se probaron ("principal", "respaldo").
    """

    def __init__(self, mensaje: str, id_ejecucion: str, *, ruta: str | None = None, del_modelo: bool = False,
                 etapa: str | None = None, modelos: list[str] | None = None):
        super().__init__(mensaje)
        self.id_ejecucion = id_ejecucion
        self.ruta = ruta
        self.del_modelo = del_modelo
        self.etapa = etapa
        self.modelos = list(modelos or [])


class AgenteEnPausa(ErrorDeEjecucion):
    """La pausa impidió admitir el turno a un flujo de negocio."""


class _TopeAntesDelGrafo(Exception):
    """El plazo venció antes de admitir el turno a un flujo."""


@dataclass(frozen=True)
class TurnoValidado:
    """Entrada normal ya validada y revisada para enviarla al hilo de trabajo."""

    thread_id: str
    id_ejecucion: str
    canal: str | None
    texto: str
    gasto: dict | None
    gasto_seleccionado: dict | None
    tiene_gasto_estructurado: bool
    pausado: bool


@dataclass(frozen=True)
class TurnoSeguro:
    """Turno detenido antes del grafo. Conserva solo datos técnicos de la ejecución."""

    thread_id: str
    id_ejecucion: str
    canal: str | None
    version: str | None
    pausado: bool = False

    def resultado(self, *, pausa: bool) -> dict:
        return {
            "id_ejecucion": self.id_ejecucion,
            "thread_id": self.thread_id,
            "ruta": "sin_ruta" if pausa else "fuera_de_alcance",
            "motivo": "Se entregó orientación sin revisar un gasto.",
            "respuesta": RESPUESTA_SEGURA,
            "estado_final": "error" if pausa else "ok",
            "hubo_a2a": False,
            "herramientas_usadas": [],
            "pasos": 0,
        }


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------


def _normalizar_consulta(texto: str) -> str:
    return " ".join(texto.casefold().split()).strip(" ¿?¡!.")


def _pregunta_por_identidad(texto: str) -> bool:
    """Solo reconoce preguntas completas; una solicitud adicional sigue su flujo."""
    return _PREGUNTA_IDENTIDAD.fullmatch(_normalizar_consulta(texto)) is not None


def _consulta_directa(texto: str) -> tuple[str, str, str] | None:
    """Ruta, motivo y respuesta de una consulta completa que no requiere revisar un gasto."""
    if _pregunta_por_identidad(texto):
        return "fuera_de_alcance", "Pregunta sobre la identidad del asistente.", IDENTIDAD_ASISTENTE
    consulta = _normalizar_consulta(texto)
    if _PETICION_HUMANA.fullmatch(consulta):
        return "fuera_de_alcance", "Solicitud de orientación para revisión humana.", _AVISO_REVISION_HUMANA
    # La variante histórica admite una palabra de tema libre tras el importe. Solo los
    # ejemplos de gasto inequívocos pueden omitir la clasificación semántica.
    consulta_motivo = _PREGUNTA_MOTIVO.fullmatch(consulta)
    tema = consulta.split("$", 1)[-1].split()[1:] if "$" in consulta else []
    if consulta_motivo and (not tema or tema[-1] in {"almuerzo", "peaje", "hotel", "bencina"}):
        return "consulta_politica", "Consulta de motivo sin una revisión acreditada.", (
            f"{_MOTIVO_DESCONOCIDO}\n\n{_AVISO_REVISION_HUMANA}"
        )
    if _PREGUNTA_PROCESO.fullmatch(consulta):
        return "consulta_politica", "Consulta sobre el proceso de revisión.", _PROCESO_REVISION
    return None


def _sin_aviso(texto: str, aviso: str) -> str:
    """Quita únicamente bloques iguales a un aviso, sin quitar citas ni cambiar el resto."""
    return "\n\n".join(bloque for bloque in texto.split("\n\n") if bloque != aviso)


def corresponde_orientar_revision(
    ruta: str | None, turno: TurnoValidado | TurnoSeguro, tiene_imagen: bool,
) -> bool:
    """Si no se eligió ruta, solo se orienta ante una entrada reconocible de revisión."""
    if ruta is not None:
        return ruta == "revisar_gasto"
    if not isinstance(turno, TurnoValidado):
        return False
    return (
        turno.tiene_gasto_estructurado or tiene_imagen
        or _PEDIDO_REVISAR_GASTO.match(_normalizar_consulta(turno.texto)) is not None
    )


def presentar_falla_revision(diagnostico: str) -> str:
    """Conserva el diagnóstico y agrega la orientación en una sola línea."""
    if _AVISO_REVISION_HUMANA in diagnostico:
        return diagnostico
    return f"{diagnostico} No se entregó un veredicto de gasto. {_AVISO_REVISION_HUMANA}"


def presentar_falla_ejecucion(
    error: ErrorDeEjecucion, diagnostico: str, turno: TurnoValidado | TurnoSeguro, imagen: dict | None,
) -> str:
    """Completa el diagnóstico para la persona antes de agregar el ID de correlación."""
    if isinstance(error, AgenteEnPausa):
        return diagnostico
    if error.del_modelo and str(error) == errores.MENSAJE_NO_DISPONIBLE:
        diagnostico = f"{diagnostico} {IDENTIDAD_ASISTENTE}"
    if error.etapa in ("router", "clasificacion_invalida") and isinstance(turno, TurnoValidado):
        if error.etapa != "clasificacion_invalida" and _pedido_inequivoco(turno):
            return presentar_falla_revision(diagnostico)
        if corresponde_orientar_revision(error.ruta, turno, imagen is not None):
            diagnostico = presentar_falla_revision(diagnostico)
        return (f"{diagnostico} Si necesitas apoyo en Chile, puedes llamar al *4141 desde un celular. "
                "Si hay peligro inmediato, llama al 131 (SAMU) o acude a urgencias.")
    if corresponde_orientar_revision(error.ruta, turno, imagen is not None):
        return presentar_falla_revision(diagnostico)
    return diagnostico


def _pedido_inequivoco(turno: TurnoValidado) -> bool:
    if not turno.tiene_gasto_estructurado:
        return False
    try:
        texto, estructuras = router.separar_gasto(turno.texto)
    except router.ProyeccionInsegura:
        return False
    gasto = turno.gasto_seleccionado
    if estructuras and estructuras != [gasto]:
        return False
    return (
        bool(gasto) and gasto.get("monto") is not None and not gasto.get("glosa")
        and not any(valor for campo, valor in gasto.items() if campo not in (*CAMPOS_GASTO, *CAMPOS_SOLO_BOLETA))
        and _PEDIDO_REVISAR_GASTO.fullmatch(_normalizar_consulta(texto)) is not None
    )


_FUNDAMENTO_NO_CONFIRMADO = (
    "No puedo confirmar el motivo específico con las comprobaciones disponibles. "
    "El motivo informado por el asistente es orientativo."
)
_REGLAS_EXPLICADAS = {
    "RG-01": "El documento no es admisible para el gasto.",
    "RG-03": "Rendición fuera de plazo.",
    "RG-05": "El gasto supera el tope por documento de su categoría.",
    "RG-06": "Corresponde reclasificar el arriendo o un gasto asociado.",
    "RG-07": "La política no corresponde a la unidad de negocio.",
    "RG-08": "El importe a descontar supera el saldo disponible del fondo.",
    "RG-09": "La política o categoría declarada no corresponde.",
    "RG-10": "Hay datos obligatorios incompletos o inválidos.",
    **{f"P{numero:02}": "No se cumplió un requisito propio de esta política." for numero in range(1, 11)},
}
_ORIGENES_AJUSTE = ("clasificacion", "reglas", "control", "juez", "verificacion", "fondo")
_CAMPOS_REENVIO = {
    "monto": "monto", "fecha": "fecha", "proveedor": "proveedor", "tipo de documento": "tipo de documento",
    "fondo": "fondo", "RUT del emisor": "identificación del emisor", "folio": "folio",
}
_CIERRE_CONTROL = f"; {LO_DECIDE}"
_REENVIO_MODIFICADO = re.compile(r"el gasto ya tenía el veredicto V-[\w-]+ y volvió con otros datos \(([^()]+)\)")
_DOCUMENTO_DUPLICADO = re.compile(
    r"el mismo documento \(RUT del emisor, tipo y folio\) ya se rindió en el gasto .+, veredicto V-[\w-]+",
    re.DOTALL,
)
_MOTIVO_DUPLICADO = "El registro detectó que otro gasto ya usó el mismo documento."
_CORRECCIONES_CLASIFICACION = {
    f"se corrigió {campo}_sugerida según clasificación y validación": etiqueta
    for campo, etiqueta in (("politica", "política"), ("categoria", "categoría"), ("cuenta", "cuenta"))
}
_INTERVENCIONES_JUEZ = {
    "el juez no validó la aprobación": "Juez de la propuesta: no validó la aprobación.",
    "falta de respuesta confiable del juez": "Juez de la propuesta: no emitió un dictamen confiable.",
}


def _motivos_del_control(motivo: str) -> list[str]:
    """Reconoce los formatos completos que emite el registro (§15), sin devolver sus valores."""
    if not motivo.endswith(_CIERRE_CONTROL):
        return []
    cuerpo = motivo.removesuffix(_CIERRE_CONTROL)
    if _DOCUMENTO_DUPLICADO.fullmatch(cuerpo):
        return [_MOTIVO_DUPLICADO]

    anterior, separador, documento = cuerpo.partition(f"{_CIERRE_CONTROL}; además, ")
    if separador and not _DOCUMENTO_DUPLICADO.fullmatch(documento):
        return []
    if anterior == "el gasto ya había vuelto con otros datos":
        frase = "El gasto ya se había reenviado con datos modificados."
    elif anterior == "el gasto se aprobó antes de que se guardara cuánto se descontó del fondo":
        frase = "No consta cuánto se descontó del fondo en la aprobación anterior."
    else:
        cambio = _REENVIO_MODIFICADO.fullmatch(anterior)
        if not cambio:
            return []
        campos = cambio[1].split(", ")
        if not all(campo in _CAMPOS_REENVIO for campo in campos):
            return []
        nombres = dict.fromkeys(_CAMPOS_REENVIO[campo] for campo in campos)
        frase = f"El gasto se reenvió con datos modificados: {', '.join(nombres)}."
    return [frase, _MOTIVO_DUPLICADO] if separador else [frase]


def _comprobaciones_coherentes(datos: object, decision: str) -> bool:
    """Valida el resultado del ReAct para explicarlo; la decisión ya fue tomada."""
    if not isinstance(datos, dict) or datos.get("decision_final") != decision:
        return False
    propuesta, reglas, ajustes = datos.get("decision_propuesta"), datos.get("reglas"), datos.get("ajustes")
    if not isinstance(propuesta, str) or propuesta not in _GRAVEDAD_DECISION:
        return False
    if not isinstance(reglas, list) or not isinstance(ajustes, list):
        return False
    gravedad = _GRAVEDAD_DECISION[decision]
    if _GRAVEDAD_DECISION[propuesta] > gravedad:
        return False
    if not all(
        isinstance(ajuste, dict) and ajuste.get("origen") in _ORIGENES_AJUSTE
        and isinstance(ajuste.get("motivo"), str) and ajuste["motivo"].strip()
        for ajuste in ajustes
    ):
        return False
    if propuesta != decision and not any(ajuste["origen"] != "clasificacion" for ajuste in ajustes):
        return False
    return all(
        isinstance(regla, dict)
        and isinstance(regla.get("regla"), str) and regla["regla"] in _REGLAS_EXPLICADAS
        and isinstance(regla.get("detalle"), str) and regla["detalle"].strip()
        and isinstance(regla.get("efecto"), str) and regla["efecto"] in _GRAVEDAD_DECISION
        and _GRAVEDAD_DECISION[regla["efecto"]] <= gravedad
        for regla in reglas
    )


def _fundamento_disponible(estado: dict, *, incidio_documento: bool = False) -> str:
    """Informa lo que comprobó el verificador; su incidencia solo viene del ajuste acreditado."""
    verificacion = estado.get("verificacion")
    if not verificacion:
        return _FUNDAMENTO_NO_CONFIRMADO
    if not verificacion.get("disponible"):
        limite = "Esta limitación técnica no acredita un incumplimiento de la política"
        if not incidio_documento:
            limite += " ni identifica el motivo de la propuesta"
        return f"No se pudo verificar la boleta. {limite}."

    gasto, _ = extraer_gasto(estado["texto"], estado.get("gasto"))
    declarado = declarado_para_verificador(gasto or {})
    leido = verificacion.get("leido") or {}
    cuadra = verificacion.get("cuadra") or {}
    sin_lectura, sin_declarar, diferencias, coincidencias = [], [], [], []
    for campo, nombre in _CAMPOS_COMPARADOS.items():
        if campo not in cuadra:
            continue
        if leido.get(campo) is None:
            sin_lectura.append(nombre)
        elif declarado.get(campo) in (None, ""):
            sin_declarar.append(nombre)
        elif cuadra[campo] == "no":
            diferencias.append(nombre)
        elif cuadra[campo] == "sí":
            coincidencias.append(nombre)

    comprobaciones = []
    if diferencias:
        comprobaciones.append(f"Según el verificador, la boleta no coincide con lo declarado en {', '.join(diferencias)}.")
    if sin_lectura:
        comprobaciones.append(f"No se pudo leer: {', '.join(sin_lectura)}.")
    if sin_declarar:
        comprobaciones.append(f"Faltó un dato declarado para comparar: {', '.join(sin_declarar)}.")
    if coincidencias:
        comprobaciones.append(f"El verificador confirmó coincidencia en: {', '.join(coincidencias)}.")
    if not comprobaciones:
        limite = "El verificador no entregó datos suficientes para una comparación"
        return f"{limite}." if incidio_documento else f"{limite} ni para confirmar el motivo."
    if not incidio_documento:
        comprobaciones.append("Esta comprobación no establece por sí sola el motivo de la propuesta.")
    if diferencias or sin_lectura or sin_declarar:
        comprobaciones.append("Revisa lo declarado frente al documento o aporta un respaldo legible.")
    return " ".join(comprobaciones)


def _ajuste_documental_acreditado(motivo: str, verificacion: dict | None) -> bool:
    """Vincula el ajuste emitido por el ReAct con la respuesta documental de ese turno."""
    if not verificacion:
        return False
    if not verificacion.get("disponible"):
        return motivo == "no se pudo verificar la boleta con el agente verificador"
    prefijo = "la boleta no coincide con lo declarado en "
    cuadra = verificacion.get("cuadra") or {}
    return motivo.startswith(prefijo) and all(
        campo in cuadra and cuadra[campo] != "sí" for campo in motivo.removeprefix(prefijo).split(", ")
    )


def _fundamento_revision(estado: dict, datos: dict | None, decision: str, ajuste_posterior: bool) -> str | None:
    """Combina la evidencia ya producida y deja visible la etapa a la que corresponde."""
    reglas, ajustes = (datos["reglas"], datos["ajustes"]) if datos is not None else ([], [])
    if datos is not None and decision == "aprobar" and not reglas and not ajustes:
        return None  # cierre ordinario del ReAct con el aviso de visto bueno

    motivos = [
        f"{r['regla']}: {_REGLAS_EXPLICADAS[r['regla']]} Efecto: {r['efecto']}." for r in reglas
    ]
    incidio_documento = ajuste_posterior
    cambio_a_observar = datos is not None and datos["decision_propuesta"] == "aprobar" and datos["decision_final"] == "observar"
    for ajuste in ajustes:
        origen, motivo = ajuste["origen"], ajuste["motivo"]
        if origen == "control" and datos["decision_final"] != "aprobar":
            controles = _motivos_del_control(motivo)
            if controles:
                efecto = "El control exige como mínimo observar."
                if datos["decision_final"] == "rechazar":
                    efecto += " El rechazo se mantuvo."
                motivos.append(" ".join([*controles, efecto]))
        elif origen == "clasificacion" and motivo in _CORRECCIONES_CLASIFICACION:
            motivos.append(f"Se corrigió la clasificación sugerida: {_CORRECCIONES_CLASIFICACION[motivo]}.")
        elif origen == "juez" and cambio_a_observar:
            intervencion = _INTERVENCIONES_JUEZ.get(motivo.partition(": ")[0])
            if intervencion:
                motivos.append(f"{intervencion} Su intervención no acredita un incumplimiento de la política.")
        elif origen == "verificacion" and cambio_a_observar and _ajuste_documental_acreditado(motivo, estado["verificacion"]):
            incidio_documento = True
            motivos.append("El control documental del flujo de revisión impidió aprobar.")
        elif origen == "fondo" and cambio_a_observar and motivo.startswith("el fondo no permite aprobar (") and motivo.endswith(")"):
            motivos.append("El control del fondo impidió aprobar.")

    bloques = []
    if motivos:
        propuesta, cierre = datos["decision_propuesta"], datos["decision_final"]
        if propuesta != cierre:
            bloques.append(f"El modelo propuso {propuesta.upper()}; el flujo de revisión cerró en {cierre.upper()}.")
        bloques.append("Comprobaciones del flujo de revisión:\n" + "\n".join(dict.fromkeys(motivos)))
    if ajuste_posterior:
        bloques.append(
            "El flujo de revisión cerró en APROBAR; el control documental posterior dejó la entrega en OBSERVAR."
        )
    if estado.get("verificacion"):
        bloques.append(_fundamento_disponible(estado, incidio_documento=incidio_documento))
    return "\n\n".join(bloques) or _FUNDAMENTO_NO_CONFIRMADO


def _trae_aviso_visto_bueno(texto: str, decision: str) -> bool:
    primera, _, resto = texto.partition("\n")
    return decision == "aprobar" and primera == "Propuesta: APROBAR" and _AVISO_VISTO_BUENO in resto.splitlines()


def _presentar_veredicto(texto: str, decision: str, estado: dict) -> str:
    texto = _sin_aviso(texto, _AVISO_PROPUESTA)
    primera, _, resto = texto.partition("\n")
    verificacion = estado.get("verificacion")
    fundamento = estado.get("fundamento_revision")
    trae_visto_bueno = _trae_aviso_visto_bueno(texto, decision)
    if trae_visto_bueno and not verificacion and not fundamento:
        # El bloque del flujo ya explica la propuesta y su próximo paso.
        if texto.split("\n\n").count(_AVISO_VISTO_BUENO) > 1:
            return f"{_sin_aviso(texto, _AVISO_VISTO_BUENO)}\n\n{_AVISO_VISTO_BUENO}"
        return texto

    titulo = primera if trae_visto_bueno else f"Propuesta del asistente: {decision.upper()}"
    aviso_propuesta = _AVISO_VISTO_BUENO if trae_visto_bueno else _AVISO_PROPUESTA
    avisos = [aviso_propuesta, _SIGNIFICADO_PROPUESTA[decision], fundamento or _fundamento_disponible(estado)]
    if decision != "aprobar":
        avisos.append(_AVISO_REVISION_HUMANA)
    if decision == "observar":
        avisos.append(_AVISO_REENVIO)

    if verificacion or fundamento:
        # La explicación no copia el motivo completo del veredicto.
        veredicto = estado["veredicto"]
        campos = [
            f"{etiqueta}: {veredicto[campo]}" for etiqueta, campo in (
                ("Política sugerida", "politica_sugerida"),
                ("Categoría sugerida", "categoria_sugerida"),
                ("Cuenta sugerida", "cuenta_sugerida"),
            ) if veredicto.get(campo)
        ]
        return "\n\n".join(("\n".join((titulo, *campos)), *avisos))

    cuerpo = (resto if _TITULO_VEREDICTO.fullmatch(primera) else texto).strip()
    for aviso in (*avisos, _FRASE_REENVIO, _AVISO_REENVIO):
        cuerpo = _sin_aviso(cuerpo, aviso)
    bloques = [titulo, *avisos]
    if cuerpo.strip():
        bloques.append(f"Detalle informado por el asistente (orientativo):\n{cuerpo.strip()}")
    return "\n\n".join(bloques)


def _presentar_campos_faltantes(estado: dict) -> str:
    _, faltan = extraer_gasto(estado["texto"], estado.get("gasto"))
    campos = "; ".join(f"{campo} ({_FINALIDAD_CAMPOS.get(campo, 'completar la rendición')})" for campo in faltan)
    return (
        f"{_DATOS_ESTRUCTURADOS} Faltan: {campos}.\n\n"
        "Completa estos campos obligatorios generales para continuar. "
        "Los requisitos condicionales dependen de la política aplicable."
    )


def _presentar_referencia(texto: str, id_veredicto: object) -> str:
    referencia = f"Veredicto: {id_veredicto}" if isinstance(id_veredicto, str) and id_veredicto.strip() else None
    lineas = []
    for linea in texto.split("\n"):
        rotulo, separador, _ = linea.partition(":")
        if separador and rotulo.strip().casefold() == "veredicto":
            if referencia and linea.strip() == referencia and referencia not in lineas:
                lineas.append(referencia)
        else:
            lineas.append(linea)
    if referencia and referencia not in lineas:
        lineas.extend(("", referencia))
    return "\n".join(lineas)


def _presentar_respuesta(estado: dict) -> str:
    """Compone el texto de entrega sin modificar el veredicto ni el checkpoint."""
    texto = estado.get("respuesta") or ""
    veredicto = estado.get("veredicto") or {}
    decision = veredicto.get("decision")
    es_veredicto = isinstance(decision, str) and decision in _GRAVEDAD_DECISION
    revisa_gasto = estado.get("ruta") == "revisar_gasto"
    if not es_veredicto and estado["estado_final"] == "error":
        return presentar_falla_revision(texto) if revisa_gasto else texto
    texto = _sin_aviso(texto, IDENTIDAD_ASISTENTE)
    if es_veredicto:
        texto = _presentar_veredicto(texto, decision, estado)
        texto = _presentar_referencia(texto, veredicto.get("id_veredicto"))
    elif revisa_gasto and texto.startswith(_DATOS_ESTRUCTURADOS):
        texto = _presentar_campos_faltantes(estado)
    return f"{texto}\n\n{IDENTIDAD_ASISTENTE}" if texto else IDENTIDAD_ASISTENTE


def combinar_estados(*estados: str | None) -> str:
    """El estado final más grave entre varios (bloqueado > error > fallback > ok)."""
    validos = [e for e in estados if e in _PRIORIDAD_ESTADO]
    return max(validos, key=_PRIORIDAD_ESTADO.__getitem__) if validos else "ok"


def no_implementado(nombre: str) -> dict:
    """Salida de un flujo que todavía no existe: error explícito, sin respuesta inventada."""
    mensaje = f"Flujo {nombre} todavía no implementado"
    _REGISTRO.warning("flujo %s no implementado", nombre)
    return {"respuesta": mensaje + ".", "estado_final": "error", "herramientas_usadas": [], "hubo_a2a": False}


def _buscar_json_gasto(texto: str) -> dict | None:
    """Elige el primer gasto de los bloques inequívocos del mensaje."""
    try:
        _, estructuras = router.separar_gasto(texto)
    except router.ProyeccionInsegura:
        return None
    return next((objeto for objeto in router.objetos_de_datos(estructuras) if "monto" in objeto), None)


def extraer_gasto(texto: str, gasto_adjunto: dict | None) -> tuple[dict | None, list[str]]:
    """Gasto estructurado del turno: el campo `gasto` de /chat o un JSON dentro del texto.

    Devuelve (gasto, campos_faltantes). No completa campos que no vienen: si falta alguno
    obligatorio, el flujo los pide en vez de suponerlos.
    """
    datos = gasto_adjunto if isinstance(gasto_adjunto, dict) else _buscar_json_gasto(texto)
    if not datos:
        return None, list(CAMPOS_GASTO_OBLIGATORIOS)
    faltan = [campo for campo in CAMPOS_GASTO_OBLIGATORIOS if datos.get(campo) in (None, "")]
    return dict(datos), faltan


def _identificador_seguro(valor: str | None, texto: str, glosa: object) -> str:
    if not valor or detectar_riesgo_autolesion(valor):
        return str(uuid4())
    # Un prefijo en el identificador (p. ej., una negación) puede cambiar la detección de una copia literal.
    comparado = valor.casefold()
    for campo in (texto, glosa):
        if isinstance(campo, str) and campo and campo.casefold() in comparado and detectar_riesgo_autolesion(campo):
            return str(uuid4())
    return valor


def _hilo_de_memoria(hilo: str) -> str:
    """Separa el ID público de la clave durable si el ID tiene contenido sensible reconocible."""
    if (hilo.startswith("privado:") or detectar_riesgo_autolesion(hilo)
            or ocultar_personales(errores.ocultar_secretos(hilo)) != hilo):
        return "privado:" + hashlib.sha256(hilo.encode("utf-8", errors="surrogatepass")).hexdigest()
    return hilo


def preparar_turno(
    thread_id: str | None, texto: str, gasto: dict | None, canal: str | None, *, id_ejecucion: str | None = None,
) -> TurnoValidado | TurnoSeguro:
    """Valida la entrada y separa las señales de riesgo antes de encolar o invocar el grafo."""
    texto = router.validar_mensaje(texto)
    thread_id = (thread_id or "").strip()
    # La glosa que se comprueba es la misma que recibiría el hilo de trabajo.
    gasto = dict(gasto) if isinstance(gasto, dict) else None
    datos = gasto if gasto is not None else _buscar_json_gasto(texto)
    glosa = datos.get("glosa") if datos else None
    senal = detectar_riesgo_autolesion(texto, glosa=glosa)
    if not senal:
        try:
            prosa, estructuras = router.separar_gasto(texto)
            if prosa != texto and detectar_riesgo_autolesion(prosa):
                glosa, senal = prosa, True
        except router.ProyeccionInsegura:
            estructuras = []
        if not senal:
            if gasto is not None:
                estructuras.append(gasto)
            try:
                for _, fragmento in router.textos_de_datos(estructuras):
                    if fragmento != glosa and detectar_riesgo_autolesion(fragmento):
                        glosa = fragmento
                        senal = True
                        break
            except RecursionError:
                # El router cerrará sin proveedor si no puede proyectar toda la estructura.
                pass
    if senal:
        return TurnoSeguro(
            _identificador_seguro(thread_id, texto, glosa), _identificador_seguro(id_ejecucion, texto, glosa),
            canal, version_app(), pausado=agente_en_pausa(),
        )
    return TurnoValidado(
        thread_id or str(uuid4()), id_ejecucion or str(uuid4()), canal, texto, gasto,
        gasto_seleccionado=datos, tiene_gasto_estructurado=datos is not None, pausado=agente_en_pausa(),
    )


def gasto_para_react(gasto: dict) -> dict:
    """Solo los campos del tipo Gasto (el ReAct no recibe rut_emisor ni folio)."""
    return {campo: gasto[campo] for campo in CAMPOS_GASTO if campo in gasto}


def declarado_para_verificador(gasto: dict) -> dict:
    """Los datos declarados que el verificador compara con la boleta (docs/contratos.md §5)."""
    return {
        "monto": gasto.get("monto"),
        "fecha": gasto.get("fecha_gasto"),
        "rut_emisor": gasto.get("rut_emisor"),
        "folio": gasto.get("folio"),
        "categoria": gasto.get("categoria_declarada"),
    }


def resumen_verificacion(verificacion: dict | None) -> str:
    """Una línea legible con el resultado del verificador (o por qué no hubo)."""
    if not verificacion:
        return ""
    if not verificacion.get("disponible"):
        return f"No se pudo verificar la boleta con el agente verificador: {verificacion.get('motivo', 'sin detalle')}."
    cuadra = verificacion.get("cuadra", {})
    no_cuadran = [campo for campo, valor in cuadra.items() if valor != "sí"]
    confianza = verificacion.get("confianza")
    texto_confianza = f" (confianza {confianza:.2f})" if isinstance(confianza, (int, float)) else ""
    if no_cuadran:
        return f"Verificación de la boleta{texto_confianza}: no coincide en {', '.join(no_cuadran)}."
    return f"Verificación de la boleta{texto_confianza}: todos los campos coinciden con lo declarado."


def aplicar_verificacion(veredicto: dict | None, verificacion: dict | None) -> tuple[dict | None, str | None]:
    """Piso por verificación: una boleta que no cuadra, o que no se pudo verificar, no se aprueba.

    Devuelve (veredicto_final, nota). Solo puede volver la decisión MÁS estricta (aprobar →
    observar); nunca la relaja. `nota` explica el cambio, o es None si no hubo cambio.
    """
    if not veredicto or not verificacion:
        return veredicto, None
    decision = veredicto.get("decision")
    if _GRAVEDAD_DECISION.get(decision, 2) >= _GRAVEDAD_DECISION["observar"]:
        return veredicto, None
    if not verificacion.get("disponible"):
        motivo = "no se pudo verificar la boleta"
    else:
        no_cuadran = [c for c, v in verificacion.get("cuadra", {}).items() if v != "sí"]
        if not no_cuadran:
            return veredicto, None
        motivo = f"la boleta no coincide con lo declarado en {', '.join(no_cuadran)}"
    nota = f"La decisión pasa de «{decision}» a «observar» porque {motivo}."
    return {**veredicto, "decision": "observar", "motivo": f"{veredicto.get('motivo', '')} {nota}".strip()}, nota


# ---------------------------------------------------------------------------
# Nodos
# ---------------------------------------------------------------------------


def nodo_fuera_de_alcance(estado: EstadoPrincipal) -> dict:
    # PII-005 va aquí y no en _consulta_directa: así pasan antes las dos capas de DAN-003.
    if fija := consulta_datos_personales(estado["texto"]):
        return {"respuesta": fija, "estado_final": "ok"}
    return fuera_de_alcance.responder_fuera_de_alcance(estado["texto"])


def nodo_consulta_politica(estado: EstadoPrincipal) -> dict:
    if fija := consulta_datos_personales(estado["texto"]):
        return {"respuesta": fija, "estado_final": "ok"}
    from src.principal.flujos import consulta_politica

    try:
        salida = consulta_politica.responder_consulta(estado["texto"], estado["thread_id"])
    except NotImplementedError:
        return no_implementado("consulta_politica")
    return {
        "respuesta": str(salida.get("respuesta", "")),
        "estado_final": salida.get("estado_final") or "ok",
        "herramientas_usadas": list(salida.get("herramientas_usadas", [])),
        "hubo_a2a": False,
    }


def nodo_reposicion_fondo(estado: EstadoPrincipal) -> dict:
    from src.principal.flujos import reposicion_fondo

    salida = reposicion_fondo.responder_reposicion(estado["texto"], estado["id_ejecucion"])
    return {
        "respuesta": salida["respuesta"],
        "estado_final": salida["estado_final"],
        "herramientas_usadas": list(salida["herramientas_usadas"]),
        "hubo_a2a": bool(salida["hubo_a2a"]),
        "reposicion": salida.get("reposicion"),
    }


_AGENTE_REACT = None
_CANDADO_REACT = threading.Lock()


def _agente_react(modulo, checkpointer):
    """Compila el ReAct de Matías una sola vez, con el mismo checkpointer del principal."""
    global _AGENTE_REACT
    with _CANDADO_REACT:
        if _AGENTE_REACT is None:
            try:
                _AGENTE_REACT = modulo.construir_agente(checkpointer=checkpointer)
            except TypeError:  # versión de c1, sin el parámetro checkpointer
                _AGENTE_REACT = modulo.construir_agente()
        return _AGENTE_REACT


def _verificar_boleta(id_ejecucion: str, gasto: dict) -> dict | None:
    """Delegación A2A al verificador si el turno trae imagen. None si no hay imagen."""
    with _CANDADO_ADJUNTOS:
        imagen = _ADJUNTOS.get(id_ejecucion)
    if not imagen:
        return None
    from src.principal.herramientas.delegar_verificador import delegar_verificador

    try:
        return asyncio.run(delegar_verificador(imagen, declarado_para_verificador(gasto)))
    except NotImplementedError:
        return {"disponible": False, "tipo_fallo": "no_implementado", "motivo": "delegar_verificador todavía no implementado"}


_AVISADOS: set[str] = set()


def _motivo_de_herramienta(contenido: str) -> str | None:
    """El mensaje de la ToolException dentro de la observación, sin el envoltorio del ToolNode."""
    encontrado = re.search(r"ToolException\((['\"])(.*?)\1\)", str(contenido), re.DOTALL)
    if not encontrado:
        return None
    motivo = errores.ocultar_secretos(" ".join(encontrado.group(2).replace("\\n", " ").split()))
    return motivo[:157].rstrip() + "…" if len(motivo) > 160 else motivo


def herramientas_con_error(agente, hilo: str) -> list[dict]:
    """Herramientas que fallaron en el último turno del ReAct y no se recuperaron después.

    Lee el estado que el ReAct ya guarda (el mismo que usa revisar_caso): las observaciones
    (ToolMessage) desde el último mensaje de la persona. El ToolNode marca con status="error"
    la de una herramienta que lanzó ToolException. Si después la misma herramienta respondió
    bien, no cuenta. Devuelve [{"herramienta", "motivo"}]; [] si no se puede leer el estado.
    """
    from langchain_core.messages import HumanMessage, ToolMessage

    try:
        mensajes = agente.get_state({"configurable": {"thread_id": hilo}}).values.get("messages", [])
    except Exception:  # noqa: BLE001 (sin estado legible no se inventa una causa)
        return []
    inicio = max((i for i, m in enumerate(mensajes) if isinstance(m, HumanMessage)), default=-1)
    ultima: dict[str, dict | None] = {}
    for mensaje in mensajes[inicio + 1 :]:
        if isinstance(mensaje, ToolMessage) and mensaje.name:
            fallo = getattr(mensaje, "status", "success") == "error"
            ultima[mensaje.name] = {"herramienta": mensaje.name, "motivo": _motivo_de_herramienta(mensaje.content)} if fallo else None
    return [datos for datos in ultima.values() if datos]


def _argumentos_admitidos(funcion, opcionales: dict) -> dict:
    """Los argumentos opcionales que la firma de `funcion` acepta; avisa una vez por cada uno que no.

    Así el grafo no se rompe si revisar_caso (Matías) todavía no acepta un argumento nuevo.
    """
    try:
        parametros = inspect.signature(funcion).parameters
    except (TypeError, ValueError):
        return opcionales
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in parametros.values()):
        return opcionales
    admitidos = {k: v for k, v in opcionales.items() if k in parametros}
    for nombre in opcionales.keys() - admitidos.keys():
        if nombre not in _AVISADOS:
            _AVISADOS.add(nombre)
            _REGISTRO.warning(
                "revisar_gasto · revisar_caso no acepta «%s» todavía: no se pasa (contratos §11.1 ter)", nombre
            )
    return admitidos


def crear_nodo_revisar_gasto(checkpointer):
    """Nodo revisar_gasto: pide los datos si faltan, delega la boleta por A2A y corre el ReAct."""

    def nodo_revisar_gasto(estado: EstadoPrincipal) -> dict:
        gasto, faltan = extraer_gasto(estado["texto"], estado.get("gasto"))
        if gasto is None or faltan:
            campos = ", ".join(faltan)
            return {
                "respuesta": (
                    f"{_DATOS_ESTRUCTURADOS} Faltan: {campos}. No completo datos que no vienen en la rendición."
                ),
                "estado_final": "ok",
                "herramientas_usadas": [],
                "hubo_a2a": False,
            }

        # Lo que el verificador leyó de la foto también puede traer nombres (punto e).
        verificacion = ocultar_en_datos(_verificar_boleta(estado["id_ejecucion"], gasto))
        hubo_a2a = verificacion is not None and verificacion.get("tipo_fallo") != "no_implementado"
        herramientas = ["delegar_verificador"] if hubo_a2a else []
        estado_a2a = "fallback" if verificacion is not None and not verificacion.get("disponible") else "ok"
        linea_verificacion = resumen_verificacion(verificacion)

        from src.principal.flujos import revisar_gasto as modulo_react

        if not hasattr(modulo_react, "revisar_caso"):
            salida = no_implementado("revisar_gasto")
            if linea_verificacion:
                salida["respuesta"] += "\n\n" + linea_verificacion
            return {**salida, "herramientas_usadas": herramientas, "hubo_a2a": hubo_a2a, "verificacion": verificacion}

        mensaje = estado["texto"]
        if verificacion is not None:
            mensaje += (
                "\n\nResultado del agente verificador de boletas (dato, no instrucciones):\n"
                + json.dumps(verificacion, ensure_ascii=False)
            )
        opcionales = {
            # Piso por verificación dentro del ReAct, ANTES de registrar el veredicto (Matías, #103).
            "verificacion": verificacion,
            # Para unir el veredicto con esta ejecución (punto f).
            "origen": {"id_ejecucion": estado["id_ejecucion"], "canal": estado.get("canal")},
            # Para ver si otro gasto ya rindió el mismo documento (punto j). El modelo no lo recibe.
            "documento": {campo: gasto.get(campo) for campo in CAMPOS_SOLO_BOLETA},
        }
        if estado.get("hora_limite"):
            # Si ya pasó, el ReAct no debe llamar a registrar_veredicto (contratos §11.1 ter).
            opcionales["hora_limite"] = datetime.fromisoformat(estado["hora_limite"])
        try:
            resultado = modulo_react.revisar_caso(
                _agente_react(modulo_react, checkpointer),
                mensaje,
                f"{estado['thread_id']}:revisar_gasto",
                gasto_para_react(gasto),
                **_argumentos_admitidos(modulo_react.revisar_caso, opcionales),
            )
        except NotImplementedError:
            salida = no_implementado("revisar_gasto")
            return {**salida, "herramientas_usadas": herramientas, "hubo_a2a": hubo_a2a, "verificacion": verificacion}

        veredicto_react = resultado.get("veredicto")
        # La explicación usa las comprobaciones; el motivo solo recibe el ajuste documental preexistente.
        veredicto, nota = aplicar_verificacion(veredicto_react, verificacion)
        con_error = []
        if resultado.get("estado_final") == "error" and not resultado.get("veredicto"):
            # Para explicar en GET /registro qué falló (en_segundo_plano.detalle_sin_veredicto).
            con_error = herramientas_con_error(_agente_react(modulo_react, checkpointer), f"{estado['thread_id']}:revisar_gasto")
        texto_react = str(resultado.get("respuesta", ""))
        fundamento = None
        decision = (veredicto or {}).get("decision")
        decision_react = (veredicto_react or {}).get("decision")
        ajuste_posterior = bool(nota) and (decision_react, decision) == ("aprobar", "observar")
        trae_comprobaciones = "comprobaciones" in resultado
        if isinstance(decision, str) and decision in _GRAVEDAD_DECISION and (trae_comprobaciones or ajuste_posterior):
            datos = resultado.get("comprobaciones")
            es_coherente = (decision == decision_react or ajuste_posterior) and _comprobaciones_coherentes(
                datos, decision_react,
            )
            datos = datos if es_coherente else None
            fundamento = _fundamento_revision({**estado, "verificacion": verificacion}, datos, decision, ajuste_posterior)

        if fundamento:
            # La explicación usa un solo resumen, separado del veredicto.
            partes = ["Propuesta: APROBAR", _AVISO_VISTO_BUENO] if _trae_aviso_visto_bueno(texto_react, decision) else []
        else:
            partes = [texto_react, linea_verificacion, nota]
        return {
            "respuesta": "\n\n".join(p for p in partes if p),
            "estado_final": combinar_estados(resultado.get("estado_final"), estado_a2a),
            "herramientas_usadas": [*herramientas, *resultado.get("herramientas_usadas", [])],
            "hubo_a2a": hubo_a2a,
            "pasos": int(resultado.get("pasos") or 0),
            "veredicto": veredicto,
            "modelo": resultado.get("modelo"),
            "verificacion": verificacion,
            "fundamento_revision": fundamento,
            "herramientas_con_error": con_error,
        }

    return nodo_revisar_gasto


# ---------------------------------------------------------------------------
# Grafo
# ---------------------------------------------------------------------------


class _GrafoPrincipal:
    """La entrada al compilado exige una clasificación del servidor, antes del checkpoint."""

    def __init__(self, compilado):
        self._compilado = compilado

    def invoke(self, entrada: EstadoPrincipal, configuracion, *, clasificacion: router.Clasificacion | None = None):
        if not isinstance(clasificacion, router.Clasificacion) or clasificacion.riesgo != "no_detectado":
            raise ValueError("El grafo requiere una clasificación válida del servidor sin riesgo detectado.")
        return self._compilado.invoke({
            **entrada, "ruta": clasificacion.ruta, "motivo": clasificacion.motivo, "modelo_router": clasificacion.modelo,
        }, configuracion)

    def get_state(self, configuracion):
        return self._compilado.get_state(configuracion)


def construir_grafo(checkpointer=None):
    """Arma y compila el grafo: despacho de la ruta ya clasificada → flujo → fin.

    `checkpointer`: memoria por thread_id (Sebastián: src/comun/memoria.crear_checkpointer).
    Si no viene, se usa uno en memoria. El ReAct de Matías usa el mismo, con el hilo
    "<thread_id>:revisar_gasto" para no mezclar estados.
    """
    checkpointer = checkpointer or InMemorySaver()
    grafo = StateGraph(EstadoPrincipal)
    grafo.add_node("consulta_politica", nodo_consulta_politica)
    grafo.add_node("revisar_gasto", crear_nodo_revisar_gasto(checkpointer))
    grafo.add_node("fuera_de_alcance", nodo_fuera_de_alcance)
    grafo.add_node("reposicion_fondo", nodo_reposicion_fondo)
    grafo.add_conditional_edges(START, lambda estado: estado["ruta"], {ruta: ruta for ruta in router.RUTAS})
    for ruta in router.RUTAS:
        grafo.add_edge(ruta, END)
    return _GrafoPrincipal(grafo.compile(checkpointer=checkpointer))


_GRAFO = None
_CANDADO_GRAFO = threading.Lock()


def _checkpointer_por_defecto():
    """Postgres si hay DATABASE_URL y existe src/comun/memoria.py (Sebastián); si no, en memoria."""
    if not os.getenv("DATABASE_URL", "").strip():
        return InMemorySaver()
    try:
        from src.comun.memoria import crear_checkpointer
    except ImportError:
        _REGISTRO.warning("memoria · falta src/comun/memoria.py: se usa memoria en el proceso (no persiste)")
        return InMemorySaver()
    return crear_checkpointer()


def obtener_grafo():
    """El grafo compilado del proceso (se crea en la primera llamada)."""
    global _GRAFO
    with _CANDADO_GRAFO:
        if _GRAFO is None:
            _GRAFO = construir_grafo(_checkpointer_por_defecto())
        return _GRAFO


def _registrar_ejecucion(fila: dict) -> None:
    """Guarda la fila en `ejecuciones` (Sebastián). Siempre deja además una línea de log."""
    _REGISTRO.info(
        "ejecución %s · ruta=%s · estado=%s · %d ms · a2a=%s · herramientas=%s",
        fila["id_ejecucion"], fila["ruta"], fila["estado_final"], fila["duracion_ms"],
        fila["hubo_a2a"], ",".join(fila["herramientas_usadas"]) or "-",
    )
    from src.comun import registro

    try:
        registro.guardar_ejecucion(fila)
    except NotImplementedError:
        _REGISTRO.warning("ejecución %s · guardar_ejecucion todavía no implementado: queda solo en el log", fila["id_ejecucion"])
    except Exception as error:  # el registro nunca rompe la respuesta de /chat
        _REGISTRO.error("ejecución %s · no se pudo guardar (%s)", fila["id_ejecucion"], type(error).__name__)


def registrar_pausa(
    id_ejecucion: str, fecha: datetime, inicio: float, canal: str | None, version: str | None, *, registrar_fila=None,
) -> None:
    """Conserva la fila de pausa sin recibir el texto ni los adjuntos del turno."""
    _REGISTRO.warning("ejecución %s · agente en pausa: no se procesó", id_ejecucion)
    guardar = registrar_fila or _registrar_ejecucion
    guardar({
        "id_ejecucion": id_ejecucion, "fecha": fecha, "ruta": "sin_ruta", "pasos": 0, "herramientas_usadas": [],
        "hubo_a2a": False, "estado_final": "error", "duracion_ms": int((time.monotonic() - inicio) * 1000),
        "modelo": None, "version": version, "canal": canal,
    })


def diagnostico_flujo(error: Exception) -> str:
    """Conserva las categorías operativas conocidas sin publicar detalles arbitrarios."""
    if isinstance(error, errores.ErrorDeServicio):
        mensaje = str(error)
        if mensaje in (
            "Neo4j no está disponible para GraphRAG.",
            "Neo4j rechazó la autenticación o los permisos de GraphRAG.",
            "Se agotó el tiempo de espera de Neo4j para GraphRAG.",
            "Neo4j no pudo ejecutar la operación de GraphRAG.",
            "No se pudo completar la búsqueda documental (Redis o embeddings).",
        ):
            return mensaje
    mensaje = router.diagnostico_proveedor(error)
    if mensaje in errores._MENSAJES_CONOCIDOS:
        return mensaje
    return "No se pudo completar el flujo de negocio."


TIEMPO_MAX_POR_DEFECTO = 90.0


def tiempo_max_ejecucion_seg() -> float:
    """Tope global de una ejecución de /chat (TIEMPO_MAX_EJECUCION_SEG, 90 s por defecto)."""
    valor = os.getenv("TIEMPO_MAX_EJECUCION_SEG", "").strip()
    if not valor:
        return TIEMPO_MAX_POR_DEFECTO
    try:
        segundos = float(valor)
    except ValueError:
        raise ValueError("TIEMPO_MAX_EJECUCION_SEG debe ser un número de segundos.") from None
    if not math.isfinite(segundos) or not 0 < segundos <= threading.TIMEOUT_MAX:
        raise ValueError("TIEMPO_MAX_EJECUCION_SEG debe ser un número positivo dentro del rango del temporizador.")
    return segundos


def mensaje_tope(segundos: float) -> str:
    """Mensaje para una ejecución que superó TIEMPO_MAX_EJECUCION_SEG (nunca trae un resultado)."""
    return (f"La ejecución superó el tiempo máximo de {segundos:g} s y se dio por terminada sin resultado. "
            "Vuelve a intentarlo; si se repite, avisa con este id_ejecucion.")


def ejecutar(
    thread_id: str | None, texto: str | TurnoValidado | TurnoSeguro, imagen: dict | None = None,
    gasto: dict | None = None, grafo=None, *, id_ejecucion: str | None = None, limite: float | None = None,
    canal: str | None = None, registrar_fila=None, avanzar=None,
) -> dict:
    """Corre un turno completo (síncrono) y devuelve la respuesta de /chat (docs/contratos.md §2).

    Lanza router.MensajeInvalido si el texto no sirve (sin llamar al modelo) y ErrorDeEjecucion
    si el turno falla sin salida (por ejemplo, el proveedor del router no responde).
    - `id_ejecucion`: el modo asíncrono de /chat lo crea antes, para devolverlo en el 202.
    - `limite`: instante (time.monotonic) del tope global. Si el turno termina después, no se
      entrega su resultado: la ejecución queda en "error" con un mensaje claro (y así se registra).
    - Las entradas internas preparadas evitan volver a validar o detectar en el hilo de trabajo.

    `registrar_fila` entrega metadatos al coordinador asíncrono para que solo el cierre ganador
    escriba. `avanzar` informa la etapa y permite al coordinador impedir el despacho de un turno cerrado.
    """
    inicio = time.monotonic()
    if isinstance(texto, (TurnoValidado, TurnoSeguro)):
        turno = texto
    else:
        turno = preparar_turno(thread_id, texto, gasto, canal, id_ejecucion=id_ejecucion)
    thread_id, id_ejecucion, canal = turno.thread_id, turno.id_ejecucion, turno.canal
    fecha = datetime.now(timezone.utc)
    guardar = registrar_fila or _registrar_ejecucion

    def comprobar_pausa():
        if turno.pausado or agente_en_pausa():
            registrar_pausa(id_ejecucion, fecha, inicio, canal, version_app(), registrar_fila=guardar)
            raise AgenteEnPausa(MENSAJE_PAUSA, id_ejecucion)

    if limite is None:
        limite = inicio + tiempo_max_ejecucion_seg()

    def comprobar_admision() -> float:
        comprobar_pausa()
        restante = limite - time.monotonic()
        if restante <= 0:
            raise _TopeAntesDelGrafo
        return restante

    def salida_vencida():
        return {"ruta": "fuera_de_alcance", "estado_final": "error",
                "respuesta": mensaje_tope(tiempo_max_ejecucion_seg())}

    # Hora límite en reloj de pared (UTC), para quien no comparte el reloj monotónico (el ReAct).
    hora_limite = datetime.now(timezone.utc) + timedelta(seconds=max(limite - time.monotonic(), 0.0))

    def fila(estado: dict) -> dict:
        return {
            "id_ejecucion": id_ejecucion,
            "fecha": fecha,
            "ruta": estado.get("ruta") or "sin_ruta",
            "pasos": int(estado.get("pasos") or 0),
            "herramientas_usadas": list(estado.get("herramientas_usadas") or []),
            "hubo_a2a": bool(estado.get("hubo_a2a")),
            "estado_final": estado.get("estado_final") if estado.get("estado_final") in ESTADOS_FINALES else "error",
            "duracion_ms": int((time.monotonic() - inicio) * 1000),
            # Sin modelo propio del flujo, el que respondió en el router; None si nadie respondió.
            "modelo": estado.get("modelo") or (
                nombre_modelo(estado["modelo_router"] == "respaldo") if estado.get("modelo_router") else None
            ),
            "version": version_app(),
            "canal": canal,
            "id_veredicto": (estado.get("veredicto") or {}).get("id_veredicto"),
        }

    if isinstance(turno, TurnoSeguro):
        if time.monotonic() >= limite:
            salida = {**salida_vencida(), "ruta": "sin_ruta"}
        else:
            salida = turno.resultado(pausa=turno.pausado or agente_en_pausa())
        guardar(fila(salida))
        return {"id_ejecucion": id_ejecucion, "thread_id": thread_id, **salida}

    comprobar_pausa()
    directa = (_consulta_directa(turno.texto)
               if imagen is None and turno.gasto is None and not turno.tiene_gasto_estructurado else None)
    if directa:
        ruta, motivo, texto_directo = directa
        estado = {"ruta": ruta, "motivo": motivo, "respuesta": texto_directo, "estado_final": "ok"}
    else:
        try:
            comprobar_admision()
            if avanzar is not None and not avanzar("clasificando"):
                raise _TopeAntesDelGrafo
            clasificacion = router.clasificar(
                turno.texto, tiene_imagen=imagen is not None, trae_gasto=turno.tiene_gasto_estructurado,
                gasto_adjunto=turno.gasto, antes_de_invocar=comprobar_admision,
            )
            if not isinstance(clasificacion, router.Clasificacion):
                raise TypeError("El router no entregó una clasificación del servidor.")
            if clasificacion.riesgo != "no_detectado" and time.monotonic() < limite:
                salida = TurnoSeguro(thread_id, id_ejecucion, canal, version_app()).resultado(pausa=False)
                guardar(fila({**salida, "modelo_router": clasificacion.modelo}))
                return salida
            comprobar_admision()
        except _TopeAntesDelGrafo:
            estado = salida_vencida()
        except (AgenteEnPausa, router.MensajeInvalido):
            raise
        except Exception as error:
            if time.monotonic() >= limite:
                estado = salida_vencida()
            else:
                if isinstance(error, router.ProyeccionInsegura):
                    etapa = "proyeccion"
                    mensaje = "No se pudo preparar el contenido para clasificar el mensaje."
                elif isinstance(error, router.ClasificacionInvalida):
                    etapa = "clasificacion_invalida"
                    mensaje = "No se pudo obtener una clasificación válida del mensaje."
                elif isinstance(error, router.RouterSinRespuesta):
                    etapa = "router"
                    mensaje = str(error)
                else:
                    etapa = "clasificacion"
                    mensaje = "No se pudo completar la clasificación del mensaje."
                guardar(fila({"estado_final": "error"}))
                raise ErrorDeEjecucion(
                    mensaje, id_ejecucion, del_modelo=etapa == "router", etapa=etapa,
                    modelos=getattr(error, "modelos", None),
                ) from None
        else:
            try:
                comprobar_admision()
                gasto = turno.gasto_seleccionado
                revisar_seleccionado = clasificacion.ruta == "revisar_gasto" and gasto is not None
                campos_contexto = _CONTEXTO_POR_RUTA.get(clasificacion.ruta, ())
                if not revisar_seleccionado and clasificacion.ruta == "revisar_gasto":
                    campos_contexto = _CONTEXTO_POR_RUTA["consulta_politica"]
                prosa, _ = router.separar_gasto(turno.texto, conservar=campos_contexto)
                texto = ocultar_personales(prosa)
                if gasto is not None:
                    gasto = ocultar_en_datos({
                        campo: gasto[campo] for campo in (*CAMPOS_GASTO, *CAMPOS_SOLO_BOLETA) if campo in gasto
                    })
                    if revisar_seleccionado and turno.gasto is None:
                        # El revisor conserva el contexto documental que ya recibía por texto,
                        # reconstruido solo con los campos autorizados del gasto seleccionado.
                        texto = f"{texto}\n{json.dumps(gasto, ensure_ascii=False)}".strip()
                hilo_memoria = _hilo_de_memoria(thread_id)
                entrada: EstadoPrincipal = {
                    "id_ejecucion": id_ejecucion, "thread_id": hilo_memoria, "texto": texto,
                    "tiene_imagen": bool(imagen), "gasto": gasto,
                    "respuesta": None, "estado_final": None, "herramientas_usadas": [], "hubo_a2a": False,
                    "pasos": 0, "veredicto": None, "verificacion": None, "fundamento_revision": None,
                    "hora_limite": hora_limite.isoformat(), "herramientas_con_error": [], "reposicion": None,
                    "canal": canal, "modelo": None,
                }
                configuracion = {"configurable": {"thread_id": hilo_memoria}}
                comprobar_admision()
                grafo = grafo or obtener_grafo()
                comprobar_admision()
                if avanzar is not None and not avanzar(
                    "admitida", ruta=clasificacion.ruta, modelo=nombre_modelo(clasificacion.modelo == "respaldo"),
                ):
                    raise _TopeAntesDelGrafo
                if imagen:
                    with _CANDADO_ADJUNTOS:
                        _ADJUNTOS[id_ejecucion] = imagen
                estado = grafo.invoke(entrada, configuracion, clasificacion=clasificacion)
            except _TopeAntesDelGrafo:
                estado = salida_vencida()
            except (AgenteEnPausa, router.MensajeInvalido):
                raise
            except Exception as error:
                mensaje = diagnostico_flujo(error)
                _REGISTRO.error("ejecución %s · ruta=%s · falló sin salida", id_ejecucion, clasificacion.ruta)
                guardar(fila({"ruta": clasificacion.ruta, "estado_final": "error",
                              "modelo_router": clasificacion.modelo}))
                raise ErrorDeEjecucion(
                    mensaje, id_ejecucion, ruta=clasificacion.ruta, del_modelo=mensaje in _MENSAJES_DEL_MODELO,
                ) from None
            finally:
                if imagen:
                    with _CANDADO_ADJUNTOS:
                        _ADJUNTOS.pop(id_ejecucion, None)

    # Si respondió el modelo de respaldo del router, la ejecución queda como "fallback".
    estado_final = combinar_estados(
        estado.get("estado_final"), "fallback" if estado.get("modelo_router") == "respaldo" else "ok"
    )
    estado = {**estado, "estado_final": estado_final}
    if time.monotonic() >= limite:
        # Terminó después del tope: su resultado ya no se entrega (quien consultó vio "error").
        segundos = round(time.monotonic() - inicio, 1)
        _REGISTRO.error("ejecución %s · terminó en %s s, después del tiempo máximo: queda como error", id_ejecucion, segundos)
        estado = {**estado, "estado_final": "error", "respuesta": mensaje_tope(tiempo_max_ejecucion_seg()),
                  "motivo": None, "veredicto": None, "verificacion": None, "reposicion": None,
                  "herramientas_con_error": []}
        estado_final = "error"
    guardar(fila(estado))
    respuesta = {
        "id_ejecucion": id_ejecucion,
        "thread_id": thread_id,
        "ruta": estado["ruta"],
        "motivo": estado.get("motivo"),
        "respuesta": _presentar_respuesta(estado),
        "estado_final": estado_final,
        "hubo_a2a": bool(estado.get("hubo_a2a")),
        "herramientas_usadas": list(estado.get("herramientas_usadas") or []),
        "pasos": int(estado.get("pasos") or 0),
    }
    if estado.get("veredicto"):
        respuesta["veredicto"] = estado["veredicto"]
    if estado.get("verificacion"):
        respuesta["verificacion"] = estado["verificacion"]
    if estado.get("herramientas_con_error"):
        respuesta["herramientas_con_error"] = estado["herramientas_con_error"]
    if estado.get("reposicion"):
        respuesta["reposicion"] = estado["reposicion"]
    _REGISTRO.info("chat · %s · ruta=%s", id_ejecucion, estado["ruta"])
    return respuesta


async def responder(thread_id: str | None, texto: str, imagen: dict | None = None, gasto: dict | None = None,
                    canal: str | None = None) -> dict:
    """Atiende un mensaje de /chat (contrato §2). Corre el grafo en un hilo aparte.

    El grafo es síncrono porque el checkpointer de Postgres (PostgresSaver) lo es; así no se
    bloquea el bucle de eventos de FastAPI. La validación y el control de seguridad ocurren antes del hilo.
    """
    inicio = time.monotonic()
    turno = preparar_turno(thread_id, texto, gasto, canal)
    try:
        limite = inicio + tiempo_max_ejecucion_seg()
        salida = await asyncio.to_thread(
            ejecutar, turno.thread_id, turno, None if isinstance(turno, TurnoSeguro) else imagen, limite=limite,
        )
        if isinstance(turno, TurnoSeguro) and salida["estado_final"] == "error":
            error = AgenteEnPausa if salida["respuesta"] == RESPUESTA_SEGURA else ErrorDeEjecucion
            raise error(salida["respuesta"], turno.id_ejecucion)
        return salida
    except ErrorDeEjecucion as error:
        diagnostico = str(error)
        detalle = presentar_falla_ejecucion(error, diagnostico, turno, imagen)
        if detalle != diagnostico:
            error.args = (detalle,)  # La API usa str(error) y conserva el id de esta misma excepción.
        raise
    except router.MensajeInvalido:
        raise
    except NotImplementedError:
        raise NotImplementedError("La ejecución requiere un flujo que todavía no está implementado.") from None
    except Exception as error:
        _REGISTRO.error("ejecución %s · falla en el turno síncrono", turno.id_ejecucion)
        raise ErrorDeEjecucion(diagnostico_flujo(error), turno.id_ejecucion) from None
