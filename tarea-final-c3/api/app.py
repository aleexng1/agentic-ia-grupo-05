"""API del agente principal (FastAPI).

Se levanta con (desde tarea-final-c3/):  uvicorn api.app:app --port 8000
En Heroku: APP_MODULE=api.app:app (ver Procfile y docs/despliegue.md).

- GET  /                          chat web (web/index.html), público
- GET  /health                    chequeo de salud, público
- POST /chat                      {thread_id?, texto, imagen?, gasto?}; exige X-API-Key.
                                  202 {id_ejecucion, estado: "en_proceso", consultar, thread_id} y el
                                  grafo corre en segundo plano (src/principal/en_segundo_plano.py).
                                  Con ?esperar=true responde como antes, síncrono (200 / 422 / 502).
- POST /v1/chat/completions       puerta compatible con OpenAI para el Agente Auditor (api/compat_auditor.py);
                                  exige la misma clave, en X-API-Key o como Bearer
- POST /visto-bueno/{id_veredicto}  Control de Gestión aprueba o rechaza (api/visto_bueno.py); solo con la clave
                                  del canal «revisor»
- GET  /registro/{id_ejecucion}   estado de la ejecución (en_proceso / ok / bloqueado / fallback /
                                  error) y, al terminar, la respuesta completa; exige X-API-Key

Formatos exactos en docs/contratos.md (§2 y §11). /chat corre el grafo del agente principal
(src/principal/grafo.py). Una pieza que todavía no existe responde estado_final="error" con un
mensaje claro, o 501 si es la API misma: nunca una respuesta inventada.
"""

import asyncio
from typing import Literal

from anyio import create_task_group
from anyio.lowlevel import checkpoint
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.types import Receive, Scope, Send

from api.compat_auditor import router as compat_auditor
from api.visto_bueno import router as visto_bueno
from src.comun.config import CARPETA_PROYECTO
from src.comun.errores import traducir_error
from src.comun.proteccion_http import CabecerasDeSeguridad, LimiteDeSolicitudes, docs_publicos
from src.comun.registro import configurar_registro, leer_ejecucion, obtener_registro
from src.comun.seguridad import CABECERA, proteger_app, revisar_clave
from src.principal import en_segundo_plano
from src.principal.grafo import AgenteEnPausa, ErrorDeEjecucion, RESPUESTA_SEGURA, responder
from src.principal.router import MensajeInvalido
from src.principal.visto_bueno import leer_visto

configurar_registro()
_REGISTRO = obtener_registro()

ARCHIVO_CHAT = CARPETA_PROYECTO / "web" / "index.html"

app = FastAPI(
    title="Revisor de rendiciones · Comercial Los Alerces SpA (ficticia)",
    openapi_url="/openapi.json" if docs_publicos() else None,  # sin esquema, /docs y /redoc tampoco existen
)


class Imagen(BaseModel):
    """Imagen de la boleta, igual que el FilePart del encargo A2A (docs/contratos.md)."""

    mime_type: Literal["image/jpeg", "image/png", "image/webp"]
    datos_base64: str = Field(min_length=1)


class SolicitudChat(BaseModel):
    # thread_id opcional (agregado por Alex): si no viene, se crea uno nuevo por turno.
    thread_id: str | None = Field(default=None, max_length=100)
    # El largo (1 a 4000) lo revisa el router antes de llamar al modelo, con un mensaje claro.
    texto: str
    imagen: Imagen | None = None
    # gasto opcional (agregado por Alex): un Gasto (contrato §4) + rut_emisor y folio opcionales.
    gasto: dict | None = None


