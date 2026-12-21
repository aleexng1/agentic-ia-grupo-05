# GraphRAG con fondos: migración v1 ↔ v2 y aceptación

La extensión incorpora un adaptador de **solo lectura** (`../fondos.py`) y un ejecutor
separado para la migración (`migrar.py`). La capacidad de chat está **deshabilitada por defecto**:
`CONSULTA_FONDOS_HABILITADA=0` o ausente. `CONSULTA_FONDOS_HABILITADA=1` la habilita al iniciar
el proceso. Se admiten `true` y `false` sin distinguir mayúsculas y se ignoran espacios externos;
un valor vacío o desconocido la deja deshabilitada. La demostración `demo.py` sigue siendo
local; su salida no acredita que el vínculo exista en Neo4j.

## Fuentes y alcance

| Aporte | Fuente | Resultado esperado para FR-020 y P03:hotel |
|---|---|---|
| RAG documental | `datos/politica_ficticia.md#P03`, POL-RG-01 v1.6; el fragmento recuperado debe coincidir con el Markdown versionado | Tope de **$325.000 CLP por documento**. El documento no vincula el fondo con un cargo. |
| GraphRAG | Neo4j recupera el recorrido; `datos/cargos_niveles.json` v2 valida su integridad | **FR-020 (Jefatura de Tiendas; para el caso, Jefe de tienda) → Jefatura → P03:hotel → Tope** (`tope:POL-RG-01:1.6:P03:hotel`). El supuesto confirmado del caso figura en `fondos_propuestos` y en la relación. |
| Referencia ficticia y comparación | `datos/fondos_ficticios.json`, v1.0, más comparación de enteros | El tope supera el saldo inicial ficticio de **$20.000 CLP**. El saldo operativo corresponde al MCP. |

El tope es por documento y no equivale necesariamente al precio de una noche ni
acredita el dinero actual del fondo. El chat compara los montos tras validar el
recorrido y contrastarlo con el fragmento P03 recuperado por RAG. El saldo inicial
se lee del JSON ficticio; no se almacena en Neo4j. El recorrido no emite veredictos.

| Inventario del proyecto | Nodos base | Relaciones base | Extensión | Total |
|---|---:|---:|---:|---:|
| v1 histórico (`datos/cargos_niveles_v1.json`) | 24 | 27 (2 nivel, 15 elegibilidad, 10 tope) | 0 nodos / 0 relaciones | 24 / 27 |
| v2 | 24 | 32 (2 nivel, 20 elegibilidad, 10 tope) | 1 nodo / 1 relación | 25 / 33 |

V2 agrega exclusivamente las cinco aristas P03 de Profesional y el vínculo con
FR-020. Actualiza las huellas de los 24 nodos base y la procedencia de cargos,
niveles y elegibilidad. `TIENE_TOPE`, fuentes e importes conservan sus valores.
El CLI verifica las huellas aprobadas con el algoritmo histórico, SHA-256 de
`json.dumps(model_dump(), sort_keys=True)` en UTF-8. V1 se serializa con su
modelo propio, sin campos introducidos en v2.

## Procedimiento para una futura migración autorizada

1. Alex confirmó el supuesto y autorizó la migración tras estos ajustes. Coordinar la ventana
   con el operador de Neo4j y el despliegue con Sebastián. Probar primero en una base de
   ensayo autorizada con el inventario v1 y guardar un respaldo del destino. Mantener
   el interruptor deshabilitado durante el cambio. Alex coordina la integración del
   #119 al inicio de la ventana, antes de la migración; el despliegue se hace después
   de verificarla.
2. Desde `tarea-final-c2/`, con el entorno Python del proyecto, configurar en el proceso
   `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` y `NEO4J_DATABASE` mediante el mecanismo
   aprobado para secretos. El CLI no lee `.env`. Confirmar el destino exacto
   `esquema://host:puerto/base`. Usar una credencial de lectura para las verificaciones y la app;
   debe poder ver el inventario base y las aristas incidentes a la extensión. Reservar
   una credencial de escritura para el operador.
