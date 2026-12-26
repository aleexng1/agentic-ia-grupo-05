"""`ruta = "sin_ruta"` en la tabla `ejecuciones` y la migración del CHECK (Alex, con autorización).

Con Postgres real (TEST_DATABASE_URL; se omiten si no está). Borran y recrean la tabla
`ejecuciones` de la base de PRUEBAS, nunca la de Heroku.

- La migración: una tabla creada con el CHECK viejo (como la de Heroku) pasa a admitir
  "sin_ruta" sin tocar sus filas, y correrla de nuevo no falla ni cambia nada.
- Punta a punta: una falla del router queda en `ejecuciones` y GET /registro/{id} la devuelve
  aunque el proceso se reinicie (sin la memoria de en_segundo_plano).
"""

from datetime import datetime, timezone

import psycopg
import pytest

from src.comun import registro
from src.principal import en_segundo_plano, router
from tests.test_chat_async import CABECERAS, cliente, esperar_fin  # noqa: F401  (fixture del cliente)
from tests.test_persistencia import URL_PRUEBA, requiere_postgres

RUTAS_VIEJAS = ("consulta_politica", "revisar_gasto", "fuera_de_alcance")
# El esquema tal como quedó creado en Heroku antes de este cambio.
ESQUEMA_VIEJO = f"""
CREATE TABLE ejecuciones (
    id_ejecucion        TEXT PRIMARY KEY,
    fecha               TIMESTAMPTZ NOT NULL,
    ruta                TEXT NOT NULL CHECK (ruta IN {RUTAS_VIEJAS!r}),
    pasos               INTEGER NOT NULL,
    herramientas_usadas JSONB NOT NULL,
    hubo_a2a            BOOLEAN NOT NULL,
    estado_final        TEXT NOT NULL CHECK (estado_final IN {registro.ESTADOS_FINALES!r}),
    duracion_ms         INTEGER NOT NULL
)
"""

pytestmark = requiere_postgres


@pytest.fixture
def tabla_vieja(monkeypatch):
    """Base de pruebas con `ejecuciones` creada con el CHECK viejo y tres filas, una por ruta."""
    monkeypatch.setenv("DATABASE_URL", URL_PRUEBA)
    with registro.conectar_postgres() as conexion:
        conexion.execute("DROP TABLE IF EXISTS ejecuciones")
        conexion.execute(ESQUEMA_VIEJO)
        for numero, ruta in enumerate(RUTAS_VIEJAS, start=1):
            conexion.execute(
                "INSERT INTO ejecuciones VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (f"V-{numero}", datetime(2026, 11, 28, 12, numero, tzinfo=timezone.utc), ruta, numero,
                 psycopg.types.json.Jsonb(["buscar_politica"] * numero), numero == 2, "ok", 1000 * numero),
            )
    registro._tabla_lista = False
    yield
    registro._tabla_lista = False


def _todas_las_filas() -> list[tuple]:
    with registro.conectar_postgres() as conexion:
        return conexion.execute("SELECT * FROM ejecuciones ORDER BY id_ejecucion").fetchall()


def _checks_de_ruta() -> list[tuple]:
    with registro.conectar_postgres() as conexion:
        return conexion.execute(registro._CHECKS_DE_RUTA).fetchall()


def _fila(id_ejecucion: str, ruta: str) -> dict:
    return {"id_ejecucion": id_ejecucion, "fecha": datetime.now(timezone.utc), "ruta": ruta, "pasos": 0,
            "herramientas_usadas": [], "hubo_a2a": False, "estado_final": "error", "duracion_ms": 5}


def test_el_check_viejo_rechaza_sin_ruta(tabla_vieja):
    # Lo que pasa hoy en Heroku (antes de migrar): la inserción falla por el CHECK.
    with pytest.raises(psycopg.errors.CheckViolation), registro.conectar_postgres() as conexion:
        conexion.execute("INSERT INTO ejecuciones VALUES ('S-0', now(), 'sin_ruta', 0, '[]', false, 'error', 5)")


