"""Delegación A2A al agente de Tesorería en n8n (ampliación «flujo adicional A2A con n8n»).

Dueño: Alex. Encargo y respuesta en docs/contratos.md §12.

Es un caso DISTINTO de la verificación de boletas (§5): el verificador lee una imagen; Tesorería
arma la solicitud de reposición de un fondo por rendir con sus gastos ya aprobados. Comparten solo
el canal (src/comun/cliente_a2a.enviar_partes, JSON-RPC «SendMessage» de A2A 1.0).

- Dirección: N8N_WEBHOOK_URL (la base del agente; su ficha está en /.well-known/agent-card.json).
- Canal: Authorization: Bearer <TOKEN_A2A_N8N>, distinto de TOKEN_A2A. Solo va a N8N_WEBHOOK_URL.
- Tiempo máximo: TIMEOUT_N8N_SEG (15 s por defecto).

Nunca devuelve datos inventados. Si algo falla devuelve {"disponible": False, "tipo_fallo", "motivo"}.
El log no lleva la URL de n8n (es la de una instancia propia) ni el token.
"""

import asyncio
import os
import re

import httpx

from src.comun.errores import traducir_error
from src.comun.registro import obtener_registro

TAREA = "solicitar_reposicion"
TIMEOUT_POR_DEFECTO = 15.0
TIPOS_FALLO = ("sin_configurar", "timeout", "sin_conexion", "rechazado", "respuesta_invalida", "error_tesoreria")

_REGISTRO = obtener_registro()


def url_tesoreria() -> str:
    """Base del agente de Tesorería en n8n (N8N_WEBHOOK_URL), sin barra final. Vacía si falta."""
    return os.getenv("N8N_WEBHOOK_URL", "").strip().rstrip("/")


def token_tesoreria() -> str:
    return os.getenv("TOKEN_A2A_N8N", "").strip()


def timeout_n8n_seg() -> float:
    """Segundos máximos de espera a n8n (TIMEOUT_N8N_SEG, 15 por defecto)."""
    valor = os.getenv("TIMEOUT_N8N_SEG", "").strip()
    if not valor:
        return TIMEOUT_POR_DEFECTO
    try:
        segundos = float(valor)
    except ValueError:
        raise ValueError(f"TIMEOUT_N8N_SEG debe ser un número de segundos; vale «{valor}».") from None
    if segundos <= 0:
        raise ValueError(f"TIMEOUT_N8N_SEG debe ser mayor que 0; vale «{valor}».")
    return segundos


def fallo(tipo: str, motivo: str) -> dict:
    _REGISTRO.warning("a2a · tesorería (n8n) no disponible · %s · %s", tipo, motivo)
    return {"disponible": False, "tipo_fallo": tipo, "motivo": motivo}


def _sin_urls(texto: str) -> str:
    """Quita direcciones (la de n8n es de una instancia propia) de un mensaje para la persona."""
    return re.sub(r"https?://\S+", "[dirección oculta]", texto)


def _a_python(valor):
    """JSON de protobuf → Python: los números enteros vuelven a int (Struct los guarda como double)."""
    if isinstance(valor, dict):
        return {clave: _a_python(v) for clave, v in valor.items()}
    if isinstance(valor, list):
        return [_a_python(v) for v in valor]
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    return valor


def partes_del_encargo(encargo: dict) -> list:
    """El encargo como una sola parte de datos (DataPart, application/json)."""
    from a2a.types import Part
    from google.protobuf import struct_pb2

    valor = struct_pb2.Value()
    valor.struct_value.update(encargo)
    return [Part(data=valor, media_type="application/json")]


def leer_respuesta(partes: list) -> dict | None:
    """La primera parte de datos de la respuesta como dict, o None si no hay."""
    from google.protobuf import json_format

    for parte in partes:
        if parte.WhichOneof("content") == "data":
            datos = _a_python(json_format.MessageToDict(parte.data))
            return datos if isinstance(datos, dict) else None
    return None


def _clasificar_error(error: BaseException, segundos: float) -> dict:
    texto = f"{error.__class__.__name__} {error}".lower()
    if isinstance(error, (asyncio.TimeoutError, TimeoutError, httpx.TimeoutException)) or "timeout" in texto or "timed out" in texto:
        return fallo("timeout", f"el agente de Tesorería (n8n) no respondió en {segundos:g} s")
    if isinstance(error, (httpx.ConnectError, ConnectionError)) or "connect" in texto or "unreachable" in texto:
        return fallo("sin_conexion", "no hay conexión con el agente de Tesorería (¿n8n está arriba y N8N_WEBHOOK_URL es correcta?)")
    if any(codigo in texto for codigo in (" 401", " 403", "401 ", "403 ", "unauthorized", "forbidden")):
        return fallo("rechazado", "el agente de Tesorería rechazó el encargo (token del canal TOKEN_A2A_N8N)")
    if " 404" in texto or "404 " in texto or "not found" in texto:
        return fallo("sin_conexion", "el agente de Tesorería no está publicado en N8N_WEBHOOK_URL (¿el flujo está activo?)")
    return fallo("error_tesoreria", _sin_urls(f"el agente de Tesorería respondió con un error: {traducir_error(error)}"))


async def delegar_tesoreria(encargo: dict) -> dict:
    """Envía el encargo a Tesorería (n8n) y devuelve {"disponible": True, **datos de la respuesta}.

    `encargo` = {"tarea": "solicitar_reposicion", "fondo": {...}, "gastos": [...]} (contratos §12).
    """
    from src.comun.cliente_a2a import enviar_partes

    url, token = url_tesoreria(), token_tesoreria()
    if not url:
        return fallo("sin_configurar", "falta N8N_WEBHOOK_URL: no sé dónde está el agente de Tesorería")
    if not token:
        return fallo("sin_configurar", "falta TOKEN_A2A_N8N: el agente de Tesorería rechazaría el encargo")
    segundos = timeout_n8n_seg()
    _REGISTRO.info(
        "a2a · encargo → tesorería (n8n) · fondo %s · %d gasto(s) · tiempo límite %g s",
        (encargo.get("fondo") or {}).get("id_fondo"), len(encargo.get("gastos") or []), segundos,
    )
    try:
        partes = await asyncio.wait_for(
            enviar_partes(url, partes_del_encargo(encargo), cabeceras={"Authorization": f"Bearer {token}"},
                          tiempo_limite=segundos),
            timeout=segundos,
        )
    except Exception as error:  # noqa: BLE001 (toda falla se clasifica; ninguna se convierte en datos)
        return _clasificar_error(error, segundos)
    datos = leer_respuesta(partes)
    if datos is None or datos.get("estado") not in ("ok", "sin_gastos", "error"):
        return fallo("respuesta_invalida", "la respuesta de Tesorería no tiene el formato del contrato (§12)")
    _REGISTRO.info("a2a · respuesta ← tesorería (n8n) · estado=%s · ejecución n8n %s", datos["estado"], datos.get("id_ejecucion_n8n"))
    return {"disponible": True, **datos}