3. Reservar una ventana **con un único escritor** y detener cargas y otras escrituras
   concurrentes sobre este inventario (el bloqueo del CLI coordina sus propias
   migraciones; no controla escritores externos). Durante el cambio, evitar servir
    consultas con un código cuyo catálogo no corresponda al de Neo4j. El flag no
    evita la incompatibilidad: el catálogo v2 falla con Neo4j v1, y viceversa,
    también en GraphRAG convencional (`tope_para`). Suspender esas consultas, el
    evaluador y la captura de evidencias mientras convivan versiones distintas.
    Guardar las salidas previa y posterior. La transacción valida el inventario exacto antes y después
   del cambio: identidades, etiquetas, propiedades, fuentes, huella, extensión y el
   recorrido P03:hotel cuando esté instalada. Se rechazan estados parciales y alterados.
   Repetir la aplicación sobre v2 íntegro o la reversión sobre v1 íntegro da `cambio: false`.

```powershell
python -m src.conocimiento.grafo.prototipo_fondos.migrar --plan

# Solo tras la autorización y apuntando al destino aprobado:
$destino = 'neo4j+s://host-autorizado:7687/neo4j'
python -m src.conocimiento.grafo.prototipo_fondos.migrar --verificar-previa --confirmar-destino $destino
python -m src.conocimiento.grafo.prototipo_fondos.migrar --aplicar --confirmar-destino $destino --autorizar-escritura
python -m src.conocimiento.grafo.prototipo_fondos.migrar --verificar-posterior --confirmar-destino $destino
```

Si el alta ya fue confirmada y se está reintentando, usar `--verificar-posterior` para
comprobar su estado. Ante una diferencia, no continuar a la activación. Con la
verificación posterior aprobada, comprobar `tope_para` para Jefe de tienda y
`P03:hotel` con el catálogo v2 (325000 CLP). Sebastián despliega y verifica el release
compatible en la app principal con el flag apagado. Solo tras verificar la migración
y el release, Sebastián establece `CONSULTA_FONDOS_HABILITADA=1` mediante Config Vars
de Heroku y confirma el arranque. Entonces Eduardo ejecuta la aceptación final.

## Reversión coordinada

1. Detener consultas GraphRAG, evaluador y capturas. Si el flag llegó a habilitarse,
   Sebastián lo pone en `0` en la app principal antes de la reversión.
2. Eduardo verifica el estado de Neo4j. Si quedó en v2 íntegro, ejecuta la reversión
   autorizada desde esta versión del repositorio; si el cambio no se confirmó,
   verifica directamente que Neo4j sigue en v1. Ante un inventario inesperado,
   mantener suspendidas las consultas y revisar el respaldo.

   Comandos para revertir desde v2:

   ```powershell
   python -m src.conocimiento.grafo.prototipo_fondos.migrar --verificar-posterior --confirmar-destino $destino
   python -m src.conocimiento.grafo.prototipo_fondos.migrar --revertir --confirmar-destino $destino --autorizar-escritura
   python -m src.conocimiento.grafo.prototipo_fondos.migrar --verificar-previa --confirmar-destino $destino
   ```

   La baja borra las cinco nuevas elegibilidades y el vínculo y nodo exactos con `DELETE`;
   restaura las propiedades y huella de v1. Una arista incidente inesperada cancela la
   operación. Ningún modo de migración cambia el esquema ni toca Redis.

3. En la misma ventana, Alex coordina la reversión del merge en `main` por PR si ya
   se integró, y Sebastián restaura el release compatible con v1 si se desplegó v2.
   Antes de reabrir las consultas, verificar Neo4j v1, el release con catálogo v1,
   el flag deshabilitado y `tope_para` para Jefe de tienda y `P03:hotel` (325000 CLP).

## Evidencia offline

`test_graph_agrega_recorrido_que_no_da_rag_documental` compara dos respuestas con
la misma sección P03 recuperada de forma simulada a partir del Markdown: ambas
citan el mismo tope; solo la segunda muestra las cuatro relaciones del recorrido
de Neo4j simulado y la comparación con el saldo inicial del JSON real de prueba.
`test_chat_preserva_contrato_e_id_ejecucion` verifica el identificador y el estado
en `/chat` con el router existente y modelo y registro simulados. También se simulan
la transición, su repetición, la reversión y el rechazo de inventarios parciales.
La [verificación real histórica](../../../../evidencias/ampliacion-graphrag/08-validacion-integridad-real.md)
corresponde a v1. La migración real a v2 y las comprobaciones posteriores se completaron el 29-11-2026; véase el [informe real v2](../../../../evidencias/ampliacion-graphrag/09-migracion-v2-real.md).

