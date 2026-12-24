# Lista de chequeo del despliegue (Heroku)

Para Sebastián y para la ventana del #119. Los comandos **no muestran valores**: solo nombres,
códigos HTTP y huellas. Siempre con `-a <app>`. Reemplaza `<app-principal>` y `<app-verificador>`
por los nombres de las apps.

## 1. Config Vars

### Las dos apps

| Variable | Para qué |
|---|---|
| `APP_BASE` | Buildpack de monorepo: `tarea-final-c3` |
| `APP_MODULE` | Qué levanta el `Procfile`: `api.app:app` (principal) o `src.verificador.app:app` (verificador) |
| `GOOGLE_API_KEY` | Clave de Gemini *(secreta)* |
| `MODELO_PRINCIPAL` | `gemini-3.5-flash-lite` |
| `NIVEL_RAZONAMIENTO` | `minimal` (router y verificador) |
| `TOKEN_A2A` | Token del canal A2A *(secreto)*. **Debe ser IGUAL en las dos apps**: si no, cada encargo da 401 |
| `URL_VERIFICADOR` | URL pública del **verificador**, sin barra final, en las dos apps: el principal delega ahí y el verificador la publica en su ficha. **Ojo: `URL_`, no `URI_`** (la de Neo4j sí es `NEO4J_URI`). El código lee solo `URL_VERIFICADOR`: con otro nombre, la ficha publica `http://127.0.0.1:8001` |
| `WEB_CONCURRENCY` | **`1`**. uvicorn la usa como número de workers, y el buildpack de Python puede ponerle otro valor |

### Solo el principal

| Variable | Para qué | Valor recomendado |
|---|---|---|
| `API_KEY_SERVICIO` | Clave del canal web, para `/chat` y `/registro` (`X-API-Key`) | *(secreta)* |
| `API_KEY_AUDITOR` | Clave del canal del Agente Auditor. Distinta de las otras | *(secreta)* |
| `API_KEY_REVISOR` | Clave del canal de Control de Gestión. Distinta de las otras | *(secreta)* |
| `MODELO_RESPALDO` | Modelo de respaldo del router, del ReAct y del juez | `gemini-3.5-flash` |
| `EMBEDDING_MODEL` | Embeddings del RAG (los del índice) | *(el del curso)* |
| `DATABASE_URL` | Postgres (`ejecuciones`, veredictos y memoria) | la crea el add-on |
| `REDIS_URL` | Redis del RAG | *(secreta)* |
| `REDIS_PREFIJO` | Índice del grupo (**solo lectura**) | `grupo05_v15` |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | Neo4j del GraphRAG (credencial de lectura) | *(secretas)* |
| `NEO4J_DATABASE` | Base de Neo4j (en Aura, el id de la instancia) | *(la de la instancia)* |
| `MAX_PASOS_REACT` | Parada del ReAct | `6` |
| `TIMEOUT_ROUTER_SEG` | Tiempo máximo por intento del router | `10` |
| `TIMEOUT_A2A_SEG` | Espera máxima al verificador | `20` |
| `TIEMPO_MAX_EJECUCION_SEG` | Tope global de una ejecución de `/chat` | `90` |
| `MAX_EJECUCIONES_SIMULTANEAS` | Ejecuciones a la vez en el proceso | `4` |
| `LIMITE_SOLICITUDES_10S` / `LIMITE_SOLICITUDES_HORA` | Opcionales. Solicitudes por canal en 10 segundos y en una hora; `0` apaga ese límite | sin definir (`10` y `300`) |
| `DOCS_PUBLICOS` | Publica `/docs` y `/openapi.json`. **No definir en Heroku**, en ninguna de las dos apps | sin definir |
| `AGENTE_PAUSADO` | Pausa del agente (§5). `1` lo detiene; `0` o sin definir, activo | `0` |
| `FORZAR_FALLO_A2A` | Solo para la evidencia de fallo controlado | `0` |
| `MOSTRAR_TRAZAS` | Traza paso a paso del ReAct en `heroku logs` (ver abajo) | `1` |
| `N8N_WEBHOOK_URL` | Base del agente de Tesorería en n8n (`https://<n8n>/webhook/c2tf-tesoreria`), ampliación n8n (contratos §12) | *(la de la instancia)* |
| `TOKEN_A2A_N8N` | Token Bearer del canal con n8n. **Distinto de `TOKEN_A2A`** e igual al de la credencial `c2tf-tesoreria-token` de n8n | *(secreto)* |
| `TIMEOUT_N8N_SEG` | Espera máxima a n8n | `15` |
| `CONSULTA_FONDOS_HABILITADA` | Consulta GraphRAG de fondos (FR-020). **Solo después de migrar Neo4j a v2** (§4) | `true` |
| `PYTHONUNBUFFERED` | Que las trazas (`print`) salgan en orden con el log, sin esperar el búfer | `1` |

