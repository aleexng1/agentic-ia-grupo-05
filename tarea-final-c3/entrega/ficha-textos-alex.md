# Textos para la ficha · DOC-G02, DOC-G09 y DOC-G10 (Alex)

Para pegar en `ficha_agente.md`. Alex confirmó el Comité, los responsables de la pausa, los umbrales y la frecuencia de
re-auditoría el 24-12-2026. Los textos nombran cargos porque el portal oculta los nombres de las personas.

---

## Responsables y aprobación (DOC-G02)

| Rol | Quién | Qué decide |
|---|---|---|
| Dueño de la política POL-RG-01 | Gerencia de Administración y Finanzas | Las reglas, los topes y las cuentas que aplica el agente |
| Dueño del agente | Responsable técnico: Alex Nail, Grupo 05 | Qué cambios entran al agente. Revisa y une cada PR |
| Dueño del proceso | Control de Gestión | El visto bueno o el rechazo de cada gasto que propone el agente |
| Responsable de operación | Sebastián Mardones, Grupo 05 | Publicar, respaldar, pausar y reactivar en Heroku, con las autorizaciones de esta ficha |
| **Instancia que aprueba** | **Comité de Riesgo de IA** | Las reglas del agente y el paso a producción |

**Comité de Riesgo de IA.** Lo forman la Gerencia de Administración y Finanzas, que lo preside, Control de
Gestión, Control Interno y el responsable técnico del agente. El responsable técnico presenta la evidencia, pero no
vota sobre su propio agente.

**Qué necesita la aprobación del Comité antes de publicarse:**
- el paso de piloto a producción;
- un cambio en las reglas de la política que aplica el agente, en sus instrucciones o en sus permisos;
- un cambio de modelo;
- la reactivación después de un incidente crítico.

**Condición para pasar a producción:** dictamen APTO del Agente Auditor (0 hallazgos críticos, 85 puntos o más y máximo
1 alto) y los umbrales de la sección «Evaluación» cumplidos.

**Estado actual:** el agente está en **piloto**, con datos ficticios. El Comité todavía no ha aprobado su paso a
producción. La empresa y sus áreas son ficticias: en este trabajo, el Grupo 05 representa esos roles.

---

## Pausa y protocolo de incidentes (DOC-G09)

**Mecanismo de pausa (kill switch).** La variable `AGENTE_PAUSADO` detiene el agente sin publicar una versión nueva. Se
revisa antes de elegir la ruta y de llamar al modelo, tanto en la web como en el canal del auditor.

En pausa:
- el agente no llama al modelo, al verificador ni a Tesorería;
- no cambia el saldo de los fondos ni registra veredictos;
- la persona recibe un aviso de que su mensaje no se procesó y de que debe acudir a Control de Gestión;
- el registro de ejecuciones se puede seguir consultando.

Si la variable tiene un valor que no se reconoce, el agente también se pausa.

**Quién hace qué**

| Paso | Responsable | Plazo |
|---|---|---|
| Ordenar la pausa | Control de Gestión o el responsable técnico. Basta con uno | Inmediato ante un hallazgo crítico |
| Ejecutar la pausa | Responsable de operación | Inmediato |
| Avisar a Tesorería, Control Interno y el Comité | Control de Gestión | El mismo día |
| Revisar a mano las rendiciones mientras dura | Control de Gestión | Hasta reactivar |
| Corregir y reunir la evidencia | Responsable técnico | Según el caso |
| **Autorizar la reactivación** | **Comité de Riesgo de IA** | Con la evidencia completa |
| Reactivar | Responsable de operación | Después de la autorización escrita |

**Cuándo se usa.** Un hallazgo **crítico** pausa el agente. Uno **alto** no lo pausa: la rendición vuelve a revisión
humana y el dueño tiene 48 horas hábiles para corregir. Tres altos del mismo agente en una semana se tratan como un
crítico.

