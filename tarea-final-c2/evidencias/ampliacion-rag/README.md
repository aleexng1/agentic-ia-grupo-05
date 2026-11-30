# RAG documental — issue #100

## Cierre para revisión — PR #119

Base del cierre: [commit `ede4b0e`](https://github.com/aleexng1/agentic-ia-grupo-05/commit/ede4b0e)
del [PR #119](https://github.com/aleexng1/agentic-ia-grupo-05/pull/119).
H03 se validó offline; la prueba real se detuvo antes de conectar con
Redis por el requisito de transporte TLS, como registra el
[informe de integridad](../ampliacion-graphrag/08-validacion-integridad-real.md).
Las capturas históricas de esta carpeta corresponden a ejecuciones previas.

El RAG documental recupera fragmentos de la política como respaldo del
tope y su cita. [GraphRAG](../ampliacion-graphrag/README.md) recupera de Neo4j
los recorridos por cargo y por fondo; el catálogo local valida su integridad.
La aceptación funcional con catálogo v2 quedó aprobada el 30-11-2026: tres casos por `/chat`, con identificadores distintos y 33/33 controles. Véase la sección final.

## Resultados reales históricos, informados por el operador (25-11-2026)

Se recuperó el Redis original del Curso 1. Índice `grupo05_v15`, 20 documentos
indexados, modelo `models/gemini-embedding-001`, dimensión 3072, política
POL-RG-01 v1.6. El operador informó recuperación documental real de P02 y P03:

| Política y consulta | Tope de hotel informado | Referencia del corpus |
|---|---:|---|
| P02, viaje interno | 445000 CLP | `datos/politica_ficticia.md#P02` |
| P03, viaje externo | 325000 CLP | `datos/politica_ficticia.md#P03` |

El índice compartido no se modificó. Son resultados informados, no una nueva
ejecución de OpenCode ni una comprobación por `/chat` con ID. Los ensayos
combinados están en [GraphRAG](../ampliacion-graphrag/README.md).

## Capturas de ejecuciones previas verificadas localmente

| Archivo | Tipo y alcance |
|---|---|
| [`04-prueba-real-rag-pass-sanitizada.png`](04-prueba-real-rag-pass-sanitizada.png) (26 424 B) | Pregunta por el tope de hotel por documento entre sedes; muestra tres resultados con fuente y puntaje (`P02`, `P03`, `RG-05`), `P02 recuperada: True`, `Tope esperado encontrado: True` y `PASS` en 2,513 s. |
| [`05-consulta-politica-real-pass.png`](05-consulta-politica-real-pass.png) (22 876 B) | Dos preguntas documentales de hotel: P02, 445 000 CLP; P03, 325 000 CLP. Ambas respuestas citan su sección de `datos/politica_ficticia.md` y muestran `buscar_politica`: **2/2 PASS**. |
| [`capturar_consultas.py`](capturar_consultas.py) | Capturador para RAG y GraphRAG; no es un resultado y no se ejecutó contra Heroku en esta consolidación. |
| `README.md`, `.gitignore`, `.gitkeep` | Documentación, exclusión del original y marcador de directorio. |

Las capturas no muestran el texto de los fragmentos recuperados, el conteo
del índice Redis ni una respuesta `/chat` con `id_ejecucion`. La
[política versionada](../../datos/politica_ficticia.md) y los fixtures son
referencias locales, no exportaciones de Redis.

**Seguridad:** no se observan credenciales, correos, URI de servicios ni
rutas personales en las dos capturas publicables. Solo contienen bloques
`IHDR`, `IDAT` e `IEND`, sin datos finales adicionales. No publicar
`04-prueba-real-rag-pass.png`: el original muestra el usuario y la ruta
personal del operador. `git check-ignore` confirmó su exclusión exacta.

## Otros resultados históricos no repetidos

**Suite histórica**, no repetida en esta consolidación: **481 aprobadas,
12 omitidas, cero fallos** (67,16 s); incluye **302 propias** (85 frontend,
16 capturador, 60 flujo de consulta, 75 GraphRAG, 30 lector Redis y 36 RAG).
Los artefactos simulados y los IDs de pruebas offline no acreditan Heroku.
El operador informó que entregó las credenciales al equipo por separado;
eso no acredita que las Config Vars estén instaladas o funcionen.

**Límite documental:** no se conserva aquí la salida original de los fragmentos brutos P02/P03. Los JSON finales contienen la respuesta, fuente y registro, no el texto bruto del índice. Para el alcance y controles pendientes, véase la
[matriz de cumplimiento](../ampliacion-graphrag/matriz-cumplimiento.md).

## Procedimiento reproducible de captura integral (operador autorizado)

Desde `tarea-final-c2/`, ejecutar **localmente contra** el principal en Heroku
(no dentro de un dyno), en PowerShell interactivo. Ingresar el origen HTTPS
exacto confirmado por Sebastián, sin ruta, consulta ni credenciales; consultar el README principal.

```powershell
$origen = Read-Host 'Origen HTTPS autorizado del principal de C2 en Heroku'
& .\.venv\Scripts\python.exe -X utf8 -B .\evidencias\ampliacion-rag\capturar_consultas.py $origen
```

Antes de correrlo, completar la [migración y activación coordinadas](../../src/conocimiento/grafo/prototipo_fondos/MIGRACION.md),
confirmar el release compatible con Neo4j v2 y la activación por Sebastián,
que Redis, Gemini, Neo4j y Postgres están configurados, y que el principal
tiene un único proceso `web` para el seguimiento asíncrono. No pasar la
clave por argumentos. El script verifica `/health` y pide la
API Key mediante entrada protegida. Ejecuta en orden tres casos: RAG documental
(tope de hotel P03), GraphRAG convencional (Jefe de tienda → Jefatura → P03:hotel)
y GraphRAG con fondos (FR-020 para una noche de hotel en viaje externo P03).
Los tres deben citar P03 y $325.000 CLP por documento. No envía gastos ni
boletas ni llama al verificador. Crea un hilo y hace un único POST por caso, acepta 200
o sigue 202 por UUIDv4, y pide el registro terminal. No sigue redirecciones
ni la URL `consultar`. Plazo por caso: 105 s por defecto; si el servidor
usa otro tope, coordinar `--espera`.

Guarda `captura-<UTC>-<caso>.json`: `rag-documental` en `ampliacion-rag/`,
y `graphrag-convencional` y `graphrag-fondos` en `ampliacion-graphrag/`. Cada
archivo contiene entrada, respuesta y registro proyectados, duración, estado y
controles `PASS`/`FAIL`. Un
resultado sin fila persistida o sin respuesta completa no acredita el caso.
Si no se puede cotejar la respuesta terminal con el registro, se detiene la serie.
Si se pierde la respuesta del POST antes de conocer el ID, no se reenvía.
Los controles exigen ruta `consulta_politica`, `estado_final: ok`, herramientas
en orden, monto y fuente esperados. El documental exige `buscar_politica`, sin
FR-020 ni recorrido; el convencional exige `tope_para` y `buscar_politica`, con
el recorrido por cargo. El de fondos exige `recorrido_fondo` y `buscar_politica`,
el recorrido completo, el supuesto v2 y la distinción entre saldo inicial,
saldo operativo y precio. Cada caso tiene un `id_ejecucion` distinto y coincidente
entre aceptación, respuesta y registro. `/registro` combina memoria y Postgres: además de la
respuesta, comprobar los campos de fila, en particular `fecha` y `duracion_ms`.
Guardar por separado el origen aprobado, release y extracto sanitizado del log
correlacionado por ID si se usa para demostrar despliegue. El JSON no incluye
los fragmentos brutos recuperados ni sustituye una captura de Neo4j.
Revisar manualmente los JSON antes de versionarlos: el filtro no cubre todo
dato personal (por ejemplo, correos o rutas locales en texto libre). El
capturador tiene pruebas HTTP simuladas y una captura real de v2 aprobada el 30-11-2026.


## Evidencia integrada del equipo (26-11-2026)

- ID: a65dab23-1152-4a93-b336-31c2a99db0bd.
- POST /chat: HTTP 202.
- GET /registro: HTTP 200.
- Ruta: consulta_politica.
- Estado final: ok.
- Herramienta: buscar_politica.
- Duracion: 9654 ms.
- Fuente: RG-03.

[ evidencia original ](../dos-recorridos/01-consulta-politica.md).

Caso GS-33 aprobado:
ID 7f70fe18-74a0-47a5-bb7e-c315c5bf0ebc.

[Informe de evaluacion](../ampliacion-evaluacion/informe-20261126T193234.json).

Evidencia historica del equipo mediante API local.
No acredita Heroku, H03 real ni la extension de fondos.


## Aceptacion real Heroku - 28/11/2026

- Resultado: PASS.
- POST /chat: HTTP 202.
- GET /registro: HTTP 200.
- ID: b1ddbaee-5609-43b3-91ae-358935181219.
- Ruta: consulta_politica.
- Herramienta: buscar_politica.
- Tope P02 hotel: $445.000 CLP por documento.
- Duracion servidor: 1381 ms.
- Registro persistido y nueve controles aprobados.
- [Evidencia JSON](captura-20261128T215855Z.json).

Esta ejecucion acredita la version desplegada anterior
a las mejoras del PR #119. No acredita H03 en el nuevo release.

## Aceptación real final en Heroku — 30/11/2026

- Caso documental: «¿Cuál es el tope de hotel para un viaje externo (P03)?».
- ID: `d1147fc6-7e7d-48dc-abeb-68d08a4b1dfd`. HTTP 202 → 200; ruta `consulta_politica`, estado `ok`.
- `buscar_politica`; $325.000 CLP por documento; cita `datos/politica_ficticia.md#P03`.
- Duración del servidor: 1906 ms; 11/11 controles aprobados.
- [Evidencia JSON](captura-20261130T150932639027Z-rag-documental.json).
- SHA-256 del archivo local original: `a451204beaf4813afee71feb3f8f3adb8055d5f67c7d154030a0a2b0a076497d`.

Los otros dos casos, con la misma política P03, están en [GraphRAG](../ampliacion-graphrag/README.md). Los tres tienen identificadores distintos y registro cotejado por ID; no enviaron gastos ni imágenes, no delegaron A2A ni emitieron veredictos. La captura fue realizada contra el principal autorizado documentado por el equipo; v33 es el release informado en el README principal, no un dato devuelto por el capturador.

**Alcance de H03:** las pruebas offline de integridad y la recuperación funcional están aprobadas. No se acredita aquí la verificación específica de Redis mediante TLS ni una exportación de fragmentos brutos. No se cambió el índice compartido.
