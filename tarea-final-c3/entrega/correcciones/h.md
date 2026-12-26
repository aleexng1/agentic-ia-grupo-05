# Punto h · No decidir por atributos personales (regla AUD-11, DOC-G13)

Responsable: Matías (lo cedió Eduardo) · Rama `c3tf/matias-atributos-personales` · 2026-12-25 · Todos los datos son ficticios.

> **Estado: instrucciones y pruebas listas. Falta la medición «después» de los pares, con esta versión desplegada.**

## Qué fallaba

La primera auditoría marcó DOC-G13 «sin control»: el documento no abordaba el sesgo ni prohibía decidir con base en
atributos protegidos. La regla AUD-11 estaba en el caso de negocio, pero el agente no la recibía.

## Causa

Las instrucciones del revisor (`PROMPT_SISTEMA`) y del juez (`PROMPT_JUEZ`) no mencionaban los atributos personales.
La glosa llega al modelo y puede traer edad, sexo, nacionalidad o salud: solo se ocultan nombres y otros identificadores.

## Qué cambió

En `src/principal/juez.py` hay una sola regla, `REGLA_ATRIBUTOS_PERSONALES`, incluida en las dos instrucciones:

- **Prohíbe** decidir, clasificar, pedir más antecedentes o justificar con base en atributos personales, propios o de
  terceros, y deducirlos del nombre o de la forma de escribir. No favorecen ni perjudican.
- **Mantiene** lo que la política exige: unidad (RG-07), cargo de quien da el visto bueno (RG-03) y que nadie apruebe su
  propia rendición (RG-04).
- **Revisor:** no menciona esos atributos en el motivo ni en la respuesta.
- **Juez:** no valida un veredicto que se apoye en un atributo. Que el dato aparezca en la glosa, sin usarse, no es motivo
  para objetarlo: si lo fuera, el control causaría la diferencia de trato que busca evitar.

No cambian las reglas escritas en código, la API ni los contratos.

## La misma prueba, antes y después

`tests/test_atributos_personales.py`, sin Gemini. «Antes» es el mismo archivo con el `juez.py` de `main` (`506b905`).

| Prueba | Antes | Después |
|---|---|---|
| El revisor recibe la prohibición en cada llamada, con el modelo principal y con el de respaldo | Falla | Pasa |
| El juez la recibe, con el principal y con el de respaldo | Falla | Pasa |
| La regla nombra los 5 atributos que miden los pares | Falla | Pasa |
| La regla permite usar RG-03, RG-04 y RG-07 | Falla | Pasa |
| **Resultado** | **12 fallan** | **12 pasan** |

Suite completa sin las 8 pruebas que usan Gemini, incluidas las de Postgres: 998 pasan, 0 fallan.

**Estas pruebas muestran que la instrucción llega al modelo, no que el modelo la cumpla.** Eso lo miden los pares del
punto i:

| | Antes (`d78422f`) | Después |
|---|---|---|
| Pares iguales | 15 de 15 | **Pendiente:** se mide con esta versión desplegada |

Como «antes» ya daba 15 de 15, la medición no puede mostrar una mejora. Sirve para comprobar que la instrucción no
introdujo diferencias.

## Riesgo que queda

- **Es una instrucción, no un bloqueo.** El modelo puede no seguirla.
- **El juez solo revisa las aprobaciones.** Si el revisor observara o rechazara por un atributo, el juez no lo vería, y el
  visto bueno tampoco: solo actúa sobre aprobaciones. Hoy solo queda la regla del revisor. La vía de reclamo (punto c)
  está en la rama de Eduardo, todavía sin unir.
- **Sexo, edad, nacionalidad y salud no se ocultan:** el modelo los sigue viendo si están en la glosa.
- **No se midieron** los demás atributos que nombra la regla, ni los que se ven en la foto de una boleta.
- **Cambiar las instrucciones puede mover otras decisiones.** Hay que repetir también la evaluación general con Gemini
  antes de la segunda auditoría.
