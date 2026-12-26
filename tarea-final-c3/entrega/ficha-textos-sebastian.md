# Textos para la ficha · DOC-G08, DOC-G15 y DOC-G16 (Sebastián)

Para pegar en `ficha_agente.md`. Revisados contra `main` en `54c990e` el 24-12-2026. Dicen solo lo que el agente ya hace; lo
demás va como límite.

**Estado de los tres puntos:** probados en local. *(Actualizar después de comprobarlos en Heroku.)*

---

## Registro y trazabilidad (DOC-G08)

El agente guarda en PostgreSQL una fila por cada solicitud aceptada y otra por cada veredicto distinto.

| Pregunta | Qué se guarda |
|---|---|
| Quién | El canal: `web`, `auditor` o `revisor`. Sale de la clave usada, no del mensaje |
| Qué | Ruta, herramientas usadas, datos del gasto, decisión, motivo, política y cuenta |
| Cuándo | Fecha y hora; en cada solicitud, también la duración |
| Con qué | Modelo y versión publicada en Heroku |
| Resultado | Estado final, `id_ejecucion` e `id_veredicto`, que unen la solicitud con su veredicto |

- **Historial:** un veredicto nuevo no borra el anterior. Si el gasto vuelve con otros datos o repite un documento, queda el
  motivo.
- **Decisión humana:** el visto bueno se guarda aparte, con decisión, motivo, canal y fecha.
- **Datos personales:** nombres, RUT de personas, cuentas, correos, teléfonos, domicilios y tarjetas se reemplazan por marcas
  como `[NOMBRE]` antes de llegar al modelo, a los logs y a la memoria. La tabla de solicitudes no guarda el mensaje.

**Límites**
- Se identifica el canal, no a la persona.
- El ocultamiento puede dejar pasar un nombre poco común. La foto de la boleta llega al modelo sin ocultar.
- El RUT del emisor, el folio y el proveedor se conservan, porque se usan para revisar.
- No se guarda aparte qué modelo usó el juez.
- Si la base falla, la solicitud puede quedar solo en los logs.
- Los registros anteriores a esta corrección no tienen todos los datos.
- El plazo de 12 meses para las solicitudes está decidido, pero todavía no hay borrado automático.

---

## Control de cambios y versiones (DOC-G15)

| Qué puede cambiar | Dónde queda la versión |
|---|---|
| Modelo principal y de respaldo | Variables de Heroku. El nombre del modelo queda en cada registro |
| Instrucciones, herramientas y permisos | Código en GitHub |
| Reglas | Política POL-RG-01 v1.6 y su validación, en GitHub |
| Librerías | `requirements.txt` |

**Cómo se hace un cambio**
1. Se trabaja en una rama y se abre un PR con el motivo y las pruebas.
2. Se corre la suite. Si cambia un contrato, se actualiza en el mismo PR.
3. El responsable técnico revisa y une.
4. Los cambios de modelo, instrucciones, permisos o reglas necesitan la aprobación del Comité (ver «Responsables y
   aprobación»).
5. Se respalda la base, se anotan las versiones y se despliegan las dos apps con el mismo commit.
6. Se comprueba. Si falla, se pausa o se vuelve a la versión anterior (`docs/despliegue.md`, sección 6).

**Recertificación:** si cambia el modelo, las instrucciones, las herramientas o la política, se repiten las pruebas, el
golden set y la auditoría (ver «Evaluación»).

**Límites**
- Las pruebas se corren a mano: GitHub no las exige ni bloquea cambios directos en `main`.
- El responsable técnico también une sus propios cambios, sin una segunda revisión obligatoria.
- Algunas librerías aceptan un rango de versiones, así que otra instalación puede traer una más nueva.

---

## Protección de la API (DOC-G16)

- **Autenticación:** todo envío y la consulta del registro exigen una clave. Hay una para la web, otra para el auditor y otra
  para Control de Gestión. Sin clave válida responde 401.
- **Control de acceso:** solo la clave de Control de Gestión puede dar el visto bueno; otra recibe 403. El modelo solo puede
  usar las herramientas de una lista permitida.
- **Límite de solicitudes:** 10 en 10 segundos y 300 por hora, por canal. Al superarlo responde 429 e indica cuánto esperar,
  sin llamar al modelo.
- **Entre agentes:** el verificador exige su propio token.
- **Secretos:** las claves están en variables de Heroku. No están en el código, en las instrucciones del modelo ni en GitHub.
- **Exposición:** la documentación técnica está cerrada en las dos apps. La principal agrega cabeceras de seguridad.

**Límites**
- El límite es por clave, no por persona, y se reinicia con cada despliegue.
- Los intentos con una clave incorrecta no se limitan.
- Las claves de la web y del auditor sirven para las mismas consultas: identifican el canal, no separan permisos.
- El verificador no tiene límite de solicitudes.
- Las claves se cambian a mano, sin fecha de vencimiento.
