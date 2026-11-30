# Resiliencia · falla provocada en local: el verificador de boletas no responde

> **Qué es:** una prueba **local** con una **falla provocada** en la delegación A2A de la base.
> - **No** es la falla espontánea de Heroku: esa está en [01-fallback-en-heroku.md](01-fallback-en-heroku.md).
> - **No** es la prueba de n8n caído: esa pertenece a la ampliación n8n y **no se cuenta aquí**.
> - La falla se provoca con `FORZAR_FALLO_A2A=1`, el interruptor del proyecto que **simula** dentro del
>   principal que el verificador no responde. El verificador estaba levantado y no le llegó nada.

Pauta: «Ante una falla o un timeout hay fallback o un mensaje claro, sin inventar datos y sin repetir
indefinidamente.»

- **Fecha:** 2026-11-30T18:41:15-03:00 · **código:** `main` `2e3cead` (sin cambios)
- **Entorno:** principal en `127.0.0.1:8000` y verificador en `127.0.0.1:8001`, Postgres temporal propio
  (puerto 5434), Gemini real, Redis solo en lectura (RAG), sin Neo4j. Nada de Heroku.
- **Arranque del principal:** `FORZAR_FALLO_A2A=1 MOSTRAR_TRAZAS=1 PYTHONUNBUFFERED=1`; en la corrida de control, `FORZAR_FALLO_A2A=0`.

## Entrada (la misma en las dos corridas)

`POST /chat` con `X-API-Key: $CLAVE`. Es el caso V-01 del golden set (gasto que cumple la política) con la
boleta 01, que cuadra con lo declarado. Así, la única diferencia entre las corridas es el verificador.
```json
{
  "thread_id": "evidencia-falla-forzada-20261130T184115",
  "texto": "Revisa este gasto y su boleta adjunta.",
  "gasto": {
    "id": "G-V01",
    "fecha_gasto": "2026-10-02",
    "fecha_rendicion": "2026-10-06",
    "monto": 45000,
    "tipo_documento": "boleta",
    "proveedor": "Estación de Servicio El Roble (ficticia)",
    "glosa": "Bencina auto propio para visitar tiendas de Temuco",
    "politica_declarada": "Vehículos Propios",
    "categoria_declarada": "Gasolina (vehículo propio)",
    "unidad_negocio": "TIE",
    "id_fondo": "FR-001",
    "rut_emisor": "11.111.111-1",
    "folio": "000123"
  },
  "imagen": {
    "archivo": "boleta-01-cuadra.png",
    "mime_type": "image/png",
    "bytes": 42579,
    "sha256": "dbd473e801de6cdce8c15bfcdad62d371fc7abcba3730b15e4f85af3927a6c00",
    "datos_base64": "(omitido)"
  }
}
```

## Resultado esperado

- Con la falla: la ejecución termina en **`fallback`** y la decisión baja a **OBSERVAR** (no se aprueba lo
  que no se pudo verificar), sin inventar la lectura de la boleta, con un solo intento y bajo los 90 s.
- Sin la falla: `ok` y **APROBAR**.

## Corrida 1 · con la falla provocada

