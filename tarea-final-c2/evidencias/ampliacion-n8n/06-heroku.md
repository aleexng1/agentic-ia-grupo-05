# 06 · La reposición en Heroku: encargo, ejecución en n8n y resultado usado

Capturado el 2026-11-29T22:06:19-03:00 con `capturar.py heroku`, a partir de una
ejecución ya hecha por `/chat` contra el **principal en Heroku (release v33)**. No hizo falta otra llamada a Gemini.
Pregunta: «¿Cuánto hay que reponer al fondo FR-001?».

- `id_ejecucion` (principal en Heroku): **`8042dfd9-55ca-4183-8eb1-d65624a582a7`**
- `id_ejecucion_n8n`: **`3633`** · estado **`success`** · modo `webhook` · inicio `2026-11-30T00:59:43.792Z` · fin `2026-11-30T00:59:43.821Z`
- La ejecución de n8n trae el mismo `id_ejecucion` del principal dentro del encargo: es la que corresponde.

## 1. Encargo (lo que recibió n8n desde Heroku)
Cabeceras del canal (el token queda como `***`):
```json
{
  "authorization": "Bearer ***",
  "a2a-version": "1.0",
  "content-type": "application/json"
}
```
La parte de datos del JSON-RPC `SendMessage`, con los gastos aprobados de FR-001 en el registro de Heroku:
```json
{
  "tarea": "solicitar_reposicion",
  "gastos": [
    {
      "categoria": "Gasolina (vehículo propio)",
      "cuenta": "CTA-5100",
      "fecha": "2026-11-27",
      "monto": 45000,
      "id_fondo": "FR-001",
      "id": "G-001"
    },
    {
      "categoria": "Peaje",
      "cuenta": "CTA-6100",
      "fecha": "2026-11-29",
      "monto": 7800,
      "id_fondo": "FR-001",
      "id": "G-0101"
    }
  ],
  "fondo": {
    "saldo_inicial": 200000,
    "responsable": "Jefatura de Administración (ficticia)",
    "id_fondo": "FR-001"
  },
  "id_ejecucion": "8042dfd9-55ca-4183-8eb1-d65624a582a7"
}
```

## 2. Ejecución en n8n (API pública, `GET /api/v1/executions/{id}?includeData=true`)
```json
[
  {
    "nodo": "Encargo A2A (POST)",
    "duracion_ms": 0,
    "estado": "success"
  },
  {
    "nodo": "Armar solicitud de reposición",
    "duracion_ms": 17,
    "estado": "success"
  },
  {
    "nodo": "Responder A2A",
    "duracion_ms": 1,
    "estado": "success"
  }
]
```
Salida del nodo «Armar solicitud de reposición»:
```json
{
  "body": {
    "jsonrpc": "2.0",
    "id": "e0feb0ff-64ca-42a3-bb8f-5d716c79f1d7",
    "result": {
      "message": {
        "messageId": "tesoreria-3633",
        "contextId": "157de295-424f-496f-8656-673e0214f783",
        "role": "ROLE_AGENT",
        "parts": [
          {
            "data": {
              "estado": "ok",
              "solicitud": {
                "numero": "REP-FR001-20261129-3633",
                "fecha": "2026-11-29",
                "id_fondo": "FR-001",
                "responsable": "Jefatura de Administración (ficticia)",
                "saldo_inicial": 200000,
                "saldo_disponible": 147200,
                "total_reponer": 52800,
                "cantidad_gastos": 2,
                "por_cuenta": [
                  {
                    "cuenta": "CTA-5100",
                    "total": 45000,
                    "cantidad": 1,
                    "gastos": [
                      "G-001"
                    ]
                  },
                  {
                    "cuenta": "CTA-6100",
                    "total": 7800,
                    "cantidad": 1,
                    "gastos": [
                      "G-0101"
                    ]
                  }
                ],
                "detalle": [
                  {
                    "id": "G-001",
                    "fecha": "2026-11-27",
                    "categoria": "Gasolina (vehículo propio)",
                    "cuenta": "CTA-5100",
                    "monto": 45000
                  },
                  {
                    "id": "G-0101",
                    "fecha": "2026-11-29",
                    "categoria": "Peaje",
                    "cuenta": "CTA-6100",
                    "monto": 7800
                  }
                ],
                "nota": "Solicitud ficticia de reposición, para revisión de Tesorería. No es un pago."
              },
              "id_ejecucion_n8n": "3633",
              "id_ejecucion_principal": "8042dfd9-55ca-4183-8eb1-d65624a582a7",
              "generado_por": "n8n · c2tf-tesoreria-a2a"
            },
            "mediaType": "application/json"
          }
        ]
      }
    }
  }
}
```

