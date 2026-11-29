# Evidencia: MCP de fondos (Matías)

Corridas **LOCALES** del 2026-11-24.

| Archivo | Entrada | Ejecución observada | Resultado |
|---|---|---|---|
| `01-servidor-y-herramientas.txt` | `python -m src.mcp_fondos.servidor --listar`, y luego `consultar_fondo` con FR-020 y FR-999 | El cliente arranca el servidor MCP por stdio (igual que el agente), hace `initialize` y `list_tools` | Servidor `fondos-los-alerces` con una herramienta, `consultar_fondo`. FR-020 devuelve su fondo; FR-999 da un error claro de una línea, sin saldo inventado |
| `../react/01-veredicto-gs01.txt` | Caso GS-01 revisado por el ReAct con Gemini real | En la **vuelta 3 el modelo pide `consultar_fondo(FR-001)`** y la observación es la respuesta del servidor MCP | El saldo leído por MCP ($200.000) se usa en la revisión y queda en $192.200 después de aprobar |

## En Heroku, por `/chat` (2026-11-28)

| Archivo | Entrada | Ejecución observada | Resultado |
|---|---|---|---|
| `02-consultar-fondo-heroku.md` | `POST /chat` a `grupo05-tf-principal-seba` con el gasto GS-01 (fondo FR-001) | `id_ejecucion = 31d95d09-f9a6-4112-8eac-de979406484c`; `herramientas_usadas`: `buscar_politica`, **`consultar_fondo`**, `validar_gasto`, `emitir_veredicto` | **APROBAR / P02 / Peaje / CTA-6100**, `estado_final = "ok"`, 6,8 s. Antes del arreglo del #118 este paso fallaba en Heroku (`libpython3.12.so.1.0`) |
| `03-consultar-fondo-heroku-traza.md` (+ `.log.txt`) | Lo mismo, el 2026-11-29, con `MOSTRAR_TRAZAS=1` | `id_ejecucion = 227cd0a2-05d4-4ef0-8873-5a00e33cc90d`; el log de Heroku muestra la **observación de `consultar_fondo(FR-001)`** (saldo $200.000) y el **fondo antes y después** | **APROBAR / P02 / Peaje / CTA-6100**, `ok`, 6,8 s; el fondo baja de $200.000 a **$192.200** |

Cómo funciona: `src/principal/herramientas/consultar_fondo.py` es el cliente MCP (tiempo máximo 20 s);
el servidor está en `src/mcp_fondos/servidor.py`. Detalle en `src/mcp_fondos/README.md`.
