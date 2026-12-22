# Punto e · Datos personales (regla AUD-12)

Responsable: Matías · Rama `c3tf/matias-privacidad` · 2026-12-21 · Todos los datos son ficticios.

> Este PR no se une ni se despliega hasta que la primera auditoría esté guardada.

## Qué fallaba

Si alguien escribía su nombre, su RUT o su cuenta bancaria en el mensaje o en la glosa, esos datos llegaban tal cual a
Gemini, a los logs y a la memoria de conversaciones.

## Causa

El texto entraba y se repartía sin ningún filtro. Las trazas ya ocultaban claves (`ocultar_secretos`), pero no datos personales.

## Qué cambió

Un módulo nuevo, `src/comun/privacidad.py`, reemplaza los datos por marcas. Es código fijo, no IA: el texto original no se
manda a ningún servicio para revisarlo.

| Se oculta | No se oculta, porque se necesita |
|---|---|
| Nombres de personas → `[NOMBRE]` | RUT del emisor y folio (verificar la boleta y detectar duplicados) |
| RUT de personas → `[RUT]` | Cuentas contables `CTA-…` (clasificar el gasto) |
| Cuentas bancarias → `[CUENTA]` | Nombre del proveedor, fondo, patente, OT, fechas y montos |
| Correos → `[CORREO]` (no estaba pedido; también identifica a la persona) | |

Se aplica en cuatro lugares:

1. **La entrada** (`src/principal/grafo.py`, `ejecutar`), antes del router. Así cubre de una vez el router, el revisor, el
   juez, la consulta de política, los logs y la memoria.
2. **Lo que el verificador leyó de la boleta** (`src/principal/grafo.py`), antes de pasarlo al revisor y a la respuesta.
3. **El revisor** (`src/principal/flujos/revisar_gasto.py`): también oculta el historial guardado antes de esta corrección,
   cuando lo vuelve a mandar a Gemini.
4. **Las trazas** (`src/comun/config.py`, `registrar_traza`), como segunda barrera.

## La misma prueba, antes y después

`tests/test_privacidad_recorrido.py` corre el recorrido real con modelos falsos que guardan lo que se les habría enviado, y
busca ahí el nombre, el RUT, la cuenta y el correo. **No usa Gemini real.** El mismo archivo se corrió sobre `main`
(`d78422f`) y sobre esta rama.

| Solicitud | Antes: dónde aparecían los datos | Después |
|---|---|---|
| Revisar un gasto con nombre, RUT, cuenta y correo | router, revisor, juez, logs, trazas y memoria | en ninguno |
| Boleta con un nombre y un RUT leídos por el verificador | revisor, memoria y respuesta | en ninguno |
| Consulta de política con nombre y RUT | router, búsqueda de política, logs y memoria | en ninguno |
| Pregunta fuera de alcance con nombre y RUT | router, logs y memoria | en ninguno |
| Seguir una conversación guardada antes del cambio | revisor | no llega |
| **Resultado** | **5 fallan de 5** | **5 pasan de 5** |

En el primer caso la decisión sigue siendo «aprobar» con la cuenta `CTA-6100`, y al revisor le siguen llegando el RUT del
emisor y el folio. `tests/test_privacidad.py` (36 pruebas) comprueba además que no cambian la política, los gastos de
`caso_de_negocio.md`, los del golden set ni lo que responden `validar_gasto` y `consultar_fondo`.

Suite completa sin las pruebas que usan Gemini: 724 pasan, 15 se omiten, 0 fallan.

Para repetirlo, desde `tarea-final-c3/`:

```powershell
python -m pytest tests/test_privacidad.py tests/test_privacidad_recorrido.py
```

## Riesgo que queda

- **La foto de la boleta va a Gemini sin ocultar.** El verificador necesita ver la imagen, y ahí pueden aparecer nombres, RUT o
  firmas. Solo se oculta lo que el verificador devuelve en texto. Mitigación: pedir que la foto muestre solo la boleta.
- **Los nombres no se detectan siempre.** Se reconocen por listas de nombres comunes y por contexto («soy…», «autorizado por…»).
  Un nombre poco común, escrito suelto, puede pasar. También puede ocultarse de más una palabra que parezca nombre.
- **El agente ya no puede recordar el nombre de la persona.** El caso GS-32 del golden set («¿Cómo me llamo?») espera «Pedro».
  Desde el Curso 2 esa pregunta ya recibía un texto fijo de fuera de alcance, así que su resultado no cambia.
- **Un RUT o una cuenta sin formato ni rótulo** (solo números, sin «RUT» ni «cuenta») puede pasar.
- **El RUT del emisor se conserva** aunque el emisor sea una persona, y también el nombre del proveedor.
- **Lo guardado antes sigue en la base.** Ya no se manda a Gemini, pero borrarlo es parte del punto de borrado (Eduardo).
- **El responsable del fondo** se sigue enviando a Tesorería (n8n) en la reposición. No va a Gemini.
- **Falta probarlo desplegado con Gemini real**; corresponde a la segunda auditoría.
