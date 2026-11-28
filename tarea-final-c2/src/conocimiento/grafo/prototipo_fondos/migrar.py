"""Migra el catálogo GraphRAG v1 ↔ v2 y su extensión de fondos."""

import argparse
import json

from neo4j import READ_ACCESS, WRITE_ACCESS

from src.conocimiento.grafo import fondos
from src.conocimiento.grafo.cargar_grafo import _filas
from src.conocimiento.grafo.catalogo import (
    PROYECTO, RUTA_CATALOGO, RUTA_CATALOGO_V1, ErrorCatalogo, conteos, huella_catalogo, leer_catalogo,
)
from src.conocimiento.grafo.conexion import ErrorGrafo, configuracion, sesion_neo4j

_HUELLAS = {
    1: "be8457b2e4cc84d3607b14967b61cd4882a82c21671c2d63a0897c2147c7362d",
    2: "6d10d93456dcb1dbc983e91f68cb8c3e3697f5c4ec0993a8f695fc5a40fa5057",
}
_ALTA = """
MATCH (c:Grupo05C2GraphRAG:Cargo {proyecto: $proyecto, id: $cargo})
CREATE (f:Grupo05C2GraphRAGFondoPropuesto {proyecto: $extension, id_fondo: $fondo, fuente: $fuente})
CREATE (f)-[:FONDO_VINCULADO_A_CARGO_PROPUESTO
           {proyecto: $extension, estado: $estado, supuesto: $supuesto}]->(c)
"""
_BAJA = """
MATCH (f:Grupo05C2GraphRAGFondoPropuesto {proyecto: $extension, id_fondo: $fondo, fuente: $fuente})
      -[r:FONDO_VINCULADO_A_CARGO_PROPUESTO {proyecto: $extension, estado: $estado, supuesto: $supuesto}]->
      (:Grupo05C2GraphRAG:Cargo {proyecto: $proyecto, id: $cargo})
DELETE r, f
"""
_BLOQUEO = """
MATCH (n:Grupo05C2GraphRAG:Cargo {proyecto: $proyecto, id: $ancla})
SET n.bloqueo_migracion = true
REMOVE n.bloqueo_migracion
RETURN count(n) AS bloqueados
"""
_PARES = """
UNWIND $pares AS par
MATCH (n:Grupo05C2GraphRAG:Nivel {proyecto: $proyecto, id: par.origen})
MATCH (c:Grupo05C2GraphRAG:Categoria {proyecto: $proyecto, id: par.destino})
"""
_AGREGAR_ELEGIBILIDAD = _PARES + """
CREATE (n)-[:PUEDE_RENDIR {proyecto: $proyecto, origen_datos: $estado}]->(c)
"""
_QUITAR_ELEGIBILIDAD = _PARES + """
MATCH (n)-[r:PUEDE_RENDIR {proyecto: $proyecto, origen_datos: $estado}]->(c)
DELETE r
"""
_ACTUALIZAR_NODOS = """
MATCH (n:Grupo05C2GraphRAG {proyecto: $proyecto, huella: $anterior})
SET n.huella = $nueva
FOREACH (_ IN CASE WHEN n:Cargo OR n:Nivel THEN [1] ELSE [] END |
    SET n.origen_datos = $estado
)
"""
_ACTUALIZAR_RELACIONES = """
MATCH (:Grupo05C2GraphRAG {proyecto: $proyecto})-[r]->(:Grupo05C2GraphRAG {proyecto: $proyecto})
WHERE r.proyecto = $proyecto AND type(r) IN ['TIENE_NIVEL', 'PUEDE_RENDIR']
SET r.origen_datos = $estado
"""


def _catalogos():
    catalogos = {
        1: leer_catalogo(str(RUTA_CATALOGO_V1), historico=True),
        2: leer_catalogo(str(RUTA_CATALOGO)),
    }
    if {v: huella_catalogo(c) for v, c in catalogos.items()} != _HUELLAS:
        raise ErrorCatalogo("Los catálogos no coinciden con las huellas autorizadas de la migración.")
    return catalogos


def _inventario_esperado(catalogo):
    version = catalogo.version_catalogo
    return {
        "version_catalogo": version, "huella": _HUELLAS[version],
        "base": conteos(catalogo),
        "extension": {"nodos": version - 1, "relaciones": version - 1},
    }


def _estado(tx, catalogos):
    v2 = catalogos[2]
    instalada = fondos._verificar_extension(tx, v2)
    version = 2 if instalada else 1
    fondos._verificar_base(tx, catalogos[version])
    if instalada:
        vinculo, = v2.organizacion_ficticia.fondos_propuestos
        fondos._recuperar_recorrido(tx, v2, vinculo, "P03:hotel")
    return version


