"""Evidencia de memoria persistente: el fondo de una conversación sobrevive a un reinicio. Alex.

El fondo por rendir vive en el estado de cada conversación (thread_id), que el checkpointer
guarda en Postgres (contratos §9). Con FR-020 (saldo inicial $20.000):

    Turno 1 · hilo A: pasaje de $15.000 → aprobar          (el saldo del hilo A queda en $5.000)
    ── reinicio del principal ──
    Turno 2 · hilo A: pasaje de $8.000  → observar (RG-08) (supera el saldo guardado: $5.000)
    Control · hilo B: el MISMO pasaje    → aprobar          (un hilo nuevo parte con $20.000)

Uso (desde tarea-final-c2/). Para ver el saldo antes y después, deja corriendo el log del
principal en otra terminal y pásaselo con --log (opcional):

    heroku logs -a <app-principal> --tail > principal.log        # otra terminal, antes de empezar
    python evidencias/ampliacion-memoria/capturar_memoria.py https://<app-principal>.herokuapp.com --log principal.log

Pide la API Key sin mostrarla y no la guarda. No guarda la URL ni hosts. Entre el turno 1 y el 2
pide reiniciar el principal (`heroku ps:restart -a <app-principal>`) y espera Enter.
Escribe 01-memoria-persistente.md en esta carpeta y solo dice «Cumple» si salen los tres
resultados esperados y el reinicio se comprobó.

Opciones para probarlo en local: --clave-desde-entorno NOMBRE (lee la clave de esa variable) y
--comando-reinicio "…" (corre ese comando en vez de esperar Enter).
"""

import argparse
import getpass
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx

CARPETA = Path(__file__).resolve().parent
SALIDA = CARPETA / "01-memoria-persistente.md"
FONDO = "FR-020"
SALDO_INICIAL = 20000
MONTO_1, MONTO_2 = 15000, 8000
ESPERADO = {"turno1": "aprobar", "turno2": "observar", "control": "aprobar"}


# ---------------------------------------------------------------------------
# Datos
# ---------------------------------------------------------------------------


def gastos(sello: str) -> tuple[dict, dict]:
    """Dos pasajes de bus ficticios (P02 · Pasaje · CTA-6100, sin tope), con ids nuevos en cada corrida."""
    base = {"tipo_documento": "boleta", "proveedor": "Buses Lago Sur (ficticia)", "politica_declarada": "Viajes Internos",
            "categoria_declarada": "Pasaje", "unidad_negocio": "TIE", "id_fondo": FONDO, "vb_gerente_general": False}
    primero = {**base, "id": f"G-M{sello}-1", "fecha_gasto": "2026-10-08", "fecha_rendicion": "2026-10-10", "monto": MONTO_1,
               "glosa": "pasaje de bus ida y vuelta tienda Osorno - Centro de Distribución Puerto Montt, reunión mensual de inventario"}
    segundo = {**base, "id": f"G-M{sello}-2", "fecha_gasto": "2026-10-15", "fecha_rendicion": "2026-10-17", "monto": MONTO_2,
               "glosa": "pasaje de bus ida y vuelta tienda Frutillar - Centro de Distribución Puerto Montt, conteo de inventario"}
    return primero, segundo


def origen(url: str) -> str:
    """Solo un origen (esquema y host), HTTPS o HTTP en loopback, sin ruta ni credenciales."""
    partes = urlsplit(url.strip())
    local = partes.hostname in ("127.0.0.1", "localhost")
    if (partes.scheme == "https" or (partes.scheme == "http" and local)) and partes.hostname \
            and not partes.username and not partes.password and partes.path in ("", "/") and not partes.query:
        return f"{partes.scheme}://{partes.netloc}"
    raise SystemExit("Usa la URL base del principal: https://<app>… (http solo en 127.0.0.1), sin ruta ni credenciales.")


def clp(monto: int) -> str:
    return "$" + f"{int(monto):,}".replace(",", ".")


