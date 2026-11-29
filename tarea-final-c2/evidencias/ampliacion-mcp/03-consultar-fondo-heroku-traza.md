# consultar_fondo por MCP en Heroku, con traza (2026-11-29)

Repite `02-consultar-fondo-heroku.md` con `MOSTRAR_TRAZAS=1` en el principal, como pidió Alex en el
#100: que se vea **qué devolvió `consultar_fondo`** y **su efecto en la ejecución** (el fondo antes
y después). El log completo de la ejecución está en `03-consultar-fondo-heroku-traza.log.txt`:
lo recortó Sebastián de `heroku logs` (desde «chat · <id> · aceptado» hasta «ejecución <id> ·
ruta=…»). La única edición fue ocultar la IP pública de quien envió la petición.

## Entrada

`POST /chat` a `grupo05-tf-principal-seba` con `X-API-Key: ***`, el 2026-11-29 18:15:51 (hora de
Chile). Es el mismo cuerpo de `02-consultar-fondo-heroku.md` (gasto GS-01: peaje de $7.800 del
fondo FR-001), con un hilo nuevo: `evidencia-mcp-heroku-20261129T181551`.

- Respuesta: **HTTP 202**, `id_ejecucion = 227cd0a2-05d4-4ef0-8873-5a00e33cc90d`.

## Ejecución observada: el ReAct paso a paso (extracto del log)

| Hora (UTC) | Paso | Qué pasa |
|---|---|---|
| 21:15:52.507 | — | `chat · 227cd0a2-… · aceptado en segundo plano (tope 90 s)` |
| 21:15:53.379 | router | `router · revisar_gasto · «Revisa este gasto rendido.» · principal` |
| 21:15:53.999 | 1 | El modelo pide `buscar_politica` (RAG); vuelven P04, **P02** y P03 |
| 21:15:54.689 | 2 | El modelo pide **`consultar_fondo({"id_fondo": "FR-001"})`** |
| 21:15:56.576 | 2 | **Observación del servidor MCP** (ver abajo), 1,9 s después de pedirla |
| 21:15:57.367 | 3 | `validar_gasto` con P02 / Peaje. El modelo agregó un campo `cargo`; el grafo lo detecta (`campos_alterados`) y valida el gasto original (`gasto_original_restaurado`) |
| 21:15:57.371 | 3 | `{"cumple": true, "incumplimientos": [], "cuenta": "CTA-6100"}` |
| 21:15:58.334 | 4 | `emitir_veredicto`: aprobar / P02 / Peaje / CTA-6100, «El fondo FR-001 cuenta con saldo suficiente (RG-08)» |
| 21:15:59.266 | juez | `valido: true`, `uso_respaldo: false` |
| 21:15:59.308 | fondo | Se descuenta el gasto del fondo (ver abajo) |
| 21:15:59.333 | — | `ejecución 227cd0a2-… · ruta=revisar_gasto · estado=ok · 6825 ms · herramientas=buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto` |

### Lo que devolvió `consultar_fondo` (servidor MCP en Heroku)

```
── [observacion] ──
{
"herramienta": "consultar_fondo",
"resultado": "{\"id_fondo\": \"FR-001\", \"responsable\": \"Jefatura de Administración (ficticia)\", \"saldo_inicial\": 200000, \"saldo_actual\": 200000, \"gastos_aprobados\": []}"
}
```

Es el `EstadoFondo` completo, leído por MCP (proceso hijo por stdio) dentro de Heroku.

### Su efecto en la ejecución

1. **En la decisión:** con ese saldo ($200.000 ≥ $7.800), el modelo cita RG-08 en el motivo («El
   fondo FR-001 cuenta con saldo suficiente») y `validar_gasto` no marca incumplimientos.
2. **En el fondo:** al aprobar, el grafo descuenta el gasto:

```
── [fondo] ──
"antes":   "Fondo FR-001 (...): saldo disponible $200.000 de $200.000 CLP; 0 gasto(s) aprobado(s)."
"despues": "Fondo FR-001 (...): saldo disponible $192.200 de $200.000 CLP; 1 gasto(s) aprobado(s) (G-0101)."
```

## Resultado

**APROBAR / P02 / Peaje / CTA-6100**, `estado_final = "ok"`, 4 pasos, 6,8 s. Igual a lo esperado
de GS-01.

Nota sobre el registro: el bloque `[registro]` muestra `"operacion": "actualizado"` y 5 registros
antes y después. El gasto G-0101 ya estaba registrado por la corrida del 2026-11-28 (`31d95d09`,
`02-consultar-fondo-heroku.md`), así que esta vez se actualizó su fila en vez de crear otra. El
fondo, en cambio, es por hilo: por eso esta ejecución parte otra vez de $200.000.
