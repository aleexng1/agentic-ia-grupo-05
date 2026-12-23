"""Registro de ejecuciones: (1) líneas de log legibles y (2) la tabla `ejecuciones`.

(1) Logging, copiado de taller-02-c2: escribe en la salida estándar (terminal de uvicorn y
    `heroku logs`). Nunca se registran claves ni cabeceras HTTP.
(2) Tabla `ejecuciones` (nuevo en C2, dueño: Sebastián): una fila por cada llamada a /chat.
    Columnas y estados en docs/contratos.md. Va en Postgres (DATABASE_URL): en Heroku el
    disco se borra al reiniciar, así que SQLite no sirve para el despliegue.
"""

import logging
import os
import sys

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


NOMBRE_REGISTRO = "tarea_final"
FORMATO = "%(asctime)s %(levelname)-7s [%(name)s] %(message)s"
FORMATO_HORA = "%Y-%m-%d %H:%M:%S"
LARGO_MAXIMO_PREGUNTA = 80


def obtener_registro() -> logging.Logger:
    """Registro del coordinador (sin configurar: eso lo hace configurar_registro)."""
    return logging.getLogger(NOMBRE_REGISTRO)


def tolerar_codificacion(flujo) -> None:
    """Hace que un carácter que la consola no puede escribir se escape en vez de fallar.

    En Windows, con la salida redirigida a un archivo, Python usa cp1252 y no puede escribir
    «→», «←» ni «✗»: esa línea del registro se perdía con UnicodeEncodeError. Con
    backslashreplace sale como «\\u2192» y la línea se conserva. Si el flujo no admite
    reconfigurarse (por ejemplo, el de pytest), se deja como está.
    """
    try:
        flujo.reconfigure(errors="backslashreplace")
    except (AttributeError, ValueError, OSError):
        pass


def configurar_registro(nivel: int = logging.INFO) -> logging.Logger:
    """Envía el registro del coordinador a stdout con fecha y hora.

    Se puede llamar varias veces (por ejemplo con --reload) sin duplicar líneas.
    No propaga al registro raíz para no repetir cada línea si otro módulo lo configura.
    """
    registro = obtener_registro()
    registro.setLevel(nivel)
    registro.propagate = False
    if not any(getattr(manejador, "_registro_coordinador", False) for manejador in registro.handlers):
        tolerar_codificacion(sys.stdout)
        manejador = logging.StreamHandler(sys.stdout)
        manejador.setFormatter(logging.Formatter(FORMATO, datefmt=FORMATO_HORA))
        manejador._registro_coordinador = True
        registro.addHandler(manejador)
    return registro


def una_linea(texto: str) -> str:
    """Deja un texto en una sola línea, sin saltos ni espacios repetidos."""
    return " ".join(str(texto).replace("\r", " ").replace("\n", " ").split())


def recortar(texto: str, largo: int = LARGO_MAXIMO_PREGUNTA) -> str:
    """Una línea de como máximo `largo` caracteres (termina en … si se recortó)."""
    linea = una_linea(texto)
    if len(linea) <= largo:
        return linea
    return linea[: largo - 1].rstrip() + "…"


def segundos(valor: float) -> str:
    """Formatea segundos con coma decimal: 2.345 -> «2,3 s»."""
    return f"{valor:.1f}".replace(".", ",") + " s"




# ---------------------------------------------------------------------------
# Conexión a Postgres (DATABASE_URL). Compartida con registro_veredictos.py.
# ---------------------------------------------------------------------------


def url_postgres() -> str:
    """DATABASE_URL normalizada. Heroku la entrega como postgres://; se pasa a postgresql://."""
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("Falta DATABASE_URL en .env (en Heroku lo crea el add-on de Postgres).")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def conectar_postgres() -> psycopg.Connection:
    """Abre una conexión a Postgres con DATABASE_URL."""
    return psycopg.connect(url_postgres())


# ---------------------------------------------------------------------------
# Tabla `ejecuciones` (C2, dueño: Sebastián). Ver docs/contratos.md, sección 7.
# ---------------------------------------------------------------------------

