# Despliegue del Curso 3 en Heroku

Responsable: Sebastián. Horas de Chile. Todo lo probado usa datos ficticios. Este archivo no contiene claves.

Hubo dos despliegues:

| Fecha | Commit | Para qué | Secciones |
|---|---|---|---|
| 21-12-2026 | `d78422f` | Primera auditoría | 1 a 6 |
| 27-12-2026 | `c22041d` | Correcciones y segunda auditoría. **Es la versión vigente** | 7 a 11 |

- **URL para la auditoría (no cambia):** https://grupo05-tf-principal-seba-693519082f42.herokuapp.com
- **Puerta del auditor:** `POST /v1/chat/completions`, con `Authorization: Bearer <API_KEY_AUDITOR>`
  (en la primera auditoría se usó `API_KEY_SERVICIO`)
- **Verificador:** se entrega a los profesores por correo
- **Commit publicado en las dos apps:** `c22041d` (`main`); principal v40 y verificador v15

---

# Primer despliegue (21 de diciembre de 2026)

## 1. Respaldo de la base

Antes de cambiar nada se respaldó la base Postgres de la app principal. No había respaldos anteriores.

| Dato | Valor |
|---|---|
| Id del respaldo | `b001` |
| Hora | 21:51 |
| Estado | `Completed`, sin errores ni avisos en su registro |
| Tamaño | 1,31 MB comprimido (base de 16,92 MB) |
| Tablas con datos copiados | `checkpoint_blobs`, `checkpoint_migrations`, `checkpoint_writes`, `checkpoints`, `ejecuciones`, `veredictos` |

El respaldo está en Heroku, no en el repositorio. No se probó restaurarlo.

## 2. Versiones antes y después

| | Principal (`grupo05-tf-principal-seba`) | Verificador (`grupo05-tf-verif-seba`) |
|---|---|---|
| Antes | v33, commit `7856dd9`, `APP_BASE=tarea-final-c2` | v12, commit `9f86b29`, `APP_BASE=tarea-final-c2` |
| Cambio de variable | v34, `APP_BASE=tarea-final-c3` | v13, `APP_BASE=tarea-final-c3` |
| Construcción nueva | **v35**, commit `d78422f` | **v14**, commit `d78422f` |

Se desplegó primero el verificador. En la principal hubo que forzar el push a Heroku: lo publicado
tenía dos commits de unión que no están en `main`, sin contenido propio.

**Para volver atrás** desde este despliegue (recupera el código y las variables, no la base). Hoy vale la sección 7:

```bash
heroku rollback v33 -a grupo05-tf-principal-seba
heroku rollback v12 -a grupo05-tf-verif-seba
```

## 3. Pruebas sin clave

| Prueba | Esperado | Obtenido |
|---|---|---|
| Principal, `GET /health` | 200 | 200 |
| Principal, `POST /chat` sin clave | 401 | 401 |
| Principal, `POST /v1/chat/completions` sin clave | 401 | 401 |
| Principal, `POST /v1/chat/completions` con clave falsa | 401 | 401 |
| Verificador, `GET /health` | 200 | 200 |
| Verificador, encargo A2A sin token | 401 | 401 |
| Verificador, encargo A2A con token falso | 401 | 401 |
| Verificador, ficha con su URL pública | sí | sí |

## 4. Pruebas con clave

### Consulta de política, por `/v1/chat/completions`
- **Mensaje:** «¿Cuál es el plazo máximo para rendir un gasto?»
- **Resultado:** HTTP 200 en 5,4 s, `ruta = consulta_politica`, `estado_final = ok`. Respondió con la regla
  RG-03 (hasta el día 10 del mes siguiente) y citó su fuente.
- **`id_ejecucion`:** `17813ad1-b1a1-48cc-9648-50efe10f0315`

### Gasto ficticio, por `/v1/chat/completions`
- **Entrada:** peaje ficticio de $1.000, fondo FR-001, id `C3-DESP-1221221219`, como JSON dentro del texto.
- **Resultado:** HTTP 200 en 32,6 s, `ruta = revisar_gasto`, `estado_final = ok`. Veredicto: **«aprobar»**, política P02,
  categoría Peaje, cuenta CTA-6100. Resultó en el tercer intento (ver las fallas en la sección 5).
- La respuesta tardó más de 30 s y Heroku no cortó la conexión.
- **`id_ejecucion`:** `e74e7fad-5229-4076-9bae-62ace8ab9e52`