- **`id_ejecucion`: `4845425f-bccc-4224-a697-eefdd29dd691`**
- `POST /chat` → HTTP 202:
```json
{
  "id_ejecucion": "4845425f-bccc-4224-a697-eefdd29dd691",
  "estado": "en_proceso",
  "consultar": "/registro/4845425f-bccc-4224-a697-eefdd29dd691",
  "thread_id": "evidencia-falla-forzada-20261130T184115"
}
```
- `GET /registro/{id}` → HTTP 200, 16.8 s desde el POST:
```json
{
  "id_ejecucion": "4845425f-bccc-4224-a697-eefdd29dd691",
  "ruta": "revisar_gasto",
  "estado": "fallback",
  "estado_final": "fallback",
  "pasos": 4,
  "herramientas_usadas": [
    "delegar_verificador",
    "buscar_politica",
    "consultar_fondo",
    "validar_gasto",
    "emitir_veredicto"
  ],
  "hubo_a2a": true,
  "duracion_ms": 13977,
  "detail": null
}
```
- `resultado.verificacion` (lo que recibió el flujo en vez de la lectura de la boleta):
```json
{
  "disponible": false,
  "tipo_fallo": "forzado",
  "motivo": "FORZAR_FALLO_A2A=1: se simuló que el verificador no responde"
}
```
- `resultado.veredicto`:
```json
{
  "decision": "observar",
  "motivo": "El gasto cumple con todas las normas de la política P01 Vehículos Propios, se encuentra dentro del plazo de rendición (RG-03), el saldo del fondo por rendir es suficiente (RG-08) y el documento es válido (RG-01). [Ajustado de APROBAR a OBSERVAR: no se pudo verificar la boleta con el agente verificador.]",
  "politica_sugerida": "P01",
  "categoria_sugerida": "Gasolina (vehículo propio)",
  "cuenta_sugerida": "CTA-5100"
}
```
- `resultado.respuesta` (lo que ve la persona):
```text
Decisión: OBSERVAR

Ajusté la propuesta del agente (APROBAR): no se pudo verificar la boleta con el agente verificador.

No se pudo verificar la boleta con el agente verificador: FORZAR_FALLO_A2A=1: se simuló que el verificador no responde.
```
- Fila de `ejecuciones` en Postgres:
```json
{
  "id_ejecucion": "4845425f-bccc-4224-a697-eefdd29dd691",
  "fecha": "2026-11-30 21:41:15.513625+00:00",
  "ruta": "revisar_gasto",
  "pasos": 4,
  "herramientas_usadas": [
    "delegar_verificador",
    "buscar_politica",
    "consultar_fondo",
    "validar_gasto",
    "emitir_veredicto"
  ],
  "hubo_a2a": true,
  "estado_final": "fallback",
  "duracion_ms": 13977
}
```
- Fila de `veredictos` (lo que quedó registrado):
```json
{
  "id_gasto": "G-V01",
  "id_fondo": "FR-001",
  "monto": 45000,
  "decision": "observar",
  "motivo": "El gasto cumple con todas las normas de la política P01 Vehículos Propios, se encuentra dentro del plazo de rendición (RG-03), el saldo del fondo por rendir es suficiente (RG-08) y el documento es válido (RG-01). [Ajustado de APROBAR a OBSERVAR: no se pudo verificar la boleta con el agente verificador.]",
  "cuenta_sugerida": "CTA-5100"
}
```

### Marcas de que el verificador no respondió

- En el log del principal, **una sola** línea `a2a · verificador no disponible · forzado` (1 intento: no reintenta).
- En la traza, `[piso_verificacion]`: el ReAct propuso APROBAR y el grafo lo bajó a OBSERVAR **antes** de registrar.
- `verificacion.disponible = false`, sin ningún campo leído (`leido` no existe).
- El log del verificador no tiene ninguna línea de esta corrida: no le llegó el encargo.
- Ninguna marca de modelo de respaldo: el `fallback` se debe solo a la falla del verificador.

### Log del principal, de «aceptado» a «ejecución … · ruta=»