def _transicion(tx, catalogos, anterior, esperada):
    v1, v2 = catalogos[1], catalogos[2]
    _, aristas_v1 = _filas(v1)
    _, aristas_v2 = _filas(v2)
    existentes = {(f["origen"], f["destino"]) for f in aristas_v1["PUEDE_RENDIR"]}
    pares = [f for f in aristas_v2["PUEDE_RENDIR"] if (f["origen"], f["destino"]) not in existentes]
    vinculo, = v2.organizacion_ficticia.fondos_propuestos
    parametros = fondos._parametros(v2, vinculo)
    if esperada == 1:
        tx.run(_BAJA, **parametros).consume()
        tx.run(_QUITAR_ELEGIBILIDAD, proyecto=PROYECTO, pares=pares, estado=v2.estado).consume()
    estado = catalogos[esperada].estado
    tx.run(_ACTUALIZAR_NODOS, proyecto=PROYECTO, anterior=_HUELLAS[anterior],
           nueva=_HUELLAS[esperada], estado=estado).consume()
    tx.run(_ACTUALIZAR_RELACIONES, proyecto=PROYECTO, estado=estado).consume()
    if esperada == 2:
        tx.run(_AGREGAR_ELEGIBILIDAD, proyecto=PROYECTO, pares=pares, estado=estado).consume()
        tx.run(_ALTA, **parametros).consume()


def _migrar(destino: str, esperada: int, *, escribir: bool = False, autorizado: bool = False) -> dict:
    if esperada not in (1, 2):
        raise ErrorGrafo("Versión de catálogo no admitida.")
    if escribir and (not autorizado or fondos.CONSULTA_FONDOS_HABILITADA):
        raise ErrorGrafo("La escritura exige autorización explícita y la consulta de fondos deshabilitada.")
    catalogos = _catalogos()
    ajustes = configuracion()
    if ajustes.destino != destino:
        raise ErrorGrafo("La confirmación no coincide con el destino configurado de Neo4j.")
    with sesion_neo4j(ajustes, WRITE_ACCESS if escribir else READ_ACCESS) as sesion:
        with sesion.begin_transaction(timeout=15) as tx:
            anterior = _estado(tx, catalogos)
            cambio = escribir and anterior != esperada
            if cambio:
                # El SET/REMOVE temporal retiene el bloqueo hasta terminar la transacción.
                # Comprobar de nuevo tras esperar a otro migrador que utilice la misma ancla.
                ancla = catalogos[1].organizacion_ficticia.cargos[0].id
                bloqueo = tx.run(_BLOQUEO, proyecto=PROYECTO, ancla=ancla).data()
                if bloqueo != [{"bloqueados": 1}] or _estado(tx, catalogos) != anterior:
                    raise ErrorGrafo("El inventario cambió durante la verificación; vuelve a verificar el destino.")
                _transicion(tx, catalogos, anterior, esperada)
                if _estado(tx, catalogos) != esperada:
                    raise ErrorGrafo("El inventario posterior no coincide con la versión solicitada.")
                tx.commit()
            elif anterior != esperada:
                raise ErrorGrafo("El inventario no coincide con la versión solicitada.")
    return {**_inventario_esperado(catalogos[esperada]), "cambio": cambio}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_mutually_exclusive_group(required=True)
    modos.add_argument("--plan", action="store_true", help="Verificación local sin conexión.")
    modos.add_argument("--verificar-previa", action="store_true", help="Verifica v1 y ausencia de extensión.")
    modos.add_argument("--verificar-posterior", action="store_true", help="Verifica v2 con la extensión completa.")
    modos.add_argument("--aplicar", action="store_true", help="Migra a v2 con autorización.")
    modos.add_argument("--revertir", action="store_true", help="Restaura íntegramente v1 con autorización.")
    parser.add_argument("--confirmar-destino", help="Destino exacto: esquema://host:puerto/base.")
    parser.add_argument("--autorizar-escritura", action="store_true", help="Confirma la escritura en ese destino.")
    args = parser.parse_args(argv)
    escribir = args.aplicar or args.revertir
    if args.plan and args.confirmar_destino is not None:
        parser.error("--plan no admite destino.")
    if not args.plan and not args.confirmar_destino:
        parser.error("La operación en Neo4j exige --confirmar-destino.")
    if escribir != args.autorizar_escritura:
        parser.error("--autorizar-escritura es obligatorio y exclusivo para --aplicar y --revertir.")
    try:
        if args.plan:
            catalogos = _catalogos()
            vinculo, = catalogos[2].organizacion_ficticia.fondos_propuestos
            resultado = {
                "v1": _inventario_esperado(catalogos[1]),
                "v2": _inventario_esperado(catalogos[2]),
                "vinculo": vinculo.model_dump(),
            }
        else:
            esperada = 2 if args.aplicar or args.verificar_posterior else 1
            resultado = _migrar(args.confirmar_destino, esperada, escribir=escribir,
                                autorizado=args.autorizar_escritura)
        print(json.dumps(resultado, ensure_ascii=False))
    except (ErrorGrafo, ErrorCatalogo) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
