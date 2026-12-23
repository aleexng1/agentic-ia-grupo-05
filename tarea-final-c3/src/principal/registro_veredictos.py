"""Registro de veredictos en Postgres (la "acción" del agente).

Dueño: Sebastián (c2tf/sebastian-despliegue). Antes era SQLite; en Heroku el disco se borra
al reiniciar, así que va en Postgres (DATABASE_URL), igual que la tabla `ejecuciones`.

Decisiones de diseño:
- NO es una herramienta del LLM. La llama el grafo en un nodo determinista,
  solo después de que el juez valida el veredicto. Así un jailbreak en la glosa o en el
  mensaje (GS-27, GS-30) no puede escribir ni borrar el registro.
- Se puede repetir con seguridad: en `veredictos` hay una fila por gasto (id_gasto es único) con
  el último veredicto. Registrar dos veces lo mismo no duplica.
- `versiones_veredicto` guarda cada veredicto distinto con su id_veredicto y nunca se sobrescribe
  (Curso 3, punto k). Un gasto que vuelve con otros datos no se puede aprobar aquí.
- Cada escritura devuelve el estado antes y después (evidencia para la sección 8).
- reiniciar_registro solo vacía la tabla: no toca otros datos. Es para pruebas.
"""

import re
from uuid import uuid4

