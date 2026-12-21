# 05 · Falla controlada: Tesorería (n8n) no responde

Capturado el 2026-11-29T20:02:15-03:00 con `capturar.py falla caido`: el principal apuntó `N8N_WEBHOOK_URL` a un puerto local sin nadie escuchando (n8n caído).
Misma pregunta: «¿Cuánto hay que reponer al fondo FR-001?».

- `id_ejecucion`: **`6c4065d4-c652-492e-a441-0594b4f40b00`** · `estado`: **`error`**

## `detail` de GET /registro
```text
No se pudo generar la solicitud de reposición: no hay conexión con el agente de Tesorería (¿n8n está arriba y N8N_WEBHOOK_URL es correcta?). No hay total que informar. (id_ejecucion: 6c4065d4-c652-492e-a441-0594b4f40b00)
```

## Lo que se respondió y registró (sin total inventado)
```json
{
  "respuesta": "No se pudo generar la solicitud de reposición: no hay conexión con el agente de Tesorería (¿n8n está arriba y N8N_WEBHOOK_URL es correcta?). No hay total que informar.",
  "estado_final": "error",
  "hubo_a2a": false,
  "herramientas_usadas": [
    "leer_registro_veredictos",
    "delegar_tesoreria"
  ],
  "reposicion": {
    "id_fondo": "FR-001",
    "estado": "error",
    "solicitud": null,
    "motivo": "no hay conexión con el agente de Tesorería (¿n8n está arriba y N8N_WEBHOOK_URL es correcta?)",
    "tipo_fallo": "sin_conexion",
    "enviado": {
      "cantidad_gastos": 2,
      "total_enviado": 17300
    }
  }
}
```
## Fila de `ejecuciones`
```json
{
  "id_ejecucion": "6c4065d4-c652-492e-a441-0594b4f40b00",
  "fecha": "2026-11-29 23:02:12.031181+00:00",
  "ruta": "reposicion_fondo",
  "pasos": 0,
  "herramientas_usadas": [
    "leer_registro_veredictos",
    "delegar_tesoreria"
  ],
  "hubo_a2a": false,
  "estado_final": "error",
  "duracion_ms": 1589
}
```
## Log del principal
```text
2026-11-29 20:02:12 INFO    [tarea_final] chat · 6c4065d4-c652-492e-a441-0594b4f40b00 · aceptado en segundo plano (tope 90 s)
INFO:     127.0.0.1:52640 - "GET /registro/6c4065d4-c652-492e-a441-0594b4f40b00 HTTP/1.1" 200 OK
2026-11-29 20:02:13 INFO    [tarea_final] a2a · encargo → tesorería (n8n) · fondo FR-001 · 2 gasto(s) · tiempo límite 15 s
2026-11-29 20:02:13 WARNING [tarea_final] a2a · tesorería (n8n) no disponible · sin_conexion · no hay conexión con el agente de Tesorería (¿n8n está arriba y N8N_WEBHOOK_URL es correcta?)
2026-11-29 20:02:13 INFO    [tarea_final] ejecución 6c4065d4-c652-492e-a441-0594b4f40b00 · ruta=reposicion_fondo · estado=error · 1589 ms · a2a=False · herramientas=leer_registro_veredictos,delegar_tesoreria
2026-11-29 20:02:13 INFO    [tarea_final] chat · 6c4065d4-c652-492e-a441-0594b4f40b00 · «¿Cuánto hay que reponer al fondo FR-001?» → reposicion_fondo
INFO:     127.0.0.1:52640 - "GET /registro/6c4065d4-c652-492e-a441-0594b4f40b00 HTTP/1.1" 200 OK
```
