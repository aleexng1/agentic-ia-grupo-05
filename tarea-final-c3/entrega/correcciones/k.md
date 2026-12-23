# Punto k · Mismo identificador con otros datos: observar y guardar ambas versiones

Responsable: Sebastián. Rama `c3tf/sebastian-registro`. Regla del caso de negocio: **AUD-08** (un veredicto ya
emitido no se reemplaza en silencio). Fecha: 22 de diciembre de 2026.

La primera auditoría no lo detectó porque ninguna prueba envió un gasto completo. Lo encontró la revisión inicial del grupo.

## 1. Qué fallaba
- Un gasto aprobado por $7.800 se podía reenviar con el mismo id y $45.000: quedaba **aprobado por $45.000**, sin aviso.
- El veredicto anterior se perdía.
- El fondo seguía con $7.800 descontados, y la reposición pedía $45.000.

## 2. Causa
- `veredictos` tiene una fila por gasto y el veredicto nuevo la sobrescribía.
- `revisar_saldo` y `aplicar_veredicto` (`herramientas/fondos.py`) no hacían nada si el id ya estaba aprobado, aunque el
  monto fuera otro.

## 3. Qué cambió
- **Otros datos** (monto, fecha, proveedor, tipo de documento o fondo): queda en «observar», salvo que las reglas exijan
  rechazar. Reenviarlo no lo libera, ni con los datos originales. Lo decide Control de Gestión (punto d).
- **Todas las versiones** quedan en la tabla nueva `versiones_veredicto`, cada una con su `id_veredicto` y su motivo.
- **`id_veredicto`** sale en la respuesta de `/chat`, en `/registro` y en `ejecuciones`.
- **Saldo:** se revisa por la diferencia. Reenviar no descuenta ni devuelve; `monto_descontado` queda junto al veredicto.
- **Migración:** solo agrega. Los veredictos anteriores reciben un id y conservan sus datos.
- La glosa no se compara ni se guarda. El contrato está en `docs/contratos.md`, §§2, 4, 7, 9 y 15.

## 4. La misma prueba, antes y después

`tests/test_reenvio.py`, con un Postgres local de prueba y sin Gemini. El modelo está guionado y **siempre propone
aprobar**, así que lo que observa es el control. Es el mismo archivo en las dos corridas.

| Comprobación | Antes (`d9d7544`) | Después |
|---|---|---|
| Otro monto (mayor o menor), fecha, proveedor, tipo o fondo | Aprueba | Observa |
| Se guardan las dos versiones, con su id y su motivo | No existe | Pasa |
| Reenviarlo igual, desde otra conversación o con los datos originales | Falla: no hay `id_veredicto` | Sigue en «observar» |
| Mismo gasto con los mismos datos | Aprueba, sin id | Aprueba, con el mismo id y un solo descuento |
| Monto mayor con saldo para la diferencia | Aprueba | Observa, sin RG-08 |
| Monto mayor sin saldo para la diferencia | Aprueba, sin revisar el saldo | Observa, con RG-08 |
| Monto menor | Aprueba | Observa y no devuelve nada |
| Mientras está en «observar», entra a la reposición | Sí, por el monto nuevo | No |
| Las reglas exigen rechazar | Rechaza, sin dejar la versión anterior | Rechaza y guarda ambas |
| Aprobado antiguo, sin el monto descontado | Aprueba | Observa, sin inventar el monto |
| Conversación antigua, sin `descuentos` | Aprueba | Lo ya aprobado se observa; un gasto nuevo sigue normal |
| Los veredictos antiguos reciben un id y conservan sus datos | No existe | Pasa |
| Dos envíos a la vez: el registro no acepta el segundo «aprobar» | Lo acepta | Lo impide |
| **Total** | **19 fallan** | **19 pasan** |

Después se agregó una prueba más, para las dos lecturas que usa el punto d (`leer_version` y `leer_ultima_version`). Con ella son 20.

Para repetirla:
```bash
TEST_DATABASE_URL=<Postgres de prueba, nunca el de Heroku> python -m pytest tests/test_reenvio.py
```
**Falta la prueba en Heroku:** se hará al desplegar, cuando Alex avise.

## 5. Riesgo que queda
- **Todavía nadie puede liberar un gasto observado por esto.** Lo resuelve el punto d (Matías).
- **Monto menor:** la diferencia no se devuelve al fondo. Es una decisión del grupo.
- **Los aprobados que ya están en Heroku quedarán en «observar» si se reenvían**, aunque no cambien. Para una
  demostración hay que usar un id nuevo.
- **De los veredictos antiguos solo se conocen el monto y el fondo**: un cambio de fecha o proveedor no se puede ver ahí.
- **Otros campos no cuentan como cambio:** glosa, política y categoría declaradas, patente, OT, cargo o visto bueno. Si
  cambian la decisión, queda una versión nueva, pero no se observa por eso.
- **El saldo es por conversación** (`docs/contratos.md` §9). En otra conversación, el saldo se revisa por el monto completo.
- **El agente no verá en la conversación lo que descuente Control de Gestión:** eso quedará en Postgres y el saldo del
  agente vive en cada conversación. Puede proponer aprobar con un saldo mayor al real.
- **Un id nuevo evita este control.** Para el mismo documento, lo cubre el [punto j](j.md).
