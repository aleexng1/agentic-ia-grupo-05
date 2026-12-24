"""Puerta compatible con OpenAI para el portal del Agente Auditor (Curso 3, tarea final).

Dueño: Alex (c3tf/alex-adaptador-auditor).

POST /v1/chat/completions recibe {messages: [...]} y devuelve la respuesta del agente en la MISMA
solicitud. POST /chat no sirve para eso: responde 202 y hay que ir a buscar el resultado.

- Es el mismo agente: usa en_segundo_plano.lanzar, igual que /chat (mismo grafo, mismos controles,
  misma fila en `ejecuciones`). Aquí no hay reglas ni respuestas propias.
- Solo se usa el ÚLTIMO mensaje con rol "user". Los mensajes "system" o "assistant" que mande el
  cliente se ignoran: nadie de afuera puede cambiar las instrucciones del agente ni fingir que ya aprobó.
- Conversación: con `user` (o `thread_id`) se mantiene el hilo; sin él, cada solicitud es un hilo nuevo.
- Heroku corta si no recibe nada en 30 s, y una revisión puede tardar más. Si a los
  ESPERA_SIN_LATIDO segundos no hay respuesta, se empieza a responder con un espacio cada LATIDO
  segundos y al final va el JSON. Los espacios antes de un JSON son válidos.
- Una ejecución aceptada responde siempre 200; si terminó en error, el texto lo dice y
  `agente.estado_final` queda en "error" (después del primer latido ya no se puede cambiar el código).
"""

import asyncio
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field

from src.principal import en_segundo_plano
from src.principal.router import MensajeInvalido

ESPERA_SIN_LATIDO = 20.0
LATIDO = 10.0
CADA = 0.25
MODELO = "revisor-rendiciones-grupo05"

# Solo documenta el esquema (/openapi.json, con DOCS_PUBLICOS=1): quien exige la clave es el middleware de seguridad.py.
_BEARER = HTTPBearer(auto_error=False, description="La clave del canal auditor (API_KEY_AUDITOR).")
router = APIRouter()


class Mensaje(BaseModel):
    role: str
    content: str | list[dict] | None = None


class SolicitudCompletions(BaseModel):
    messages: list[Mensaje] = Field(min_length=1)
    model: str | None = None
    user: str | None = Field(default=None, max_length=100)
    thread_id: str | None = Field(default=None, max_length=100)
    stream: bool = False


def _ultimo_texto(mensajes: list[Mensaje]) -> str:
    """Texto del último mensaje de la persona; 422 si no hay o si trae algo que no es texto."""
    ultimo = next((m for m in reversed(mensajes) if m.role == "user"), None)
    if ultimo is None:
        raise HTTPException(status_code=422, detail="Falta un mensaje con role «user».")
    if isinstance(ultimo.content, list):
        if any(parte.get("type") != "text" for parte in ultimo.content):
            raise HTTPException(status_code=422, detail="Aquí solo se acepta texto. Para enviar una boleta usa POST /chat.")
        return "\n".join(str(parte.get("text", "")) for parte in ultimo.content)
    return ultimo.content or ""


def _cuerpo(datos: dict) -> dict:
    """La ejecución terminada, con la forma de una respuesta de OpenAI."""
    resultado = datos.get("resultado") or {}
    texto = datos.get("detail") or resultado.get("respuesta") or "La ejecución terminó sin respuesta."
    return {
        "id": datos["id_ejecucion"],
        "object": "chat.completion",
        "created": int(time.time()),
        "model": MODELO,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": texto}, "finish_reason": "stop"}],
        "agente": {
            "id_ejecucion": datos["id_ejecucion"],
            "thread_id": datos["thread_id"],
            "ruta": resultado.get("ruta"),
            "estado_final": datos["estado"],
        },
    }


async def _esperar(id_ejecucion: str, segundos: float) -> dict | None:
    """La ejecución si terminó dentro de `segundos`, o None si sigue en proceso."""
    fin = time.monotonic() + segundos
    while True:
        datos = en_segundo_plano.consultar(id_ejecucion)
        if datos is None:
            return {"id_ejecucion": id_ejecucion, "thread_id": None, "estado": "error",
                    "detail": "Se perdió el estado de la ejecución. Vuelve a intentarlo."}
        if datos["estado"] != "en_proceso":
            return datos
        if time.monotonic() >= fin:
            return None
        await asyncio.sleep(CADA)


@router.post("/v1/chat/completions", dependencies=[Depends(_BEARER)])
async def completions(solicitud: SolicitudCompletions, request: Request):
    if solicitud.stream:
        raise HTTPException(status_code=422, detail="stream=true no está disponible; envía stream=false.")
    texto = _ultimo_texto(solicitud.messages)
    try:
        aceptado = en_segundo_plano.lanzar(solicitud.thread_id or solicitud.user, texto, None, None, request.state.canal)
    except MensajeInvalido as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    id_ejecucion = aceptado["id_ejecucion"]
    datos = await _esperar(id_ejecucion, ESPERA_SIN_LATIDO)
    if datos is not None:
        return JSONResponse(_cuerpo(datos))

    async def con_latidos():
        yield b" "
        while (terminada := await _esperar(id_ejecucion, LATIDO)) is None:
            yield b" "
        yield json.dumps(_cuerpo(terminada), ensure_ascii=False).encode("utf-8")

    return StreamingResponse(con_latidos(), media_type="application/json")
