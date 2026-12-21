# 04 · Seguridad del webhook de n8n

Capturado el 2026-11-29T20:00:49-03:00 con `capturar.py seguridad`, directo contra `<N8N_WEBHOOK_URL>`.

El webhook usa la autenticación por cabecera de n8n con la credencial `c2tf-tesoreria-token`
(`Authorization: Bearer <TOKEN_A2A_N8N>`, distinto del `TOKEN_A2A` del verificador).

```json
[
  {
    "caso": "sin token",
    "codigo": 403,
    "respuesta": "Authorization data is wrong!"
  },
  {
    "caso": "token incorrecto",
    "codigo": 403,
    "respuesta": "Authorization data is wrong!"
  }
]
```

- n8n rechaza **antes de ejecutar el flujo**. Su autenticación por cabecera responde **403**
  («Authorization data is wrong!») tanto sin token como con uno incorrecto. El principal trata 401
  y 403 igual: `tipo_fallo = "rechazado"`, sin total.
- Ejecuciones nuevas del flujo después de los dos intentos (consultadas por la API, antes de pedir la ficha): **0**.

## La ficha (pública, GET)
```json
{
  "codigo": 200,
  "name": "Tesorería · reposición de fondos",
  "skills": [
    "solicitar_reposicion"
  ],
  "supportedInterfaces": [
    {
      "url": "<N8N_WEBHOOK_URL>",
      "protocolBinding": "JSONRPC",
      "protocolVersion": "1.0"
    }
  ]
}
```