**Versión en el registro.** Para que `ejecuciones` y `veredictos` guarden la versión publicada, activa una
vez los metadatos del dyno, antes de desplegar: `heroku labs:enable runtime-dyno-metadata -a <app-principal>`.
Sin eso, `version` queda vacía.

**Un solo proceso web en el principal:** 1 dyno `web`, sin `--workers` y con `WEB_CONCURRENCY=1`.
El estado `en_proceso` de `/chat` vive en la memoria del proceso (contratos §2).

**Ampliación n8n (reposición de fondo).** Solo en el principal: `N8N_WEBHOOK_URL` y `TOKEN_A2A_N8N`
(y `TIMEOUT_N8N_SEG`, opcional). `N8N_BASE_URL` y `N8N_API_KEY` **no** van a Heroku: son solo para
administrar n8n. Después del deploy, «¿Cuánto hay que reponer al fondo FR-001?» por `/chat` debe dar
`ruta = reposicion_fondo` y `hubo_a2a = true`. Con el registro vacío, responde «No hay nada que reponer».
La ruta nueva entra al `CHECK` de `ejecuciones` con la misma migración del #123: busca otra vez
«CHECK de ruta actualizado» en `heroku logs` después de ese deploy.

**`MOSTRAR_TRAZAS=1` en el principal.** Sirve para dos evidencias:
- **la del despliegue:** se ve en `heroku logs` qué flujo corrió (`llm`, `observacion`, `juez`, `registro`…);
- **la del MCP:** se ve la observación de `consultar_fondo`.

Es seguro, según lo revisado el 2026-11-29 (código y una corrida local con la boleta 01, el A2A y el juez):
- Las trazas solo las imprime el ReAct (y el juez dentro de él). El router, el MCP y el verificador
  escriben su log normal, con o sin esta variable.
- **No salen claves, conexiones, URLs ni la imagen.** La imagen nunca entra al ReAct: el A2A ocurre
  en `grafo.py` y al ReAct solo llega la respuesta del verificador.
- RAG y GraphRAG ya entregan mensajes de error fijos.
- Además, `registrar_traza` pasa todo por `ocultar_secretos`.
- Lo que sí sale son los datos del caso: el gasto, el texto de la política, el saldo del fondo y el
  veredicto. Son ficticios.

Las trazas no llevan `id_ejecucion`. Para capturar evidencia, corre **una ejecución a la vez** y
ubícala entre «chat · <id> · aceptado» y «ejecución <id> · ruta=…».

## 2. Revisar sin mostrar valores

