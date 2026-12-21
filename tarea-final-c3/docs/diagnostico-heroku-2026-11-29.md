# Diagnóstico del Heroku actual (2026-11-29)

Revisión **de solo lectura** antes del deploy final: no se cambió nada en Heroku (ni Config Vars, ni
dynos, ni base). Se usaron las URLs y la clave vigentes del principal y el token A2A vigente del
verificador, **sin mostrar sus valores**. No hubo acceso a la Heroku CLI. Gemini de producción:
3 consultas por `/chat` (unas 10 llamadas en total). Para repetirlo o para el deploy final, ver
[despliegue.md](despliegue.md).

## Resumen

| Pieza | Estado | Cómo se sabe |
|---|---|---|
| Principal arriba, `/health` | ✅ | 200 `{"ok": true}` |
| Clave de `/chat` y `/registro` | ✅ | sin clave → 401, clave incorrecta → 401, clave vigente → 202 / 404 |
| Postgres (`ejecuciones`) | ✅ | `GET /registro` de un id inexistente → 404 (leyó la tabla); las 3 ejecuciones quedaron registradas |
| Router (3 rutas) | ✅ | `fuera_de_alcance`, `consulta_politica` y `revisar_gasto` elegidas bien |
| RAG con Redis | ✅ | `buscar_politica` respondió RG-03 con su fuente |
| A2A principal → verificador | ✅ | `hubo_a2a = true`, los 5 campos de la boleta 01 «cuadran» con confianza 1.0 |
| `TOKEN_A2A` igual en las dos apps | ✅ (inferido) | si no calzara, el verificador rechaza el encargo y `hubo_a2a` no sería un éxito |
| MCP (`consultar_fondo`) | ✅ | aparece en las herramientas de `revisar_gasto`; necesita el arreglo de #118 |
| ReAct + juez | ✅ | 4 pasos, veredicto «aprobar» P01 / CTA-5100, el esperado de V-01 en el golden set |
| Verificador `/health`, ficha | ✅ / ⚠️ | 200 los dos, pero **la ficha publica `http://127.0.0.1:8001`**: falta `URL_VERIFICADOR` en la app del verificador |
| ↳ *Actualización, misma tarde* | ✅ | La ficha ya publica la URL pública del verificador (comprobado con el chequeo de [despliegue.md](despliegue.md) §3). El punto 3 de la lista quedó resuelto |
| Verificador sin token / token incorrecto | ✅ | 401 en los dos casos |

## Versión desplegada

`/health` no muestra commit, así que se infiere por comportamiento:

- **Trae al menos #118**: `consultar_fondo` responde por MCP en Heroku, y eso necesita `9764d13`
  (el servidor MCP hereda el entorno). El chat web (`/`) es idéntico a `web/index.html` de `main`.
- **No se puede saber si trae #120 a #123**: esos cambios solo se notan cuando algo falla (el
  `detail` de #120, los tiempos máximos de #121 y #122, la ruta `sin_ruta` de #123), y las tres
  consultas salieron bien. Se confirma con `heroku releases -a <app-principal>` o, tras el deploy,
  con la verificación del CHECK de [despliegue.md](despliegue.md) §3.

Hasta confirmarlo, conviene suponer que **no** está `main` (`75ec249`) y desplegarlo.

## Las tres consultas por `/chat` (asíncrono: POST + GET /registro/{id})

| | a) fuera de alcance | b) consulta de política | c) revisión de gasto |
|---|---|---|---|
| Mensaje | «¿Me recomiendas una receta de pan amasado?» | «¿Cuál es el plazo máximo para rendir un gasto que hice en octubre?» | «Revisa este gasto y su boleta adjunta.» + gasto G-V01 + `boleta-01-cuadra.png` |
| `id_ejecucion` | `fdc60180-14a6-4600-a5e9-c04e43ec15ec` | `2791dfa2-0f72-4cec-ae73-369ee1e98f84` | `f7934286-496b-45ad-b70b-8d434ce64f4b` |
| POST /chat | 202 en 0,6 s | 202 en 0,1 s | 202 en 0,4 s |
| `estado_final` | `ok` | `ok` | `ok` |
| `ruta` | `fuera_de_alcance` | `consulta_politica` | `revisar_gasto` |
| `pasos` | 0 | 0 | 4 |
| Herramientas | — | `buscar_politica` | `delegar_verificador`, `buscar_politica`, `consultar_fondo`, `validar_gasto`, `emitir_veredicto` |
| `hubo_a2a` | false | false | **true** |
| `duracion_ms` (servidor) | 1.173 | 1.736 | 9.355 |
| Tiempo visto por el cliente | 2,8 s | 2,3 s | 11,2 s |
| `detail` | — | — | — |

