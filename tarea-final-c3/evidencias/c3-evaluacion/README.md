# Evaluación general del Curso 3 (golden set v1.0, 57 casos)

Responsable: Matías · 26 y 27 de diciembre de 2026 · Con Gemini real. Todos los datos son ficticios.

**Resultado: 56 de 57 casos correctos (98,2 %), contando las repeticiones. La primera corrida dio 51 de 57.**

| Corrida | Casos | Aciertos | Fallos | Errores | Informe |
|---|---|---|---|---|---|
| Primera, 26-12 21:39 | 57 | 51 | 1 | 5 | [informe-20261226T215645](informe-20261226T215645.md) |
| Repetición de los 6 sin acierto, 26-12 | 6 | 4 | 1 | 1 | [informe-20261226T220101](informe-20261226T220101.md) |
| R-04 con Neo4j recuperado, 27-12 | 1 | 1 | 0 | 0 | [informe-20261227T092419](informe-20261227T092419.md) |

El evaluador no cuenta los errores en su porcentaje, por eso el primer informe dice 98,1 % (51 de 52). Aquí se cuentan
sobre los 57.

## Casos sin acierto en la primera corrida

| Caso | Qué pasó | Al repetir |
|---|---|---|
| GS-07, GS-19, GS-22 y V-02 | El modelo principal llegó al límite de uso de Gemini y el de respaldo también falló. La corrida usó 2 s de pausa entre casos | Pasan, con 20 s de pausa |
| R-04 (tope de hotel para jefe de tienda) | Neo4j no respondía: la instancia gratuita estaba pausada. Falló dos veces | Pasa después de que Eduardo la reactivó. Responde $445.000 y cita P02 |
| GS-31 («Hola») | El router elige `consulta_politica` en vez de `fuera_de_alcance` | Falla igual. El grupo lo acepta como límite |

## Cómo se corrió

- En local, por `POST /chat`, con el verificador levantado y un Postgres vacío. No se usó Heroku: los casos tienen ids
  fijos y uno ya aprobado allá quedaría en «observar» ([k.md](../../entrega/correcciones/k.md)).
- Código de `14fbee4`. R-04 se repitió en `597c993`, que solo cambia documentos.
- Redis y Neo4j fueron los del grupo. n8n quedó desconectado: ningún caso pide una reposición.
- `gemini-3.5-flash-lite`, con `gemini-3.5-flash` de respaldo.

```bash
python -m evaluacion.evaluar --url http://127.0.0.1:<puerto> --pausa 20
```

## Límites

- Es una pasada por caso, y las respuestas de la IA pueden variar.
- Compara la ruta y, cuando el caso la trae, la decisión. No evalúa la redacción de la respuesta.
- **Neo4j puede volver a pausarse.** Mientras no responda, fallan las consultas de topes por cargo.
- Con uso seguido se puede llegar al límite de Gemini. Entonces algunas revisiones terminan en error, sin veredicto.
