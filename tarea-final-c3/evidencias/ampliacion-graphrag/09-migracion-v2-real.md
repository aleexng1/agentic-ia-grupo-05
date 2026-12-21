# Migración real de Neo4j v1 → v2 — 29/11/2026

Operador: Eduardo. Cambio autorizado tras integrar el PR #119 (`013d20e`); código local `1e22e1a`. Se verificó respaldo y catálogo antes de escribir. Este informe proyecta las salidas JSON reales de la ejecución local del migrador; no es una nueva corrida ni incluye credenciales, URI, usuario o rutas personales.

## Respaldo lógico

- Archivo local: `neo4j-v1-final-20261129T233104Z.json`.
- SHA-256: `bd7ceb7cdc4d2f73246a2da6313d970cd1d26313050202c2b6eb863d47680dd4`.
- Validado antes de migrar; contiene el inventario del proyecto v1. No es un respaldo nativo completo de AuraDB. No se publica el respaldo.

## Verificaciones y transición

### Previa (solo lectura)

```json
{
  "version_catalogo": 1,
  "huella": "be8457b2e4cc84d3607b14967b61cd4882a82c21671c2d63a0897c2147c7362d",
  "base": {
    "nodos": 24,
    "relaciones": 27
  },
  "extension": {
    "nodos": 0,
    "relaciones": 0
  },
  "cambio": false
}
```

### Aplicación autorizada

```json
{
  "version_catalogo": 2,
  "huella": "6d10d93456dcb1dbc983e91f68cb8c3e3697f5c4ec0993a8f695fc5a40fa5057",
  "base": {
    "nodos": 24,
    "relaciones": 32
  },
  "extension": {
    "nodos": 1,
    "relaciones": 1
  },
  "cambio": true
}
```

### Posterior (solo lectura)

```json
{
  "version_catalogo": 2,
  "huella": "6d10d93456dcb1dbc983e91f68cb8c3e3697f5c4ec0993a8f695fc5a40fa5057",
  "base": {
    "nodos": 24,
    "relaciones": 32
  },
  "extension": {
    "nodos": 1,
    "relaciones": 1
  },
  "cambio": false
}
```

El cambio agregó un nodo y seis relaciones: 25 nodos y 33 relaciones totales, incluyendo 1/1 de extensión. La verificación posterior confirmó la huella v2 y el recorrido de FR-020. Las advertencias previas por ausencia de etiqueta/propiedad de la extensión eran coherentes con v1. No se repitió la escritura ni se ejecutó una reversión.

## Consultas directas reales `tope_para`

```json
[
  {
    "cargo": "Jefe de tienda",
    "nivel": "Jefatura",
    "categoria": "Hotel",
    "tope_clp": 325000,
    "fuente": "datos/politica_ficticia.md#P03"
  },
  {
    "cargo": "Analista de Operaciones",
    "nivel": "Profesional",
    "categoria": "Hotel",
    "tope_clp": 325000,
    "fuente": "datos/politica_ficticia.md#P03"
  },
  {
    "cargo": "Jefe de tienda",
    "nivel": "Jefatura",
    "categoria": "Hotel",
    "tope_clp": 445000,
    "fuente": "datos/politica_ficticia.md#P02"
  },
  {
    "cargo": "Analista de Operaciones",
    "nivel": "Profesional",
    "categoria": "Hotel",
    "tope_clp": 445000,
    "fuente": "datos/politica_ficticia.md#P02"
  }
]
```

**4/4 PASS.** Las consultas directas no tienen ID de `/chat`. La [aceptación remota del 30-11-2026](README.md) contiene los tres IDs de API y sus resultados. No se alteró Redis durante la migración.
