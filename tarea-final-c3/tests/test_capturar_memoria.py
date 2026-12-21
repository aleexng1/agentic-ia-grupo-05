"""evidencias/ampliacion-memoria/capturar_memoria.py (Alex). Sin red externa ni Gemini.

- Los dos gastos los aprueba la política por sí solos (validar_gasto real) y el escenario de RG-08
  sale con las funciones reales del fondo: aprobar / observar / aprobar.
- URL, limpieza, lectura del bloque [fondo] del log de Heroku y la regla de «Cumple».
- El script completo contra un principal simulado en localhost, con un reinicio que borra la
  memoria del proceso pero no el estado guardado (como Postgres).
"""

import importlib.util
import socket
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request

from src.principal.herramientas import fondos as modulo_fondos
from src.principal.herramientas.validar_gasto import validar_gasto
from src.comun.config import CARPETA_PROYECTO

_spec = importlib.util.spec_from_file_location(
    "capturar_memoria", CARPETA_PROYECTO / "evidencias" / "ampliacion-memoria" / "capturar_memoria.py")
cm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cm)


# ---------------------------------------------------------------------------
# Los gastos y el escenario
# ---------------------------------------------------------------------------


def test_los_dos_gastos_cumplen_la_politica_por_si_solos():
    for gasto in cm.gastos("0000000001"):
        resultado = validar_gasto.invoke({"gasto": gasto, "politica": "P02", "categoria": "Pasaje"})
        assert resultado["cumple"] is True and resultado["incumplimientos"] == [], resultado
        assert resultado["cuenta"] == "CTA-6100"


def test_ids_nuevos_en_cada_corrida():
    a, b = cm.gastos("1111111111"), cm.gastos("2222222222")
    assert len({g["id"] for g in (*a, *b)}) == 4


def test_el_escenario_da_aprobar_observar_aprobar_con_el_fondo_real():
    primero, segundo = cm.gastos("0000000001")
    inicial = modulo_fondos.buscar_fondo("FR-020")
    assert inicial["saldo_inicial"] == cm.SALDO_INICIAL == 20000
    # Turno 1 · hilo A: cabe en $20.000 → se aprueba y el saldo queda en $5.000.
    assert modulo_fondos.revisar_saldo(inicial, primero) is None
    tras_turno_1 = modulo_fondos.aplicar_veredicto(inicial, primero, {"decision": "aprobar"})
    assert tras_turno_1["saldo_actual"] == 5000
    # Turno 2 · hilo A (estado guardado): $8.000 > $5.000 → RG-08 «observar».
    incumplimiento = modulo_fondos.revisar_saldo(tras_turno_1, segundo)
    assert incumplimiento["regla"] == "RG-08" and "$5.000" in incumplimiento["detalle"]
    assert modulo_fondos.leer_politica()["reglas"]["RG-08"]["efecto"] == "observar"
    # Control · hilo B (fondo inicial): el mismo gasto cabe → se aprueba.
    assert modulo_fondos.revisar_saldo(inicial, segundo) is None


# ---------------------------------------------------------------------------
# Piezas
# ---------------------------------------------------------------------------


def test_origen_solo_acepta_una_base_sin_ruta_ni_credenciales():
    assert cm.origen("https://app-ejemplo.herokuapp.com/") == "https://app-ejemplo.herokuapp.com"
    assert cm.origen("http://127.0.0.1:8000") == "http://127.0.0.1:8000"
    for mala in ("http://app-ejemplo.herokuapp.com", "https://u:p@app.herokuapp.com", "https://app.herokuapp.com/chat", "ftp://x"):
        with pytest.raises(SystemExit):
            cm.origen(mala)


def test_limpio_quita_clave_url_host_e_ip():
    texto = "clave-secreta-123 en https://app-ejemplo.herokuapp.com/chat desde 200.1.2.3 y app-ejemplo.herokuapp.com"
    limpio = cm.limpio(texto, ["clave-secreta-123"])
    assert "clave-secreta-123" not in limpio and "herokuapp" not in limpio and "200.1.2.3" not in limpio


LOG_HEROKU = """\
2026-11-30T00:39:01.0+00:00 app[web.1]: 2026-11-29 21:39:01 INFO    [tarea_final] chat · ID-1 · aceptado en segundo plano (tope 90 s)
2026-11-30T00:39:05.0+00:00 app[web.1]: ── [fondo] ──
2026-11-30T00:39:05.0+00:00 app[web.1]: {
2026-11-30T00:39:05.0+00:00 app[web.1]:   "antes": "Fondo FR-020 (Jefatura de Tiendas (ficticia)): saldo disponible $20.000 de $20.000 CLP; 0 gasto(s) aprobado(s).",
2026-11-30T00:39:05.0+00:00 app[web.1]:   "despues": "Fondo FR-020 (Jefatura de Tiendas (ficticia)): saldo disponible $5.000 de $20.000 CLP; 1 gasto(s) aprobado(s) (G-1)."
2026-11-30T00:39:05.0+00:00 app[web.1]: }
2026-11-30T00:39:06.0+00:00 app[web.1]: 2026-11-29 21:39:06 INFO    [tarea_final] ejecución ID-1 · ruta=revisar_gasto · estado=ok
2026-11-30T00:39:07.0+00:00 app[web.1]: 2026-11-29 21:39:07 INFO    [tarea_final] chat · ID-2 · aceptado en segundo plano (tope 90 s)
"""