_CAMPOS_VALIDACION = {
    "/chat": {"body": {"thread_id", "texto", "imagen", "gasto"}, "query": {"esperar"}},
    "/v1/chat/completions": {"body": {"messages", "model", "user", "thread_id", "stream"}},
}
_RAZONES_VALIDACION = {
    "missing": "Falta un campo obligatorio.",
    "json_invalid": "El cuerpo no es JSON válido.",
    "string_type": "Se esperaba texto.",
    "string_too_long": "El texto supera el largo permitido.",
    "string_too_short": "El texto es demasiado corto.",
    "bool_parsing": "Se esperaba un valor booleano.",
    "bool_type": "Se esperaba un valor booleano.",
    "dict_type": "Se esperaba un objeto.",
    "list_type": "Se esperaba una lista.",
    "too_short": "La lista tiene menos elementos de los requeridos.",
    "literal_error": "El valor no está permitido.",
    "model_attributes_type": "Se esperaba un objeto.",
    "model_type": "Se esperaba un objeto.",
}


@app.exception_handler(RequestValidationError)
async def validacion_sin_datos(request: Request, error: RequestValidationError) -> JSONResponse:
    ruta = getattr(request.scope.get("route"), "path", request.url.path)
    campos = _CAMPOS_VALIDACION.get(ruta)
    if campos is None:
        return await request_validation_exception_handler(request, error)
    detalle = []
    for problema in error.errors():
        origen, campo, *resto = (*problema.get("loc", ()), None, None)
        loc = [origen] if origen in campos else ["body"]
        if campo in campos.get(origen, ()):
            loc.append(campo)
            if campo == "imagen" and resto[0] in ("mime_type", "datos_base64"):
                loc.append(resto[0])
            elif campo == "messages" and type(resto[0]) is int:
                loc.append(resto[0])
                if resto[1] in ("role", "content"):
                    loc.append(resto[1])
        tipo = problema.get("type")
        if tipo not in _RAZONES_VALIDACION:
            tipo = "value_error"
        detalle.append({"loc": loc, "type": tipo, "msg": _RAZONES_VALIDACION.get(tipo, "Valor inválido.")})
    return JSONResponse(status_code=422, content={"detail": detalle})


class _AceptacionChat(JSONResponse):
    """Transfiere la reserva al coordinador tras el envío del cuerpo final."""

    def __init__(self, aceptado: dict):
        self.id_ejecucion = aceptado["id_ejecucion"]
        super().__init__(status_code=202, content=aceptado)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        id_ejecucion = self.id_ejecucion
        enviada = False
        desconectada = False
        try:
            async with create_task_group() as tareas:
                async def escuchar_desconexion() -> None:
                    nonlocal desconectada
                    while (await receive())["type"] != "http.disconnect":
                        pass
                    if not enviada:
                        desconectada = True
                        tareas.cancel_scope.cancel()

                tareas.start_soon(escuchar_desconexion)
                # Da turno al receptor por si la conexión ya se cerró al leer el cuerpo.
                await checkpoint()
                await super().__call__(scope, receive, send)
                enviada = not desconectada
                tareas.cancel_scope.cancel()
        finally:
            if enviada:
                activacion = asyncio.get_running_loop().run_in_executor(None, en_segundo_plano.activar, id_ejecucion)
                await asyncio.shield(activacion)
            else:
                en_segundo_plano.cancelar_reserva(id_ejecucion)


def exigir_clave(x_api_key: str | None = Header(default=None, alias=CABECERA)) -> None:
    """Protege una ruta GET con la misma regla que el middleware usa para los POST."""
    rechazo = revisar_clave(x_api_key)
    if rechazo is not None:
        codigo, mensaje = rechazo
        raise HTTPException(status_code=codigo, detail=mensaje)