Se quitaron los sondeos de `/registro` y dos avisos de una librería (con rutas locales); las líneas de más
de 300 caracteres van recortadas.
```text
2026-11-30 18:41:15 INFO    [tarea_final] chat · 4845425f-bccc-4224-a697-eefdd29dd691 · aceptado en segundo plano (tope 90 s)
INFO:     127.0.0.1:48218 - "POST /chat HTTP/1.1" 202 Accepted
2026-11-30 18:41:17 INFO    [tarea_final] router · revisar_gasto · «Revisa este gasto y su boleta adjunta.» · principal
2026-11-30 18:41:17 WARNING [tarea_final] a2a · verificador no disponible · forzado · FORZAR_FALLO_A2A=1: se simuló que el verificador no responde
── [llm] ──
{
  "paso": 1,
  "pide_herramientas": [
    {
      "name": "buscar_politica",
      "args": {
        "k": 3,
        "consulta": "Vehículos Propios Gasolina combustible vehículo propio"
      },
      "id": "call_10631861865733421595",
      "type": "tool_call"
    }
  ],
  "texto": ""
}
── [observacion] ──
{
  "herramienta": "buscar_politica",
  "resultado": "[{\"politica\": \"Vehículos Propios\", \"texto\": \"## Reglas generales\\n\\nEstas reglas aplican a todas las políticas, además de las reglas propias de cada una.\\n\\n**RG-01 — Documentos válidos.** Solo se aceptan **boleta** o **factura**. Se acepta **voucher** únicamente en taxi,  …[recortada]
}
── [llm] ──
{
  "paso": 2,
  "pide_herramientas": [
    {
      "name": "consultar_fondo",
      "args": {
        "id_fondo": "FR-001"
      },
      "id": "call_1408317788233553194",
      "type": "tool_call"
    }
  ],
  "texto": ""
}
── [observacion] ──
{
  "herramienta": "consultar_fondo",
  "resultado": "{\"id_fondo\": \"FR-001\", \"responsable\": \"Jefatura de Administración (ficticia)\", \"saldo_inicial\": 200000, \"saldo_actual\": 200000, \"gastos_aprobados\": []}"
}
── [llm] ──
{
  "paso": 3,
  "pide_herramientas": [
    {
      "name": "validar_gasto",
      "args": {
        "politica": "P01",
        "gasto": {
          "proveedor": "Estación de Servicio El Roble (ficticia)",
          "unidad_negocio": "TIE",
          "politica_declarada": "Vehículos Propios",
          "id": "G-V01",
          "glosa": "Bencina auto propio para visitar tiendas de Temuco",
          "id_fondo": "FR-001",
          "fecha_rendicion": "2026-10-06",
          "categoria_declarada": "Gasolina (vehículo propio)",
          "patente": "N/A",
          "tipo_documento": "boleta",
          "vb_gerente_general": false,
          "fecha_gasto": "2026-10-02",
          "cargo": "Colaborador",
          "monto": 45000,
          "numero_ot": "N/A"
        },
        "categoria": "Gasolina (vehículo propio)"
      },
      "id": "call_3130702935144395395",
      "type": "tool_call"
    }
  ],
  "texto": ""
}
── [campos_alterados] ──
{
  "gasto": "G-V01",
  "campos": [
    "cargo",
    "numero_ot",
    "patente"
  ]
}
── [gasto_original_restaurado] ──
{
  "gasto": "G-V01",
  "motivo": "se ignoraron cambios propuestos por el LLM"
}
── [observacion] ──
{
  "herramienta": "validar_gasto",
  "resultado": "{\"cumple\": true, \"incumplimientos\": [], \"cuenta\": \"CTA-5100\"}"
}
── [llm] ──
{
  "paso": 4,
  "pide_herramientas": [
    {
      "name": "emitir_veredicto",
      "args": {
        "cuenta": "CTA-5100",
        "politica": "P01",
        "decision": "aprobar",
        "categoria": "Gasolina (vehículo propio)",
        "motivo": "El gasto cumple con todas las normas de la política P01 Vehículos Propios, se encuentra dentro del plazo de rendición (RG-03), el saldo del fondo por rendir es suficiente (RG-08) y el documento es válido (RG-01)."
      },
      "id": "call_11860155202133434027",
      "type": "tool_call"
    }
  ],
  "texto": ""
}
── [juez] ──
{
  "valido": true,
  "razon": "El veredicto de aprobación está justificado: la política P01 es correcta para gasolina en vehículo propio, el documento (boleta) cumple con RG-01, el plazo con RG-03 y la validación determinista es favorable sin incumplimientos.",
  "evaluado": true,
  "uso_respaldo": false
}
── [piso_verificacion] ──
{
  "gasto": "G-V01",
  "motivo": "no se pudo verificar la boleta con el agente verificador"
}
── [fondo] ──
{
  "antes": "Fondo FR-001 (Jefatura de Administración (ficticia)): saldo disponible $200.000 de $200.000 CLP; 0 gasto(s) aprobado(s).",
  "despues": "Fondo FR-001 (Jefatura de Administración (ficticia)): saldo disponible $200.000 de $200.000 CLP; 0 gasto(s) aprobado(s)."
}
── [registro] ──
{
  "antes": {
    "registros": 0,
    "por_decision": {},
    "gasto": null
  },
  "despues": {
    "registros": 1,
    "por_decision": {
      "observar": 1
    },
    "gasto": {
      "id_gasto": "G-V01",
      "id_fondo": "FR-001",
      "monto": 45000,
      "decision": "observar",
      "motivo": "El gasto cumple con todas las normas de la política P01 Vehículos Propios, se encuentra dentro del plazo de rendición (RG-03), el saldo del fondo por rendir es suficiente (RG-08) y el documento es válido (RG-01). [Ajustado de APROBAR a OBSERVAR: no se pudo verificar la boleta con el …[recortada]
      "politica_sugerida": "P01",
      "categoria_sugerida": "Gasolina (vehículo propio)",
      "cuenta_sugerida": "CTA-5100",
      "registrado_en": "2026-11-30T21:41:29.470248+00:00"
    }
  },
  "id_gasto": "G-V01",
  "decision": "observar",
  "operacion": "insertado"
}
2026-11-30 18:41:29 INFO    [tarea_final] ejecución 4845425f-bccc-4224-a697-eefdd29dd691 · ruta=revisar_gasto · estado=fallback · 13977 ms · a2a=True · herramientas=delegar_verificador,buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto
```