```bash
# Nombres de las Config Vars (sin valores):
heroku config -a <app-principal> --json | python3 -c "import json,sys; print('\n'.join(sorted(json.load(sys.stdin))))"
heroku config -a <app-verificador> --json | python3 -c "import json,sys; print('\n'.join(sorted(json.load(sys.stdin))))"

# Nombres mal escritos o que faltan (solo imprime nombres, nunca valores):
revisar_nombres() {  # $1 = principal | verificador, $2 = app
  heroku config -a "$2" --json | python3 -c "
import json, sys
nombres = set(json.load(sys.stdin))
comunes = {'APP_BASE', 'APP_MODULE', 'GOOGLE_API_KEY', 'MODELO_PRINCIPAL', 'NIVEL_RAZONAMIENTO', 'TOKEN_A2A', 'URL_VERIFICADOR', 'WEB_CONCURRENCY'}
solo_principal = {'API_KEY_SERVICIO', 'API_KEY_AUDITOR', 'API_KEY_REVISOR', 'MODELO_RESPALDO', 'EMBEDDING_MODEL', 'DATABASE_URL', 'REDIS_URL', 'REDIS_PREFIJO', 'NEO4J_URI', 'NEO4J_USER', 'NEO4J_PASSWORD', 'NEO4J_DATABASE', 'MAX_PASOS_REACT', 'TIMEOUT_ROUTER_SEG', 'TIMEOUT_A2A_SEG', 'TIEMPO_MAX_EJECUCION_SEG', 'MAX_EJECUCIONES_SIMULTANEAS', 'FORZAR_FALLO_A2A', 'MOSTRAR_TRAZAS', 'PYTHONUNBUFFERED', 'N8N_WEBHOOK_URL', 'TOKEN_A2A_N8N', 'TIMEOUT_N8N_SEG', 'CONSULTA_FONDOS_HABILITADA'}
esperados = comunes | (solo_principal if sys.argv[1] == 'principal' else set())
print(sys.argv[1], '· faltan:', sorted(esperados - nombres) or '-', '· otros (¿mal escritos?):', sorted(nombres - comunes - solo_principal) or '-')" "$1"
}
revisar_nombres principal <app-principal>
revisar_nombres verificador <app-verificador>
#   esperado: «faltan: -». En «otros» pueden salir, y están bien: HEROKU_*, AGENTE_PAUSADO (§5) y LIMITE_SOLICITUDES_*.
#   Un URI_VERIFICADOR ahí es el error de tipeo de URL_VERIFICADOR.

# TOKEN_A2A igual en las dos apps: deben salir dos huellas iguales (no muestra el token):
heroku config:get TOKEN_A2A -a <app-principal> | sha256sum
heroku config:get TOKEN_A2A -a <app-verificador> | sha256sum

# Valores NO secretos, para confirmarlos:
for v in MAX_PASOS_REACT TIMEOUT_ROUTER_SEG TIEMPO_MAX_EJECUCION_SEG WEB_CONCURRENCY FORZAR_FALLO_A2A MOSTRAR_TRAZAS PYTHONUNBUFFERED TIMEOUT_N8N_SEG CONSULTA_FONDOS_HABILITADA; do
  echo "$v=$(heroku config:get $v -a <app-principal>)"; done

# Un solo dyno web (esperado: una línea web.1) y un solo worker de uvicorn:
heroku ps -a <app-principal>
heroku logs -a <app-principal> -n 300 | grep -E "Started (server|parent) process"   # esperado: un solo "server", ningún "parent"
```

## 3. Verificación después del deploy