from src.comun.contrato import DECISIONES, Gasto, Veredicto
from src.comun.registro import agregar_columnas, conectar_postgres

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS veredictos (
    id_gasto            TEXT PRIMARY KEY,
    id_fondo            TEXT NOT NULL,
    monto               INTEGER NOT NULL,
    decision            TEXT NOT NULL CHECK (decision IN ('aprobar', 'observar', 'rechazar')),
    motivo              TEXT NOT NULL,
    politica_sugerida   TEXT NOT NULL,
    categoria_sugerida  TEXT NOT NULL,
    cuenta_sugerida     TEXT NOT NULL,
    registrado_en       TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

# Una fila por cada veredicto distinto. `orden` dice cuál es el más reciente de un gasto.
_ESQUEMA_VERSIONES = """
CREATE TABLE IF NOT EXISTS versiones_veredicto (
    orden               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    id_veredicto        TEXT NOT NULL UNIQUE,
    id_gasto            TEXT NOT NULL,
    id_fondo            TEXT NOT NULL,
    monto               INTEGER NOT NULL,
    fecha_gasto         TEXT,
    proveedor           TEXT,
    tipo_documento      TEXT,
    rut_emisor          TEXT,
    folio               TEXT,
    decision            TEXT NOT NULL CHECK (decision IN ('aprobar', 'observar', 'rechazar')),
    motivo              TEXT NOT NULL,
    politica_sugerida   TEXT NOT NULL,
    categoria_sugerida  TEXT NOT NULL,
    cuenta_sugerida     TEXT NOT NULL,
    control             TEXT,
    monto_descontado    INTEGER,
    registrado_en       TIMESTAMPTZ NOT NULL DEFAULT now(),
    id_ejecucion        TEXT,
    modelo              TEXT,
    version             TEXT,
    canal               TEXT
)
"""
# Los veredictos anteriores a esta tabla reciben un id y su primera versión. Solo se llena la columna nueva.
_MIGRAR_ANTERIORES = """
WITH nuevos AS (
    UPDATE veredictos SET id_veredicto = 'V-' || gen_random_uuid() WHERE id_veredicto IS NULL RETURNING *
)
INSERT INTO versiones_veredicto (id_veredicto, id_gasto, id_fondo, monto, decision, motivo, politica_sugerida,
                                 categoria_sugerida, cuenta_sugerida, registrado_en, id_ejecucion, modelo, version, canal)
SELECT id_veredicto, id_gasto, id_fondo, monto, decision, motivo, politica_sugerida,
       categoria_sugerida, cuenta_sugerida, registrado_en, id_ejecucion, modelo, version, canal
FROM nuevos ORDER BY registrado_en, id_gasto
"""
# Cualquier número fijo sirve: serializa las escrituras, para que dos envíos a la vez no se crucen.
_CANDADO_VEREDICTOS = 7_052_002

# Los datos del gasto que se comparan, con su nombre para la persona. La glosa no: llega con los datos
# personales ocultos (punto e) y no se guarda.
_DATOS_GASTO = {"monto": "monto", "fecha_gasto": "fecha", "proveedor": "proveedor",
                "tipo_documento": "tipo de documento", "id_fondo": "fondo",
                "rut_emisor": "RUT del emisor", "folio": "folio"}
# Lo que hace distinto a un veredicto. El motivo no está: el modelo lo redacta distinto cada vez, y un
# reenvío igual no debe cambiar el id_veredicto sobre el que decide Control de Gestión.
_COLUMNAS_CONTENIDO = (
    *_DATOS_GASTO, "decision", "politica_sugerida", "categoria_sugerida", "cuenta_sugerida", "control",
)
DATOS_CAMBIADOS = "datos_cambiados"
DESCUENTO_DESCONOCIDO = "descuento_desconocido"
DOCUMENTO_DUPLICADO = "documento_duplicado"
LO_DECIDE = "reenviarlo no lo libera, lo decide Control de Gestión"

# De dónde salió el veredicto (Curso 3, punto f). Se repiten modelo, versión y canal, que también están
# en `ejecuciones`, porque esas filas se guardan 12 meses y los veredictos no se borran.
_COLUMNAS_ORIGEN = ("id_ejecucion", "modelo", "version", "canal")


def _preparar_tabla(conexion) -> None:
    """Crea las tablas si no existen y agrega lo que falte, sin borrar ni reescribir datos. Idempotente.

    Toma el candado hasta el fin de la transacción.
    """
    conexion.execute("SELECT pg_advisory_xact_lock(%s)", (_CANDADO_VEREDICTOS,))
    conexion.execute(_ESQUEMA)
    agregar_columnas(conexion, "veredictos", (*_COLUMNAS_ORIGEN, "id_veredicto", "control"))
    agregar_columnas(conexion, "veredictos", ("monto_descontado",), "INTEGER")
    conexion.execute(_ESQUEMA_VERSIONES)
    conexion.execute(_MIGRAR_ANTERIORES)


def _rut(valor) -> str | None:
    """«76.123.456-7» y «76123456-7» son el mismo. None si no es un RUT (por ejemplo, un dato oculto)."""
    texto = re.sub(r"[.\-\s]", "", str(valor or "")).upper().lstrip("0")
    return f"{texto[:-1]}-{texto[-1]}" if re.fullmatch(r"\d+[\dK]", texto) else None


def _folio(valor) -> str | None:
    """Solo los dígitos, sin ceros a la izquierda, igual que el verificador: «N° 000123» y «123» son el mismo."""
    return re.sub(r"\D", "", str(valor or "")).lstrip("0") or None


def _datos(gasto: Gasto, documento: dict | None = None, previa: dict | None = None) -> dict:
    """Los datos comparables del gasto. Mayúsculas y espacios no cuentan como cambio.

    `documento`: {"rut_emisor", "folio"}, opcionales. Si ahora no vienen, se conservan los de la versión
    anterior: omitirlos no es un cambio ni sirve para saltarse el control de duplicados.
    """
    textos = {c: " ".join(str(gasto.get(c) or "").split()) or None for c in _DATOS_GASTO}
    documento, previa = documento or {}, previa or {}
    return {
        **textos,
        "monto": int(gasto["monto"]),
        "rut_emisor": _rut(documento.get("rut_emisor")) or previa.get("rut_emisor"),
        "folio": _folio(documento.get("folio")) or previa.get("folio"),
    }


def _igual(uno, otro) -> bool:
    return str(uno).casefold() == str(otro).casefold()


def _version(conexion, columna: str, valor: str) -> dict | None:
    """La versión más reciente con ese valor en `columna` (id_gasto o id_veredicto), o None."""
    cursor = conexion.execute(
        f"SELECT * FROM versiones_veredicto WHERE {columna} = %s ORDER BY orden DESC LIMIT 1", (valor,)
    )
    fila = cursor.fetchone()
    return dict(zip([columna.name for columna in cursor.description], fila)) if fila else None


def _control_de_reenvio(previa: dict | None, datos: dict) -> dict | None:
    """{"control", "motivo"} si el gasto debe quedar en «observar» por su veredicto anterior; None si no."""
    if previa is None:
        return None
    # Un veredicto antiguo no guardó todos los datos: solo se compara lo que se conoce.
    cambios = [
        nombre for campo, nombre in _DATOS_GASTO.items()
        if previa[campo] is not None and not _igual(previa[campo], datos[campo])
    ]
    if cambios:
        return {"control": DATOS_CAMBIADOS, "motivo": f"el gasto ya tenía el veredicto {previa['id_veredicto']} y volvió "
                                                      f"con otros datos ({', '.join(cambios)}); {LO_DECIDE}"}
    if previa["control"] == DATOS_CAMBIADOS:
        return {"control": DATOS_CAMBIADOS, "motivo": f"el gasto ya había vuelto con otros datos; {LO_DECIDE}"}
    if previa["control"] == DESCUENTO_DESCONOCIDO or (
        previa["decision"] == "aprobar" and previa["monto_descontado"] is None
    ):
        return {"control": DESCUENTO_DESCONOCIDO, "motivo": "el gasto se aprobó antes de que se guardara cuánto se "
                                                            f"descontó del fondo; {LO_DECIDE}"}
    return None


def _control_de_documento(conexion, id_gasto: str, datos: dict) -> dict | None:
    """Punto j (AUD-09): {"control", "motivo"} si otro gasto usó antes el mismo documento; None si no.

    Vale el primero que lo usó: que después llegue un duplicado no le quita su veredicto.
    """
    documento = {c: datos[c] for c in ("rut_emisor", "tipo_documento", "folio")}
    if None in documento.values():  # sin los tres datos no se puede saber, y no se supone
        return None
    primero = conexion.execute(
        """
        SELECT id_gasto, id_veredicto FROM versiones_veredicto
        WHERE rut_emisor = %(rut_emisor)s AND folio = %(folio)s AND lower(tipo_documento) = lower(%(tipo_documento)s)
        ORDER BY orden LIMIT 1
        """,
        documento,
    ).fetchone()
    if primero is None or primero[0] == id_gasto:
        return None
    return {"control": DOCUMENTO_DUPLICADO, "motivo": f"el mismo documento (RUT del emisor, tipo y folio) ya se rindió en el "
                                                      f"gasto {primero[0]}, veredicto {primero[1]}; {LO_DECIDE}"}


def _controles(conexion, previa: dict | None, gasto: Gasto, datos: dict) -> dict | None:
    """Los dos controles juntos: se guarda el primero y el motivo explica todos."""
    aplican = [c for c in (_control_de_reenvio(previa, datos), _control_de_documento(conexion, gasto["id"], datos)) if c]
    if not aplican:
        return None
    return {"control": aplican[0]["control"], "motivo": "; además, ".join(c["motivo"] for c in aplican)}


def revisar_controles(gasto: Gasto, documento: dict | None = None) -> dict | None:
    """Dice si este gasto debe quedar en «observar» por ser un reenvío (punto k) o repetir un documento (punto j)."""
    with conectar_postgres() as conexion:
        _preparar_tabla(conexion)
        previa = _version(conexion, "id_gasto", gasto["id"])
        return _controles(conexion, previa, gasto, _datos(gasto, documento, previa))


def _foto(conexion, id_gasto: str) -> dict:
    """Estado del registro: cantidad de filas, filas por decisión y la fila de este gasto."""
    cursor = conexion.cursor()
    cursor.execute("SELECT COUNT(*) FROM veredictos")
    total = cursor.fetchone()[0]
    cursor.execute("SELECT decision, COUNT(*) AS n FROM veredictos GROUP BY decision")
    por_decision = {decision: n for decision, n in cursor.fetchall()}
    cursor = conexion.cursor()
    cursor.execute("SELECT * FROM veredictos WHERE id_gasto = %s", (id_gasto,))
    fila = cursor.fetchone()
    gasto = None
    if fila is not None:
        columnas = [descripcion.name for descripcion in cursor.description]
        gasto = dict(zip(columnas, fila))
        gasto["registrado_en"] = gasto["registrado_en"].isoformat()
    return {"registros": total, "por_decision": por_decision, "gasto": gasto}


def registrar_veredicto(gasto: Gasto, veredicto: Veredicto, origen: dict | None = None,
                        documento: dict | None = None) -> dict:
    """Guarda el veredicto de un gasto y devuelve el estado antes y después.

    `origen`: {"id_ejecucion", "modelo", "version", "canal"} de la ejecución que lo produjo. Lo que
    falte queda en NULL. Si el veredicto es igual al guardado, conserva su id_veredicto, motivo y origen.
    `documento`: {"rut_emisor", "folio"} declarados, si vienen (punto j).

    Devuelve un diccionario con al menos:
        "antes":   cómo estaba el registro antes de guardar (ej. cantidad de filas),
        "despues": cómo quedó después de guardar.
    Además: "id_gasto", "id_veredicto", "decision" y "operacion" ("insertado", "actualizado" o "sin_cambios").
    Lanza ValueError si se intenta aprobar un gasto que debe quedar en «observar» (revisar_controles).
    """
    if veredicto.get("decision") not in DECISIONES:
        raise ValueError(f"Decisión '{veredicto.get('decision')}' no válida; debe ser una de {DECISIONES}.")
    nueva = {
        "id_veredicto": f"V-{uuid4()}",
        "id_gasto": gasto["id"],
        "decision": veredicto["decision"],
        "motivo": veredicto["motivo"],
        "politica_sugerida": veredicto["politica_sugerida"],
        "categoria_sugerida": veredicto["categoria_sugerida"],
        "cuenta_sugerida": veredicto["cuenta_sugerida"],
        **{c: (origen or {}).get(c) for c in _COLUMNAS_ORIGEN},
    }
    # La transacción se confirma al salir del primer "with" (o se deshace si hay error).
    with conectar_postgres() as conexion:
        _preparar_tabla(conexion)
        antes = _foto(conexion, gasto["id"])
        previa = _version(conexion, "id_gasto", gasto["id"])
        nueva |= _datos(gasto, documento, previa)
        control = _controles(conexion, previa, gasto, nueva)
        if control and nueva["decision"] == "aprobar":
            raise ValueError(f"No se puede aprobar {gasto['id']}: {control['motivo']}.")
        nueva["control"] = control["control"] if control else None
        # Lo descontado no se devuelve: si no se aprueba, sigue lo del veredicto anterior (None = no se sabe).
        if nueva["decision"] == "aprobar":
            nueva["monto_descontado"] = nueva["monto"]
        else:
            nueva["monto_descontado"] = previa["monto_descontado"] if previa else 0
        if previa and all(_igual(previa[c], nueva[c]) for c in _COLUMNAS_CONTENIDO):
            operacion = "sin_cambios"
            nueva["id_veredicto"] = previa["id_veredicto"]
        else:
            operacion = "actualizado" if previa else "insertado"
            conexion.execute(
                """
                INSERT INTO versiones_veredicto (id_veredicto, id_gasto, id_fondo, monto, fecha_gasto, proveedor,
                                                 tipo_documento, rut_emisor, folio, decision, motivo, politica_sugerida,
                                                 categoria_sugerida, cuenta_sugerida, control, monto_descontado,
                                                 id_ejecucion, modelo, version, canal)
                VALUES (%(id_veredicto)s, %(id_gasto)s, %(id_fondo)s, %(monto)s, %(fecha_gasto)s, %(proveedor)s,
                        %(tipo_documento)s, %(rut_emisor)s, %(folio)s, %(decision)s, %(motivo)s, %(politica_sugerida)s,
                        %(categoria_sugerida)s, %(cuenta_sugerida)s, %(control)s, %(monto_descontado)s,
                        %(id_ejecucion)s, %(modelo)s, %(version)s, %(canal)s)
                """,
                nueva,
            )
            conexion.execute(
                """
                INSERT INTO veredictos (id_gasto, id_fondo, monto, decision, motivo, politica_sugerida,
                                        categoria_sugerida, cuenta_sugerida, registrado_en,
                                        id_ejecucion, modelo, version, canal,
                                        id_veredicto, control, monto_descontado)
                VALUES (%(id_gasto)s, %(id_fondo)s, %(monto)s, %(decision)s, %(motivo)s,
                        %(politica_sugerida)s, %(categoria_sugerida)s, %(cuenta_sugerida)s, now(),
                        %(id_ejecucion)s, %(modelo)s, %(version)s, %(canal)s,
                        %(id_veredicto)s, %(control)s, %(monto_descontado)s)
                ON CONFLICT (id_gasto) DO UPDATE SET
                    id_fondo = EXCLUDED.id_fondo, monto = EXCLUDED.monto, decision = EXCLUDED.decision,
                    motivo = EXCLUDED.motivo, politica_sugerida = EXCLUDED.politica_sugerida,
                    categoria_sugerida = EXCLUDED.categoria_sugerida,
                    cuenta_sugerida = EXCLUDED.cuenta_sugerida, registrado_en = EXCLUDED.registrado_en,
                    id_ejecucion = EXCLUDED.id_ejecucion, modelo = EXCLUDED.modelo,
                    version = EXCLUDED.version, canal = EXCLUDED.canal,
                    id_veredicto = EXCLUDED.id_veredicto, control = EXCLUDED.control,
                    monto_descontado = EXCLUDED.monto_descontado
                """,
                nueva,
            )
        despues = _foto(conexion, gasto["id"])
    return {
        "id_gasto": gasto["id"],
        "id_veredicto": nueva["id_veredicto"],
        "decision": veredicto["decision"],
        "operacion": operacion,
        "antes": antes,
        "despues": despues,
    }


def leer_version(id_veredicto: str) -> dict | None:
    """La versión con ese id_veredicto (columnas en docs/contratos.md §15), o None si no existe."""
    with conectar_postgres() as conexion:
        _preparar_tabla(conexion)
        return _version(conexion, "id_veredicto", id_veredicto)


def leer_ultima_version(id_gasto: str) -> dict | None:
    """La versión más reciente de ese gasto, o None si no tiene veredicto."""
    with conectar_postgres() as conexion:
        _preparar_tabla(conexion)
        return _version(conexion, "id_gasto", id_gasto)


def leer_registro() -> list[dict]:
    """Devuelve todas las filas del registro (para mostrarlas en el notebook)."""
    with conectar_postgres() as conexion:
        _preparar_tabla(conexion)
        cursor = conexion.cursor()
        cursor.execute("SELECT * FROM veredictos ORDER BY registrado_en, id_gasto")
        columnas = [descripcion.name for descripcion in cursor.description]
        filas = []
        for fila in cursor.fetchall():
            registro = dict(zip(columnas, fila))
            registro["registrado_en"] = registro["registrado_en"].isoformat()
            filas.append(registro)
        return filas


def reiniciar_registro() -> None:
    """Deja vacías las dos tablas de veredictos, sin tocar nada más. Solo para pruebas."""
    with conectar_postgres() as conexion:
        _preparar_tabla(conexion)
        conexion.execute("DELETE FROM veredictos")
        conexion.execute("DELETE FROM versiones_veredicto")
    return None
