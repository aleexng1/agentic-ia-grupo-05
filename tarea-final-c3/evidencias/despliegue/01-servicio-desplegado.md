# Despliegue: el servicio responde en Heroku y el registro dice qué flujo corrió

Pauta: «El docente puede enviar una solicitud al servicio desplegado. Un registro simple permite
comprobar qué flujo se ejecutó y cómo terminó.»

Capturado por Alex el 2026-11-29T22:12:37-03:00, **solo lectura** sobre Heroku (no se cambió nada allá). La clave
va como `$CLAVE`.

- **URL pública del principal:** https://grupo05-tf-principal-seba-693519082f42.herokuapp.com
- **Endpoints:** `GET /health` (público) · `POST /chat` (asíncrono, exige `X-API-Key`) · `GET /registro/{id_ejecucion}` (exige `X-API-Key`)

## Caso 0 · El servicio está arriba

- **Entorno:** Heroku · **fecha:** 2026-11-29T22:12:37-03:00
- **Solicitud:** `curl -s "$URL/health"`
- **Resultado esperado:** HTTP 200 `{"ok": true}`, sin clave.
- **Resultado obtenido:** HTTP **200** `{"ok": true}`.

## Caso 1 · Una consulta de política (`consulta_politica`)

- **Entorno:** Heroku, principal en producción · **fecha:** 2026-11-29T22:12:37-03:00
- **`id_ejecucion`:** **`4bca456f-2998-45a9-99d6-6207a4eb7fcd`** · `thread_id`: `0f1527bd-8aec-4405-af49-ddaa34cdd9d5`

**Solicitud**
```bash
chat '{"texto":"¿Cuál es el plazo máximo para rendir un gasto que hice en octubre?"}'
registro
```

**Resultado esperado:** 202 con su `id_ejecucion` y, en el registro, `ruta = consulta_politica`, `estado_final = ok`, `herramientas_usadas = ["buscar_politica"]` y la regla RG-03 con su fuente.

**Resultado obtenido**
1. `POST /chat` → **HTTP 202** al instante:
```json
{
  "id_ejecucion": "4bca456f-2998-45a9-99d6-6207a4eb7fcd",
  "estado": "en_proceso",
  "consultar": "/registro/4bca456f-2998-45a9-99d6-6207a4eb7fcd",
  "thread_id": "0f1527bd-8aec-4405-af49-ddaa34cdd9d5"
}
```
2. `GET /registro/{id}` consultado 1 vez/veces hasta que dejó de estar `en_proceso` (2.3 s desde el POST) → **HTTP 200**. La fila de `ejecuciones`:
```json
{
  "id_ejecucion": "4bca456f-2998-45a9-99d6-6207a4eb7fcd",
  "fecha": "2026-11-30T01:12:37.472417+00:00",
  "ruta": "consulta_politica",
  "estado": "ok",
  "estado_final": "ok",
  "pasos": 0,
  "herramientas_usadas": [
    "buscar_politica"
  ],
  "hubo_a2a": false,
  "duracion_ms": 1508
}
```
Respuesta al usuario (`resultado.respuesta`):
```text
Según la política de rendiciones:
- **RG-03 — Plazo de rendición.** El gasto se rinde en el mismo mes en que se hizo o, como máximo, hasta el **día 10 del mes siguiente**. Fuera de ese plazo el gasto se **rechaza**, salvo que el informe incluya el visto bueno escrito del Gerente General; en ese caso queda **observado** para revisión. [Fuente: datos/politica_ficticia.md#reglas-generales/RG-03]
```

**Observaciones:** El registro identifica el flujo (`consulta_politica`), cómo terminó (`ok`), qué herramienta usó (el RAG) y cuánto duró. No hubo A2A ni veredicto, porque es una consulta.

## Caso 2 · Una revisión de gasto (`revisar_gasto`, GS-01, sin boleta)

- **Entorno:** Heroku, principal en producción · **fecha:** 2026-11-29T22:12:39-03:00
- **`id_ejecucion`:** **`a7880a87-1ca3-4de5-aa11-4c12364edc8e`** · `thread_id`: `f672ed1d-64fb-47e4-9875-949ae8adf08f`

**Solicitud**
```bash
chat "{\"texto\":\"Revisa este gasto rendido.\",\"gasto\":$GASTO_GS01}"
registro
```

**Resultado esperado:** 202 con su `id_ejecucion` y, en el registro, `ruta = revisar_gasto`, `estado_final = ok`, el ReAct con `buscar_politica`, `consultar_fondo`, `validar_gasto` y `emitir_veredicto`, y **APROBAR** P02 / Peaje / CTA-6100.

