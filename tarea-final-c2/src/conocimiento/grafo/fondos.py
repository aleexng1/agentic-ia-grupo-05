"""Lectura de la extensión académica Fondo → Cargo → Nivel → Categoría → Tope."""

import os

from langchain_core.tools import ToolException
from neo4j import READ_ACCESS

from src.conocimiento.grafo.cargar_grafo import _INVENTARIO, _filas, _validar_inventario
from src.conocimiento.grafo.catalogo import (
    FUENTE_FONDOS,
    ID_FONDO,
    PROYECTO,
    RELACIONES,
    RUTA_CATALOGO,
    Catalogo,
    CatalogoV1,
    ErrorCatalogo,
    FondoPropuesto,
    huella_catalogo,
    id_tope,
    leer_catalogo,
    leer_fondos_ficticios,
    normalizar,
)
from src.conocimiento.grafo.conexion import ErrorGrafo, configuracion, sesion_neo4j
from src.conocimiento.grafo.consultar import _categoria

# Se lee al iniciar el proceso; activar solo tras verificar la migración y el release.
CONSULTA_FONDOS_HABILITADA = os.getenv("CONSULTA_FONDOS_HABILITADA", "").strip().lower() in {"1", "true"}
TIPO_VINCULO = "FONDO_VINCULADO_A_CARGO_PROPUESTO"
PROYECTO_FONDOS = "grupo05-tarea-final-c2-graphrag-fondos-propuesta-1"

_ETIQUETA = "Grupo05C2GraphRAGFondoPropuesto"
_INVALIDA = "El inventario de la extensión de fondos en Neo4j no coincide con la propuesta."
_NODOS = """
MATCH (f)
WHERE f:Grupo05C2GraphRAGFondoPropuesto OR f.proyecto = $extension
RETURN labels(f) AS etiquetas, properties(f) AS propiedades
LIMIT 2
"""
_VINCULOS = """
MATCH (a)-[r]->(b)
WHERE type(r) = $tipo OR r.proyecto = $extension
   OR a:Grupo05C2GraphRAGFondoPropuesto OR a.proyecto = $extension
   OR b:Grupo05C2GraphRAGFondoPropuesto OR b.proyecto = $extension
RETURN type(r) AS tipo, properties(r) AS propiedades,
       a.proyecto AS origen_proyecto, a.id_fondo AS origen,
       b.proyecto AS destino_proyecto, b.id AS destino, labels(b) AS etiquetas_destino
LIMIT 2
"""
_RECORRIDO = """
MATCH camino =
    (f:Grupo05C2GraphRAGFondoPropuesto {proyecto: $extension, id_fondo: $fondo, fuente: $fuente})
    -[v:FONDO_VINCULADO_A_CARGO_PROPUESTO {proyecto: $extension, estado: $estado, supuesto: $supuesto}]->
    (c:Grupo05C2GraphRAG:Cargo {proyecto: $proyecto, id: $cargo})
    -[:TIENE_NIVEL {proyecto: $proyecto}]->(n:Grupo05C2GraphRAG:Nivel {proyecto: $proyecto})
    -[:PUEDE_RENDIR {proyecto: $proyecto}]->
    (cat:Grupo05C2GraphRAG:Categoria {proyecto: $proyecto, id: $categoria})
    -[:TIENE_TOPE {proyecto: $proyecto}]->(t:Grupo05C2GraphRAG:Tope {proyecto: $proyecto})
RETURN f.id_fondo AS fondo, v.supuesto AS supuesto, c.id AS cargo_id, c.nombre AS cargo, n.id AS nivel_id,
       n.nombre AS nivel, cat.id AS categoria_id, t.id AS tope_id, t.tope_clp AS tope_clp,
       t.fuente AS fuente, t.codigo AS documento, t.version AS version, t.base AS base,
       [rel IN relationships(camino) | type(rel)] AS relaciones
LIMIT 2
"""


def _parametros(catalogo: Catalogo, vinculo: FondoPropuesto) -> dict:
    return {
        "proyecto": PROYECTO, "extension": PROYECTO_FONDOS,
        "fondo": vinculo.id_fondo, "cargo": vinculo.cargo_id, "fuente": FUENTE_FONDOS,
        "estado": catalogo.estado, "supuesto": vinculo.supuesto,
    }


def _verificar_base(tx, catalogo: Catalogo | CatalogoV1) -> None:
    nodos, aristas = _filas(catalogo)
    _validar_inventario(tx.run(_INVENTARIO, proyecto=PROYECTO).data(), nodos, aristas, huella_catalogo(catalogo))