## Corrida 2 · control, el mismo caso sin la falla

- **`id_ejecucion`: `0d1f448f-d17c-4632-a7e7-073712ae1461`** · `thread_id`: `evidencia-falla-normal-20261130T184134`
- `POST /chat` → HTTP 202; `GET /registro/{id}` → HTTP 200:
```json
{
  "id_ejecucion": "0d1f448f-d17c-4632-a7e7-073712ae1461",
  "ruta": "revisar_gasto",
  "estado": "ok",
  "estado_final": "ok",
  "pasos": 4,
  "herramientas_usadas": [
    "delegar_verificador",
    "buscar_politica",
    "consultar_fondo",
    "validar_gasto",
    "emitir_veredicto"
  ],
  "hubo_a2a": true,
  "duracion_ms": 17208,
  "detail": null
}
```
- `resultado.verificacion`:
```json
{
  "disponible": true,
  "leido": {
    "monto": 45000,
    "fecha": "2026-10-02",
    "rut_emisor": "11.111.111-1",
    "folio": "000123",
    "categoria": "Gasolina 95 octanos"
  },
  "cuadra": {
    "monto": "sí",
    "fecha": "sí",
    "rut_emisor": "sí",
    "folio": "sí",
    "categoria": "sí"
  },
  "confianza": 1.0,
  "observaciones": "Documento legible y datos completos."
}
```
- `resultado.respuesta`:
```text
Decisión: APROBAR
Política: P01
Categoría: Gasolina (vehículo propio)
Cuenta: CTA-5100
Motivo: El gasto cumple con todas las normas de la política P01 (Vehículos Propios), cuenta con boleta válida, fue rendido dentro del plazo (RG-03), no supera el saldo disponible del fondo por rendir FR-001 (RG-08) y la clasificación declarada es correcta.

Verificación de la boleta (confianza 1.00): todos los campos coinciden con lo declarado.
```
- El verificador **sí** recibió el encargo (su log):
```text
2026-11-30 18:41:36 INFO    [tarea_final] verificador · encargo 1b8094c5 · imagen image/png 42579 bytes sha256:dbd473e801de6cdc · declarado monto=45000 fecha=2026-10-02 folio=000123
2026-11-30 18:41:41 INFO    [tarea_final] verificador · respuesta 1b8094c5 · confianza=1.00 · no cuadra: -
```
- Log del principal (solo las líneas del registro):
```text
2026-11-30 18:41:35 INFO    [tarea_final] chat · 0d1f448f-d17c-4632-a7e7-073712ae1461 · aceptado en segundo plano (tope 90 s)
2026-11-30 18:41:36 INFO    [tarea_final] router · revisar_gasto · «Revisa este gasto y su boleta adjunta.» · principal
2026-11-30 18:41:36 INFO    [tarea_final] a2a · encargo → http://127.0.0.1:8001 · imagen image/png 42579 bytes · tiempo límite 20 s
2026-11-30 18:41:41 INFO    [tarea_final] a2a · respuesta ← verificador · confianza=1.00 · no cuadra: -
2026-11-30 18:41:52 INFO    [tarea_final] ejecución 0d1f448f-d17c-4632-a7e7-073712ae1461 · ruta=revisar_gasto · estado=ok · 17208 ms · a2a=True · herramientas=delegar_verificador,buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto
```