def test_fondos_del_log_lee_el_bloque_de_cada_ejecucion():
    fondo = cm.fondos_del_log(LOG_HEROKU, "ID-1")
    assert cm.saldo_de(fondo["antes"]) == "$20.000" and cm.saldo_de(fondo["despues"]) == "$5.000"
    assert cm.fondos_del_log(LOG_HEROKU, "ID-2") is None  # sin el cierre de la ejecución


def _turnos(t1="aprobar", t2="observar", control="aprobar", motivo2="supera el saldo (RG-08)"):
    return {"turno1": {"decision": t1, "thread_id": "A"}, "turno2": {"decision": t2, "thread_id": "A", "motivo": motivo2},
            "control": {"decision": control, "thread_id": "B"}}


REINICIO_OK = {"health": True, "turno1_en_memoria_antes": True, "turno1_en_memoria_despues": False}


@pytest.mark.parametrize("turnos, reinicio, cumple", [
    (_turnos(), REINICIO_OK, True),
    (_turnos(t2="aprobar"), REINICIO_OK, False),                         # no recordó el saldo
    (_turnos(control="observar"), REINICIO_OK, False),                   # el control no parte de cero
    (_turnos(motivo2="otra razón"), REINICIO_OK, False),                 # observar, pero no por RG-08
    (_turnos(), {**REINICIO_OK, "turno1_en_memoria_despues": True}, False),  # no hubo reinicio
])
def test_cumple_solo_con_los_tres_resultados_y_el_reinicio(turnos, reinicio, cumple):
    assert cm.evaluar(turnos, reinicio)["cumple"] is cumple


# ---------------------------------------------------------------------------
# El script completo contra un principal simulado
# ---------------------------------------------------------------------------


class PrincipalSimulado:
    """/health, /chat y /registro. El saldo por thread_id persiste (Postgres); los resultados en memoria, no."""

    def __init__(self):
        self.saldos, self.filas, self.memoria = {}, {}, {}
        self.app = FastAPI()
        self.app.get("/health")(lambda: {"ok": True})
        self.app.post("/chat", status_code=202)(self.chat)
        self.app.get("/registro/{id_ejecucion}")(self.registro)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.puerto = s.getsockname()[1]
        self.servidor = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.puerto, log_level="warning"))

    async def chat(self, request: Request):
        cuerpo = await request.json()
        hilo, gasto = cuerpo["thread_id"], cuerpo["gasto"]
        saldo = self.saldos.get(hilo, 20000)
        if gasto["monto"] <= saldo:
            self.saldos[hilo] = saldo - gasto["monto"]
            veredicto = {"decision": "aprobar", "motivo": "Cumple P02."}
        else:
            veredicto = {"decision": "observar", "motivo": f"Supera el saldo de ${saldo:,} (RG-08).".replace(",", ".")}
        id_ejecucion = f"id-{len(self.filas) + 1}"
        self.filas[id_ejecucion] = {"estado_final": "ok", "ruta": "revisar_gasto", "pasos": 3, "herramientas_usadas": ["validar_gasto"]}
        self.memoria[id_ejecucion] = {"veredicto": veredicto, "respuesta": f"Decisión: {veredicto['decision'].upper()}"}
        return {"id_ejecucion": id_ejecucion, "estado": "en_proceso"}

    async def registro(self, id_ejecucion: str):
        fila = self.filas[id_ejecucion]
        return {**fila, "estado": fila["estado_final"], "resultado": self.memoria.get(id_ejecucion)}

    def reiniciar(self, *_args, **_kwargs):
        self.memoria.clear()  # se pierde la memoria del proceso; los saldos (Postgres) quedan


def test_script_completo_cumple_y_no_guarda_la_url_ni_la_clave(monkeypatch, tmp_path):
    simulado = PrincipalSimulado()
    threading.Thread(target=simulado.servidor.run, daemon=True).start()
    for _ in range(100):
        if simulado.servidor.started:
            break
        time.sleep(0.05)
    monkeypatch.setenv("CLAVE_DE_PRUEBA", "clave-de-prueba-0123456789")
    monkeypatch.setattr(cm, "SALIDA", tmp_path / "01-memoria-persistente.md")
    monkeypatch.setattr(cm.subprocess, "run", simulado.reiniciar)
    monkeypatch.setattr(cm.time, "sleep", lambda *_: None)
    try:
        codigo = cm.main([f"http://127.0.0.1:{simulado.puerto}", "--clave-desde-entorno", "CLAVE_DE_PRUEBA",
                          "--comando-reinicio", "reiniciar"])
    finally:
        simulado.servidor.should_exit = True
    informe = (tmp_path / "01-memoria-persistente.md").read_text(encoding="utf-8")
    assert codigo == 0 and "**Cumple.**" in informe
    assert "**OBSERVAR**" in informe and "**APROBAR**" in informe and "Supera el saldo de $5.000 (RG-08)" in informe
    assert f"127.0.0.1:{simulado.puerto}" not in informe and "clave-de-prueba" not in informe
    assert "(sin log)" in informe  # sin --log no inventa los saldos observados