def limpio(texto: str, secretos: list[str]) -> str:
    for secreto in secretos:
        if secreto and len(secreto) >= 6:
            texto = texto.replace(secreto, "***")
    texto = re.sub(r"https?://[^\s\"'<>)]+", "<URL>", texto)
    texto = re.sub(r"[A-Za-z0-9-]+\.herokuapp\.com", "<host>", texto)
    return re.sub(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b", "[ip oculta]", texto)


# ---------------------------------------------------------------------------
# Servicio
# ---------------------------------------------------------------------------


def turno(cliente: httpx.Client, base: str, hilo: str, gasto: dict, tope: float = 150.0) -> dict:
    aceptado = cliente.post(f"{base}/chat", json={"thread_id": hilo, "texto": "Revisa este gasto rendido.", "gasto": gasto})
    if aceptado.status_code == 401:
        raise SystemExit("La API Key fue rechazada (401).")
    aceptado.raise_for_status()
    id_ejecucion = aceptado.json()["id_ejecucion"]
    fin = time.monotonic() + tope
    while True:
        time.sleep(2)
        datos = cliente.get(f"{base}/registro/{id_ejecucion}").json()
        if datos.get("estado") != "en_proceso" or time.monotonic() > fin:
            break
    resultado = datos.get("resultado") or {}
    veredicto = resultado.get("veredicto") or {}
    return {"thread_id": hilo, "id_ejecucion": id_ejecucion, "gasto": gasto["id"], "monto": gasto["monto"],
            "estado": datos.get("estado"), "estado_final": datos.get("estado_final"), "ruta": datos.get("ruta") or resultado.get("ruta"),
            "decision": veredicto.get("decision"), "motivo": veredicto.get("motivo"), "respuesta": resultado.get("respuesta"),
            "pasos": datos.get("pasos"), "herramientas": datos.get("herramientas_usadas"), "detail": datos.get("detail")}


def esperar_health(cliente: httpx.Client, base: str, segundos: float = 180.0) -> bool:
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        try:
            if cliente.get(f"{base}/health", timeout=10).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(3)
    return False


def resultado_en_memoria(cliente: httpx.Client, base: str, id_ejecucion: str) -> bool | None:
    """True si el proceso todavía tiene el resultado del turno (no se reinició); False si solo queda la fila."""
    r = cliente.get(f"{base}/registro/{id_ejecucion}")
    if r.status_code != 200:
        return None
    return r.json().get("resultado") is not None


# ---------------------------------------------------------------------------
# Log (opcional): el bloque [fondo] de la traza del ReAct, por ejecución
# ---------------------------------------------------------------------------

_PREFIJO_HEROKU = re.compile(r"^\S+\s+app\[[\w.]+\]:\s?")


def fondos_del_log(texto: str, id_ejecucion: str) -> dict | None:
    """{"antes", "despues"} del bloque «── [fondo] ──» entre «chat · <id> · aceptado» y «ejecución <id> · ruta=»."""
    lineas = [_PREFIJO_HEROKU.sub("", linea) for linea in texto.splitlines()]
    inicio = next((i for i, l in enumerate(lineas) if f"chat · {id_ejecucion} · aceptado" in l), None)
    fin = next((i for i, l in enumerate(lineas) if f"ejecución {id_ejecucion} · ruta=" in l), None)
    if inicio is None or fin is None:
        return None
    ventana = lineas[inicio:fin + 1]
    for i, linea in enumerate(ventana):
        if linea.strip() == "── [fondo] ──":
            bloque = []
            for siguiente in ventana[i + 1:]:
                bloque.append(siguiente)
                if siguiente.strip() == "}":
                    break
            try:
                datos = json.loads("\n".join(bloque))
            except json.JSONDecodeError:
                return None
            return {"antes": datos.get("antes"), "despues": datos.get("despues")}
    return None


def saldo_de(resumen: str | None) -> str | None:
    encontrado = re.search(r"saldo disponible (\$[\d.]+)", resumen or "")
    return encontrado.group(1) if encontrado else None


# ---------------------------------------------------------------------------
# Evaluación e informe
# ---------------------------------------------------------------------------


def evaluar(turnos: dict, reinicio: dict) -> dict:
    t2 = turnos["turno2"]
    texto_t2 = f"{t2.get('motivo') or ''} {t2.get('respuesta') or ''}"
    controles = {
        "turno 1 (hilo A) aprobar": turnos["turno1"]["decision"] == "aprobar",
        "reinicio comprobado (health 200 y el turno 1 ya no está en la memoria del proceso)":
            bool(reinicio.get("health")) and reinicio.get("turno1_en_memoria_despues") is False,
        "turno 2 (hilo A) observar por RG-08": t2["decision"] == "observar" and "RG-08" in texto_t2,
        "control (hilo B) aprobar": turnos["control"]["decision"] == "aprobar",
        "mismo hilo en los turnos 1 y 2, otro en el control":
            turnos["turno1"]["thread_id"] == t2["thread_id"] != turnos["control"]["thread_id"],
    }
    return {"controles": controles, "cumple": all(controles.values())}


def informe(turnos: dict, reinicio: dict, evaluacion: dict, fondos: dict, secretos: list[str]) -> str:
    def fila_saldo(clave):
        f = fondos.get(clave)
        if not f:
            return "(sin log)", "(sin log)"
        return saldo_de(f.get("antes")) or "?", saldo_de(f.get("despues")) or "?"

    esperado_saldo = {"turno1": ("$20.000", "$5.000"), "turno2": ("$5.000", "$5.000"), "control": ("$20.000", "$12.000")}
    nombres = {"turno1": "Turno 1 · hilo A", "turno2": "Turno 2 · hilo A (después del reinicio)", "control": "Control · hilo B"}
    md = [
        "# Memoria persistente: el fondo de la conversación sobrevive a un reinicio",
        "",
        f"Capturado el {datetime.now().astimezone().isoformat(timespec='seconds')} con `capturar_memoria.py` "
        "(la URL del principal no se guarda).",
        "",
        f"Fondo **{FONDO}**, saldo inicial **{clp(SALDO_INICIAL)}** (`datos/fondos_ficticios.json`). Dos pasajes de bus "
        f"ficticios (P02 · Pasaje · CTA-6100): **{clp(MONTO_1)}** y **{clp(MONTO_2)}**.",
        "",
        f"- Hilo A: `thread_id = {turnos['turno1']['thread_id']}`",
        f"- Hilo B (control): `thread_id = {turnos['control']['thread_id']}`",
        "",
        "## Turnos",
    ]
    for clave in ("turno1", "turno2", "control"):
        t = turnos[clave]
        antes, despues = fila_saldo(clave)
        md += [
            "",
            f"### {nombres[clave]}",
            f"- `id_ejecucion`: **`{t['id_ejecucion']}`** · gasto `{t['gasto']}` por {clp(t['monto'])}",
            f"- Resultado: `estado_final = {t['estado_final']}` · ruta `{t['ruta']}` · {t['pasos']} pasos · herramientas {t['herramientas']}",
            f"- **Decisión: {str(t['decision']).upper()}** (se esperaba {ESPERADO[clave]})",
            f"- Motivo: {t['motivo']}",
            f"- Saldo del fondo en este hilo: antes **{antes}** → después **{despues}** "
            f"(esperado: {esperado_saldo[clave][0]} → {esperado_saldo[clave][1]})",
        ]
        if clave == "turno1":
            md += ["", "### Reinicio del principal",
                   f"- `/health` respondió 200 después del reinicio: **{reinicio.get('health')}**",
                   f"- `GET /registro/{t['id_ejecucion']}` antes del reinicio traía el resultado en memoria: "
                   f"**{reinicio.get('turno1_en_memoria_antes')}**; después, solo la fila de Postgres "
                   f"(resultado en memoria: **{reinicio.get('turno1_en_memoria_despues')}**). Es decir, el proceso sí se reinició."]
    t1, t2, tc = turnos["turno1"], turnos["turno2"], turnos["control"]
    md += [
        "",
        "## Hilo A contra hilo B, con el mismo gasto",
        "",
        "| | Hilo A (turno 2, después del reinicio) | Hilo B (control, hilo nuevo) |",
        "|---|---|---|",
        f"| Gasto | `{t2['gasto']}` · {clp(t2['monto'])} | `{tc['gasto']}` · {clp(tc['monto'])} (el mismo) |",
        f"| Saldo con el que decide | {fila_saldo('turno2')[0]} (guardado del turno 1) | {fila_saldo('control')[0]} (inicial) |",
        f"| Decisión | **{str(t2['decision']).upper()}** | **{str(tc['decision']).upper()}** |",
        f"| `id_ejecucion` | `{t2['id_ejecucion']}` | `{tc['id_ejecucion']}` |",
        "",
        "La única diferencia entre las dos columnas es el estado guardado del hilo: la misma entrada da otra",
        "decisión porque el hilo A recuerda, después del reinicio, que ya gastó $15.000 del fondo.",
        "",
        "## Controles",
        "",
        *[f"- {'✅' if ok else '❌'} {nombre}" for nombre, ok in evaluacion["controles"].items()],
        "",
        f"**{'Cumple' if evaluacion['cumple'] else 'No cumple'}.**",
    ]
    if not fondos:
        md += ["", "_Sin log del principal: el saldo antes y después no se observó (se muestra el esperado). "
                   "Para verlo, corre el script con `--log` (ver el README de esta carpeta)._"]
    return limpio("\n".join(md), secretos) + "\n"


# ---------------------------------------------------------------------------


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("url_base", help="URL base del principal (no se guarda)")
    parser.add_argument("--log", help="archivo con el log del principal (heroku logs --tail > archivo)")
    parser.add_argument("--clave-desde-entorno", metavar="VARIABLE", help="lee la API Key de esta variable (pruebas locales)")
    parser.add_argument("--comando-reinicio", help="comando que reinicia el principal, en vez de esperar Enter (pruebas locales)")
    args = parser.parse_args(argv)
    base = origen(args.url_base)
    clave = os.environ.get(args.clave_desde_entorno, "") if args.clave_desde_entorno else getpass.getpass("API Key del principal (no se guarda): ")
    clave = clave.strip()
    if not clave:
        raise SystemExit("Falta la API Key.")
    secretos = [clave, base, urlsplit(base).hostname or ""]
    sello = datetime.now(timezone.utc).strftime("%m%d%H%M%S")
    primero, segundo = gastos(sello)
    hilo_a, hilo_b = f"memoria-A-{sello}", f"memoria-B-{sello}"

    with httpx.Client(timeout=40, headers={"X-API-Key": clave}) as cliente:
        if not esperar_health(cliente, base, 30):
            raise SystemExit("/health no responde.")
        print(f"Turno 1 · hilo A · {primero['id']} por {clp(MONTO_1)}…")
        turnos = {"turno1": turno(cliente, base, hilo_a, primero)}
        print(f"  → {turnos['turno1']['decision']} ({turnos['turno1']['id_ejecucion']})")
        reinicio = {"turno1_en_memoria_antes": resultado_en_memoria(cliente, base, turnos["turno1"]["id_ejecucion"])}
        if args.comando_reinicio:
            subprocess.run(args.comando_reinicio, shell=True, check=True)
        else:
            input("\nAhora reinicia el principal con:  heroku ps:restart -a <app-principal>\n"
                  "y aprieta Enter cuando termine… ")
        time.sleep(3)
        reinicio["health"] = esperar_health(cliente, base)
        reinicio["turno1_en_memoria_despues"] = resultado_en_memoria(cliente, base, turnos["turno1"]["id_ejecucion"])
        print(f"Reinicio: health={reinicio['health']} · turno 1 en memoria después={reinicio['turno1_en_memoria_despues']}")
        print(f"Turno 2 · hilo A · {segundo['id']} por {clp(MONTO_2)}…")
        turnos["turno2"] = turno(cliente, base, hilo_a, segundo)
        print(f"  → {turnos['turno2']['decision']} ({turnos['turno2']['id_ejecucion']})")
        print("Control · hilo B · el mismo gasto…")
        turnos["control"] = turno(cliente, base, hilo_b, segundo)
        print(f"  → {turnos['control']['decision']} ({turnos['control']['id_ejecucion']})")

    fondos = {}
    if args.log:
        time.sleep(3)  # que el log alcance a escribir las últimas líneas
        texto = Path(args.log).read_text(encoding="utf-8", errors="replace")
        fondos = {k: f for k, t in turnos.items() if (f := fondos_del_log(texto, t["id_ejecucion"]))}
    evaluacion = evaluar(turnos, reinicio)
    SALIDA.write_text(informe(turnos, reinicio, evaluacion, fondos, secretos), encoding="utf-8")
    print(f"\n{'Cumple' if evaluacion['cumple'] else 'No cumple'} · escrito {SALIDA.name} en {SALIDA.parent.name}/")
    return 0 if evaluacion["cumple"] else 1


if __name__ == "__main__":
    sys.exit(main())