@app.get("/", include_in_schema=False)
async def chat_web() -> FileResponse:
    return FileResponse(ARCHIVO_CHAT, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-store"})


@app.get("/health")
async def health() -> dict[str, bool]:
    return {"ok": True}


@app.post("/chat", status_code=202)
async def chat(solicitud: SolicitudChat, request: Request, esperar: bool = False):
    """202 + id_ejecucion (el grafo sigue en segundo plano), o la respuesta completa con ?esperar=true.

    Heroku corta a los 30 s y una revisión de gasto tarda más (docs/medicion-tiempos.md); el modo
    síncrono queda para uso local, el evaluador y las pruebas.
    """
    imagen = solicitud.imagen.model_dump() if solicitud.imagen else None
    canal = request.state.canal  # lo deja ControlDeAcceso según la clave usada
    if not esperar:
        try:
            aceptado = en_segundo_plano.reservar(solicitud.thread_id, solicitud.texto, imagen, solicitud.gasto, canal)
        except MensajeInvalido as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        except ValueError as error:  # configuración no válida (TIEMPO_MAX_EJECUCION_SEG, ...)
            raise HTTPException(status_code=500, detail=str(error)) from None
        return _AceptacionChat(aceptado)
    try:
        respuesta = await responder(solicitud.thread_id, solicitud.texto, imagen, solicitud.gasto, canal)
        return JSONResponse(status_code=200, content=respuesta)
    except MensajeInvalido as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ErrorDeEjecucion as error:
        detail = (RESPUESTA_SEGURA if isinstance(error, AgenteEnPausa) and str(error) == RESPUESTA_SEGURA
                  else f"{error} (id_ejecucion: {error.id_ejecucion})")
        raise HTTPException(status_code=502, detail=detail) from None
    except NotImplementedError as error:
        raise HTTPException(status_code=501, detail=f"Todavía no implementado: {error}") from None
    except Exception as error:
        _REGISTRO.error("falla en /chat · %s", traducir_error(error))
        raise HTTPException(status_code=502, detail=traducir_error(error)) from None


@app.get("/registro/{id_ejecucion}", dependencies=[Depends(exigir_clave)])
async def registro(id_ejecucion: str) -> dict:
    """Estado de una ejecución: la de este proceso (memoria) más su fila de `ejecuciones` (Postgres).

    - En proceso: {id_ejecucion, estado: "en_proceso", thread_id, inicio, segundos}.
    - Terminada: los campos de la fila (ruta, pasos, estado_final, ...) + estado + resultado (la
      respuesta completa de /chat) o detail (el mensaje de error). Si el proceso se reinició, solo
      queda la fila: estado = estado_final y resultado = null.
    - Con veredicto: `visto_bueno`, la decisión de Control de Gestión o null si falta. Si no se pudo leer, no viene.
    """
    actual = en_segundo_plano.consultar(id_ejecucion)
    fila, error_registro = None, None
    if actual is None or actual["estado"] != "en_proceso":
        try:
            fila = leer_ejecucion(id_ejecucion)
        except NotImplementedError as error:
            error_registro = f"Todavía no implementado: {error}"
        except Exception as error:  # noqa: BLE001 (sin DATABASE_URL o base caída: se dice, no se inventa)
            error_registro = traducir_error(error)
    if fila and fila.get("id_veredicto"):
        try:
            fila = {**fila, "visto_bueno": await asyncio.to_thread(leer_visto, fila["id_veredicto"])}
        except Exception as error:  # noqa: BLE001 (sin el dato no se dice «falta»: se omite)
            _REGISTRO.error("no se pudo leer el visto bueno · %s", traducir_error(error))
    if actual is None:
        if fila is None and error_registro:
            raise HTTPException(status_code=503, detail=f"El registro de ejecuciones no está disponible: {error_registro}")
        if fila is None:
            raise HTTPException(status_code=404, detail="No existe una ejecución con ese id.")
        return {**fila, "estado": fila["estado_final"], "resultado": None}
    return {**(fila or {}), **actual}


app.include_router(compat_auditor)
app.include_router(visto_bueno)

# El último que se agrega es el primero que recibe la solicitud: cabeceras → clave → límite por canal.
app.add_middleware(LimiteDeSolicitudes)  # src/comun/proteccion_http.py
# Todo POST exige la clave de un canal en la cabecera X-API-Key (src/comun/seguridad.py).
proteger_app(app)
app.add_middleware(CabecerasDeSeguridad)
