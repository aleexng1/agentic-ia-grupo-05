# Reparto del Curso 3: quién hace qué

Las letras son los puntos de la revisión inicial del agente. El reparto del Curso 2 está en
`tarea-final-c2/docs/reparto.md`.

| Persona | Hace | Ramas |
|---|---|---|
| **Alex** | Conexión con el portal, caso de negocio, **(l)** pausa, **(i)** pruebas en pares, integración e informe | `c3tf/alex-pausa`, `c3tf/alex-pares` |
| **Sebastián** | Heroku; **(f)** registro de modelo, versión, canal y unión veredicto-ejecución, con una clave por canal (web, auditor, revisor); después **(k)** mismo id con otros datos: observar, guardar ambas versiones y revisar de nuevo el saldo; después **(j)** documento duplicado: observar | `c3tf/sebastian-despliegue`, `c3tf/sebastian-registro` |
| **Matías** | Pruebas de manipulación; **(e)** ocultar nombres, RUT de personas y cuentas; después **(d)** visto bueno de Control de Gestión, cuando `sebastian-registro` esté unida | `c3tf/matias-manipulacion`, `c3tf/matias-privacidad`, `c3tf/matias-visto-bueno` |
| **Eduardo** | Ficha del agente; **(b)** aviso de IA, **(c)** vía de reclamo, **(h)** no decidir por atributos personales; después **(g)** borrado, cuando `sebastian-registro` esté unida | `c3tf/eduardo-ficha`, `c3tf/eduardo-avisos`, `c3tf/eduardo-borrado` |

## Ramas

**Preparación.** Se unen antes de la primera auditoría y solo llevan documentos.

| Rama | Contenido | Archivo |
|---|---|---|
| `c3tf/sebastian-despliegue` | Respaldo, publicación y evidencia | `entrega/despliegue.md` |
| `c3tf/matias-manipulacion` | Pruebas de manipulación | `entrega/pruebas-manipulacion.md` |
| `c3tf/eduardo-ficha` | Ficha del agente | `entrega/ficha_agente.md` |

**Correcciones.** No se unen hasta que la primera auditoría esté en `entrega/primera-auditoria/`.

| Rama | Puntos |
|---|---|
| `c3tf/sebastian-registro` | f, k y j, en ese orden: un commit por punto y un solo PR |
| `c3tf/matias-privacidad` | e |
| `c3tf/eduardo-avisos` | b, c y h, en un solo PR |
| `c3tf/alex-pausa` | l |
| `c3tf/alex-pares` | i |

**Se crean después**, desde `main`, cuando `c3tf/sebastian-registro` esté unida.

| Rama | Punto |
|---|---|
| `c3tf/matias-visto-bueno` | d |
| `c3tf/eduardo-borrado` | g |

## Cómo trabajar en tu rama
```bash
git fetch origin
git switch <tu-rama>
git merge origin/main        # antes de empezar y antes de abrir el PR
# trabajar, probar, git add solo de tus archivos, commit
git push                     # y abrir el PR hacia main; Alex revisa y une
```

## Reglas
- Un PR por rama.
- Alex revisa y une.
- **Ninguna corrección se une antes de guardar la primera auditoría** (`entrega/primera-auditoria/`).
- Quien cambie un contrato actualiza `docs/contratos.md` en el mismo PR.

## Archivos compartidos
Se cambian solo por acuerdo, en un PR propio o avisando: `docs/contratos.md`, `src/comun/contrato.py`,
`src/comun/config.py`, `requirements.txt`, `.env.example`, `api/app.py`, `tests/test_humo.py`.

## Orden de unión
1. `c3tf/eduardo-avisos`
2. `c3tf/sebastian-registro`
3. `c3tf/matias-privacidad`
4. `c3tf/matias-visto-bueno`
5. `c3tf/eduardo-borrado`

`c3tf/alex-pausa` y `c3tf/alex-pares`, cuando estén listas.