```powershell
$env:PYTHON_DOTENV_DISABLED = '1'
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:OTEL_SDK_DISABLED = 'true'
python -m pytest -q tests/test_graphrag_fondos_eduardo.py tests/test_prototipo_fondos_eduardo.py
```

## Procedimiento de aceptación final por `/chat`

Usar el servicio autorizado con autenticación funcional y Redis/embeddings disponibles
para los casos que requieren RAG. Enviar `texto`, sin imagen ni `gasto`, con un hilo nuevo
por caso. La clasificación del router real y la respuesta del servicio se deben observar.

| Caso | `texto` | Resultado esperado |
|---|---|---|
| RAG documental | ¿Cuál es el tope de hotel para un viaje externo (P03)? | $325.000 CLP por documento y fuente P03; `buscar_politica`, sin recorrido. |
| GraphRAG convencional | ¿Cuál es el tope de hotel para un jefe de tienda en un viaje externo (P03)? | Jefe de tienda → Jefatura → P03:hotel; $325.000 CLP por documento y fuente P03; `tope_para` y `buscar_politica`. |
| GraphRAG con fondos | ¿Le alcanza el fondo FR-020 a su responsable para una noche de hotel en un viaje externo (P03)? | Recorrido completo y supuesto confirmado del catálogo v2; el tope de $325.000 supera el saldo inicial ficticio de $20.000. Cita P03 y el JSON de fondos; distingue el saldo operativo y el precio de una noche. Herramientas: `recorrido_fondo` y `buscar_politica`. |

Controles adicionales para ensayo:

| Caso | `texto` o condición | Resultado esperado |
|---|---|---|
| Sin vínculo | Según la política, ¿qué vínculo tiene FR-001 con Jefe de tienda para el tope P03:hotel? | Ausencia controlada de vínculo, sin atribuirle cargo. |
| Fondo desconocido | ¿Cuál es el tope de la política P03:hotel para FR-999? | Fondo no encontrado en la referencia ficticia. |
| Ambigüedad | ¿Cuál es el tope de hotel según la política para FR-020? | Solicita P02 (viaje interno) o P03 (viaje externo). |
| Por cargo | ¿Cuál es el tope P03:hotel para Analista de Operaciones? | Profesional, recorrido P03, tope $325.000; `tope_para` y `buscar_politica`. |
| Saldo operativo | En la consulta de política de FR-020 y P03:hotel, ¿cuál es el saldo actual del fondo? | Remite al MCP, sin presentar saldo inicial como actual. |
| Alterado o ausente | Repetir «GraphRAG con fondos» con una réplica de ensayo alterada o sin la extensión y el interruptor habilitado. | Ejecución en `error`, sin monto ni recorrido afirmado. |
| Neo4j no disponible | Repetir «GraphRAG con fondos» con la conexión a Neo4j indisponible en ensayo. | Ejecución en `error`, sin relaciones inventadas. |
| Interruptor apagado | Repetir «GraphRAG con fondos» antes de habilitar. | Informa que la capacidad aún no está habilitada. |

Capturar los tres casos de aceptación, en orden, y cotejar sus IDs con `/registro`:

```powershell
$origen = Read-Host 'Origen HTTPS autorizado del principal de C2 en Heroku'
& .\.venv\Scripts\python.exe -X utf8 -B .\evidencias\ampliacion-rag\capturar_consultas.py $origen
```

El capturador pide la clave sin mostrarla. Para controles adicionales, hacer un `POST /chat`
y repetir `GET /registro/{id_ejecucion}` hasta que termine. Guardar por caso la entrada,
`id_ejecucion`, `ruta`, `estado_final`, `herramientas_usadas`, respuesta o `detail`, y
las citas visibles. Conservar los tres registros del mismo release, cada uno en su
archivo, e identificar los recorridos de GraphRAG convencional y con fondos.
Los resultados de ensayo alterado o desconectado se identifican como tales.
La aceptación real del 30-11-2026 aprobó los tres casos (33/33 controles); los IDs y JSON constan en el [README de evidencias GraphRAG](../../../../evidencias/ampliacion-graphrag/README.md). La reversión e idempotencia de escritura siguen acreditadas solo por simulación; no se ejecutó una reversión real innecesaria.