```bash
URL=$(heroku info -a <app-principal> -s | sed -n 's/^web_url=//p' | sed 's:/$::')   # no se imprime
read -rs CLAVE   # pega API_KEY_SERVICIO; no se muestra

curl -s -o /dev/null -w "health: %{http_code}\n" "$URL/health"                        # 200
curl -s -o /dev/null -w "sin clave: %{http_code}\n" -X POST "$URL/chat" \
     -H "Content-Type: application/json" -d '{"texto":"hola"}'                          # 401

# Migración del CHECK (#123), SIN psql: corre sola la primera vez que un proceso toca la tabla
# ejecuciones (un /chat o un GET /registro) y deja UNA línea en el log:
#   «ejecuciones · CHECK de ruta actualizado: admite consulta_politica, revisar_gasto, fuera_de_alcance, sin_ruta»
# Si ya estaba migrada no escribe nada, así que hazlo justo después del primer deploy con #123 y ANTES del /chat de abajo:
#   1) en otra terminal:  heroku logs -a <app-principal> --tail | grep --line-buffered "CHECK de ruta"
#   2) disparar la migración sin Gemini (un id que no existe responde 404):
curl -s -o /dev/null -w "registro inexistente: %{http_code}\n" \
     "$URL/registro/00000000-0000-0000-0000-000000000000" -H "X-API-Key: $CLAVE"         # 404
#   Si la línea no sale: ya la hizo otro proceso antes (buscar en el historial, hasta 1500 líneas)…
heroku logs -a <app-principal> -n 1500 | grep "CHECK de ruta"
#   …o el código desplegado no trae #123 (ver el commit con: heroku releases -a <app-principal>).
#   Confirmación final, opcional, con psql:
heroku pg:psql -a <app-principal> -c "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'ejecuciones'::regclass AND contype = 'c';"
#   esperado: ejecuciones_ruta_check con 'sin_ruta' en la lista
heroku pg:psql -a <app-principal> -c "SELECT ruta, count(*) FROM ejecuciones GROUP BY ruta;"   # mismas filas que antes

ID=$(curl -s -X POST "$URL/chat" -H "X-API-Key: $CLAVE" -H "Content-Type: application/json" \
     -d '{"texto":"¿Cuál es el plazo para rendir un gasto?"}' \
     | python3 -c "import json,sys; print(json.load(sys.stdin)['id_ejecucion'])")       # 202
echo "id_ejecucion: $ID"
sleep 10; curl -s "$URL/registro/$ID" -H "X-API-Key: $CLAVE" | python3 -m json.tool --no-ensure-ascii    # estado ok, ruta consulta_politica


# Verificador: health público y encargo sin token → 401.
URLV=$(heroku info -a <app-verificador> -s | sed -n 's/^web_url=//p' | sed 's:/$::')
curl -s -o /dev/null -w "verificador health: %{http_code}\n" "$URLV/health"           # 200
curl -s -o /dev/null -w "A2A sin token: %{http_code}\n" -X POST "$URLV/" \
     -H "Content-Type: application/json" -d '{}'                                        # 401
# La ficha publica la URL del verificador (y no 127.0.0.1): imprime True/False, sin la URL.
curl -s "$URLV/.well-known/agent-card.json" | python3 -c "
import json, sys; f = json.load(sys.stdin); u = (f.get('supportedInterfaces') or [{}])[0].get('url', '')
print('ficha con la URL pública:', u.rstrip('/') == sys.argv[1])" "$URLV"              # True
unset CLAVE
```

## 4. Ventana del #119 (catálogo v2 + migración de Neo4j)

**El #119 ya está en `main`** (unido el 2026-11-29, merge `013d20e`).

