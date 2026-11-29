# Lista de chequeo del despliegue (Heroku)

Para Sebastián y para la ventana del #119. Los comandos **no muestran valores**: solo nombres,
códigos HTTP y huellas. Siempre con `-a <app>`. Reemplaza `<app-principal>` y `<app-verificador>`
por los nombres de las apps.

## 1. Config Vars

### Las dos apps

| Variable | Para qué |
|---|---|
| `APP_BASE` | Buildpack de monorepo: `tarea-final-c2` |
| `APP_MODULE` | Qué levanta el `Procfile`: `api.app:app` (principal) o `src.verificador.app:app` (verificador) |
| `GOOGLE_API_KEY` | Clave de Gemini *(secreta)* |
| `MODELO_PRINCIPAL` | `gemini-3.5-flash-lite` |
| `NIVEL_RAZONAMIENTO` | `minimal` (router y verificador) |
| `TOKEN_A2A` | Token del canal A2A *(secreto)*. **Debe ser IGUAL en las dos apps**: si no, cada encargo da 401 |
| `URL_VERIFICADOR` | URL pública del **verificador**, sin barra final, en las dos apps: el principal delega ahí y el verificador la publica en su ficha |
| `WEB_CONCURRENCY` | **`1`**. uvicorn la usa como número de workers, y el buildpack de Python puede ponerle otro valor |

### Solo el principal

| Variable | Para qué | Valor recomendado |
|---|---|---|
| `API_KEY_SERVICIO` | Clave de `/chat` y `/registro` (`X-API-Key`) | *(secreta)* |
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
| `FORZAR_FALLO_A2A` | Solo para la evidencia de fallo controlado | `0` |
| `MOSTRAR_TRAZAS` | Traza paso a paso del ReAct en `heroku logs` (ver abajo) | `1` |
| `PYTHONUNBUFFERED` | Que las trazas (`print`) salgan en orden con el log, sin esperar el búfer | `1` |

**Un solo proceso web en el principal:** 1 dyno `web`, sin `--workers` y con `WEB_CONCURRENCY=1`.
El estado `en_proceso` de `/chat` vive en la memoria del proceso (contratos §2).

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

# TOKEN_A2A igual en las dos apps: deben salir dos huellas iguales (no muestra el token):
heroku config:get TOKEN_A2A -a <app-principal> | sha256sum
heroku config:get TOKEN_A2A -a <app-verificador> | sha256sum

# Valores NO secretos, para confirmarlos:
for v in MAX_PASOS_REACT TIMEOUT_ROUTER_SEG TIEMPO_MAX_EJECUCION_SEG WEB_CONCURRENCY FORZAR_FALLO_A2A MOSTRAR_TRAZAS PYTHONUNBUFFERED; do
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

ID=$(curl -s -X POST "$URL/chat" -H "X-API-Key: $CLAVE" -H "Content-Type: application/json" \
     -d '{"texto":"¿Cuál es el plazo para rendir un gasto?"}' \
     | python3 -c "import json,sys; print(json.load(sys.stdin)['id_ejecucion'])")       # 202
echo "id_ejecucion: $ID"
sleep 10; curl -s "$URL/registro/$ID" -H "X-API-Key: $CLAVE" | python3 -m json.tool    # estado ok, ruta consulta_politica

# Migración del CHECK (#123): corre sola en el primer /chat o GET /registro después del deploy.
heroku logs -a <app-principal> -n 1500 | grep "CHECK de ruta"        # solo la primera vez
heroku pg:psql -a <app-principal> -c "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = 'ejecuciones'::regclass AND contype = 'c';"
#   esperado: ejecuciones_ruta_check con 'sin_ruta' en la lista
heroku pg:psql -a <app-principal> -c "SELECT ruta, count(*) FROM ejecuciones GROUP BY ruta;"   # mismas filas que antes

# Verificador: health público y encargo sin token → 401.
URLV=$(heroku info -a <app-verificador> -s | sed -n 's/^web_url=//p' | sed 's:/$::')
curl -s -o /dev/null -w "verificador health: %{http_code}\n" "$URLV/health"           # 200
curl -s -o /dev/null -w "A2A sin token: %{http_code}\n" -X POST "$URLV/" \
     -H "Content-Type: application/json" -d '{}'                                        # 401
unset CLAVE
```

## 4. Ventana del #119 (catálogo v2 + migración de Neo4j)

El catálogo v2 y Neo4j v1 **no conviven**: con uno actualizado y el otro no, toda consulta
GraphRAG (`tope_para`) falla con «resultado incompatible». Comprobado en el #119. Los pasos 1 a 3 van
**seguidos, con Eduardo y Sebastián conectados a la vez**. Entre medio nadie despliega `main`, ni
corre el evaluador, ni captura evidencia de GraphRAG.

| Paso | Quién | Qué |
|---|---|---|
| 0 | Eduardo | `git merge main` en su rama. Recomendado: que `CONSULTA_FONDOS_HABILITADA` se lea del entorno (apagada si falta). Sacar el PR de borrador |
| 1 | Alex | Unir el #119 a `main` con el flag apagado, al empezar la ventana |
| 2 | Eduardo | Respaldo y `migrar --verificar-previa`, `--aplicar` y `--verificar-posterior` (`src/conocimiento/grafo/prototipo_fondos/MIGRACION.md`). Comprobar que `tope_para` vuelve a responder: Jefe de tienda P03:hotel → 325000 |
| 3 | Sebastián | Desplegar `main` (sección 3 de esta página) y activar `CONSULTA_FONDOS_HABILITADA` (Config Var, si se hizo el paso 0) |
| 4 | Eduardo | Capturar por `/chat` en Heroku, con su `id_ejecucion`, la pregunta de FR-020 y una consulta GraphRAG normal (`tope_para`) |

**Marcha atrás si falla el paso 2:**
1. `migrar --revertir` deja Neo4j en v1.
2. Revertir el merge del #119 en `main` (`git revert -m 1 <merge>`, por PR).
3. Si alcanzó a desplegarse, volver a desplegar.

Así el código y el grafo vuelven a coincidir.
