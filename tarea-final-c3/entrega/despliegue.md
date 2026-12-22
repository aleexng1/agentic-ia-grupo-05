# Despliegue del Curso 3 en Heroku

Responsable: Sebastián. Fecha: 21 de diciembre de 2026 (horas de Chile). Todo lo probado usa datos
ficticios. Este archivo no contiene claves.

- **URL para la auditoría (no cambia):** https://grupo05-tf-principal-seba-693519082f42.herokuapp.com
- **Puerta del auditor:** `POST /v1/chat/completions`, con `Authorization: Bearer <API_KEY_SERVICIO>`
- **Verificador:** https://grupo05-tf-verif-seba-ed689daf3158.herokuapp.com
- **Commit publicado en las dos apps:** `d78422f` (`main`)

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

**Para volver atrás** (recupera el código y las variables, no la base):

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
