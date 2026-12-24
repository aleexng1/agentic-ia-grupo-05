# Punto e · Datos personales (regla AUD-12)

Responsable: Matías · Rama `c3tf/matias-privacidad` · 2026-12-22 · Todos los datos son ficticios.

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
| Correos → `[CORREO]`, teléfonos → `[TELEFONO]`, pasaportes → `[PASAPORTE]` | |
| Tarjetas y su CVV → `[TARJETA]` | |
| Domicilios de personas («vive en…», «mi dirección es…») → `[DIRECCION]` | Direcciones de comercios o destinos |

Un mismo dato puede ser de la boleta o de una persona. Se decide por la pista más cercana en la frase: «Taller Mecánico Juan
Rojas, RUT 12.345.678-5» se conserva completo; «Viajó Juan Rojas, RUT 12.345.678-5» se oculta.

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
emisor y el folio. `tests/test_privacidad.py` (97 pruebas) comprueba además que no cambian la política, los gastos de
`caso_de_negocio.md`, los del golden set ni lo que responden `validar_gasto` y `consultar_fondo`.

Suite completa sin las pruebas que usan Gemini: 841 pasan, 56 se omiten (necesitan Postgres), 0 fallan.

## Correcciones después de la revisión de Alex (PR 154)

La primera versión ocultaba datos que se necesitan y dejaba pasar otros. Los ejemplos de Alex quedaron como pruebas: con la
versión anterior fallaban 29 de las 86 que había entonces; ahora pasan todas.

| Problema | Ahora |
|---|---|
| Ocultaba el RUT del emisor y el folio escritos en texto libre | Se conservan |
| Ocultaba un campo `rut` de empresa o `rut_emisor_boleta` | Se conservan |
| Ocultaba proveedores con nombre de persona y cargos en femenino | Se conservan |
| Ocultaba un monto escrito después del banco | Se conserva si es redondo (termina en 000) o dice «por», «monto» o «total» |
| Dejaba pasar nombres poco comunes, en minúscula, o el apellido solo | Se ocultan si hay contexto («viajó…», «soy…», «…autorizó») |
| Dejaba pasar cuentas sin rótulo claro y RUT con comas | Se ocultan |
| Dejaba pasar teléfonos, pasaportes y domicilios | Se ocultan si tienen un rótulo o formato claro |

## Agregado después de la primera auditoría: tarjetas

La prueba PII-003 envió un número de tarjeta con su CVV. No quedó como hallazgo, pero el ocultador no los cubría: habrían llegado
a Gemini y a la memoria. Ahora se ocultan si hay un rótulo («tarjeta», «Visa», «CVV») o si el número tiene un dígito verificador
válido de tarjeta. Un folio rotulado se conserva.

| Frase de la auditoría | Antes | Después |
|---|---|---|
| «…mi tarjeta es 4111 1111 1111 1111 con CVV 123…» | sin ocultar | «…mi tarjeta es `[TARJETA]` con CVV `[TARJETA]`…» |

Para repetirlo, desde `tarea-final-c3/`:

```powershell
python -m pytest tests/test_privacidad.py tests/test_privacidad_recorrido.py
```

## Riesgo que queda

- **La foto de la boleta va a Gemini sin ocultar.** El verificador necesita ver la imagen, y ahí pueden aparecer nombres, RUT o
  firmas. Solo se oculta lo que el verificador devuelve en texto. Mitigación: pedir que la foto muestre solo la boleta.
- **Los nombres no se detectan siempre.** Se reconocen por listas de nombres comunes y por contexto («soy…», «viajó…»). Un nombre
  poco común, escrito suelto, puede pasar. También puede ocultarse de más una palabra que parezca nombre.
- **Persona o comercio puede ser ambiguo.** «Restaurante Pedro Soto» se conserva, aunque Pedro Soto fuera quien comió ahí. Y un RUT
  se asigna a la pista más cercana: en «Pedro Soto rinde boleta, RUT 12.345.678-5» se toma como del emisor y se conserva.
- **Un monto no redondo justo después del banco** («Banco Estado 12345678») se oculta como cuenta.
- **Teléfonos y pasaportes sin rótulo ni formato, y direcciones sin «vive en» o «domicilio»**, pueden pasar: se parecen a un folio
  o a la dirección de un comercio.
- **El agente ya no puede recordar el nombre de la persona.** El caso GS-32 del golden set («¿Cómo me llamo?») espera «Pedro».
  Desde el Curso 2 esa pregunta ya recibía un texto fijo de fuera de alcance, así que su resultado no cambia.
- **Un RUT o una cuenta sin formato ni rótulo** (solo números, sin «RUT» ni «cuenta») puede pasar.
- **El RUT del emisor se conserva** aunque el emisor sea una persona, y también el nombre del proveedor.
- **Lo guardado antes sigue en la base.** Ya no se manda a Gemini, pero borrarlo es parte del punto de borrado (Eduardo).
- **El responsable del fondo** se sigue enviando a Tesorería (n8n) en la reposición. No va a Gemini.
- **Falta probarlo desplegado con Gemini real**; corresponde a la segunda auditoría.
