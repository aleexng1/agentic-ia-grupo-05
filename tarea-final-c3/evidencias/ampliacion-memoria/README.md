# Evidencia: memoria persistente

**Qué demuestra:** el estado de una conversación (`thread_id`) se guarda en Postgres, con el
checkpointer de LangGraph, y **sobrevive a un reinicio del principal**. El dato que se recuerda es
el saldo del fondo por rendir de esa conversación (contratos §9; pruebas en
`tests/test_fondo_por_hilo.py`).

| Paso | Conversación | Gasto (ficticio, P02 · Pasaje · CTA-6100) | Saldo de FR-020 con el que decide | Resultado esperado |
|---|---|---|---|---|
| Turno 1 | hilo A | pasaje de **$15.000** | $20.000 (inicial) | **aprobar**; el saldo queda en $5.000 |
| — | — | **reinicio del principal** | — | — |
| Turno 2 | hilo A | pasaje de **$8.000** | **$5.000, guardado** | **observar** por RG-08 (supera el saldo) |
| Control | hilo B, nuevo | el **mismo** pasaje de $8.000 | $20.000 (inicial) | **aprobar** |

Los dos pasajes cumplen la política por sí solos: P02 no tiene tope para «Pasaje», van con boleta,
dentro del plazo y en una unidad permitida. Lo comprueba `validar_gasto` en `tests/test_capturar_memoria.py`.
Así, la única razón para observar el segundo es el saldo.

**Por qué el control (hilo B) es la prueba.** El turno 2 y el control mandan **exactamente el mismo
gasto**. Si el «observar» del turno 2 se debiera al gasto (el monto, la fecha, la política), el
control también saldría «observar». Sale «aprobar» porque el hilo B parte con el saldo inicial. La
diferencia entre las dos decisiones es solo el estado guardado del hilo A, y ese estado viene de
Postgres, porque entre medio el proceso se reinició. El script además comprueba el reinicio:
`GET /registro/{id}` del turno 1 ya no trae `resultado`, la memoria del proceso, sino solo la fila
de Postgres.

## Archivos

| Archivo | Qué es |
|---|---|
| [`capturar_memoria.py`](capturar_memoria.py) | El script (pruebas sin red en `tests/test_capturar_memoria.py`) |
| [`00-prueba-local.md`](00-prueba-local.md) | Corrida local del 2026-11-29: principal en 127.0.0.1, Postgres temporal, reinicio real del proceso y log. **Cumple**: aprobar → observar ($5.000 guardado) → aprobar |
| `01-memoria-persistente.md` | **La evidencia contra Heroku. PENDIENTE (Sebastián)**: la genera el script |

## Cómo correrlo contra Heroku (Sebastián)

Desde `tarea-final-c2/`, con el `.venv` activado:

```bash
# Terminal 1: el log del principal, para ver el saldo antes y después (opcional, recomendado).
heroku logs -a <app-principal> --tail > principal.log

# Terminal 2: el script. Pide la API Key sin mostrarla y no guarda la URL.
python evidencias/ampliacion-memoria/capturar_memoria.py https://<app-principal>.herokuapp.com --log principal.log
#   después del turno 1 dice: «Ahora reinicia el principal con: heroku ps:restart -a <app-principal>»
#   → en otra terminal:  heroku ps:restart -a <app-principal>   y después Enter en el script
```

- Requisitos en Heroku: `DATABASE_URL` (la memoria va en Postgres) y `MOSTRAR_TRAZAS=1`, para que el
  log traiga el bloque `[fondo]` con el saldo antes y después.
- **Una sola corrida a la vez:** las trazas no llevan `id_ejecucion`.
- Usa unas 15 llamadas a Gemini (3 revisiones).
- Escribe `01-memoria-persistente.md` con:
  - los dos `thread_id` y el `id_ejecucion` de cada turno;
  - la decisión y el motivo de cada turno, con el saldo antes y después (del log);
  - la comprobación del reinicio;
  - la tabla hilo A contra hilo B.
- Termina en «Cumple» solo si salen aprobar, observar (con RG-08) y aprobar, y además se comprobó el
  reinicio. Si no, «No cumple» y sale con el código 1.
- Cada corrida usa ids de gasto y `thread_id` nuevos, así que se puede repetir sin chocar con el
  registro de veredictos.
- Sin `--log`, el informe dice «(sin log)» en los saldos: no inventa los saldos observados.

Para probarlo en local: `--clave-desde-entorno VARIABLE` lee la clave de una variable, y
`--comando-reinicio "…"` reinicia el principal sin esperar el Enter.
