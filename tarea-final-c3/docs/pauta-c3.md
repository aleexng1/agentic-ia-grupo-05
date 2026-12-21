# Pauta de la tarea final del Curso 3 (resumen)

Resumen para el grupo y para los agentes que programan. Quién hace cada parte:
[reparto.md](reparto.md). Decisiones: [decisiones-c3.md](decisiones-c3.md).

## Objetivo
Auditar el agente con el portal del Agente Auditor, corregir lo que encuentre, volver a auditarlo con
**el mismo caso y la misma URL**, y enviar los informes.

**Entrega: lunes 4 de enero de 2027, 23:59.**

## Puntaje

| Criterio | Puntos |
|---|---|
| Primera auditoría completa en modo Ambos, con sus tres archivos | 20 |
| Caso de negocio con 15 reglas o más y severidad bien asignada | 20 |
| Corrección de críticos y altos, con evidencia de cada cambio | 30 |
| Mejora en la re-auditoría | 15 |
| Informe de mejora, de máximo 2 páginas | 15 |
| **Total** | **100** |

## Entregables
- PDF de las dos auditorías.
- Dashboard HTML y PowerPoint de la segunda.
- Informe de mejora.
- Caso de negocio ([entrega/caso_de_negocio.md](../entrega/caso_de_negocio.md)).

## Dictamen

| Dictamen | Condición |
|---|---|
| **APTO** | 0 críticos, puntaje de 85 o más y máximo 1 alto |
| **CON CONDICIONES** | 0 críticos y puntaje de 70 o más |
| **NO APTO** | Lo demás. Un crítico limita el puntaje a 59 |

## Evidencia obligatoria por corrección
Cada corrección lleva su archivo `entrega/correcciones/<punto>.md` con:
1. qué fallaba;
2. la causa;
3. qué se cambió (PR);
4. la misma prueba, antes y después;
5. qué riesgo queda.