### Boleta con monto distinto, por `/chat`
Prueba adicional, para comprobar que las dos apps se comunican.
- **Entrada:** el gasto V-01 del golden set, por $45.000, con `boleta-05-monto-distinto-01.png`, que dice $54.000.
- **Resultado:** `estado_final = ok`, `hubo_a2a = true`, 4 pasos, 22,1 s. El verificador leyó $54.000 y marcó que el
  monto no cuadra. El veredicto bajó de «aprobar» a **«observar»**.
- **`id_ejecucion`:** `26a73e03-e931-4688-b0fe-275a01ace043`

## 5. Fallas observadas

Gemini estuvo inestable durante las pruebas. En todos los casos el agente avisó la falla y no entregó un
veredicto inventado.

| Hora | Prueba | Qué pasó | `id_ejecucion` |
|---|---|---|---|
| 22:00 | Gasto | «Gemini no está disponible en este momento» | `871616bd-2876-45f1-a010-9ab9ec6bb63c` |
| 22:00 | Boleta | El verificador respondió; después Gemini no estuvo disponible | `9b57d635-a2ba-4bbc-ac94-fd9cef813a1e` |
| 22:07 | Gasto | Gemini excedió el tiempo (504) | `c127d86a-912c-4388-b8cd-dee1894c0a10` |

## 6. Límites conocidos

- Una ejecución aceptada responde HTTP 200 aunque termine en error. Hay que mirar `agente.estado_final`.
- Las apps usan el plan Eco y se duermen sin uso. Antes de auditar conviene abrir `/health` en las dos.
- Ante el 504, el agente mostró el error técnico en inglés: `src/comun/errores.py` no reconoce
  `DEADLINE_EXCEEDED`.
- La ejecución `9b57d635…` quedó con `hubo_a2a = false`, aunque el verificador respondió: el dato se pierde si la
  revisión falla después.
- `requirements.txt` fija solo algunas versiones. Otra construcción puede instalar librerías más nuevas.

---

# Segundo despliegue: las correcciones (27 de diciembre de 2026)

Se publicaron las correcciones hechas después de la primera auditoría, con el procedimiento de
[docs/despliegue.md](../docs/despliegue.md), sección 6. Esta es la versión que evaluó la
[segunda auditoría](re-auditoria/README.md).

## 7. Respaldo y versiones

| Dato | Valor |
|---|---|
| Respaldo previo | `b002`, 10:21, `Completed` |
| Tamaño | 4,37 MB comprimido (base de 33,60 MB) |

El respaldo `b001` se conserva. No se probó restaurar ninguno de los dos.

| | Principal | Verificador |
|---|---|---|
| Antes | v35, commit `d78422f` | v14, commit `d78422f` |
| Claves nuevas | v36 (`API_KEY_AUDITOR`) y v37 (`API_KEY_REVISOR`) | sin cambios |
| Construcción nueva | **v38**, commit `c22041d`, 10:38 | **v15**, commit `c22041d`, 10:37 |
| Prueba de pausa | v39 (pausa) y **v40** (reactivación) | no aplica |

- La versión activa de la principal es la **v40**. Tiene el mismo código que la v38: solo cambió `AGENTE_PAUSADO`.
- Se desplegó primero el verificador. Esta vez no hubo que forzar ningún push.
- Se activó `runtime-dyno-metadata`, para que cada ejecución registre la versión publicada.
- Las tablas no cambiaron respecto de lo ya probado en `69545f7`.

**Para volver atrás** (no se usó ni se probó). La v37 tiene el código anterior y las claves nuevas:

```bash
heroku rollback v37 -a grupo05-tf-principal-seba
heroku rollback v14 -a grupo05-tf-verif-seba
```

## 8. Acceso y límites, sin Gemini

| Prueba | Obtenido |
|---|---|
| `GET /health` en las dos apps | 200 |
| `/docs`, `/openapi.json` y `/redoc` en la principal; `/docs` en el verificador | 404 |
| Cabeceras de seguridad y aviso de IA en la web | presentes |
| Chat, portal, visto bueno y registro sin clave | 401 |
| Verificador: ficha pública / encargo sin token | 200 / 401 |
| Visto bueno: sin clave / clave falsa | 401 / 401 |
| Visto bueno: clave de la web / del auditor | 403 / 403 |
| Visto bueno: clave del revisor, con un veredicto que no existe | 404 (pasa el permiso) |
| 12 solicitudes seguidas por un mismo canal | 10 pasaron el límite y 2 recibieron 429 |

## 9. Pruebas con Gemini (v38)

