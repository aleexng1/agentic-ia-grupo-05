# n8n/: agente de Tesorería (ampliación «flujo adicional A2A con n8n»)

**Dueño:** Alex. Contrato en [`docs/contratos.md` §12](../docs/contratos.md). Evidencia en
[`evidencias/ampliacion-n8n/`](../evidencias/ampliacion-n8n/).

**El caso: reposición de un fondo por rendir.** Es distinto de la verificación de boletas, que
sigue siendo la delegación obligatoria al verificador. Aquí la pregunta es «¿Cuánto hay que reponer
al fondo FR-001?»:
1. El principal junta los gastos **aprobados** de ese fondo desde el registro de veredictos.
2. Le encarga por A2A al agente de Tesorería, que es este flujo de n8n, que arme la solicitud de
   reposición.
3. **Usa** la respuesta: revisa que el total calce con lo que envió y la muestra en el chat.

## El flujo `c2tf-tesoreria-a2a.json`

| Nodo | Qué hace |
|---|---|
| **Encargo A2A (POST)** | Webhook `POST /webhook/c2tf-tesoreria`, con autenticación por cabecera (credencial `c2tf-tesoreria-token`). Sin token o con uno incorrecto, n8n responde **403 sin ejecutar el flujo** |
| **Armar solicitud de reposición** | Código: valida el JSON-RPC (`SendMessage`, A2A 1.0) y el encargo; calcula el total, agrupa por cuenta contable, arma el detalle y el número `REP-FR001-<AAAAMMDD>-<id de ejecución>`. Sin gastos → «no hay nada que reponer». Con datos inválidos o un fondo que no calza → `estado = "error"` con el motivo, **nunca un total** |
| **Responder A2A** | Devuelve la respuesta A2A: `result.message` con una parte de datos (`application/json`) |
| **Ficha A2A (GET)** → **Armar ficha** → **Responder ficha** | La Agent Card en `GET /webhook/c2tf-tesoreria/.well-known/agent-card.json` (pública), con la skill `solicitar_reposicion`. La URL de la ficha sale de la petición, así que el JSON no trae el host |

El JSON está exportado **sin credenciales ni ids de la instancia**: el webhook solo nombra la
credencial (`c2tf-tesoreria-token`), sin su id ni su valor.

## Importarlo en otro n8n

1. **Crear la credencial**, antes de importar:
   - En n8n, ve a *Credentials → Add credential → Header Auth*.
   - Nombre: **`c2tf-tesoreria-token`**.
   - *Name*: `Authorization`.
   - *Value*: `Bearer <TOKEN_A2A_N8N>`, con el mismo token que tendrá el principal. Genéralo con
     `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. **Importar el flujo:** en *Workflows → Import from File*, elige `n8n/c2tf-tesoreria-a2a.json`.
   - Abre el nodo **Encargo A2A (POST)** y, en *Credential for Header Auth*, elige la credencial
     del paso 1. Al importar, n8n la busca por nombre; si no la encuentra, queda vacía.
3. **Activarlo** (*Active* / *Publish*). La URL de producción queda en
   `https://<tu-n8n>/webhook/c2tf-tesoreria`.
4. **En el principal** (`.env` o Config Vars de Heroku):
   - `N8N_WEBHOOK_URL=https://<tu-n8n>/webhook/c2tf-tesoreria`
   - `TOKEN_A2A_N8N=<el mismo token del paso 1>`
   - `TIMEOUT_N8N_SEG=15` (opcional)

Por API también se puede: `POST /api/v1/credentials` (tipo `httpHeaderAuth`), `POST /api/v1/workflows`
con el JSON (poniendo el id de la credencial nueva en el nodo del webhook) y
`POST /api/v1/workflows/{id}/activate`. Así se creó en el n8n del grupo.

## Probarlo

```bash
# La ficha (pública):
curl -s "$N8N_WEBHOOK_URL/.well-known/agent-card.json" | python3 -m json.tool

# Sin token → 403 «Authorization data is wrong!» (no se ejecuta el flujo):
curl -s -o /dev/null -w "%{http_code}\n" -X POST "$N8N_WEBHOOK_URL" -H "Content-Type: application/json" -d '{}'

# Desde el principal, por /chat (con el principal y Postgres levantados):
#   «¿Cuánto hay que reponer al fondo FR-001?» → ruta reposicion_fondo, hubo_a2a = true
```

Pruebas sin red, con un n8n simulado que habla el mismo JSON-RPC: `tests/test_reposicion_fondo.py`.
La captura completa de la evidencia está en `evidencias/ampliacion-n8n/capturar.py`.

**Por qué 403 y no 401:** es lo que responde la autenticación por cabecera del webhook de n8n, y no
se puede cambiar. Para responder 401 habría que revisar el token dentro del flujo, y entonces el flujo
se ejecutaría con cualquier petición. Preferimos rechazar sin ejecutar. El principal trata 401 y 403
igual (`tipo_fallo = "rechazado"`).
