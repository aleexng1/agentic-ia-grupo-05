# Punto f · Unir cada veredicto con su ejecución, modelo, versión y canal

Responsable: Sebastián. Rama `c3tf/sebastian-registro`. Regla del caso de negocio: **AUD-16** (cada decisión
se puede reconstruir). Fecha: 22 de diciembre de 2026.

## 1. Qué fallaba
- Con una fila de `veredictos` no se podía saber qué ejecución la produjo, qué modelo la propuso, con qué
  versión publicada ni por qué canal entró.
- Web, auditor y revisor usaban la misma clave, así que tampoco se podían distinguir.

## 2. Causa
- `registrar_veredicto` recibía solo el gasto y el veredicto. El `id_ejecucion` se quedaba en el grafo.
- El modelo usado se conocía solo como «principal» o «respaldo», y no se guardaba.
- La seguridad comparaba con una única clave, `API_KEY_SERVICIO`.

## 3. Qué cambió
- **`veredictos`** suma `id_ejecucion`, `modelo`, `version` y `canal`. **`ejecuciones`** suma `modelo`, `version`
  y `canal`. Se repiten porque las ejecuciones se guardarán 12 meses y los veredictos no se borran.
- **Migración:** solo agrega columnas. Las filas anteriores quedan vacías en ellas; no se inventa el dato.
- **Modelo:** el que propuso el veredicto, sea el principal o el de respaldo.
- **Una clave por canal:** `API_KEY_SERVICIO` (web), `API_KEY_AUDITOR` y `API_KEY_REVISOR`. El canal sale de la
  clave usada, no de lo que diga el mensaje.
- El contrato está en `docs/contratos.md`, §§2, 6, 7, 8 y 13.

## 4. La misma prueba, antes y después

`tests/test_trazabilidad.py`, con un Postgres local de prueba y sin Gemini. Es el mismo archivo en las dos corridas.

| Comprobación | Antes (`d78422f`) | Después |
|---|---|---|
| El canal sale de la clave, por `/chat` y por `/v1/chat/completions` | Falla | Pasa |
| El modo en segundo plano y el formato Bearer conservan el canal | Falla | Pasa |
| Se guarda el modelo que propuso, también si cae el principal | Falla | Pasa |
| Sin veredicto, se guarda el modelo del router | Falla | Pasa |
| Sin el dato de Heroku, la versión queda vacía | Falla | Pasa |
| `veredictos JOIN ejecuciones` devuelve la ejecución del veredicto | Falla | Pasa |
| Si el veredicto cambia, apunta a la ejecución nueva | Falla | Pasa |
| La migración conserva las filas viejas | Falla (no hay columnas) | Pasa |
| Una clave vacía o desconocida no abre ningún canal | Pasa | Pasa |
| **Total** | **14 fallan, 3 pasan** | **17 pasan** |

En Heroku, antes del cambio, la fila `MAN-02` (leída el 21/12/2026, solo lectura) tenía las 9 columnas originales y
ninguna de estas cuatro. **Falta la lectura posterior en Heroku:** se hará cuando se guarde la primera auditoría y se
despliegue.

Después de unir la pausa (punto l) se agregó una prueba más: una ejecución en pausa también guarda versión y canal.
Con ella son 18.

Para repetirla:
```bash
TEST_DATABASE_URL=<Postgres de prueba, nunca el de Heroku> python -m pytest tests/test_trazabilidad.py
```

## 5. Riesgo que queda
- **Hay una sola fila por gasto.** Si se reenvía, el veredicto nuevo reemplaza al anterior y a su ejecución. Lo
  corrige el punto k. Si el veredicto es idéntico, la fila conserva la primera ejecución.
- **La versión depende de Heroku.** Hay que activar `runtime-dyno-metadata` antes de desplegar; sin eso queda vacía.
- **El modelo del juez no se guarda.** Si el juez usó el respaldo y el revisor no, solo se nota en
  `estado_final = fallback`.
- **La clave identifica el canal, no limita rutas.** Si el portal sigue con la clave web, sus consultas quedarán
  como `web`: hay que ponerle `API_KEY_AUDITOR` antes de la re-auditoría.
- **Las filas anteriores no se pueden completar:** ese dato nunca se guardó.