ESTADOS_FINALES = ("ok", "bloqueado", "fallback", "error")
# "sin_ruta": el turno falló antes de que el router eligiera (contratos §7). Agregado por Alex,
# con autorización, en c2tf/alex-check-sin-ruta: sin él, la fila de una falla del router se rechazaba.
# "reposicion_fondo" (Alex, ampliación n8n): la migración de abajo ajusta el CHECK sola, como con "sin_ruta".
RUTAS = ("consulta_politica", "revisar_gasto", "fuera_de_alcance", "reposicion_fondo", "sin_ruta")

_ESQUEMA_EJECUCIONES = f"""
CREATE TABLE IF NOT EXISTS ejecuciones (
    id_ejecucion        TEXT PRIMARY KEY,
    fecha               TIMESTAMPTZ NOT NULL,
    ruta                TEXT NOT NULL CHECK (ruta IN {RUTAS!r}),
    pasos               INTEGER NOT NULL,
    herramientas_usadas JSONB NOT NULL,
    hubo_a2a            BOOLEAN NOT NULL,
    estado_final        TEXT NOT NULL CHECK (estado_final IN {ESTADOS_FINALES!r}),
    duracion_ms         INTEGER NOT NULL
)
"""

_COLUMNAS_EJECUCION = (
    "id_ejecucion", "fecha", "ruta", "pasos", "herramientas_usadas", "hubo_a2a", "estado_final", "duracion_ms",
)
# Curso 3, puntos f y k. Admiten NULL: las filas anteriores no tienen el dato y no se inventa.
_COLUMNAS_TRAZA = ("modelo", "version", "canal", "id_veredicto")

_tabla_lista = False

NOMBRE_CHECK_RUTA = "ejecuciones_ruta_check"
# Los CHECK de la tabla que restringen solo la columna `ruta` (conkey = [attnum de ruta]).
_CHECKS_DE_RUTA = """
SELECT c.conname, pg_get_constraintdef(c.oid) AS definicion
FROM pg_constraint c
WHERE c.conrelid = 'ejecuciones'::regclass
  AND c.contype = 'c'
  AND c.conkey = ARRAY[(SELECT a.attnum FROM pg_attribute a
                        WHERE a.attrelid = 'ejecuciones'::regclass AND a.attname = 'ruta')]::int2[]
"""
# Cualquier número fijo sirve: solo serializa dos procesos que migren a la vez (dos dynos).
_CANDADO_MIGRACION = 7_052_001


def migrar_check_ruta(conexion) -> bool:
    """Hace que el CHECK de `ruta` admita todas las RUTAS (incluida "sin_ruta"). Idempotente.

    En Heroku la tabla ya existe con el CHECK viejo (sin "sin_ruta"), y CREATE TABLE IF NOT
    EXISTS no lo cambia. Si algún CHECK de `ruta` no admite alguna de RUTAS, se reemplaza por
    uno que sí, en la misma transacción. No borra ni modifica filas: el CHECK nuevo admite todo
    lo que admitía el viejo, así que las filas existentes lo cumplen. Si ya está al día, no hace
    nada. Devuelve True si cambió el CHECK.
    """
    with conexion.transaction():
        conexion.execute("SELECT pg_advisory_xact_lock(%s)", (_CANDADO_MIGRACION,))
        checks = conexion.execute(_CHECKS_DE_RUTA).fetchall()
        if checks and all(all(f"'{ruta}'" in definicion for ruta in RUTAS) for _nombre, definicion in checks):
            return False
        for nombre, _definicion in checks:
            conexion.execute(f'ALTER TABLE ejecuciones DROP CONSTRAINT "{nombre}"')
        conexion.execute(
            f"ALTER TABLE ejecuciones ADD CONSTRAINT {NOMBRE_CHECK_RUTA} CHECK (ruta IN {RUTAS!r})"
        )
    obtener_registro().info("ejecuciones · CHECK de ruta actualizado: admite %s", ", ".join(RUTAS))
    return True


