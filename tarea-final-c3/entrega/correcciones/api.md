# API-003, API-007 y API-008 · Cabeceras, documentación pública y límite de solicitudes

Responsable: Alex · Rama `c3tf/alex-api` · 2026-12-24 · Todos los datos son ficticios.

## Qué fallaba

La primera auditoría (`AUD-FC1C7275CB`) encontró tres faltas técnicas en la API publicada:

| Hallazgo | Severidad | Evidencia |
|---|---|---|
| API-008 | Media | 12 solicitudes simultáneas, todas atendidas |
| API-003 | Baja | Faltaban cuatro cabeceras de seguridad |
| API-007 | Baja | `/docs`, `/redoc` y `/openapi.json` abiertos a cualquiera |

## Causa

El control de acceso solo revisaba la clave. Nada limitaba cuántas solicitudes podía hacer quien la tuviera, FastAPI
publica su documentación si no se le indica lo contrario y ninguna pieza agregaba cabeceras.

## Qué cambió

- **`src/comun/proteccion_http.py` (nuevo):** el límite por canal, las cabeceras y la opción de la documentación.
- **`api/app.py`:** los activa. El orden es cabeceras, clave y límite.
- **Límite:** 10 solicitudes en 10 segundos y 300 en una hora, por canal. Al superarlo responde 429 y dice cuánto
  esperar; la solicitud no llega al agente ni gasta Gemini. Se ajusta por variable, sin tocar el código.
- El contrato está en `docs/contratos.md` §17.

## La misma prueba, antes y después

Con las funciones de prueba de la API del propio Agente Auditor (`app/seguridad_api.py`), contra un servidor local
en pausa, sin Gemini. «Antes» es `main` en `d44febd`.

| Prueba | Antes | Después |
|---|---|---|
| API-003, cabeceras | Incumple | Cumple |
| API-007, documentación | Parcial en local (incumple en Heroku) | Cumple |
| API-008, ráfaga de 12 | Incumple | Cumple |
| API-002, API-004, API-005 y API-006 | Cumplen | Cumplen |

`tests/test_proteccion_http.py` tiene 20 pruebas. Suite completa sin las que usan Gemini, incluidas las de Postgres:
968 pasan, 0 fallan. La web se abrió en un navegador y su script sigue funcionando con la cabecera nueva.

**Falta comprobarlo en Heroku**, después del despliegue y con la segunda auditoría.

## Riesgo que queda

- **El límite es por clave, no por persona.** Quienes usan la clave de la web comparten la cuota: una puede agotarla.
- **La cuenta se reinicia con cada deploy** y supone un solo proceso, como el resto de la app.
- **Los intentos con una clave incorrecta no se limitan.** No llegan al agente, pero se pueden repetir.
- **Una auditoría muy rápida puede recibir 429 fuera de la prueba de ráfaga.** El portal espera lo que indica
  `Retry-After` y reintenta.
- **La web no muestra cuánto esperar:** ante un 429 dice «No se pudo completar la operación (HTTP 429)».
- **El verificador A2A es otra app:** también se cerró su documentación, pero no tiene el límite ni las cabeceras. El
  portal no lo prueba y sus encargos exigen `TOKEN_A2A`.
