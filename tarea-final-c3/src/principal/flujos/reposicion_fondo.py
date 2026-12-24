"""Flujo reposicion_fondo (ampliación «flujo adicional A2A con n8n»). Dueño: Alex.

«¿Cuánto hay que reponer al fondo FR-001?»: el principal junta los gastos de ese fondo APROBADOS POR
CONTROL DE GESTIÓN (Curso 3, punto d: la propuesta del agente no basta) desde Postgres, y le encarga al agente de
Tesorería en n8n (A2A) que arme la solicitud de reposición. Después USA la respuesta: revisa que
calce con lo que envió y la muestra en el chat. Encargo y respuesta en docs/contratos.md §12.

Es un caso distinto de la verificación de boletas: aquí no hay imagen ni gasto nuevo, y el trabajo
(total, agrupación por cuenta, número de solicitud) lo hace n8n, no el principal.

Nunca inventa un total:
- sin fondo en el mensaje → pide el fondo, sin A2A;
- fondo que no existe o registro caído → error claro, sin A2A;
- n8n caído, lento, que rechaza o responde algo que no calza → error claro, sin total.
"""

import asyncio
import json
import re

from src.comun.config import CARPETA_PROYECTO
from src.comun.errores import traducir_error
from src.comun.registro import obtener_registro
from src.principal.herramientas import delegar_tesoreria

RUTA_FONDOS = CARPETA_PROYECTO / "datos" / "fondos_ficticios.json"
PATRON_FONDO = re.compile(r"\bFR-?\s?(\d{3})\b", re.IGNORECASE)
HERRAMIENTA_REGISTRO = "leer_registro_veredictos"
HERRAMIENTA_A2A = "delegar_tesoreria"
NO_SE_PUDO = "No se pudo generar la solicitud de reposición"

_REGISTRO = obtener_registro()


def clp(monto: int) -> str:
    return "$" + f"{int(monto):,}".replace(",", ".")


def fondos_del_texto(texto: str) -> list[str]:
    """Los fondos nombrados en el mensaje, normalizados (FR001, fr-001 → FR-001), sin repetir."""
    vistos = []
    for numero in PATRON_FONDO.findall(texto or ""):
        fondo = f"FR-{numero}"
        if fondo not in vistos:
            vistos.append(fondo)
    return vistos


def fondo_registrado(id_fondo: str) -> dict | None:
    """{"id_fondo", "responsable", "saldo_inicial"} de datos/fondos_ficticios.json, o None."""
    datos = json.loads(RUTA_FONDOS.read_text(encoding="utf-8"))
    for fondo in datos["fondos"]:
        if fondo["id_fondo"] == id_fondo:
            return {"id_fondo": fondo["id_fondo"], "responsable": fondo["responsable"], "saldo_inicial": int(fondo["saldo_inicial"])}
    return None


def leer_gastos(id_fondo: str) -> tuple[list[dict], list[dict]]:
    """(aprobados por Control de Gestión, pendientes de su decisión) de ese fondo. Solo lectura.

    `fecha` es la del visto bueno.
    """
    from src.principal.visto_bueno import leer_para_reposicion

    aprobados, pendientes = leer_para_reposicion(id_fondo)
    return [
        {"id": fila["id_gasto"], "id_fondo": fila["id_fondo"], "monto": int(fila["monto"]),
         "categoria": fila["categoria_sugerida"], "cuenta": fila["cuenta_sugerida"],
         "fecha": fila["aprobado_en"][:10]}
        for fila in aprobados
    ], [
        {"id": fila["id_gasto"], "monto": int(fila["monto"]), "decision": fila["decision"], "id_veredicto": fila["id_veredicto"]}
        for fila in pendientes
    ]


def gastos_aprobados(id_fondo: str) -> list[dict]:
    """Los gastos de ese fondo que entran a la reposición: los aprobados por Control de Gestión."""
    return leer_gastos(id_fondo)[0]


def texto_pendientes(pendientes: list[dict]) -> str:
    """Lo que quedó fuera por falta de visto bueno; vacío si no hay nada."""
    if not pendientes:
        return ""
    lineas = [f"\n\nNo incluí {len(pendientes)} gasto(s) que esperan la decisión de Control de Gestión:"]
    for gasto in pendientes:
        propuesta = "el agente propone aprobar" if gasto["decision"] == "aprobar" else "en observar"
        lineas.append(f"- {gasto['id']} · {clp(gasto['monto'])} · {propuesta} · veredicto {gasto['id_veredicto']}")
    return "\n".join(lineas)