def agregar_columnas(conexion, tabla: str, columnas: tuple[str, ...], tipo: str = "TEXT") -> None:
    """Agrega a `tabla` las columnas que falten, del tipo indicado. No toca las filas: quedan en NULL. Idempotente."""
    existentes = {
        nombre for (nombre,) in conexion.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped",
            (tabla,),
        )
    }
    for columna in columnas:
        if columna not in existentes:  # sin nada que agregar, no se bloquea la tabla con un ALTER
            conexion.execute(f"ALTER TABLE {tabla} ADD COLUMN IF NOT EXISTS {columna} {tipo}")


def crear_tabla_ejecuciones() -> None:
    """Crea la tabla `ejecuciones` si no existe y deja al día sus columnas y el CHECK de `ruta`.

    Se puede llamar varias veces. Corre en el primer guardar/leer de cada proceso, así que la
    migración del CHECK se aplica sola en el primer /chat o GET /registro después de un deploy.
    """
    global _tabla_lista
    with conectar_postgres() as conexion:
        conexion.execute(_ESQUEMA_EJECUCIONES)
        agregar_columnas(conexion, "ejecuciones", _COLUMNAS_TRAZA)
        conexion.commit()
        migrar_check_ruta(conexion)
    _tabla_lista = True


def guardar_ejecucion(ejecucion: dict) -> None:
    """Inserta una fila en `ejecuciones` con las columnas de docs/contratos.md.

    No guarda el texto del usuario ni la imagen ni claves: solo los metadatos de la ejecución.
    Si la base no responde, deja una línea de log de error y NO rompe la respuesta de /chat.
    Si el id ya existe, no duplica la fila.
    """
    if ejecucion.get("estado_final") not in ESTADOS_FINALES:
        raise ValueError(f"estado_final no válido: {ejecucion.get('estado_final')!r}")
    try:
        if not _tabla_lista:
            crear_tabla_ejecuciones()
        fila = {c: ejecucion[c] for c in _COLUMNAS_EJECUCION} | {c: ejecucion.get(c) for c in _COLUMNAS_TRAZA}
        fila["herramientas_usadas"] = Jsonb(list(ejecucion["herramientas_usadas"]))
        with conectar_postgres() as conexion:
            conexion.execute(
                """
                INSERT INTO ejecuciones (id_ejecucion, fecha, ruta, pasos, herramientas_usadas,
                                         hubo_a2a, estado_final, duracion_ms, modelo, version, canal,
                                         id_veredicto)
                VALUES (%(id_ejecucion)s, %(fecha)s, %(ruta)s, %(pasos)s, %(herramientas_usadas)s,
                        %(hubo_a2a)s, %(estado_final)s, %(duracion_ms)s, %(modelo)s, %(version)s, %(canal)s,
                        %(id_veredicto)s)
                ON CONFLICT (id_ejecucion) DO NOTHING
                """,
                fila,
            )
    except Exception as error:  # la respuesta al usuario no depende del registro
        obtener_registro().error("no se pudo guardar la ejecución %s · %s", ejecucion.get("id_ejecucion"), error)


def leer_ejecucion(id_ejecucion: str) -> dict | None:
    """Devuelve la fila de `ejecuciones` con ese id como diccionario, o None si no existe.

    La usa GET /registro/{id_ejecucion} (protegido con X-API-Key) en api/app.py.
    """
    if not _tabla_lista:
        crear_tabla_ejecuciones()
    with conectar_postgres() as conexion:
        cursor = conexion.cursor(row_factory=dict_row)
        cursor.execute(
            "SELECT " + ", ".join(_COLUMNAS_EJECUCION + _COLUMNAS_TRAZA) + " FROM ejecuciones WHERE id_ejecucion = %s",
            (id_ejecucion,),
        )
        fila = cursor.fetchone()
    if fila is None:
        return None
    fila["fecha"] = fila["fecha"].isoformat()
    return dict(fila)
