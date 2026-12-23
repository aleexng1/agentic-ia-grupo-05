"""POST /visto-bueno/{id_veredicto}: Control de Gestión aprueba o rechaza lo que propuso el agente.

Dueño: Matías (punto d). Contrato en docs/contratos.md §16; las reglas están en src/principal/visto_bueno.py.

La clave la revisa el middleware (src/comun/seguridad.py), que deja el canal en request.state.canal. Una
clave válida de otro canal no alcanza: aquí se exige el canal «revisor».
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints

from src.comun.errores import traducir_error
from src.comun.registro import obtener_registro
from src.principal import visto_bueno
from src.principal.visto_bueno import CANAL_REVISOR, NoExiste, NoSePuede

_REGISTRO = obtener_registro()
_DEL_AGENTE = ("id_veredicto", "id_gasto", "id_fondo", "monto", "decision", "motivo", "control")
_DE_LA_PERSONA = ("decision", "motivo", "descuento_adicional", "total_descontado", "canal", "decidido_en")

router = APIRouter()


class SolicitudVistoBueno(BaseModel):
    decision: Literal["aprobar", "rechazar"]
    motivo: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def exigir_canal_revisor(request: Request) -> str:
    canal = getattr(request.state, "canal", None)
    if canal != CANAL_REVISOR:
        _REGISTRO.warning("visto bueno rechazado · canal %s", canal or "desconocido")
        raise HTTPException(status_code=403, detail="Solo Control de Gestión, con su propia clave, puede dar el visto bueno.")
    return canal


@router.post("/visto-bueno/{id_veredicto}")
def dar_visto_bueno(id_veredicto: str, solicitud: SolicitudVistoBueno, canal: str = Depends(exigir_canal_revisor)) -> dict:
    try:
        resultado = visto_bueno.decidir(id_veredicto, solicitud.decision, solicitud.motivo, canal)
    except NoExiste as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except NoSePuede as error:
        raise HTTPException(status_code=409, detail=str(error)) from None
    except Exception as error:  # noqa: BLE001 (sin DATABASE_URL o base caída: se dice, no se da por guardado)
        _REGISTRO.error("falla en /visto-bueno · %s", traducir_error(error))
        raise HTTPException(status_code=503, detail=f"No se guardó la decisión: {traducir_error(error)}") from None
    agente, persona = resultado["veredicto"], resultado["visto_bueno"]
    _REGISTRO.info("visto bueno · %s · %s · %s", agente["id_veredicto"], persona["decision"], resultado["operacion"])
    return {
        "veredicto_agente": {campo: agente[campo] for campo in _DEL_AGENTE},
        "visto_bueno": {campo: persona[campo] for campo in _DE_LA_PERSONA},
        "operacion": resultado["operacion"],
    }