def test_la_migracion_admite_sin_ruta_sin_tocar_las_filas_y_se_puede_repetir(tabla_vieja):
    antes = _todas_las_filas()
    assert len(antes) == 3

    registro.crear_tabla_ejecuciones()  # lo que corre solo en el primer /chat o GET /registro tras el deploy

    # Ninguna fila borrada ni modificada; solo se suman las columnas del punto f, vacías.
    assert _todas_las_filas() == [fila + (None,) * 4 for fila in antes]
    checks = _checks_de_ruta()
    assert [nombre for nombre, _ in checks] == [registro.NOMBRE_CHECK_RUTA]
    assert all(f"'{ruta}'" in checks[0][1] for ruta in registro.RUTAS)

    registro.guardar_ejecucion(_fila("S-1", "sin_ruta"))
    assert registro.leer_ejecucion("S-1")["ruta"] == "sin_ruta"

    # Repetirla (otro dyno, otro reinicio) no falla ni vuelve a cambiar el CHECK.
    with registro.conectar_postgres() as conexion:
        assert registro.migrar_check_ruta(conexion) is False
        assert registro.migrar_check_ruta(conexion) is False
    registro._tabla_lista = False
    registro.crear_tabla_ejecuciones()
    assert _checks_de_ruta() == checks
    assert len(_todas_las_filas()) == 4


def test_despues_de_migrar_el_check_sigue_rechazando_rutas_inventadas(tabla_vieja):
    registro.crear_tabla_ejecuciones()
    with pytest.raises(psycopg.errors.CheckViolation), registro.conectar_postgres() as conexion:
        conexion.execute("INSERT INTO ejecuciones VALUES ('X-1', now(), 'aprobar_todo', 0, '[]', false, 'error', 5)")


def test_tabla_nueva_ya_nace_con_sin_ruta_y_no_migra(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL_PRUEBA)
    with registro.conectar_postgres() as conexion:
        conexion.execute("DROP TABLE IF EXISTS ejecuciones")
    registro._tabla_lista = False
    registro.crear_tabla_ejecuciones()
    with registro.conectar_postgres() as conexion:
        assert registro.migrar_check_ruta(conexion) is False
    registro._tabla_lista = False


def test_falla_del_router_queda_registrada_y_se_lee_despues_de_reiniciar(cliente, tabla_vieja, monkeypatch):  # noqa: F811
    """Con la tabla vieja de Heroku: el primer /chat migra el CHECK y la fila sin_ruta queda guardada."""

    def falla(*_args, **_kwargs):
        raise router.RouterSinRespuesta(router.diagnostico_proveedor(TimeoutError()), ["principal", "respaldo"])

    monkeypatch.setattr(router, "clasificar", falla)
    aceptado = cliente.post("/chat", json={"texto": "¿Cuál es el plazo para rendir?"}, headers=CABECERAS).json()
    id_ejecucion = aceptado["id_ejecucion"]
    en_memoria = esperar_fin(cliente, id_ejecucion)
    assert en_memoria["estado"] == "error" and "el router no pudo clasificar" in en_memoria["detail"]

    # «Reinicio»: se pierde la memoria del proceso y la marca de tabla lista.
    with en_segundo_plano._CANDADO:
        en_segundo_plano._EJECUCIONES.clear()
    registro._tabla_lista = False

    respuesta = cliente.get(f"/registro/{id_ejecucion}", headers=CABECERAS)
    assert respuesta.status_code == 200
    datos = respuesta.json()
    assert datos["id_ejecucion"] == id_ejecucion
    assert datos["ruta"] == "sin_ruta" and datos["estado_final"] == "error" and datos["estado"] == "error"
    assert datos["resultado"] is None and datos["pasos"] == 0
    assert len(_todas_las_filas()) == 4  # las 3 viejas, intactas, más esta
