# 03 · Resultado usado: la respuesta en /chat y la fila del registro

`GET /registro/0047100e-3eec-40cd-a726-867ad3cb6eec` del principal local.

## Respuesta al usuario (`resultado.respuesta`)
```text
Solicitud de reposición REP-FR001-20261129-3630 (la armó el agente de Tesorería en n8n; ficticia).
Fondo FR-001 · Jefatura de Administración (ficticia) · fecha 2026-11-29
Total a reponer: $17.300 (2 gasto(s) aprobado(s)). Saldo disponible hoy: $182.700 de $200.000.

Por cuenta contable:
- CTA-6100: $7.800 (1 gasto(s): G-0101)
- CTA-6110: $9.500 (1 gasto(s): G-0201)

Detalle:
- G-0101 · aprobado el 2026-11-29 · Peaje · CTA-6100 · $7.800
- G-0201 · aprobado el 2026-11-29 · Almuerzo · CTA-6110 · $9.500

Revisé que el total ($17.300) calce con la suma de los gastos aprobados que envié y con los totales por cuenta. Es una solicitud para Tesorería; no es un pago.
```

**Dónde se usó el resultado de n8n:** el número de solicitud, el total, los totales por cuenta y el
detalle salen de la respuesta de Tesorería (`resultado.reposicion.solicitud`). Antes de mostrarlos,
el principal revisó que el total calce con la suma de lo que envió y con los totales por cuenta
(`total_calza = True`). Si no calzara, respondería «No se pudo generar la
solicitud de reposición: …» y no la presentaría como válida (prueba en `tests/test_reposicion_fondo.py`).

## `resultado.reposicion`
```json
{
  "id_fondo": "FR-001",
  "estado": "ok",
  "solicitud": {
    "saldo_disponible": 182700,
    "numero": "REP-FR001-20261129-3630",
    "cantidad_gastos": 2,
    "por_cuenta": [
      {
        "cantidad": 1,
        "cuenta": "CTA-6100",
        "total": 7800,
        "gastos": [
          "G-0101"
        ]
      },
      {
        "cantidad": 1,
        "cuenta": "CTA-6110",
        "total": 9500,
        "gastos": [
          "G-0201"
        ]
      }
    ],
    "saldo_inicial": 200000,
    "id_fondo": "FR-001",
    "responsable": "Jefatura de Administración (ficticia)",
    "detalle": [
      {
        "monto": 7800,
        "id": "G-0101",
        "cuenta": "CTA-6100",
        "categoria": "Peaje",
        "fecha": "2026-11-29"
      },
      {
        "monto": 9500,
        "id": "G-0201",
        "cuenta": "CTA-6110",
        "categoria": "Almuerzo",
        "fecha": "2026-11-29"
      }
    ],
    "total_reponer": 17300,
    "nota": "Solicitud ficticia de reposición, para revisión de Tesorería. No es un pago.",
    "fecha": "2026-11-29"
  },
  "enviado": {
    "cantidad_gastos": 2,
    "total_enviado": 17300
  },
  "total_calza": true,
  "tesoreria": {
    "id_ejecucion_n8n": "3630",
    "generado_por": "n8n · c2tf-tesoreria-a2a",
    "id_ejecucion_principal": "0047100e-3eec-40cd-a726-867ad3cb6eec"
  }
}
```

## Campos de la ejecución
```json
{
  "id_ejecucion": "0047100e-3eec-40cd-a726-867ad3cb6eec",
  "ruta": "reposicion_fondo",
  "motivo": "Consulta sobre el monto a reponer a un fondo por rendir específico.",
  "estado_final": "ok",
  "hubo_a2a": true,
  "herramientas_usadas": [
    "leer_registro_veredictos",
    "delegar_tesoreria"
  ],
  "pasos": 0
}
```

## Fila de `ejecuciones` (Postgres)
```json
{
  "id_ejecucion": "0047100e-3eec-40cd-a726-867ad3cb6eec",
  "fecha": "2026-11-29 23:00:42.783289+00:00",
  "ruta": "reposicion_fondo",
  "pasos": 0,
  "herramientas_usadas": [
    "leer_registro_veredictos",
    "delegar_tesoreria"
  ],
  "hubo_a2a": true,
  "estado_final": "ok",
  "duracion_ms": 2013
}
```

## Log del principal (esta ejecución)
```text
2026-11-29 20:00:42 INFO    [tarea_final] chat · 0047100e-3eec-40cd-a726-867ad3cb6eec · aceptado en segundo plano (tope 90 s)
INFO:     127.0.0.1:36874 - "GET /registro/0047100e-3eec-40cd-a726-867ad3cb6eec HTTP/1.1" 200 OK
2026-11-29 20:00:44 INFO    [tarea_final] a2a · encargo → tesorería (n8n) · fondo FR-001 · 2 gasto(s) · tiempo límite 15 s
2026-11-29 20:00:44 INFO    [tarea_final] a2a · respuesta ← tesorería (n8n) · estado=ok · ejecución n8n 3630
2026-11-29 20:00:44 INFO    [tarea_final] ejecución 0047100e-3eec-40cd-a726-867ad3cb6eec · ruta=reposicion_fondo · estado=ok · 2013 ms · a2a=True · herramientas=leer_registro_veredictos,delegar_tesoreria
2026-11-29 20:00:44 INFO    [tarea_final] chat · 0047100e-3eec-40cd-a726-867ad3cb6eec · «¿Cuánto hay que reponer al fondo FR-001?» → reposicion_fondo
INFO:     127.0.0.1:36874 - "GET /registro/0047100e-3eec-40cd-a726-867ad3cb6eec HTTP/1.1" 200 OK
```
