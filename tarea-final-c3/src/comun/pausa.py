"""Pausa del agente (Curso 3, punto l): una variable de Heroku lo detiene y lo vuelve a activar.

Dueño: Alex (c3tf/alex-pausa). Contrato en docs/contratos.md §14; cómo usarla, en docs/despliegue.md §5.

La revisa src/principal/grafo.ejecutar antes del router, por donde pasan /chat (en sus dos modos) y
/v1/chat/completions. En pausa no se llama a Gemini, no se toca el fondo ni se registran veredictos.
"""

import os

VARIABLE = "AGENTE_PAUSADO"
_ACTIVO = frozenset({"", "0", "false", "no", "off"})

# Es el `detail` que ve la persona: una línea, sin códigos internos.
MENSAJE_PAUSA = (
    "El agente está en pausa y no está revisando rendiciones. Tu mensaje no se procesó: no se revisó, "
    "aprobó ni registró ningún gasto. Envía tu rendición o consulta a Control de Gestión, donde la verá una persona"
)


def agente_en_pausa() -> bool:
    """True si AGENTE_PAUSADO está puesta. Un valor que no se reconoce también pausa.

    Es un freno de emergencia: ante la duda, el agente se detiene. Solo sigue activo si la variable
    no existe, está vacía o vale 0, false, no u off.
    """
    return os.getenv(VARIABLE, "").strip().lower() not in _ACTIVO