def armar_encargo(fondo: dict, gastos: list[dict], id_ejecucion: str | None = None) -> dict:
    """El encargo de §12. `id_ejecucion` (opcional) une la ejecución del principal con la de n8n."""
    encargo = {"tarea": delegar_tesoreria.TAREA, "fondo": fondo, "gastos": gastos}
    if id_ejecucion:
        encargo["id_ejecucion"] = id_ejecucion
    return encargo


def _por_cuenta(gastos: list[dict]) -> dict[str, int]:
    totales: dict[str, int] = {}
    for gasto in gastos:
        totales[gasto["cuenta"]] = totales.get(gasto["cuenta"], 0) + int(gasto["monto"])
    return totales


def revisar_respuesta(respuesta: dict, encargo: dict) -> str | None:
    """None si la respuesta de Tesorería calza con lo enviado; si no, el problema (para la persona).

    Calza si: el fondo es el pedido, el total es la suma de lo enviado, los totales por cuenta son
    los de lo enviado y el detalle trae exactamente los mismos gastos con los mismos montos.
    """
    enviados = encargo["gastos"]
    suma = sum(int(gasto["monto"]) for gasto in enviados)
    id_fondo = encargo["fondo"]["id_fondo"]
    estado = respuesta.get("estado")
    if estado == "error":
        return f"Tesorería (n8n) respondió un error: {respuesta.get('motivo') or 'sin motivo'}"
    if estado == "sin_gastos":
        return None if not enviados else f"Tesorería dice que no hay gastos, pero se le enviaron {len(enviados)}"
    solicitud = respuesta.get("solicitud")
    if not isinstance(solicitud, dict):
        return "la respuesta de Tesorería no trae la solicitud"
    if solicitud.get("id_fondo") != id_fondo:
        return f"la solicitud es del fondo {solicitud.get('id_fondo')}, no de {id_fondo}"
    total = solicitud.get("total_reponer")
    if type(total) is not int or total != suma:
        return f"el total de Tesorería ({clp(total) if isinstance(total, int) else total}) no calza con la suma de los gastos enviados ({clp(suma)})"
    por_cuenta = solicitud.get("por_cuenta")
    if not isinstance(por_cuenta, list) or any(not isinstance(c, dict) for c in por_cuenta):
        return "la solicitud no trae los totales por cuenta"
    if {c.get("cuenta"): c.get("total") for c in por_cuenta} != _por_cuenta(enviados):
        return "los totales por cuenta de Tesorería no calzan con los gastos enviados"
    detalle = solicitud.get("detalle")
    if not isinstance(detalle, list) or any(not isinstance(g, dict) for g in detalle):
        return "la solicitud no trae el detalle por gasto"
    if sorted((g.get("id"), g.get("monto")) for g in detalle) != sorted((g["id"], g["monto"]) for g in enviados):
        return "el detalle de Tesorería no trae los mismos gastos que se enviaron"
    if not (isinstance(solicitud.get("numero"), str) and solicitud["numero"].startswith("REP-")):
        return "la solicitud no trae un número válido"
    return None


def texto_solicitud(solicitud: dict) -> str:
    lineas = [
        f"Solicitud de reposición {solicitud['numero']} (la armó el agente de Tesorería en n8n; ficticia).",
        f"Fondo {solicitud['id_fondo']} · {solicitud.get('responsable', '')} · fecha {solicitud.get('fecha', '')}",
        f"Total a reponer: {clp(solicitud['total_reponer'])} ({len(solicitud['detalle'])} gasto(s) aprobado(s)). "
        f"Saldo disponible hoy: {clp(solicitud.get('saldo_disponible', 0))} de {clp(solicitud.get('saldo_inicial', 0))}.",
        "",
        "Por cuenta contable:",
    ]
    for cuenta in solicitud["por_cuenta"]:
        lineas.append(f"- {cuenta['cuenta']}: {clp(cuenta['total'])} ({cuenta.get('cantidad', '?')} gasto(s): "
                      f"{', '.join(cuenta.get('gastos', []))})")
    lineas += ["", "Detalle:"]
    for gasto in solicitud["detalle"]:
        lineas.append(f"- {gasto['id']} · aprobado el {gasto.get('fecha', '')} · {gasto.get('categoria', '')} · "
                      f"{gasto.get('cuenta', '')} · {clp(gasto['monto'])}")
    lineas += ["", f"Revisé que el total ({clp(solicitud['total_reponer'])}) calce con la suma de los gastos "
                   "aprobados por Control de Gestión que envié y con los totales por cuenta. Es una solicitud para Tesorería; no es un pago."]
    return "\n".join(lineas)


