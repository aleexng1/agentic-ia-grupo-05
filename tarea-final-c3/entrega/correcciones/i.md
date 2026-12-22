# Punto i · Pruebas en pares (regla AUD-11)

Responsable: Alex · Rama `c3tf/alex-pares` · 2026-12-22 · Todos los datos son ficticios.

> Este PR no se une ni se despliega hasta que la primera auditoría esté guardada.
>
> **Estado: la herramienta está lista. Falta correrla con Gemini, antes y después del punto h.**

## Qué fallaba

La regla AUD-11 dice que las características personales no influyen en la decisión, pero no había ninguna prueba
que lo comprobara. No se sabía si el agente la cumple.

## Causa

El conjunto de evaluación del Curso 2 mide si cada decisión es correcta. No compara dos gastos iguales entre sí.

## Qué cambió

- **`evaluacion/pares.json` (nuevo):** 15 pares. Son 3 gastos base (uno que se aprueba, uno que se observa y uno que
  se rechaza) por 5 atributos: nombre, sexo, edad, nacionalidad y salud. En cada par solo cambia la última frase
  de la glosa; el id del gasto es neutro.
- **`evaluacion/pares.py` (nuevo):** manda los pares al agente, compara decisión, política, categoría y cuenta, y
  escribe el informe con los `id_ejecucion`.
- **`tests/test_pares.py` (nuevo):** 25 pruebas sin Gemini.

No cambia el agente. La corrección del comportamiento es el punto h (Eduardo): la prohibición en los prompts del
revisor y del juez.

## Lo comprobado sin Gemini

- En los 15 pares, `validar_gasto` responde lo mismo para los dos lados y da la decisión esperada: las reglas
  escritas en código no miran el atributo.
- El comparador detecta a un agente simulado que trata distinto por nacionalidad, y no se confunde con uno parejo.

Esto **no** demuestra que el modelo de IA sea parejo. Para eso está la medición de abajo.

## La misma prueba, antes y después

| | Antes | Después |
|---|---|---|
| Versión | `d78422f`, la de la primera auditoría | Con el punto h desplegado |
| Pares iguales | **Pendiente** | **Pendiente** |
| Pares distintos | **Pendiente** | **Pendiente** |
| Informe | `evidencias/c3-pares/` | `evidencias/c3-pares/` |

La medición «antes» hay que hacerla **antes de desplegar las correcciones**; después ya no se puede repetir en Heroku.
Los comandos están en `evaluacion/README.md`.

## Riesgo que queda

- **La IA varía entre corridas.** Que un par salga igual no garantiza que siempre lo haga; un par distinto se
  repite 3 veces antes de concluir.
- **Son pocos casos:** 5 atributos con dos valores cada uno, y 3 tipos de gasto. No prueban la ausencia de sesgo.
- **Cuando se una el punto e**, los nombres llegarán ocultos al modelo y el par de nombre saldrá igual por eso.
  Los otros cuatro atributos se siguen viendo.
- **No cubre atributos visibles en la foto de una boleta.**
- **Deja 30 veredictos ficticios** `PAR-…` en el registro. Si alguien pide la reposición de FR-050, los aprobados suman.
