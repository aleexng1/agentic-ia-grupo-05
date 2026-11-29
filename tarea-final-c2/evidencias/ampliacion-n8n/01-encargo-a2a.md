# 01 · Encargo A2A del principal al agente de Tesorería (n8n)

Capturado el 2026-11-29T20:00:46-03:00 con `capturar.py reposicion`.
Pregunta por `/chat` (principal local con Postgres): «¿Cuánto hay que reponer al fondo FR-001?».

- `id_ejecucion` (principal): **`0047100e-3eec-40cd-a726-867ad3cb6eec`**
- `id_ejecucion_n8n`: **`3630`** (lo devuelve n8n y está en `02-ejecucion-n8n.md`)

Es un caso **distinto** de la verificación de boletas (§5): no hay imagen ni gasto nuevo. El principal
lee del registro de veredictos (Postgres) los gastos **aprobados** de FR-001 y le pide a Tesorería
que arme la solicitud de reposición (contratos §12).

## Lo que recibió n8n (salida del nodo «Encargo A2A (POST)»)
Cabeceras del canal (el token queda como `***`):
```json
{
  "authorization": "Bearer ***",
  "a2a-version": "1.0",
  "content-type": "application/json"
}
```
Cuerpo JSON-RPC (`SendMessage`, A2A 1.0). La parte de datos es el encargo:
```json
{
  "method": "SendMessage",
  "params": {
    "message": {
      "messageId": "58b8d726-3fbb-446e-9a08-340442cf4f24",
      "contextId": "de9bf788-1938-4b7e-9b92-33418b8618ed",
      "role": "ROLE_USER",
      "parts": [
        {
          "data": {
            "id_ejecucion": "0047100e-3eec-40cd-a726-867ad3cb6eec",
            "fondo": {
              "responsable": "Jefatura de Administración (ficticia)",
              "saldo_inicial": 200000,
              "id_fondo": "FR-001"
            },
            "gastos": [
              {
                "monto": 7800,
                "id_fondo": "FR-001",
                "cuenta": "CTA-6100",
                "fecha": "2026-11-29",
                "categoria": "Peaje",
                "id": "G-0101"
              },
              {
                "monto": 9500,
                "id_fondo": "FR-001",
                "cuenta": "CTA-6110",
                "fecha": "2026-11-29",
                "categoria": "Almuerzo",
                "id": "G-0201"
              }
            ],
            "tarea": "solicitar_reposicion"
          },
          "mediaType": "application/json"
        }
      ]
    },
    "configuration": {
      "acceptedOutputModes": [
        "application/json",
        "text/plain"
      ],
      "returnImmediately": true
    }
  },
  "id": "1b111840-aa0e-4e4c-bb77-5dace67bca76",
  "jsonrpc": "2.0"
}
```

## El mismo encargo, leído del registro de veredictos en ese momento
```json
[
  {
    "id_gasto": "G-0101",
    "id_fondo": "FR-001",
    "monto": 7800,
    "decision": "aprobar",
    "categoria_sugerida": "Peaje",
    "cuenta_sugerida": "CTA-6100",
    "registrado_en": "2026-11-29 23:00:20.970187+00:00"
  },
  {
    "id_gasto": "G-0201",
    "id_fondo": "FR-001",
    "monto": 9500,
    "decision": "aprobar",
    "categoria_sugerida": "Almuerzo",
    "cuenta_sugerida": "CTA-6110",
    "registrado_en": "2026-11-29 23:00:33.784039+00:00"
  }
]
```
El encargo trae 2 gasto(s), los aprobados de FR-001, y el `id_ejecucion` del principal (`0047100e-3eec-40cd-a726-867ad3cb6eec`).