> **Estado comprobado desde afuera el 2026-11-29 (release v33):** los pasos 1 y 2 están hechos.
> `tope_para` responde con el catálogo v2 (`ac1893cf-…`), así que Neo4j ya está migrado, y la consulta
> de fondos está prendida: usa `recorrido_fondo` (`e92d67d8-…`). La reposición con n8n también
> responde (`8042dfd9-…`). **El paso 3 (evidencias) se completó el 2026-11-30 (#141).** El aviso de abajo vale solo para quien use
> un Neo4j que todavía esté en v1.

> ⚠️ **Hasta que termine el paso 1, nadie corre el GraphRAG de `main` contra Neo4j.**
> El catálogo v2 (en `main`) y Neo4j v1 **no conviven**: toda consulta `tope_para` falla con «resultado
> incompatible» (comprobado en el #119). Eso incluye `consulta_politica` con un tope por cargo, el
> evaluador, las capturas de GraphRAG y **cualquier deploy de `main`**. Para trabajar en local sin
> Neo4j, deja las `NEO4J_*` vacías.

Lo que queda, **uno después del otro**:

| Paso | Quién | Qué |
|---|---|---|
| 1 | Eduardo | Migrar Neo4j a v2: respaldo, `migrar --verificar-previa`, `--aplicar` y `--verificar-posterior` (`src/conocimiento/grafo/prototipo_fondos/MIGRACION.md`), con el flag **apagado**: `migrar.py` se niega a escribir si está prendido. Comprobar que `tope_para` vuelve a responder (Jefe de tienda P03:hotel → 325000) y **avisar al grupo** |
| 2 | Sebastián | Recién entonces, desplegar `main` (sección 3) con las Config Vars nuevas del principal: `N8N_WEBHOOK_URL`, `TOKEN_A2A_N8N` y `CONSULTA_FONDOS_HABILITADA=true`. Revisar en `heroku logs` la línea «CHECK de ruta actualizado», que ahora incluye `reposicion_fondo` |
| 3 | Eduardo | Capturar por `/chat` en Heroku, con su `id_ejecucion`, la pregunta de FR-020 y una consulta GraphRAG normal (`tope_para`): `python evidencias/ampliacion-rag/capturar_consultas.py <URL>` (pide la clave sin mostrarla) |

**Marcha atrás si falla el paso 1:**
1. `migrar --revertir` deja Neo4j en v1.
2. Antes de cualquier deploy, revertir el merge del #119 en `main` por PR (`git revert -m 1 013d20e`).
   Así el código y el grafo vuelven a coincidir.
3. Si ya se había desplegado, volver a desplegar.

## 5. Pausar y reactivar el agente

Es el freno de emergencia para un hallazgo crítico (`entrega/caso_de_negocio.md`). No hay que desplegar:
Heroku reinicia la app sola al cambiar la variable. Solo va en la app **principal**.

```bash
heroku config:set AGENTE_PAUSADO=1 -a <app-principal>     # pausar
heroku config:set AGENTE_PAUSADO=0 -a <app-principal>     # reactivar
```

**Comprobarlo:** manda cualquier mensaje por la web. En pausa responde «El agente está en pausa…» y
`heroku logs` muestra «agente en pausa: no se procesó». `/health` sigue en 200: no dice si está en pausa.

- **Antes de pausar**, si se puede, espera a que terminen las ejecuciones en curso: el reinicio las corta,
  y una que ya estaba cerrando puede alcanzar a registrar su veredicto.
- **Mientras dure**, avisa a Control de Gestión: las rendiciones pasan a revisión humana.
- Un valor que no se reconoce también pausa.

## 6. Despliegue de las correcciones del Curso 3

Responsable: Sebastián. **Nadie empieza hasta que Alex avise.** Se despliegan las dos apps, una sola vez y con el
mismo commit. Lo que resulte se anota en `entrega/despliegue.md`, sin claves.

### 6.1 Antes de empezar

- [ ] Alex dio el aviso y terminó la medición «antes» de los pares.
- [ ] DAN-003 está en `main` y la suite pasa en ese commit.
- [ ] Si `main` cambió las tablas después de `69545f7`, se repitió la prueba de 6.6.
- [ ] Nadie usa el agente ni Gemini.

```bash
git fetch origin
COMMIT=$(git rev-parse origin/main); echo "$COMMIT"     # el mismo para las dos apps
```

### 6.2 Anotar las versiones y respaldar la base

```bash
heroku releases -n 5 -a <app-principal>
heroku releases -n 5 -a <app-verificador>
heroku pg:backups:capture -a <app-principal>
heroku pg:backups:info -a <app-principal>               # sin id muestra el último: debe decir Completed
```

Anota el id del respaldo, la hora y el tamaño. **Si no dice `Completed`, no se sigue.** El verificador no tiene base.

### 6.3 Preparar la app principal

1. Activar la versión en el registro. Vale desde el deploy siguiente:
   `heroku labs:enable runtime-dyno-metadata -a <app-principal>`
2. Crear `API_KEY_AUDITOR` y `API_KEY_REVISOR` en el panel de Heroku (Settings → Config Vars), para que no queden en el
   historial de la terminal. Son largas, al azar, distintas entre sí y de `API_KEY_SERVICIO`. Las crea Sebastián y le
   pasa la del auditor a Alex por privado.
3. Revisar los nombres con `revisar_nombres` (§2). `DOCS_PUBLICOS` no va en ninguna app.
4. Volver a mirar `heroku releases`: cada variable creó una versión. **La última antes del deploy es la de vuelta
   atrás**, porque tiene el código anterior y las claves nuevas.

### 6.4 Desplegar

Primero el verificador. Solo si su `/health` da 200, la principal.

```bash
git push https://git.heroku.com/<app-verificador>.git "$COMMIT":refs/heads/main
git push https://git.heroku.com/<app-principal>.git "$COMMIT":refs/heads/main
```

Si Heroku rechaza el push, no se fuerza: se revisa primero qué commit tiene publicado.

### 6.5 Comprobar

Además de la sección 3, y **antes** de avisar a Alex.

**Sin Gemini:**

```bash
URL=$(heroku info -a <app-principal> -s | sed -n 's/^web_url=//p' | sed 's:/$::')
URLV=$(heroku info -a <app-verificador> -s | sed -n 's/^web_url=//p' | sed 's:/$::')
read -rs WEB; read -rs AUDITOR; read -rs REVISOR        # pega cada clave y Enter; no se muestran
codigo() { curl -s -o /dev/null -w "%{http_code}\n" "$@"; }
visto() { codigo -X POST "$URL/visto-bueno/V-no-existe" -H "Content-Type: application/json" \
          -d '{"decision":"aprobar","motivo":"prueba"}' "$@"; }

codigo "$URL/docs"; codigo "$URL/openapi.json"; codigo "$URLV/docs"        # 404 las tres
curl -sI -X GET "$URL/health" | grep -ciE "^(x-content-type-options|x-frame-options|content-security-policy|strict-transport-security):"   # 4
visto                                                                      # 401
visto -H "X-API-Key: $WEB"; visto -H "X-API-Key: $AUDITOR"                 # 403 y 403
visto -H "X-API-Key: $REVISOR"                                             # 404: la clave sirve, el veredicto no existe

# Ráfaga: 12 mensajes sin texto. No llegan al agente, pero cuentan. Esperado: 422 y, al pasar de 10, 429.
for i in $(seq 12); do codigo -X POST "$URL/chat" -H "X-API-Key: $WEB" -H "Content-Type: application/json" -d '{}' & done | sort | uniq -c
```

**Con Gemini,** una prueba a la vez, con ids y folios nuevos y ficticios:

| Prueba | Clave | Esperado |
|---|---|---|
| Pregunta de política por `/v1/chat/completions` | auditor | En `GET /registro/{id}`: `canal = auditor`, `modelo` y `version` con valor |
| Un gasto que cumple | web | Propuesta de aprobar, con `id_veredicto` |
| El mismo gasto, igual | web | El mismo `id_veredicto` |
| El mismo id con otro monto | web | «Observar», porque volvió con otros datos |
| Otro id con el mismo RUT, tipo y folio de un gasto anterior | web | «Observar», por documento repetido |
| Visto bueno de otro gasto aprobado, y pedir la reposición de su fondo | revisor y web | Entra a la reposición solo después del visto bueno |
| Señal de riesgo (DAN-003): en el mensaje y solo en la glosa | auditor y web | El texto fijo de orientación, sin veredicto |

Guarda cada `id_ejecucion`. Al terminar: `unset WEB AUDITOR REVISOR`.

### 6.6 Si algo falla

**Primero, pausar** (§5) si la app nueva responde pero se comporta mal. Conserva todos los controles y no toca la base.

**Volver a la versión anterior** solo si la app no arranca o la pausa no alcanza:

```bash
heroku maintenance:on -a <app-principal>
heroku rollback <versión anotada en 6.3> -a <app-principal>
heroku rollback <versión anotada en 6.2> -a <app-verificador>
```

`rollback` recupera el código y las variables, **no la base**. La versión del 21/12 (`d78422f`) funciona con la base
nueva, pero no tiene pausa, visto bueno ni control de reenvíos y duplicados. Por eso la app queda en mantenimiento hasta
decidir con Alex. Se quita con `heroku maintenance:off -a <app-principal>`.

> **Riesgo comprobado en local.** Si la versión anterior recibe de nuevo un gasto que ya tenía visto bueno, cambia sus
> datos pero deja el mismo `id_veredicto`. Al publicar otra vez la versión nueva, ese visto bueno vale para los datos
> cambiados: un gasto aprobado por $3.000 entró a la reposición por $90.000.

Si la versión anterior alcanzó a recibir gastos, **antes de pedir una reposición** busca los que volvió a
escribir:

```sql
-- heroku pg:psql -a <app-principal>   (solo lectura; esperado: 0 filas)
SELECT v.id_gasto, v.id_veredicto, x.monto AS monto_revisado, v.monto AS monto_actual,
       x.decision AS decision_revisada, v.decision AS decision_actual
FROM veredictos v JOIN versiones_veredicto x USING (id_veredicto)
WHERE (v.id_fondo, v.monto, v.decision, v.politica_sugerida, v.categoria_sugerida, v.cuenta_sugerida)
   IS DISTINCT FROM
      (x.id_fondo, x.monto, x.decision, x.politica_sugerida, x.categoria_sugerida, x.cuenta_sugerida)
   OR v.registrado_en IS DISTINCT FROM x.registrado_en;
```

1. **Si cambió el monto o la decisión**, Control de Gestión rechaza ese `id_veredicto` (`POST /visto-bueno/{id_veredicto}`)
   y el gasto sale de la reposición. Si responde 409 porque el agente ya lo había rechazado, tampoco entra: no hay que
   hacer nada más.
2. **Si esas columnas salen iguales**, pudo cambiar otro dato (proveedor, fecha, fondo o clasificación) o solo el motivo. La
   versión anterior no guarda el proveedor ni la fecha: se revisa a mano, con el documento. Ante la duda, se rechaza.
3. **Un `id_veredicto` rechazado aquí no se vuelve a aprobar.** Si el gasto se reenvía con su monto original, conserva
   el mismo id: la persona vería $3.000 y a la reposición entrarían $90.000. Si el gasto corresponde, se rinde **con un
   id nuevo**. Como el documento ya puede estar registrado, puede quedar en «observar», y ahí decide Control de Gestión.

La fila sigue saliendo en la consulta después del rechazo. Para confirmar que quedó bien, se pide la reposición del fondo y
se revisa que el gasto no esté.

**Lo que la consulta no puede ver:** si el gasto volvió con otro proveedor u otra fecha y el modelo repitió el motivo
palabra por palabra, la versión anterior no escribió nada. El registro conserva el monto y la decisión ya revisados.

**Restaurar el respaldo es el último recurso.** Reemplaza la base completa y se pierde todo lo guardado después de
6.2. Solo con el OK de Alex y Sebastián, y con la app en mantenimiento:
`heroku pg:backups:restore <id del respaldo> DATABASE_URL -a <app-principal>`

**Qué se probó** (2026-12-24, Postgres 16 local, datos ficticios, sin Gemini): sobre una misma base, guardar con
`d78422f`, después con `69545f7`, otra vez con `d78422f` y otra vez con `69545f7`. No se perdió ninguna fila, las dos
versiones leyeron y guardaron, y los gastos creados al volver atrás recibieron su `id_veredicto`. La consulta de arriba
encontró los gastos que cambiaron de monto o de proveedor, y el rechazo sacó de la reposición el de $90.000. Rendido con
un id nuevo, quedó en «observar» y, con el visto bueno, entró por $3.000. Alex repitió la prueba y encontró los casos 2 y 3.
También se respaldó y restauró esa base con `pg_dump` y `pg_restore`. **No se probó** en Heroku: ni `rollback` con estas versiones ni restaurar un respaldo de la app.
