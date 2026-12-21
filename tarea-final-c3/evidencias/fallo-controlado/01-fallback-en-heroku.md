# Resiliencia: un fallo real en Heroku que terminó en `fallback` sin inventar nada

Pauta: «Provoquen un fallo y demuestren qué hace el flujo sin inventar resultados ni repetir
indefinidamente.»

Capturado por Alex el 2026-11-29, **solo lectura** sobre Heroku. El fallo no se forzó: ocurrió en
una corrida normal por `/chat`, y el sistema lo resolvió con el modelo de respaldo.

## Caso · Revisión con boleta que terminó en `fallback`

- **Entorno:** Heroku, principal en producción · **fecha de la ejecución:** 2026-11-29T23:19:13.024834+00:00 (UTC)
- **`id_ejecucion`:** **`b0c5ce93-9feb-4500-81ff-f23cdf386293`**

**Solicitud** (README, bloque c): el gasto G-V01 (bencina de $45.000, fondo FR-001) con la boleta
`datos/boletas/boleta-05-monto-distinto-01.png`, que es la boleta 01 con otro monto impreso.
```bash
chat "$(cuerpo 'Revisa este gasto y su boleta adjunta.' "$GASTO_V01" datos/boletas/boleta-05-monto-distinto-01.png)"
registro
```

**Resultado esperado:** **OBSERVAR**, porque la boleta no cuadra en monto y el piso por verificación
baja la aprobación. Si una pieza falla, el turno no debe inventar datos ni quedarse esperando.

**Resultado obtenido**

1. **Hoy, `GET /registro/{id}`** (la fila de la tabla `ejecuciones` en Postgres):
```json
{
  "id_ejecucion": "b0c5ce93-9feb-4500-81ff-f23cdf386293",
  "fecha": "2026-11-29T23:19:13.024834+00:00",
  "ruta": "revisar_gasto",
  "pasos": 4,
  "herramientas_usadas": [
    "delegar_verificador",
    "buscar_politica",
    "consultar_fondo",
    "validar_gasto",
    "buscar_politica",
    "emitir_veredicto"
  ],
  "hubo_a2a": true,
  "estado_final": "fallback",
  "estado": "fallback",
  "duracion_ms": 43449
}
```
   `resultado` viene en `null`: el principal se reinició después (la prueba de memoria del
   2026-11-29), así que la respuesta completa ya no está en la memoria del proceso. Queda la fila.

2. **Al terminar la ejecución**, cuando el proceso todavía tenía la respuesta, `GET /registro/{id}`
   mostró lo siguiente. Lo leyó Alex al probar el README, y quedó escrito en la descripción del #134:
   - veredicto **OBSERVAR**;
   - verificación de la boleta: `leido.monto = 54000` contra los $45.000 declarados,
     `cuadra.monto = "no"`, y los otros cuatro campos en «sí» (confianza 1.0);
   - respuesta: «Decisión: OBSERVAR · Ajusté la propuesta del agente (APROBAR): la boleta no coincide
     con lo declarado en monto. Verificación de la boleta (confianza 1.00): no coincide en monto.»

**Qué pasó, en simple:**
- La ejecución terminó en **`fallback`** y tardó **43.4 s**. Para comparar: el mismo
  día, una revisión con boleta sin fallas tardó 9,4 s en Heroku (`f7934286-…`, en
  [diagnostico-heroku-2026-11-29.md](../../docs/diagnostico-heroku-2026-11-29.md)).
- `fallback` quiere decir que, en algún paso, el modelo principal (`MODELO_PRINCIPAL`) no respondió y
  contestó el de respaldo (`MODELO_RESPALDO`). Eso puede pasar en el router, en el ReAct o en el juez.
- El A2A no falló: `hubo_a2a = true` y el verificador entregó su lectura completa.
- **El resultado no cambió:** OBSERVAR, el correcto según la boleta. No se inventó ningún dato y la
  ejecución terminó con veredicto, dentro del tope.
- **Lo que el registro no dice:** qué paso falló, qué modelo respondió en cada paso y si el principal
  dio un timeout o un error. Los ~20 s de más calzan con un intento que agotó su tiempo máximo de
  20 s, pero eso es una inferencia que ya no se puede confirmar (ver «Logs de Heroku», al final).

**Observaciones:** es un fallo real, no simulado, y en producción. El turno avisó con
`estado_final = fallback`, dio la decisión correcta y no repitió llamadas sin límite (ver abajo).

## Por qué no repite indefinidamente

Hay límites en cada capa ([contratos §2](../../docs/contratos.md), «Tiempo por llamada a Gemini,
reintentos y peor caso»):
- **Tiempo máximo por llamada:**
  - router: `TIMEOUT_ROUTER_SEG` (10 s), con 1 reintento y después el respaldo;
  - ReAct y juez: 20 s por llamada, y con respaldo el principal intenta una sola vez;
  - verificador A2A: `TIMEOUT_A2A_SEG` (20 s).
- **Respaldo «pegajoso»:** si el principal falla una vez en una revisión, los pasos que siguen y el
  juez van directo al respaldo, sin volver a esperar al principal.
- **Tope de pasos del ReAct:** `MAX_PASOS_REACT` (6).
- **Tope global:** `TIEMPO_MAX_EJECUCION_SEG` (90 s). Si una ejecución lo supera, termina en `error`,
  sin veredicto y con un `detail` que lo explica.

Con el principal caído durante toda una revisión con boleta, el peor caso calculado es ≈ 75–83 s, bajo
ese tope.

## Otras evidencias de fallo

| Falla | Evidencia | Qué hace el flujo |
|---|---|---|
| **Provocada en Heroku:** boleta con base64 inválido | [03-fallo-provocado-heroku.md](03-fallo-provocado-heroku.md) | `fallback` y «observar»; la rechaza el principal antes de llamar al verificador |
| **Provocada en local, por `/chat`:** el verificador no responde (`FORZAR_FALLO_A2A=1`) | [02-fallo-provocado-local.md](02-fallo-provocado-local.md) | `fallback` y «observar», sin lectura inventada; con control sin falla |
| A2A forzado (captura de la delegación) | [fallo-forzado-boleta-02-monto-distinto.md](../a2a/fallo-forzado-boleta-02-monto-distinto.md) | Error estructurado, sin ningún campo leído |
| Verificador apagado (captura de la delegación) | [fallo-verificador-apagado-boleta-02-monto-distinto.md](../a2a/fallo-verificador-apagado-boleta-02-monto-distinto.md) | `sin_conexion`, igual que arriba |

La prueba de Tesorería (n8n) caído pertenece a la ampliación n8n y **no se cuenta** como resiliencia de la base.

## Logs de Heroku: no se pudieron extraer (nota del 2026-11-30)

Heroku ya había rotado las líneas de esta ejecución cuando se intentó sacarlas (Sebastián, 2026-11-30):
**no hay extracto y no se sabe qué modelo respondió** ni en qué paso falló el principal.

La evidencia de esta ejecución se apoya en su `GET /registro/{id}`: la fila de arriba (`fallback`, 43,4 s,
`hubo_a2a = true`, las herramientas) y lo que mostró cuando la respuesta aún estaba en memoria
(OBSERVAR y la lectura del verificador), anotado en la descripción del #134.