def _verificar_extension(tx, catalogo: Catalogo) -> bool:
    """Acepta únicamente un espacio vacío o el nodo y vínculo exactos."""
    nodos = tx.run(_NODOS, extension=PROYECTO_FONDOS).data()
    aristas = tx.run(_VINCULOS, extension=PROYECTO_FONDOS, tipo=TIPO_VINCULO).data()
    if not nodos and not aristas:
        return False
    vinculo, = catalogo.organizacion_ficticia.fondos_propuestos
    nodo = {"etiquetas": [_ETIQUETA], "propiedades": {
        "proyecto": PROYECTO_FONDOS, "id_fondo": vinculo.id_fondo, "fuente": FUENTE_FONDOS,
    }}
    arista = {
        "tipo": TIPO_VINCULO, "propiedades": {
            "proyecto": PROYECTO_FONDOS, "estado": catalogo.estado, "supuesto": vinculo.supuesto,
        },
        "origen_proyecto": PROYECTO_FONDOS, "origen": vinculo.id_fondo,
        "destino_proyecto": PROYECTO, "destino": vinculo.cargo_id,
    }
    if nodos == [nodo] and len(aristas) == 1:
        candidata = dict(aristas[0])
        etiquetas = candidata.pop("etiquetas_destino", None)
        if candidata == arista and etiquetas and set(etiquetas) == {"Cargo", "Grupo05C2GraphRAG"}:
            return True
    raise ErrorGrafo(_INVALIDA)


def _recuperar_recorrido(tx, catalogo: Catalogo, vinculo: FondoPropuesto, categoria_id: str) -> dict:
    org = catalogo.organizacion_ficticia
    cargo = next(c for c in org.cargos if c.id == vinculo.cargo_id)
    nivel = next(n for n in org.niveles if n.id == cargo.nivel_id)
    categoria = next(c for c in catalogo.normativa.categorias if c.id == categoria_id)
    filas = tx.run(_RECORRIDO, **_parametros(catalogo, vinculo), categoria=categoria_id).data()
    esperado = {
        "fondo": vinculo.id_fondo, "supuesto": vinculo.supuesto, "cargo_id": cargo.id, "cargo": cargo.nombre,
        "nivel_id": nivel.id, "nivel": nivel.nombre, "categoria_id": categoria.id,
        "tope_id": id_tope(categoria.id), "tope_clp": categoria.tope_clp, "fuente": categoria.fuente,
        "documento": catalogo.normativa.codigo, "version": catalogo.normativa.version, "base": "por_documento",
        "relaciones": [TIPO_VINCULO, *RELACIONES],
    }
    if filas != [esperado] or type(filas[0]["tope_clp"]) is not int:
        raise ErrorGrafo("Neo4j no devolvió el recorrido íntegro esperado para el fondo.")
    return filas[0]


def recorrido_fondo(id_fondo: str, categoria: str, *, cargo_explicito: str | None = None) -> dict | None:
    """Devuelve evidencia de Neo4j y el saldo inicial; None si no hay vínculo propuesto."""
    if not CONSULTA_FONDOS_HABILITADA:
        raise ToolException("La consulta de GraphRAG con fondos aún no está habilitada.")
    if not isinstance(id_fondo, str) or not ID_FONDO.fullmatch(id_fondo.strip()):
        raise ToolException("Indica un identificador de fondo con formato FR-000.")
    id_fondo = id_fondo.strip().upper()
    categoria_id, clave = _categoria(categoria)
    try:
        referencia = leer_fondos_ficticios().get(id_fondo)
        if referencia is None:
            raise ToolException("El fondo no figura en la referencia ficticia versionada.")
        catalogo = leer_catalogo(str(RUTA_CATALOGO))
        org = catalogo.organizacion_ficticia
        categorias = [
            c.id for c in catalogo.normativa.categorias
            if (c.id == categoria_id if categoria_id else normalizar(c.nombre) == clave)
        ]
        if len(categorias) > 1:
            raise ToolException("La categoría es ambigua. Indica la política, por ejemplo P02:hotel o P03:hotel.")
        if not categorias:
            raise ToolException("La categoría no figura en el catálogo de viajes del grafo.")
        vinculo = next((v for v in org.fondos_propuestos if v.id_fondo == id_fondo), None)
        if vinculo is None:
            return None
        cargo = next(c for c in org.cargos if c.id == vinculo.cargo_id)
        if cargo_explicito is not None and cargo_explicito != normalizar(cargo.nombre):
            raise ToolException(f"El cargo solicitado es incompatible con el vínculo organizacional propuesto para {id_fondo}.")

        with sesion_neo4j(configuracion(), READ_ACCESS) as sesion:
            with sesion.begin_transaction(timeout=5) as tx:
                if not _verificar_extension(tx, catalogo):
                    raise ErrorGrafo(f"Falta en Neo4j el vínculo propuesto esperado para {id_fondo}.")
                _verificar_base(tx, catalogo)
                recorrido = _recuperar_recorrido(tx, catalogo, vinculo, categorias[0])
    except (ErrorCatalogo, ErrorGrafo) as error:
        raise ErrorGrafo(str(error)) from None
    return {
        **recorrido,
        "estado_vinculo": catalogo.estado,
        "responsable_ficticio": referencia["responsable"],
        "saldo_inicial_ficticio_clp": referencia["saldo_inicial"],
        "fuente_saldo_inicial": FUENTE_FONDOS,
    }