**Resultado obtenido**
1. `POST /chat` → **HTTP 202** al instante:
```json
{
  "id_ejecucion": "a7880a87-1ca3-4de5-aa11-4c12364edc8e",
  "estado": "en_proceso",
  "consultar": "/registro/a7880a87-1ca3-4de5-aa11-4c12364edc8e",
  "thread_id": "f672ed1d-64fb-47e4-9875-949ae8adf08f"
}
```
2. `GET /registro/{id}` consultado 4 vez/veces hasta que dejó de estar `en_proceso` (8.7 s desde el POST) → **HTTP 200**. La fila de `ejecuciones`:
```json
{
  "id_ejecucion": "a7880a87-1ca3-4de5-aa11-4c12364edc8e",
  "fecha": "2026-11-30T01:12:39.764327+00:00",
  "ruta": "revisar_gasto",
  "estado": "ok",
  "estado_final": "ok",
  "pasos": 4,
  "herramientas_usadas": [
    "buscar_politica",
    "consultar_fondo",
    "validar_gasto",
    "emitir_veredicto"
  ],
  "hubo_a2a": false,
  "duracion_ms": 6857
}
```
Veredicto:
```json
{
  "decision": "aprobar",
  "motivo": "El gasto cumple con todas las normativas aplicables de la política P02 (Viajes Internos), categoría Peaje. Se trata de un viaje de trabajo entre sedes de la empresa (CD y tienda Norte) utilizando un camión de reparto con documento boleta válido, dentro del plazo de rendición (RG-03), respaldado por saldo suficiente en el fondo FR-001 (RG-08) y con la patente informada correctamente.",
  "politica_sugerida": "P02",
  "categoria_sugerida": "Peaje",
  "cuenta_sugerida": "CTA-6100"
}
```
Respuesta al usuario (`resultado.respuesta`):
```text
Decisión: APROBAR
Política: P02
Categoría: Peaje
Cuenta: CTA-6100
Motivo: El gasto cumple con todas las normativas aplicables de la política P02 (Viajes Internos), categoría Peaje. Se trata de un viaje de trabajo entre sedes de la empresa (CD y tienda Norte) utilizando un camión de reparto con documento boleta válido, dentro del plazo de rendición (RG-03), respaldado por saldo suficiente en el fondo FR-001 (RG-08) y con la patente informada correctamente.
```

**Observaciones:** La misma API y el mismo registro, pero **otro flujo**: el registro cambia de ruta, de herramientas y de pasos. Sin boleta no hay A2A (`hubo_a2a = false`).

## El registro distingue los flujos

| | Caso 1 | Caso 2 |
|---|---|---|
| `id_ejecucion` | `4bca456f-2998-45a9-99d6-6207a4eb7fcd` | `a7880a87-1ca3-4de5-aa11-4c12364edc8e` |
| `ruta` | `consulta_politica` | `revisar_gasto` |
| `estado_final` | `ok` | `ok` |
| `pasos` | 0 | 4 |
| `herramientas_usadas` | buscar_politica | buscar_politica, consultar_fondo, validar_gasto, emitir_veredicto |
| `hubo_a2a` | false | false |
| `duracion_ms` | 1508 | 6857 |

## La versión desplegada

| Qué | Cómo se sabe |
|---|---|
| Release **v33** | **Informado** por Sebastián (es la release contra la que corrió la evidencia de memoria). `/health` no muestra la versión |
| Trae el **#133** (`reposicion_fondo` con el agente de Tesorería en n8n) | **Comprobado** desde afuera el 2026-11-29: `8042dfd9-…` por `/chat`, con la ejecución n8n `3633` ([06-heroku.md](../ampliacion-n8n/06-heroku.md)) |
| Trae el **#119** (catálogo v2 de GraphRAG) y **Neo4j está migrado** | **Comprobado**: `tope_para` responde con el texto del catálogo v2, sin «resultado incompatible» (`ac1893cf-…`) |
| `CONSULTA_FONDOS_HABILITADA` prendida | **Comprobado**: la pregunta de FR-020 usa `recorrido_fondo` (`e92d67d8-…`) |
| Memoria en Postgres que sobrevive a un reinicio | **Comprobado** por Sebastián: [01-memoria-persistente.md](../ampliacion-memoria/01-memoria-persistente.md) («Cumple») |
| `WEB_CONCURRENCY=1` y un solo dyno | No se puede ver desde afuera (necesita la Heroku CLI) |

## Cómo repetirlo

Con las funciones `chat`, `registro` y `cuerpo` de la sección 2 del [README](../../README.md) (bloques a y f):
```bash
export URL="https://grupo05-tf-principal-seba-693519082f42.herokuapp.com"
export CLAVE="<la clave que les mandamos por correo>"
# … definir chat, registro y cuerpo (README, sección 2) …
curl -s "$URL/health"; echo
chat '{"texto":"¿Cuál es el plazo máximo para rendir un gasto que hice en octubre?"}'; registro
GASTO_GS01='{"id":"G-0101", …}'      # el gasto completo está en el README, bloque a
chat "{\"texto\":\"Revisa este gasto rendido.\",\"gasto\":$GASTO_GS01}"; registro
```
