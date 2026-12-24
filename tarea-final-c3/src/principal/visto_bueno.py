"""Visto bueno de Control de Gestión: la decisión de una persona sobre un veredicto del agente.

Dueño: Matías (c3tf/matias-visto-bueno, punto d; regla AUD-10). Contrato en docs/contratos.md §16.

- El agente solo propone. Un gasto entra a la reposición si una persona lo aprobó aquí.
- NO es una herramienta del LLM: solo la llama la ruta de api/visto_bueno.py, con la clave del canal
  «revisor». Decir por chat que alguien aprobó no cambia nada.
- Se decide sobre un id_veredicto y solo si es la versión más reciente. Si el gasto vuelve cambiado,
  hay otro id y el visto bueno anterior deja de valer.
- `vistos_buenos` va aparte y no se sobrescribe: el veredicto del agente queda igual y se ven los dos.
  Si la persona cambia de opinión, se agrega una fila y vale la última.
"""

from src.comun.privacidad import ocultar_personales
from src.comun.registro import conectar_postgres
from src.principal import registro_veredictos
from src.principal.herramientas.fondos import buscar_fondo

CANAL_REVISOR = "revisor"
DECISIONES_HUMANAS = ("aprobar", "rechazar")

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS vistos_buenos (
    orden                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_veredicto         TEXT NOT NULL,
    id_gasto             TEXT NOT NULL,
    decision             TEXT NOT NULL CHECK (decision IN ('aprobar', 'rechazar')),
    motivo               TEXT NOT NULL,
    descuento_adicional  INTEGER,
    total_descontado     INTEGER,
    canal                TEXT NOT NULL,
    decidido_en          TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""


class NoExiste(Exception):
    """No hay un veredicto con ese id."""


class NoSePuede(Exception):
    """El veredicto existe, pero no se puede decidir así sobre él. El mensaje es para la persona."""


def preparar(version: dict, ultima: dict, decision: str, motivo: str, canal: str,
             previos: tuple | list = (), fondo_original: str | None = None) -> dict:
    """La fila por guardar, sin tocar la base. Lanza NoSePuede si la decisión no corresponde.

    `previos`: los vistos buenos ya dados a este gasto, en cualquiera de sus versiones.
    `fondo_original`: el fondo de la primera versión del gasto.
    """
    if decision not in DECISIONES_HUMANAS:
        raise NoSePuede(f"La decisión debe ser una de {', '.join(DECISIONES_HUMANAS)}.")
    motivo = ocultar_personales(" ".join(motivo.split()))
    if not motivo:
        raise NoSePuede("Falta el motivo de la decisión.")
    if version["id_veredicto"] != ultima["id_veredicto"]:
        raise NoSePuede(f"El gasto {version['id_gasto']} tiene un veredicto más reciente ({ultima['id_veredicto']}): "
                        "hay que decidir sobre ese.")
    if version["decision"] == "rechazar":
        raise NoSePuede("El agente rechazó este gasto: no se decide por esta vía.")
    if decision == "aprobar":
        if fondo_original and version["id_fondo"] != fondo_original:
            raise NoSePuede(f"El gasto cambió del fondo {fondo_original} al {version['id_fondo']}: solo se puede rechazar. "
                            "Hay que rendirlo con un id nuevo y el fondo correcto.")
        if buscar_fondo(version["id_fondo"]) is None:
            raise NoSePuede(f"El fondo {version['id_fondo']} no existe: solo se puede rechazar.")
    # `monto_descontado` no incluye lo que aprobó una persona. Se toma el mayor y no la suma, porque
    # puede ser el mismo dinero. Si no se conoce, queda vacío: no se inventa.
    conocidos = [m for m in (version["monto_descontado"], *(p["total_descontado"] for p in previos)) if m is not None]
    ya_descontado = max(conocidos) if conocidos else None
    total = ya_descontado
    if decision == "aprobar" and ya_descontado is not None:
        total = max(ya_descontado, version["monto"])  # si el monto es menor, no se devuelve nada
    return {
        "id_veredicto": version["id_veredicto"],
        "id_gasto": version["id_gasto"],
        "decision": decision,
        "motivo": motivo,
        "descuento_adicional": None if total is None else total - ya_descontado,
        "total_descontado": total,
        "canal": canal,
    }


def separar_para_reposicion(veredictos: list[dict], vistos: list[dict]) -> tuple[list[dict], list[dict]]:
    """(aprobados por Control de Gestión, pendientes de su decisión), entre los últimos veredictos.

    `vistos` va del más antiguo al más reciente. Un gasto rechazado, por el agente o por la persona, no
    está en ninguna de las dos listas.
    """
    ultimo = {visto["id_veredicto"]: visto["decision"] for visto in vistos}
    vigentes = [v for v in veredictos if v["decision"] != "rechazar"]
    return (
        [v for v in vigentes if ultimo.get(v["id_veredicto"]) == "aprobar"],
        [v for v in vigentes if v["id_veredicto"] not in ultimo],
    )


def _filas(cursor) -> list[dict]:
    columnas = [columna.name for columna in cursor.description]
    filas = [dict(zip(columnas, fila)) for fila in cursor.fetchall()]
    for fila in filas:
        if "decidido_en" in fila:
            fila["decidido_en"] = fila["decidido_en"].isoformat()
    return filas


def _preparar_tablas(conexion) -> None:
    """Las tablas de veredictos y la de vistos buenos. Toma el candado de veredictos hasta el fin de la transacción."""
    registro_veredictos._preparar_tabla(conexion)
    conexion.execute(_ESQUEMA)


def decidir(id_veredicto: str, decision: str, motivo: str, canal: str) -> dict:
    """Guarda la decisión y devuelve {"veredicto": el del agente, "visto_bueno": el de la persona, "operacion"}.

    Todo va en una transacción y con el candado de los veredictos: el gasto no puede volver cambiado entre
    la comprobación y la escritura. Repetir la misma decisión no agrega otra fila ("sin_cambios").
    Lanza NoExiste o NoSePuede.
    """
    with conectar_postgres() as conexion:
        _preparar_tablas(conexion)
        version = registro_veredictos._version(conexion, "id_veredicto", id_veredicto)
        if version is None:
            raise NoExiste("No existe un veredicto con ese id.")
        id_gasto = version["id_gasto"]
        ultima = registro_veredictos._version(conexion, "id_gasto", id_gasto)
        (fondo_original,) = conexion.execute(
            "SELECT id_fondo FROM versiones_veredicto WHERE id_gasto = %s ORDER BY orden LIMIT 1", (id_gasto,)
        ).fetchone()
        # Solo los de versiones que siguen en el registro: si se reinició, un id reutilizado no hereda descuentos.
        previos = _filas(conexion.execute(
            "SELECT vistos_buenos.* FROM vistos_buenos JOIN versiones_veredicto USING (id_veredicto) "
            "WHERE versiones_veredicto.id_gasto = %s ORDER BY vistos_buenos.orden", (id_gasto,)
        ))
        nueva = preparar(version, ultima, decision, motivo, canal, previos, fondo_original)
        vigente = next((p for p in reversed(previos) if p["id_veredicto"] == id_veredicto), None)
        operacion = "sin_cambios"
        if vigente is None or vigente["decision"] != decision:
            operacion = "registrado"
            (vigente,) = _filas(conexion.execute(
                """
                INSERT INTO vistos_buenos (id_veredicto, id_gasto, decision, motivo, descuento_adicional, total_descontado, canal)
                VALUES (%(id_veredicto)s, %(id_gasto)s, %(decision)s, %(motivo)s, %(descuento_adicional)s, %(total_descontado)s,
                        %(canal)s)
                RETURNING *
                """,
                nueva,
            ))
    return {"veredicto": version, "visto_bueno": vigente, "operacion": operacion}


def leer_visto(id_veredicto: str) -> dict | None:
    """La última decisión de Control de Gestión sobre ese veredicto, o None si no ha decidido."""
    with conectar_postgres() as conexion:
        _preparar_tablas(conexion)
        filas = _filas(conexion.execute(
            "SELECT * FROM vistos_buenos WHERE id_veredicto = %s ORDER BY orden DESC LIMIT 1", (id_veredicto,)
        ))
    return filas[0] if filas else None


def leer_para_reposicion(id_fondo: str) -> tuple[list[dict], list[dict]]:
    """(aprobados, pendientes) de ese fondo. A los aprobados se les agrega `aprobado_en`, la fecha del visto bueno."""
    with conectar_postgres() as conexion:
        _preparar_tablas(conexion)
        veredictos = _filas(conexion.execute("SELECT * FROM veredictos WHERE id_fondo = %s ORDER BY id_gasto", (id_fondo,)))
        vistos = _filas(conexion.execute(
            "SELECT * FROM vistos_buenos WHERE id_veredicto = ANY(%s) ORDER BY orden", ([v["id_veredicto"] for v in veredictos],)
        ))
    aprobados, pendientes = separar_para_reposicion(veredictos, vistos)
    fechas = {visto["id_veredicto"]: visto["decidido_en"] for visto in vistos}
    return [{**v, "aprobado_en": fechas[v["id_veredicto"]]} for v in aprobados], pendientes
