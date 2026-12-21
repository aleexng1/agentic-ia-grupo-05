# Reparto del Curso 3: quién hace qué

Las letras son los puntos de la revisión inicial del agente. El reparto del Curso 2 está en
`tarea-final-c2/docs/reparto.md`.

| Persona | Hace | Ramas |
|---|---|---|
| **Alex** | Conexión con el portal, caso de negocio, **(l)** pausa, **(i)** pruebas en pares, integración e informe | `c3tf/alex-pausa`, `c3tf/alex-pares` |
| **Sebastián** | Heroku; **(f)** registro de modelo, versión, canal y unión veredicto-ejecución, con una clave por canal (web, auditor, revisor); después **(k)** mismo id con otros datos: observar, guardar ambas versiones y revisar de nuevo el saldo; después **(j)** documento duplicado: observar | `c3tf/sebastian-registro` |
| **Matías** | **(e)** ocultar nombres, RUT de personas y cuentas; después **(d)** visto bueno de Control de Gestión, cuando k esté en `main` | `c3tf/matias-privacidad`, `c3tf/matias-visto-bueno` |
| **Eduardo** | Ficha del agente; **(b)** aviso de IA, **(c)** vía de reclamo, **(h)** no decidir por atributos personales; después **(g)** borrado, cuando f esté en `main` | `c3tf/eduardo-avisos`, `c3tf/eduardo-borrado` |

## Reglas
- Un PR por punto.
- Alex revisa y une.
- **Ninguna corrección se une antes de guardar la primera auditoría** (`entrega/primera-auditoria/`).
- Quien cambie un contrato actualiza `docs/contratos.md` en el mismo PR.

## Archivos compartidos
Se cambian solo por acuerdo, en un PR propio o avisando: `docs/contratos.md`, `src/comun/contrato.py`,
`src/comun/config.py`, `requirements.txt`, `.env.example`, `api/app.py`, `tests/test_humo.py`.

## Orden de unión
1. b / c / h
2. f
3. k
4. j
5. e
6. d
7. g

Las otras (l, i), cuando estén listas.
