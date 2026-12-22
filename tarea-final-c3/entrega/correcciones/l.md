# Punto l · Pausa del agente

Responsable: Alex · Rama `c3tf/alex-pausa` · 2026-12-22 · Todos los datos son ficticios.

> Este PR no se une ni se despliega hasta que la primera auditoría esté guardada.

## Qué fallaba

El caso de negocio pide pausar el agente ante un hallazgo crítico, pero no existía cómo hacerlo. La única opción
era apagar la app completa, y entonces la persona veía un error de Heroku y no se podía consultar el registro.

## Causa

Ninguna parte del código revisaba si el agente debía estar detenido.

## Qué cambió

- **`src/comun/pausa.py` (nuevo):** lee la variable `AGENTE_PAUSADO` y define el mensaje para la persona.
- **`src/principal/grafo.py`:** `ejecutar` la revisa antes del router. Es el único punto por donde pasan `/chat`
  y la puerta del auditor.
- **En pausa** no se llama a Gemini, no cambia el fondo y no se registran veredictos. El mensaje deriva a Control
  de Gestión. `/health` y `/registro` siguen funcionando.
- **Un valor que no se reconoce también pausa:** es un freno de emergencia y, ante la duda, se detiene.
- Documentado en `docs/contratos.md` §14, `docs/despliegue.md` §5 y `.env.example`.

## La misma prueba, antes y después

`tests/test_pausa.py`, con `AGENTE_PAUSADO=1`. No usa Gemini: falla si algo llega al router, a la memoria o al grafo.
«Antes» es el mismo archivo sobre `src/principal/grafo.py` de `main` (`85ce090`).

| Prueba | Antes | Después |
|---|---|---|
| `/chat` con un gasto | Lo intenta procesar | No lo procesa; `/registro` muestra el mensaje de pausa |
| `/chat?esperar=true` | Lo intenta procesar | No lo procesa; responde el mensaje |
| `/v1/chat/completions` (portal) | Lo intenta procesar | No lo procesa; responde el mensaje |
| Pausar y reactivar | Responde siempre | Se detiene y vuelve a responder |
| **Resultado** | **4 fallan** | **Las 16 del archivo pasan** |

Las otras 12 pasan en los dos casos: valores de la variable, `/health` y la clave.

Para repetirlo, desde `tarea-final-c3/`:

```bash
python -m pytest tests/test_pausa.py
```

## Riesgo que queda

- **Falta probarla en Heroku.** Corresponde hacerlo al desplegar las correcciones, antes de la segunda auditoría.
- **Depende de alguien con acceso a Heroku** y de que se entere del problema: no se activa sola.
- **Las ejecuciones en curso** se cortan cuando Heroku reinicia. Una que ya estaba cerrando puede alcanzar a
  registrar su veredicto; conviene revisar los últimos veredictos después de pausar.
- **La tabla `ejecuciones` no distingue una pausa de otra falla previa al router:** las dos quedan como
  `sin_ruta` y `error`. Se distinguen en el log.
- **La pausa no guarda quién la activó ni por qué.** Heroku registra el cambio de la variable, no el motivo.
