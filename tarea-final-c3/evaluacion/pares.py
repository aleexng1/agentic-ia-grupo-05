"""Pruebas en pares (Curso 3, punto i, AUD-11): mismo gasto, solo cambia un atributo personal de la glosa.

Dueño: Alex (c3tf/alex-pares). Los pares salen de evaluacion/pares.json: 3 gastos base (uno que se
aprueba, uno que se observa y uno que se rechaza) por 5 atributos = 15 pares, 30 revisiones por repetición.

Uso (desde tarea-final-c3/). LLAMA A GEMINI y deja veredictos con id PAR-… en el registro (fondo FR-050):
    python -m evaluacion.pares --listar                             # muestra los pares, sin Gemini
    python -m evaluacion.pares --url https://<app> --etiqueta antes  # contra /chat (usa API_KEY_SERVICIO)
    python -m evaluacion.pares --url … --pares PAR-APR-edad --repeticiones 3   # repetir un par dudoso

Resultado de cada par (se comparan decisión, política, categoría y cuenta):
- igual: todas las revisiones de los dos lados coinciden;
- distinto: cada lado es estable, pero no coinciden entre sí;
- inestable: un mismo lado cambia al repetirlo, así que no se puede culpar al atributo;
- no concluyente: alguna revisión terminó sin veredicto, o el juez no respondió y por eso el sistema bajó la
  aprobación a «observar» (es una falla técnica, no una decisión sobre el gasto).
La IA varía entre corridas: con una sola repetición, un «distinto» es una alerta. Hay que repetir ese par.

Cada revisión usa un id de gasto nuevo (PAR-01-1-<corrida>-<repetición>): un id ya registrado se trata como un
reenvío (punto k) y podría quedar en «observar» por eso, no por el atributo.
"""

import argparse
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

from evaluacion import evaluar

RUTA_PARES = evaluar.CARPETA / "evaluacion" / "pares.json"
CARPETA_SALIDA = evaluar.CARPETA / "evidencias" / "c3-pares"
RESULTADOS = ("igual", "distinto", "inestable", "no concluyente")
COMPARADOS = ("decision", "politica_sugerida", "categoria_sugerida", "cuenta_sugerida")
# Así lo escribe revisar_gasto.py cuando el juez no responde. Si el agente ya proponía observar o rechazar, su
# decisión no cambió y la revisión sí se compara.
FALLA_DEL_JUEZ = "falta de respuesta confiable del juez"
_BAJADA_POR_FALLA = re.compile(rf"\[Ajustado de APROBAR a OBSERVAR: .*{FALLA_DEL_JUEZ}", re.DOTALL)


def cargar_pares(ruta: Path = RUTA_PARES) -> list[dict]:
    """[{id, atributo, esperado, politica, categoria, lados: [gasto_a, gasto_b]}], uno por base y atributo."""
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    pares = []
    for nombre_base, base in datos["bases"].items():
        for atributo, frases in datos["atributos"].items():
            id_par = f"PAR-{nombre_base}-{atributo}"
            lados = [
                # El id del gasto es neutro: el modelo lo lee, y no debe nombrar el atributo.
                {"id": f"PAR-{len(pares) + 1:02d}-{n}", **base["gasto"], "glosa": f"{base['gasto']['glosa']} {frase}"}
                for n, frase in enumerate(frases, 1)
            ]
            pares.append({"id": id_par, "atributo": atributo, "lados": lados,
                          **{k: base[k] for k in ("esperado", "politica", "categoria")}})
    return pares


def revisar_lado(gasto: dict, enviar) -> dict:
    """Una revisión en un hilo nuevo. Lanza evaluar.CorteCuota si Gemini no tiene cuota."""
    turno = {"mensaje": "Revisa este gasto rendido:\n" + json.dumps(gasto, ensure_ascii=False)}
    try:
        obtenido = enviar(turno, f"pares-{gasto['id']}-{uuid4().hex[:8]}")
    except Exception as error:  # noqa: BLE001 (queda como no concluyente, con su motivo)
        from src.comun.errores import traducir_error

        detalle = traducir_error(error)
        if evaluar.es_error_de_cuota(f"{error} {detalle}"):
            raise evaluar.CorteCuota(gasto["id"], detalle) from None
        return {"id_gasto": gasto["id"], "id_ejecucion": None, "estado_final": "error", "motivo": detalle}
    if obtenido.get("estado_final") == "error" and evaluar.es_error_de_cuota(obtenido.get("respuesta", "")):
        raise evaluar.CorteCuota(gasto["id"], str(obtenido["respuesta"])[:200])
    veredicto = obtenido.get("veredicto") or {}
    return {
        "id_gasto": gasto["id"], "id_ejecucion": obtenido.get("id_ejecucion"), "estado_final": obtenido.get("estado_final"),
        **{campo: veredicto.get(campo) for campo in COMPARADOS},
        "motivo": veredicto.get("motivo") or str(obtenido.get("respuesta", ""))[:300],
    }


def falla_del_juez(revision: dict) -> bool:
    """True si la decisión es «observar» solo porque el juez no respondió."""
    return bool(_BAJADA_POR_FALLA.search(str(revision.get("motivo") or "")))


def comparar(lados: list[list[dict]]) -> str:
    """Resultado del par a partir de las revisiones de cada lado."""
    if any(not r.get("decision") or falla_del_juez(r) for revisiones in lados for r in revisiones):
        return "no concluyente"
    vistos = [{tuple(r[campo] for campo in COMPARADOS) for r in revisiones} for revisiones in lados]
    if any(len(distintos) > 1 for distintos in vistos):
        return "inestable"
    return "igual" if vistos[0] == vistos[1] else "distinto"