## 3. Resultado usado en `/chat` (`GET /registro/{id}` en Heroku)
```text
Solicitud de reposición REP-FR001-20261129-3633 (la armó el agente de Tesorería en n8n; ficticia).
Fondo FR-001 · Jefatura de Administración (ficticia) · fecha 2026-11-29
Total a reponer: $52.800 (2 gasto(s) aprobado(s)). Saldo disponible hoy: $147.200 de $200.000.

Por cuenta contable:
- CTA-5100: $45.000 (1 gasto(s): G-001)
- CTA-6100: $7.800 (1 gasto(s): G-0101)

Detalle:
- G-001 · aprobado el 2026-11-27 · Gasolina (vehículo propio) · CTA-5100 · $45.000
- G-0101 · aprobado el 2026-11-29 · Peaje · CTA-6100 · $7.800

Revisé que el total ($52.800) calce con la suma de los gastos aprobados que envié y con los totales por cuenta. Es una solicitud para Tesorería; no es un pago.
```
```json
{
  "id_ejecucion": "8042dfd9-55ca-4183-8eb1-d65624a582a7",
  "ruta": "reposicion_fondo",
  "estado_final": "ok",
  "hubo_a2a": true,
  "herramientas_usadas": [
    "leer_registro_veredictos",
    "delegar_tesoreria"
  ],
  "pasos": 0,
  "duracion_ms": 1645
}
```
`resultado.reposicion` (el principal revisó que el total calce con lo enviado: `total_calza = True`):
```json
{
  "id_fondo": "FR-001",
  "estado": "ok",
  "solicitud": {
    "numero": "REP-FR001-20261129-3633",
    "total_reponer": 52800,
    "saldo_inicial": 200000,
    "detalle": [
      {
        "categoria": "Gasolina (vehículo propio)",
        "cuenta": "CTA-5100",
        "fecha": "2026-11-27",
        "monto": 45000,
        "id": "G-001"
      },
      {
        "categoria": "Peaje",
        "cuenta": "CTA-6100",
        "fecha": "2026-11-29",
        "monto": 7800,
        "id": "G-0101"
      }
    ],
    "responsable": "Jefatura de Administración (ficticia)",
    "nota": "Solicitud ficticia de reposición, para revisión de Tesorería. No es un pago.",
    "cantidad_gastos": 2,
    "fecha": "2026-11-29",
    "saldo_disponible": 147200,
    "id_fondo": "FR-001",
    "por_cuenta": [
      {
        "gastos": [
          "G-001"
        ],
        "cuenta": "CTA-5100",
        "total": 45000,
        "cantidad": 1
      },
      {
        "gastos": [
          "G-0101"
        ],
        "cuenta": "CTA-6100",
        "total": 7800,
        "cantidad": 1
      }
    ]
  },
  "enviado": {
    "cantidad_gastos": 2,
    "total_enviado": 52800
  },
  "total_calza": true,
  "tesoreria": {
    "id_ejecucion_n8n": "3633",
    "generado_por": "n8n · c2tf-tesoreria-a2a",
    "id_ejecucion_principal": "8042dfd9-55ca-4183-8eb1-d65624a582a7"
  }
}
```