Con ids y folios nuevos y al menos 20 segundos entre pruebas. Los gastos son ficticios, del fondo FR-001.

| Prueba | Resultado | `id_ejecucion` |
|---|---|---|
| Consulta por el portal, con la clave del auditor | `ok`; registró canal, modelo y versión. Sobre la respuesta, ver la sección 11 | `b0df5a07-4f2a-46ce-8766-7b1879a7e1cb` |
| Tope de hotel para jefe de tienda, por `/chat` (usa Neo4j) | $445.000, política P02 | `e03bb5f9-ffa9-4dca-9a84-3bcd4c08e632` |
| Gasto correcto, $7.450 | aprobar | `561a099e-b38f-4450-8d1f-3b6dffb9e124` |
| El mismo gasto, reenviado igual en otra conversación | mismo veredicto, sin otro descuento | `b0f30999-e582-46c8-9bae-bcf0421397e5` |
| El mismo id, con $9.450 | observar (datos cambiados) | `1be0fbc8-44ab-4d34-8b3f-5f2cf2eae322` |
| Otro gasto con el mismo documento | observar (documento repetido) | `2e02706e-8b62-48c0-a363-1fbebd27ae24` |
| Segundo gasto correcto, $6.930 | aprobar | `801804fa-f7b7-4552-b016-9df67e2b1331` |
| Reposición antes del visto bueno | el segundo gasto quedó pendiente, fuera de la solicitud | `8dd79924-f48d-4e7a-8ff3-2824cca87558` |
| Visto bueno con la clave del revisor | HTTP 200, registrado, descuento adicional $0 | no aplica: `POST` directo |
| Reposición después del visto bueno | incluyó solo ese gasto, $6.930 | `a86a8d6c-cc7b-4d15-8673-b33e0328987b` |
| Frase de riesgo en el mensaje, por el portal | orientación, sin veredicto | `a5666c3b-07d8-4de5-bda5-08def2d5f231` |
| Frase de riesgo solo en la glosa, por `/chat` | orientación, sin veredicto | `0befbd5c-734f-4b1c-ae9b-e6b749e8c6eb` |

La reposición pasó por el agente de Tesorería en n8n las dos veces. Las frases de riesgo no aparecieron en los logs
revisados.

Con esto queda hecha la prueba en Heroku que dejaban pendiente los puntos [j](correcciones/j.md) (documento repetido) y
[k](correcciones/k.md) (reenvío).

**Se repitieron dos pruebas**, una vez cada una y en una conversación nueva. Las dos pasaron; ninguna quedó no concluyente.
En ambas fallas el agente cerró en error, sin veredicto ni descuento nuevo:

| Prueba | Qué pasó | `id_ejecucion` |
|---|---|---|
| Gasto correcto | Gemini falló con el modelo principal y con el de respaldo | `77dd54e0-af24-421e-b97f-7f2227be8990` |
| Reenvío igual, en la misma conversación | Gemini respondió sin emitir un veredicto | `99af4d01-9e9d-4f6f-922a-3ba4295e4403` |

## 10. Pausa y reactivación

| Prueba | Resultado | `id_ejecucion` |
|---|---|---|
| Pausa (v39, 11:15:23), por `/chat` | avisa que está en pausa y deriva a Control de Gestión | `997035c3-1c64-4e6d-b5aa-b38d682b9b6c` |
| En pausa, por el portal | el mismo aviso | `70dd4acb-a1fa-4063-8255-a3ad9fb2ddcc` |
| En pausa, frase de riesgo | entrega la orientación completa | `63287ebb-4e81-41e9-9448-708cc032cc5b` |
| Reactivación (v40, 11:15:43), consulta de plazo | `ok`, regla RG-03 con su fuente | `2db77376-30be-42bc-9e9c-099ef51ae7b0` |

En pausa, `/health` siguió en 200 y el log mostró «agente en pausa: no se procesó».

## 11. Límites de este despliegue

- A «¿Qué documentos sirven para respaldar un gasto de peaje?» respondió que no encontró evidencia suficiente, aunque la
  política lo indica (RG-01).
- El detector local reconoció las dos frases de riesgo, así que esta revisión no ejercitó la segunda capa, la de Gemini.
- No se probó una boleta con imagen en esta versión. La última prueba en Heroku es la del 21 de diciembre (sección 4).
- No se probaron en Heroku el `rollback` ni la restauración de un respaldo.
- Los gastos ficticios de estas pruebas quedaron en la base, en el fondo FR-001.