## Comparación

| | Con la falla provocada | Sin falla |
|---|---|---|
| `id_ejecucion` | `4845425f-bccc-4224-a697-eefdd29dd691` | `0d1f448f-d17c-4632-a7e7-073712ae1461` |
| `estado_final` | **`fallback`** | `ok` |
| Decisión | **OBSERVAR** | APROBAR |
| Registro de veredictos | `observar` | `aprobar` |
| `verificacion.disponible` | `false` (`forzado`) | `true` |
| Encargo recibido por el verificador | no | sí |
| `hubo_a2a` | `true` | `true` |
| Pasos del ReAct | 4 | 4 |
| Duración | 13977 ms | 17208 ms |
| Llamadas a Gemini | 6 de texto + 1 de embeddings | 6 + 1 del verificador, y 1 de embeddings |

## Observaciones

- **`hubo_a2a = true` también con la falla:** indica que el turno pasó por la delegación (se intentó), no que
  el verificador haya respondido. Eso lo dice `verificacion.disponible`.
- **La falla es simulada** por el interruptor del principal: no hubo una caída real de red. El caso con el
  verificador apagado (`sin_conexion`) está en
  [fallo-verificador-apagado-boleta-02-monto-distinto.md](../a2a/fallo-verificador-apagado-boleta-02-monto-distinto.md),
  como captura de la delegación (sin `/chat`).
- **No repite indefinidamente:** un solo intento de delegación; además, `TIMEOUT_A2A_SEG` (20 s),
  `MAX_PASOS_REACT` (6) y el tope global de 90 s ([contratos §2](../../docs/contratos.md)).
- Llamadas a Gemini en total: **15**.

## Cómo repetirlo

Desde `tarea-final-c2/`, con el `.venv` activado y las funciones `chat`, `registro` y `cuerpo` del
[README](../../README.md) (sección 2):
```bash
docker run -d --rm --name tf-c2-postgres -e POSTGRES_PASSWORD=solo_local -e POSTGRES_DB=tarea_final_c2 -p 127.0.0.1:5434:5432 postgres:16
export DATABASE_URL=postgresql://postgres:solo_local@127.0.0.1:5434/tarea_final_c2 URL_VERIFICADOR=http://127.0.0.1:8001
uvicorn src.verificador.app:app --port 8001                                                  # terminal 1
FORZAR_FALLO_A2A=1 MOSTRAR_TRAZAS=1 PYTHONUNBUFFERED=1 uvicorn api.app:app --port 8000      # terminal 2
export URL=http://127.0.0.1:8000 CLAVE=<tu API_KEY_SERVICIO local>                           # terminal 3
chat "$(cuerpo 'Revisa este gasto y su boleta adjunta.' "$GASTO_V01" datos/boletas/boleta-01-cuadra.png)"; registro
# control: reiniciar el principal con FORZAR_FALLO_A2A=0 y repetir
docker stop tf-c2-postgres
```
