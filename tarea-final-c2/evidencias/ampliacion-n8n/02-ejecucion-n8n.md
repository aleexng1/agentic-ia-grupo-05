# 02 · La ejecución en n8n (sacada por la API pública)

`GET /api/v1/executions/3630?includeData=true` del flujo `c2tf-tesoreria-a2a` (sin el host ni claves).

- id de ejecución n8n: **`3630`** · estado: **`success`** · modo: `webhook`
- inicio: `2026-11-29T23:00:44.721Z` · fin: `2026-11-29T23:00:44.768Z`
- `id_ejecucion` del principal que la pidió: `0047100e-3eec-40cd-a726-867ad3cb6eec`

## Nodos que corrieron
```json
[
  {
    "nodo": "Encargo A2A (POST)",
    "inicio_ms": 1795993244730,
    "duracion_ms": 0,
    "estado": "success"
  },
  {
    "nodo": "Armar solicitud de reposición",
    "inicio_ms": 1795993244730,
    "duracion_ms": 37,
    "estado": "success"
  },
  {
    "nodo": "Responder A2A",
    "inicio_ms": 1795993244767,
    "duracion_ms": 1,
    "estado": "success"
  }
]
```

## Salida del nodo «Armar solicitud de reposición» (el trabajo lo hace n8n)
```json
{
  "body": {
    "jsonrpc": "2.0",
    "id": "1b111840-aa0e-4e4c-bb77-5dace67bca76",
    "result": {
      "message": {
        "messageId": "tesoreria-3630",
        "contextId": "de9bf788-1938-4b7e-9b92-33418b8618ed",
        "role": "ROLE_AGENT",
        "parts": [
          {
            "data": {
              "estado": "ok",
              "solicitud": {
                "numero": "REP-FR001-20261129-3630",
                "fecha": "2026-11-29",
                "id_fondo": "FR-001",
                "responsable": "Jefatura de Administración (ficticia)",
                "saldo_inicial": 200000,
                "saldo_disponible": 182700,
                "total_reponer": 17300,
                "cantidad_gastos": 2,
                "por_cuenta": [
                  {
                    "cuenta": "CTA-6100",
                    "total": 7800,
                    "cantidad": 1,
                    "gastos": [
                      "G-0101"
                    ]
                  },
                  {
                    "cuenta": "CTA-6110",
                    "total": 9500,
                    "cantidad": 1,
                    "gastos": [
                      "G-0201"
                    ]
                  }
                ],
                "detalle": [
                  {
                    "id": "G-0101",
                    "fecha": "2026-11-29",
                    "categoria": "Peaje",
                    "cuenta": "CTA-6100",
                    "monto": 7800
                  },
                  {
                    "id": "G-0201",
                    "fecha": "2026-11-29",
                    "categoria": "Almuerzo",
                    "cuenta": "CTA-6110",
                    "monto": 9500
                  }
                ],
                "nota": "Solicitud ficticia de reposición, para revisión de Tesorería. No es un pago."
              },
              "id_ejecucion_n8n": "3630",
              "id_ejecucion_principal": "0047100e-3eec-40cd-a726-867ad3cb6eec",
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
