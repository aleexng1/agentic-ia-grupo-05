# Matriz de cumplimiento: RAG y GraphRAG

Cierre al 30-11-2026. [PR #119](https://github.com/aleexng1/agentic-ia-grupo-05/pull/119) integrado; [issue #100](https://github.com/aleexng1/agentic-ia-grupo-05/issues/100). Referencias: [pauta](../../docs/pauta.md), [reparto](../../docs/reparto.md), [contratos](../../docs/contratos.md), [mapa del equipo](../../docs/mapa-evidencias.md).

## Responsabilidad propia

| Criterio | Evidencia | Estado y límites |
|---|---|---|
| RAG documental (+0,5) | [JSON final](../ampliacion-rag/captura-20261130T150932639027Z-rag-documental.json), ID `d1147fc6-7e7d-48dc-abeb-68d08a4b1dfd` | PASS 11/11, fuente P03, $325.000; H03 offline aprobado, TLS específico no acreditado y fragmentos brutos no incluidos. |
| GraphRAG: inventario y migración / H06 | [Informe real v2](09-migracion-v2-real.md) | 24/27 → 25/33, cambio confirmado, inventario y huella posterior verificados. Idempotencia de escritura y reversión de v2 probadas por simulación; no repetidas en producción. |
| GraphRAG: recorrido por cargo / H02 | [JSON final](captura-20261130T150932639027Z-graphrag-convencional.json), ID `ea94c3f5-9457-46a2-9c3b-95712b2b417b` | PASS 11/11; Jefe de tienda → Jefatura → P03:hotel; cuatro consultas directas reales v2 aprobadas. |
| GraphRAG: consulta distintiva FR-020 (+1,0 para toda la ampliación) | [JSON final](captura-20261130T150932639027Z-graphrag-fondos.json), ID `87af96b8-9972-41bb-abda-3a38aecde2f9` | PASS 11/11; camino completo recuperado de Neo4j, cita P03, supuesto académico y comparación con saldo inicial ficticio. No autoriza gasto. |
| Chat web / despliegue (sin puntos propios para el frontend) | 89 pruebas del frontend aprobadas localmente; [evidencia de servicio desplegado](../despliegue/01-servicio-desplegado.md) y tres capturas finales autenticadas por API | El capturador acredita la API, no sustituye una prueba visual del navegador en Heroku. Evidencia de despliegue a cargo del equipo. |

Los tres casos finales: 3/3 PASS, 33/33 controles, IDs distintos, entrada, respuesta y fila cotejada. Regresión local previa del commit `1e22e1a`: 567 backend y 89 frontend, total 656 en dos corridas; 15 omitidas, 8 excluidas, 0 fallos. No se suman suites superpuestas.

## Evidencia histórica conservada

- [RAG: README y capturas históricas](../ampliacion-rag/README.md).
- [GraphRAG: README, visualizaciones y CSV](README.md): cinco PNG sanitizados de ambas carpetas, CSV de 15 recorridos v1, y [validación real histórica H02/H06](08-validacion-integridad-real.md). Las cargas e idempotencia v1 son resultados informados; no se conservan todos los originales de las trazas.
- No se presentan capturas locales ni simuladas como ejecuciones remotas. El respaldo lógico permanece fuera de Git.

## Resto de la pauta (referencias a responsables del equipo)

Estados documentados por el equipo al revisar `main` (`d3a90f1`); la fila de resiliencia se actualizó el 30-11-2026 (#143, #144 y #146). No constituyen una nueva ejecución ni una calificación.

| Criterio | Referencia y estado informado |
|---|---|
| Router + worker + ReAct | [Dos recorridos y paradas](../react/README.md), listo según mapa. |
| A2A obligatorio | [Uso del resultado](../a2a/05-uso-del-resultado-en-el-veredicto.md), listo según mapa. |
| Seguridad | [Evidencias](../seguridad/README.md): 401 y bloqueo determinista local con modelo guionado. |
| Resiliencia | [Falla provocada en Heroku](../fallo-controlado/03-fallo-provocado-heroku.md) (#144), con su [extracto de logs](../fallo-controlado/03-extractos-heroku-logs.md) (#146); [falla provocada local](../fallo-controlado/02-fallo-provocado-local.md) (#143); y [fallback espontáneo en Heroku](../fallo-controlado/01-fallback-en-heroku.md), cuyos logs ya habían rotado: no se sabe qué modelo respondió. Listo según mapa. |
| Evaluación | [Golden set](../ampliacion-evaluacion/informe-20261126T193234.md), 57/57 informado. |
| Memoria | [Heroku](../ampliacion-memoria/01-memoria-persistente.md), «Cumple», #137. |
| MCP | [Traza real](../ampliacion-mcp/03-consultar-fondo-heroku-traza.md), #129. |
| n8n A2A | [Heroku](../ampliacion-n8n/06-heroku.md), ejecución 3633, ruta `reposicion_fondo`, total validado. |
| Despliegue | [Servicio y registro](../despliegue/01-servicio-desplegado.md), v33 informado por el equipo. |

La evaluación de la base y los extras corresponde al profesor; no se afirma una nota. El README principal y el mapa quedaron actualizados (#142) y las dos casillas propias de #100, cerradas.