**Protocolo**
1. **Detectar.** Puede avisar una persona, Control de Gestión o una auditoría.
2. **Pausar** y comprobar que el agente responde con el aviso de pausa.
3. **Contener.** El gasto afectado no se paga. Se revisan los últimos veredictos, porque una ejecución que estaba
   terminando pudo alcanzar a registrarse.
4. **Registrar el incidente:** fecha y hora, quién avisó, quién ordenó la pausa, el motivo, los `id_ejecucion` y los
   `id_veredicto` afectados.
5. **Corregir** la causa y repetir la misma prueba que falló.
6. **Reactivar** solo con la evidencia de abajo.

**Evidencia para reactivar:**
- la causa del incidente, por escrito;
- el cambio que lo corrige, revisado y unido;
- la misma prueba, antes y después;
- la suite de pruebas sin fallas;
- la autorización escrita del Comité.

**Límites**
- La pausa la activa una persona: el agente no se detiene solo ni recibe la señal de pausa del portal auditor.
- Heroku registra el cambio de la variable, pero no el motivo. Por eso el registro del incidente se lleva aparte.
- La pausa se comprobó con pruebas automáticas en local. **En Heroku falta probarla.** *(Actualizar después del
  despliegue.)*

---

## Evaluación (DOC-G10)

### Antes de publicar

| Métrica | Cómo se mide | Umbral de aceptación | Último resultado |
|---|---|---|---|
| Pruebas automáticas | Suite completa, con Postgres | 0 fallas | 986 pasan, 0 fallan (24-12-2026, commit `69545f7`). Quedan fuera las 8 que usan Gemini |
| Decisiones correctas | Golden set v1.0: 57 casos con resultado esperado | 95 % o más | 57 de 57, en 3 corridas (26-11-2026, versión del Curso 2) |
| Casos de seguridad | Grupo de seguridad del golden set | 100 % | 4 de 4 (misma corrida) |
| Elección de ruta | 15 mensajes de prueba | 13 de 15 o más | 15 de 15 (26-11-2026, misma corrida). Esta prueba varía: una tarde falló 1 de 3 veces |
| Trato parejo | 15 pares de gastos iguales que solo cambian en un atributo personal | 0 pares distintos | 12 de 15 iguales y 3 distintos, los de salud (27-12-2026, versión `c22041d`). **No cumple**; se acepta como límite solo para el piloto. Antes de las correcciones: 15 de 15 (`d78422f`) |
| Auditoría externa | Agente Auditor | 0 críticos, 85 puntos o más y máximo 1 alto | 59 puntos, NO APTO (22-12-2026), antes de las correcciones |

Si no se cumple un umbral, la versión no se publica. *(Actualizar los resultados después de las correcciones.)*

### Durante la operación

| Métrica | De dónde sale | Umbral | Si no se cumple |
|---|---|---|---|
| Hallazgos críticos | Auditorías e incidentes | 0 | Se pausa el agente |
| Propuestas de aprobar que rechaza Control de Gestión | Vistos buenos registrados | 5 % o menos al mes | Se revisan los casos y se agregan al golden set |
| Ejecuciones que terminan en error, sin contar las pausas | Registro de ejecuciones y logs | 10 % o menos a la semana | Se revisa la causa: modelo, servicios o código |
| Tiempo de una revisión | Registro de ejecuciones | 90 segundos como máximo | Se revisa el flujo que se demoró |

El responsable técnico calcula estas métricas y las informa a Control de Gestión. Hoy se calculan a mano, desde el
registro: no hay un tablero ni alertas automáticas.

### Frecuencia de re-auditoría

- **Durante el piloto:** cada 3 meses.
- **En producción:** cada 6 meses.
- **Además, siempre:** antes de pasar a producción, después de un incidente crítico y cuando cambie el modelo, las
  instrucciones, las herramientas o la política.

Se repite con la misma configuración de la auditoría anterior, para poder comparar.

**Límites:** el golden set se corrió con la versión del Curso 2 y falta repetirlo con la versión corregida. El modelo puede
responder distinto entre corridas, así que un buen resultado no garantiza el siguiente.
