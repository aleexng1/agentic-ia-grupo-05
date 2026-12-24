"""Límite de solicitudes, cabeceras de seguridad y documentación cerrada (Curso 3: API-008, API-003 y API-007).

Dueño: Alex (c3tf/alex-api). Contrato en docs/contratos.md §17.

- Límite por canal, es decir, por clave de acceso: uno corto para las ráfagas y uno por hora para acotar el costo.
  Vive en la memoria del proceso, que es uno solo (contratos §2): se reinicia con cada deploy.
- Solo cuentan las solicitudes con clave válida que se aceptan. GET /registro no se limita: la web lo consulta seguido.
"""

import math
import os
import time
from collections import deque

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.comun.registro import obtener_registro
from src.comun.seguridad import METODOS_PROTEGIDOS

_REGISTRO = obtener_registro()

# (variable, máximo por defecto, segundos de la ventana). Un máximo de 0 apaga ese límite.
LIMITES = (("LIMITE_SOLICITUDES_10S", 10, 10.0), ("LIMITE_SOLICITUDES_HORA", 300, 3600.0))

_CSP_DATOS = "default-src 'none'; frame-ancestors 'none'"
# La página web ya trae su propia política en un <meta>, con el hash de su script. frame-ancestors solo vale aquí.
_CSP_PAGINA = "frame-ancestors 'none'"


def docs_publicos() -> bool:
    """¿Se publican /docs, /redoc y /openapi.json? Solo con DOCS_PUBLICOS=1, para trabajar en local."""
    return os.getenv("DOCS_PUBLICOS", "").strip() == "1"


def _maximo(variable: str, por_defecto: int) -> int:
    valor = os.getenv(variable, "").strip()
    if valor and not valor.isdecimal():
        _REGISTRO.error("%s debe ser un entero de 0 o más: se usa %d", variable, por_defecto)
    return int(valor) if valor.isdecimal() else por_defecto


class LimiteDeSolicitudes:
    """Responde 429 con Retry-After cuando un canal supera su límite. Va por dentro de ControlDeAcceso."""

    def __init__(self, app: ASGIApp, reloj=time.monotonic) -> None:
        self.app = app
        self._reloj = reloj
        self._aceptadas: dict[str, deque[float]] = {}

    def espera(self, canal: str) -> int:
        """Segundos que faltan para aceptar otra solicitud de ese canal. Si es 0, la cuenta como aceptada."""
        ahora = self._reloj()
        horas = self._aceptadas.setdefault(canal, deque())
        while horas and ahora - horas[0] >= LIMITES[-1][2]:
            horas.popleft()
        falta = 0.0
        for variable, por_defecto, ventana in LIMITES:
            maximo = _maximo(variable, por_defecto)
            # Hay lugar cuando la solicitud número `maximo`, contando desde la última, ya salió de la ventana.
            if maximo and len(horas) >= maximo:
                falta = max(falta, horas[-maximo] + ventana - ahora)
        if falta > 0:
            return math.ceil(falta)
        horas.append(ahora)
        return 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in METODOS_PROTEGIDOS:
            canal = scope.get("state", {}).get("canal") or "desconocido"
            espera = self.espera(canal)
            if espera:
                _REGISTRO.warning("límite de solicitudes · %s %s · canal %s", scope["method"], scope["path"], canal)
                respuesta = JSONResponse(
                    status_code=429, headers={"Retry-After": str(espera)},
                    content={"detail": f"Demasiadas solicitudes seguidas. Vuelve a intentarlo en {espera} s."},
                )
                await respuesta(scope, receive, send)
                return
        await self.app(scope, receive, send)


class CabecerasDeSeguridad:
    """Agrega las cabeceras de seguridad a toda respuesta, también a los rechazos. Va por fuera de todo."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def enviar(mensaje: Message) -> None:
            if mensaje["type"] == "http.response.start":
                cabeceras = MutableHeaders(scope=mensaje)
                es_pagina = cabeceras.get("content-type", "").startswith("text/html")
                cabeceras["X-Content-Type-Options"] = "nosniff"
                cabeceras["X-Frame-Options"] = "DENY"
                cabeceras["Content-Security-Policy"] = _CSP_PAGINA if es_pagina else _CSP_DATOS
                cabeceras["Strict-Transport-Security"] = "max-age=31536000"
            await send(mensaje)

        await self.app(scope, receive, enviar)
