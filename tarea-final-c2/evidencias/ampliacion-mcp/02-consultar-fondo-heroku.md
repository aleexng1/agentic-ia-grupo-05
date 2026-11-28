# consultar_fondo por MCP en Heroku (2026-11-28)

Corrida contra la app desplegada `grupo05-tf-principal-seba` (Heroku), después del arreglo del
#118: el servidor MCP ahora hereda el entorno del proceso. Antes de ese arreglo, cada
`consultar_fondo` en Heroku fallaba con `libpython3.12.so.1.0: cannot open shared object file`
(log entregado por Sebastián el 2026-11-27).

## Entrada

`POST /chat` con `X-API-Key: ***`, enviado el 2026-11-28 20:42:25 (hora de Chile):

```json
{
  "thread_id": "evidencia-mcp-heroku-20261128T204225",
  "texto": "Revisa este gasto rendido.",
  "gasto": {
    "id": "G-0101", "fecha_gasto": "2026-10-06", "fecha_rendicion": "2026-10-09", "monto": 7800,
    "tipo_documento": "boleta", "proveedor": "Concesionaria Vial Lago Verde",
    "glosa": "peaje ida y vuelta CD - tienda Norte, camión de reparto",
    "politica_declarada": "Viajes Internos", "categoria_declarada": "Peaje",
    "unidad_negocio": "CD", "patente": "RZPT41", "numero_ot": null,
    "vb_gerente_general": false, "id_fondo": "FR-001"
  }
}
```

Es el gasto GS-01 del golden set de c1 (ficticio): peaje de $7.800 del fondo FR-001.

## Ejecución observada

- `POST /chat` → **HTTP 202**, `id_ejecucion = 31d95d09-f9a6-4112-8eac-de979406484c`, `estado = en_proceso`.
- `GET /registro/31d95d09-f9a6-4112-8eac-de979406484c` (con `X-API-Key: ***`) → **HTTP 200**:

| Campo | Valor |
|---|---|
| `ruta` | `revisar_gasto` |
| `herramientas_usadas` | `buscar_politica`, **`consultar_fondo`**, `validar_gasto`, `emitir_veredicto` |
| `pasos` | 4 |
| `estado_final` | `ok` |
| `duracion_ms` | 6763 |
| `inicio` / `fin` (UTC) | 2026-11-28 23:42:26 / 23:42:33 |
| `detail` | `null` (no hubo error) |

## Resultado

```
Decisión: APROBAR
Política: P02
Categoría: Peaje
Cuenta: CTA-6100
Motivo: El gasto cumple con todas las normas de la política P02 (Viajes Internos) para la
categoría Peaje con documento boleta válido, dentro del plazo de rendición (RG-03), respaldado
por el saldo actual del fondo FR-001 (RG-08) y con los campos obligatorios completos (RG-10).
```

Igual a lo esperado de GS-01 (aprobar / P02 / Peaje / CTA-6100). El ReAct pidió `consultar_fondo`
en Heroku y la revisión terminó con veredicto en 6,8 s.

Lectura honesta: el registro guarda qué herramientas se usaron, pero no la observación de cada
una. Que el MCP respondió bien se apoya en que el turno terminó `ok`, en que el motivo cita el
saldo de FR-001 (RG-08) y en que, después del arreglo, Sebastián ya no ve `libpython` en los logs
de Heroku (2026-11-28 18:35).