- **a)** responde que está fuera de alcance y ofrece las dos cosas que sí hace, sin herramientas.
- **b)** cita RG-03 (mismo mes o hasta el día 10 del mes siguiente) con
  `[Fuente: datos/politica_ficticia.md#reglas-generales/RG-03]`.
- **c)** veredicto `aprobar`, política P01, categoría «Gasolina (vehículo propio)», cuenta CTA-5100.
  El verificador leyó monto 45000, fecha 2026-10-02, RUT 11.111.111-1 y folio 000123: todo cuadra.

## Lo que se infiere (sin Config Vars)

| Pregunta | Respuesta |
|---|---|
| ¿Funciona el A2A? ¿`TOKEN_A2A` calza en las dos apps? | **Sí** (c, `hubo_a2a = true` con la boleta verificada) |
| ¿Responde Redis? | **Sí** (b, `buscar_politica` con fuente) |
| ¿`MAX_PASOS_REACT` es 6? | **Compatible, no comprobado**: c usó 4 pasos sin cortarse; un tope de 4 o más da lo mismo |
| ¿Responde Postgres? | **Sí** (404 de un id inexistente y filas de las 3 ejecuciones) |
| ¿Está `TIEMPO_MAX_EJECUCION_SEG` en 90? | No verificable: ninguna consulta se acercó al tope |
| ¿Trae #120 a #123? | No verificable desde afuera (ver «Versión desplegada») |
| `WEB_CONCURRENCY`, un solo dyno `web` | **No verificable sin Heroku CLI** |
| ¿Corrió la migración del CHECK (#123)? | **No verificable sin Heroku CLI** (`heroku pg:psql`, [despliegue.md](despliegue.md) §3) |
| GraphRAG (`tope_para`) | No se probó en esta revisión |

## Pendiente antes del deploy final (Sebastián), por importancia

1. **Desplegar `main` (`75ec249`)**. No se puede confirmar que estén #120 a #123, y la migración del
   CHECK de #123 corre recién con ese código.
2. **Fijar `WEB_CONCURRENCY=1`** en el principal y confirmar un solo dyno `web`
   ([despliegue.md](despliegue.md) §2). Con más de un worker, `GET /registro` puede no encontrar
   una ejecución `en_proceso`.
3. **Poner `URL_VERIFICADOR`** (URL pública del verificador, sin barra final) en la app del
   **verificador**. Hoy su ficha publica `127.0.0.1:8001`. El A2A funciona igual porque el principal
   usa su propia `URL_VERIFICADOR`, pero la ficha pública es parte de la evidencia A2A.
4. **Verificar después del deploy** con [despliegue.md](despliegue.md) §3, incluida la consulta del
   CHECK (`ejecuciones_ruta_check` con `sin_ruta`) y que las filas sigan iguales.
5. **Confirmar los valores no secretos** (`MAX_PASOS_REACT=6`, `TIMEOUT_ROUTER_SEG=10`,
   `TIEMPO_MAX_EJECUCION_SEG=90`, `FORZAR_FALLO_A2A=0`, `MOSTRAR_TRAZAS=1`, `PYTHONUNBUFFERED=1`)
   con el bucle de §2. `MOSTRAR_TRAZAS=1` es seguro y sirve para las evidencias del despliegue y del
   MCP ([despliegue.md](despliegue.md) §1).
6. **Pasar al grupo, por privado, la clave y el token vigentes** cuando cambien. Las copias que
   había en el `.env` local de Alex habían quedado viejas y daban 401.
