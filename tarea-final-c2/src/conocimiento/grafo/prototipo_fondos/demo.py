"""Demostración local de la propuesta Fondo → Cargo → Nivel → Categoría → Tope."""

import json

from src.conocimiento.grafo.catalogo import (
    FUENTE_FONDOS,
    RUTA_CATALOGO,
    RUTA_POLITICA,
    _topes_documentados,
    leer_catalogo,
    leer_fondos_ficticios,
)

from src.conocimiento.grafo.fondos import TIPO_VINCULO


def demostrar(id_fondo: str | None = None, categoria_id: str = "P03:hotel") -> dict:
    """Compara la lectura documental con un recorrido del catálogo v2 en memoria."""
    topes = _topes_documentados(RUTA_POLITICA.read_text(encoding="utf-8"))
    tope = topes.get(categoria_id)
    resultado = {
        "documental": None if tope is None else {"tope_clp": tope[1], "fuente": tope[2]},
        "relacional_propuesto": None,
    }
    catalogo = leer_catalogo(str(RUTA_CATALOGO))
    org = catalogo.organizacion_ficticia
    vinculo, = org.fondos_propuestos
    if tope is None or (id_fondo is not None and id_fondo != vinculo.id_fondo):
        return resultado
    id_fondo = vinculo.id_fondo
    cargo = next(c for c in org.cargos if c.id == vinculo.cargo_id)
    nivel = next(n for n in org.niveles if n.id == cargo.nivel_id)
    if not any(e.nivel_id == nivel.id and categoria_id in e.categorias for e in org.elegibilidad_propuesta):
        return resultado
    categoria = next(c for c in catalogo.normativa.categorias if c.id == categoria_id)

    saldo_inicial = leer_fondos_ficticios()[id_fondo]["saldo_inicial"]

    resultado["relacional_propuesto"] = {
        "recorrido": [id_fondo, cargo.nombre, nivel.nombre, categoria.id],
        "vinculo_fondo_cargo": {"tipo": TIPO_VINCULO, "estado": catalogo.estado, "supuesto": vinculo.supuesto},
        "tope_clp": categoria.tope_clp,
        "fuente_tope": categoria.fuente,
        "saldo_inicial_ficticio_clp": saldo_inicial,
        "fuente_saldo_inicial": FUENTE_FONDOS,
    }
    return resultado


if __name__ == "__main__":
    print(json.dumps(demostrar(), ensure_ascii=False, indent=2))
