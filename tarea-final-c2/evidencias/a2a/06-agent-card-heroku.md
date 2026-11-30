# A2A · la Agent Card del verificador (Heroku)

Capturada el 2026-11-30T19:33:16-03:00 con `GET <URL del verificador>/.well-known/agent-card.json`: pública, sin clave ni
token, y sin llamar al modelo. **La URL del verificador no se publica en el repositorio**: se entrega a
los profesores por correo, junto con la clave `X-API-Key`. Aquí va reemplazada.

- HTTP **200** · `Content-Type: application/json`
- La interfaz publicada es la URL pública del verificador, no una local: **True**
  (se comparó sin escribirla).

```json
{
  "name": "Verificador de boletas",
  "description": "Lee la imagen de una boleta o factura de Comercial Los Alerces SpA (empresa ficticia) y compara monto, fecha, RUT del emisor, folio y categoría con lo declarado en la rendición.",
  "supportedInterfaces": [
    {
      "url": "<URL del verificador: se entrega a los profesores por correo>",
      "protocolBinding": "JSONRPC",
      "protocolVersion": "1.0"
    }
  ],
  "version": "1.0.0",
  "capabilities": {
    "streaming": false
  },
  "defaultInputModes": [
    "image/png",
    "image/jpeg",
    "image/webp",
    "application/json"
  ],
  "defaultOutputModes": [
    "application/json"
  ],
  "skills": [
    {
      "id": "verificar_boleta",
      "name": "Verificar boleta",
      "description": "Recibe la imagen (FilePart) y los datos declarados (DataPart) y responde qué leyó, si cuadra cada campo y con qué confianza. Formato en docs/contratos.md.",
      "tags": [
        "verificar_boleta"
      ],
      "examples": [
        "Boleta adjunta; declarado: monto 45000, fecha 2026-10-02, folio 000123."
      ],
      "inputModes": [
        "image/png",
        "image/jpeg",
        "image/webp",
        "application/json"
      ],
      "outputModes": [
        "application/json"
      ]
    }
  ]
}
```

**Qué muestra:** el verificador se presenta como un agente A2A propio, con la skill `verificar_boleta`,
el protocolo JSON-RPC de A2A 1.0 y los tipos de entrada que acepta (imágenes y JSON). El principal lee
esta ficha antes de cada encargo (`src/comun/cliente_a2a.py`), y el canal se protege con
`Authorization: Bearer <TOKEN_A2A>` ([seguridad-token-a2a.md](seguridad-token-a2a.md)). Formato en
[contratos §5](../../docs/contratos.md).