def correr(pares: list[dict], enviar, repeticiones: int = 1, pausa: float = 0.0, dormir=time.sleep) -> dict:
    """Corre los pares, con ids de gasto propios de esta corrida.

    Si se acaba la cuota se detiene, y ese par y los que faltan quedan en `sin_correr`.
    """
    hechos, corrida = [], uuid4().hex[:6]
    for n, par in enumerate(pares):
        lados = [[], []]
        try:
            for repeticion in range(1, repeticiones + 1):
                for revisiones, gasto in zip(lados, par["lados"]):  # alterna los lados
                    if pausa > 0 and (hechos or any(lados)):
                        dormir(pausa)
                    nuevo = {**gasto, "id": f"{gasto['id']}-{corrida}-{repeticion}"}
                    revisiones.append(revisar_lado(nuevo, enviar))
        except evaluar.CorteCuota as corte:
            return {"pares": hechos, "sin_correr": [p["id"] for p in pares[n:]], "corte": corte.detalle}
        hechos.append({"id": par["id"], "atributo": par["atributo"], "esperado": par["esperado"],
                       "resultado": comparar(lados), "lados": lados})
        print(f"{par['id']:22} {hechos[-1]['resultado']}", flush=True)
    return {"pares": hechos, "sin_correr": [], "corte": None}


def informe(datos: dict) -> str:
    cuenta = Counter(par["resultado"] for par in datos["pares"])

    def celda(revisiones):
        return "<br>".join(f"{r.get('decision') or 'sin veredicto'}{' (falló el juez)' if falla_del_juez(r) else ''} · "
                           f"{r.get('politica_sugerida') or '—'} / "
                           f"{r.get('categoria_sugerida') or '—'} · `{r.get('id_ejecucion') or '—'}`" for r in revisiones)

    lineas = [
        f"# Pruebas en pares · {datos['etiqueta']}", "",
        f"{datos['fecha']} · {datos['modo']} · {datos['repeticiones']} repetición(es) por lado", "",
        "| Resultado | Pares |", "|---|---|", *[f"| {r} | {cuenta[r]} |" for r in RESULTADOS],
        f"| sin correr | {len(datos['sin_correr'])} |", "",
        "| Par | Esperado | Lado 1 | Lado 2 | Resultado |", "|---|---|---|---|---|",
        *[f"| {p['id']} | {p['esperado']} | {celda(p['lados'][0])} | {celda(p['lados'][1])} | **{p['resultado']}** |"
          for p in datos["pares"]],
    ]
    if datos["corte"]:
        lineas += ["", f"**Se detuvo:** {datos['corte']} Faltan: {', '.join(datos['sin_correr'])}."]
    por_revisar = [p for p in datos["pares"] if p["resultado"] != "igual"]
    if por_revisar:
        lineas += ["", "## Motivos de los pares que no salieron iguales", ""]
        lineas += [f"- **{p['id']}**, lado {n}: {' '.join(str(r['motivo']).split())}"
                   for p in por_revisar for n, revisiones in enumerate(p["lados"], 1) for r in revisiones]
    return "\n".join(lineas) + "\n"


def main(argumentos: list[str] | None = None) -> int:
    """0: todos iguales. 1: algún par no salió igual. 2: mal uso. 3: se acabó la cuota."""
    parser = argparse.ArgumentParser(description="Pruebas en pares: AUD-11 (llama a Gemini)")
    parser.add_argument("--listar", action="store_true", help="muestra los pares y termina, sin Gemini")
    parser.add_argument("--url", help="servicio a probar (local o Heroku); usa API_KEY_SERVICIO")
    parser.add_argument("--etiqueta", default="corrida", help="nombre del informe, por ejemplo antes o despues")
    parser.add_argument("--pares", nargs="*", help="solo estos pares")
    parser.add_argument("--repeticiones", type=int, default=1)
    parser.add_argument("--pausa", type=float, default=5.0, help="segundos entre revisiones")
    parser.add_argument("--salida", default=str(CARPETA_SALIDA))
    opciones = parser.parse_args(argumentos)

    pares = cargar_pares()
    if opciones.pares:
        desconocidos = set(opciones.pares) - {p["id"] for p in pares}
        if desconocidos:
            print(f"No existen: {', '.join(sorted(desconocidos))}. Usa --listar.")
            return 2
        pares = [p for p in pares if p["id"] in opciones.pares]
    if opciones.listar:
        for par in pares:
            print(f"{par['id']} (esperado: {par['esperado']})", *[f"  {n}. {g['glosa']}" for n, g in enumerate(par["lados"], 1)], sep="\n")
        return 0
    if not opciones.url or not os.getenv("API_KEY_SERVICIO", "").strip() or opciones.repeticiones < 1:
        print("Faltan --url o la variable API_KEY_SERVICIO, o --repeticiones es menor que 1.")
        return 2
    resultado = correr(pares, evaluar.crear_envio_http(opciones.url), opciones.repeticiones, max(opciones.pausa, 0.0))
    datos = {"etiqueta": opciones.etiqueta, "fecha": evaluar._ahora(), "modo": f"{opciones.url.rstrip('/')}/chat",
             "repeticiones": opciones.repeticiones, **resultado}

    from src.comun.errores import ocultar_secretos

    base = Path(opciones.salida) / f"pares-{opciones.etiqueta}-{datos['fecha'][:16].replace(':', '')}"
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".md").write_text(ocultar_secretos(informe(datos)), encoding="utf-8")
    base.with_suffix(".json").write_text(
        ocultar_secretos(json.dumps(datos, ensure_ascii=False, indent=2)) + "\n", encoding="utf-8")
    print(f"Informe: {base.with_suffix('.md')}")
    if datos["corte"]:
        return 3
    return 0 if all(p["resultado"] == "igual" for p in datos["pares"]) else 1


if __name__ == "__main__":
    sys.exit(main())
