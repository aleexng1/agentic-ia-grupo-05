# Evidencia: flujo adicional A2A con n8n (reposición de fondo)

Pauta: «Integren un flujo ejecutable en n8n que participe en un intercambio A2A y resuelva un caso
adicional. Prueba: encargo, ejecución en n8n y resultado utilizado.»

**El caso** (distinto de la verificación de boletas): «¿Cuánto hay que reponer al fondo FR-001?».
- El principal lee del registro de veredictos los gastos **aprobados** de FR-001.
- Le encarga por A2A al agente de Tesorería en n8n (`c2tf-tesoreria-a2a`) que arme la solicitud de
  reposición.
- Usa la respuesta en el chat, después de revisar que el total calce con lo que envió.

Contrato en `docs/contratos.md` §12. Capturado el 2026-11-29 con el principal **local**, un Postgres
de prueba y el n8n del grupo (VPS), con `capturar.py`. Antes se aprobaron por `/chat` GS-01 y GS-02
del golden set de c1 (`capturar.py aprobar`) para que el registro tuviera gastos reales.

| Archivo | Qué muestra | Pauta |
|---|---|---|
| [`01-encargo-a2a.md`](01-encargo-a2a.md) | El encargo JSON-RPC que recibió n8n (token como `***`), con el `id_ejecucion` del principal, y las filas del registro de donde salió | **Encargo** |
| [`02-ejecucion-n8n.md`](02-ejecucion-n8n.md) | La ejecución de n8n por su API: id `3630`, `success`, los 3 nodos que corrieron y la salida del nodo que arma la solicitud | **Ejecución en n8n** |
| [`03-respuesta-chat-y-registro.md`](03-respuesta-chat-y-registro.md) | La respuesta en `/chat` con la solicitud `REP-FR001-20261129-3630` ($17.300 en CTA-6100 y CTA-6110), `total_calza = true`, y la fila de `ejecuciones` con `ruta = reposicion_fondo` y `hubo_a2a = true` | **Resultado utilizado** |
| [`04-seguridad-webhook.md`](04-seguridad-webhook.md) | Sin token y con token incorrecto → 403, **0 ejecuciones** nuevas en n8n; la ficha pública | Seguridad del canal |
| [`05-falla-n8n.md`](05-falla-n8n.md) | n8n caído: `detail` «No se pudo generar la solicitud de reposición: …», sin total, `hubo_a2a = false` | Resiliencia **del flujo n8n** (no cuenta como resiliencia de la base) |
| [`06-heroku.md`](06-heroku.md) | **La misma reposición en Heroku (v33)**: `8042dfd9-…` por `/chat`, el encargo que llegó a n8n, la ejecución n8n `3633` (`success`) por su API y el resultado usado (`REP-FR001-…`, `total_calza = true`) | **Encargo, ejecución y resultado en producción** |

Las mismas situaciones, más el timeout y un total que no calza, se prueban sin red en
`tests/test_reposicion_fondo.py`. Las de Gemini se prueban en
`test_chat_con_gemini_elige_reposicion_y_usa_la_solicitud` y en la batería del router.

Los archivos no traen claves, tokens, el host de n8n ni IPs. `capturar.py` los tapa y se revisaron
con un escáner.