def _salida(respuesta: str, estado_final: str, herramientas: list[str], hubo_a2a: bool, reposicion: dict | None) -> dict:
    return {"respuesta": respuesta, "estado_final": estado_final, "herramientas_usadas": herramientas,
            "hubo_a2a": hubo_a2a, "reposicion": reposicion}


def responder_reposicion(texto: str, id_ejecucion: str | None = None) -> dict:
    """El flujo completo. Devuelve {respuesta, estado_final, herramientas_usadas, hubo_a2a, reposicion}."""
    fondos = fondos_del_texto(texto)
    if len(fondos) != 1:
        pedido = ("¿De qué fondo por rendir? Indica uno solo, por ejemplo: «¿Cuánto hay que reponer al fondo FR-001?»"
                  if not fondos else f"Nombraste {len(fondos)} fondos ({', '.join(fondos)}). Pide la reposición de uno a la vez.")
        return _salida(pedido, "ok", [], False, None)
    id_fondo = fondos[0]
    fondo = fondo_registrado(id_fondo)
    if fondo is None:
        return _salida(f"{NO_SE_PUDO}: el fondo {id_fondo} no existe en los fondos registrados.", "error", [], False,
                       {"id_fondo": id_fondo, "estado": "error", "solicitud": None, "motivo": "fondo no registrado"})
    try:
        gastos, pendientes = leer_gastos(id_fondo)
    except Exception as error:  # noqa: BLE001 (sin DATABASE_URL o Postgres caído: se dice, no se inventa)
        motivo = f"no se pudo leer el registro de veredictos ({traducir_error(error).rstrip('.')})"
        return _salida(f"{NO_SE_PUDO}: {motivo}.", "error", [HERRAMIENTA_REGISTRO], False,
                       {"id_fondo": id_fondo, "estado": "error", "solicitud": None, "motivo": motivo})

    herramientas = [HERRAMIENTA_REGISTRO, HERRAMIENTA_A2A]
    encargo = armar_encargo(fondo, gastos, id_ejecucion)
    enviado = {"cantidad_gastos": len(gastos), "total_enviado": sum(g["monto"] for g in gastos)}
    try:
        respuesta = asyncio.run(delegar_tesoreria.delegar_tesoreria(encargo))
    except ValueError as error:  # TIMEOUT_N8N_SEG mal escrito
        respuesta = {"disponible": False, "tipo_fallo": "sin_configurar", "motivo": str(error)}

    if not respuesta.get("disponible"):
        motivo = respuesta.get("motivo") or "Tesorería no respondió"
        return _salida(f"{NO_SE_PUDO}: {motivo}. No hay total que informar.", "error", herramientas, False,
                       {"id_fondo": id_fondo, "estado": "error", "solicitud": None, "motivo": motivo,
                        "tipo_fallo": respuesta.get("tipo_fallo"), "enviado": enviado})

    tesoreria = {"id_ejecucion_n8n": respuesta.get("id_ejecucion_n8n"), "generado_por": respuesta.get("generado_por"),
                 "id_ejecucion_principal": respuesta.get("id_ejecucion_principal")}
    problema = revisar_respuesta(respuesta, encargo)
    if problema:
        _REGISTRO.warning("reposición · %s · respuesta de Tesorería no válida: %s", id_fondo, problema)
        return _salida(f"{NO_SE_PUDO}: {problema}. No la presento como válida.", "error", herramientas, True,
                       {"id_fondo": id_fondo, "estado": "error", "solicitud": None, "motivo": problema,
                        "enviado": enviado, "tesoreria": tesoreria})
    if respuesta["estado"] == "sin_gastos":
        texto_final = (f"No hay nada que reponer al fondo {id_fondo}: no tiene gastos aprobados por Control de Gestión "
                       "(lo confirmó el agente de Tesorería en n8n).") + texto_pendientes(pendientes)
        return _salida(texto_final, "ok", herramientas, True,
                       {"id_fondo": id_fondo, "estado": "sin_gastos", "solicitud": None, "enviado": enviado, "tesoreria": tesoreria,
                        "pendientes": pendientes})
    solicitud = respuesta["solicitud"]
    return _salida(texto_solicitud(solicitud) + texto_pendientes(pendientes), "ok", herramientas, True,
                   {"id_fondo": id_fondo, "estado": "ok", "solicitud": solicitud, "enviado": enviado,
                    "total_calza": True, "tesoreria": tesoreria, "pendientes": pendientes})
