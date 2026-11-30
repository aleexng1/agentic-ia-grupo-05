# Resiliencia · falla provocada en Heroku: una boleta que no se puede leer

> **Qué es:** una falla **real en el servicio desplegado**, provocada con la entrada. La boleta llega con un
> `datos_base64` que no es base64 ni una imagen. No se cambió código, configuración ni Config Vars.
> - **Quién la rechaza:** el **principal**, en su paso de delegación (`delegar_verificador`), **antes** de
>   llamar al verificador. Responde `tipo_fallo = "encargo_invalido"`. **El verificador no la rechaza,
>   porque no la recibe** (así está en el código; falta confirmarlo con el log).
> - No es la falla **simulada** en local ([02](02-fallo-provocado-local.md), `FORZAR_FALLO_A2A=1`).
> - No es la falla **espontánea** del modelo en Heroku ([01](01-fallback-en-heroku.md), `b0c5ce93-…`).
> - La de n8n caído pertenece a la ampliación n8n y **no se cuenta** en la base.

Pauta: «Ante una falla o un timeout hay fallback o un mensaje claro, sin inventar datos y sin repetir
indefinidamente.»

- **Entorno:** principal en Heroku (release v33, informado) · **fecha:** 2026-11-30T18:51:09-03:00
- `GET /health` antes de cada corrida: HTTP 200.

## Entrada

`POST $URL/chat` con `X-API-Key: $CLAVE`. Es el caso V-01 del golden set (el mismo de la prueba local), con
la imagen dañada a propósito:
```json
{
  "thread_id": "evidencia-heroku-falla-20261130T185108",
  "texto": "Revisa este gasto y su boleta adjunta.",
  "gasto": {
    "id": "G-V01",
    "fecha_gasto": "2026-10-02",
    "fecha_rendicion": "2026-10-06",
    "monto": 45000,
    "tipo_documento": "boleta",
    "proveedor": "Estación de Servicio El Roble (ficticia)",
    "glosa": "Bencina auto propio para visitar tiendas de Temuco",
    "politica_declarada": "Vehículos Propios",
    "categoria_declarada": "Gasolina (vehículo propio)",
    "unidad_negocio": "TIE",
    "id_fondo": "FR-001",
    "rut_emisor": "11.111.111-1",
    "folio": "000123"
  },
  "imagen": {
    "mime_type": "image/png",
    "datos_base64": "ESTO NO ES UNA IMAGEN: texto de prueba, no es base64 !!!"
  }
}
```

## Resultado esperado

El principal acepta el mensaje (202), no puede verificar la boleta, no inventa su lectura y no aprueba lo
que no pudo verificar: **`fallback`** y **OBSERVAR**.

## Corrida 1 · con la boleta inválida

- **`id_ejecucion`: `e2c8d231-c3b4-468f-9b0b-d62d16c869cd`**
- `POST /chat` → HTTP **202** (el principal acepta el mensaje):
```json
{
  "id_ejecucion": "e2c8d231-c3b4-468f-9b0b-d62d16c869cd",
  "estado": "en_proceso",
  "consultar": "/registro/e2c8d231-c3b4-468f-9b0b-d62d16c869cd",
  "thread_id": "evidencia-heroku-falla-20261130T185108"
}
```
- `GET /registro/{id}` → HTTP 200, 8.7 s desde el POST:
```json
{
  "id_ejecucion": "e2c8d231-c3b4-468f-9b0b-d62d16c869cd",
  "fecha": "2026-11-30T21:51:09.259562+00:00",
  "ruta": "revisar_gasto",
  "estado": "fallback",
  "estado_final": "fallback",
  "pasos": 4,
  "herramientas_usadas": [
    "delegar_verificador",
    "buscar_politica",
    "consultar_fondo",
    "validar_gasto",
    "emitir_veredicto"
  ],
  "hubo_a2a": true,
  "duracion_ms": 7417,
  "detail": null
}
```
- `resultado.verificacion`:
```json
{
  "disponible": false,
  "tipo_fallo": "encargo_invalido",
  "motivo": "la imagen no es base64 válido"
}
```
- `resultado.veredicto`:
```json
{
  "decision": "observar",
  "motivo": "El gasto cumple con todas las normas de la política P01 (Vehículos Propios), la boleta es válida, fue rendido dentro del plazo (RG-03), no supera el saldo del fondo por rendir FR-001 (RG-08) y corresponde a un traslado laboral justificado. [Ajustado de APROBAR a OBSERVAR: no se pudo verificar la boleta con el agente verificador.]",
  "politica_sugerida": "P01",
  "categoria_sugerida": "Gasolina (vehículo propio)",
  "cuenta_sugerida": "CTA-5100"
}
```
- `resultado.respuesta`:
```text
Decisión: OBSERVAR

Ajusté la propuesta del agente (APROBAR): no se pudo verificar la boleta con el agente verificador.

No se pudo verificar la boleta con el agente verificador: la imagen no es base64 válido.
```

## Corrida 2 · control, el mismo gasto con la boleta válida

- **`id_ejecucion`: `0d5d9d61-8902-4036-aa50-4f4c15be6d56`** · `thread_id`: `evidencia-heroku-control-20261130T185122`
- Imagen: `datos/boletas/boleta-01-cuadra.png` (42579 bytes, sha256 `dbd473e801de6cdc…`), en base64.
- `POST /chat` → HTTP 202; `GET /registro/{id}` → HTTP 200:
```json
{
  "id_ejecucion": "0d5d9d61-8902-4036-aa50-4f4c15be6d56",
  "fecha": "2026-11-30T21:51:23.443961+00:00",
  "ruta": "revisar_gasto",
  "estado": "ok",
  "estado_final": "ok",
  "pasos": 4,
  "herramientas_usadas": [
    "delegar_verificador",
    "buscar_politica",
    "consultar_fondo",
    "validar_gasto",
    "emitir_veredicto"
  ],
  "hubo_a2a": true,
  "duracion_ms": 17549,
  "detail": null
}
```
- `resultado.verificacion` (esta vez el verificador leyó la boleta):
```json
{
  "disponible": true,
  "leido": {
    "monto": 45000,
    "fecha": "2026-10-02",
    "rut_emisor": "11.111.111-1",
    "folio": "000123",
    "categoria": "Gasolina 95 octanos"
  },
  "cuadra": {
    "monto": "sí",
    "fecha": "sí",
    "rut_emisor": "sí",
    "folio": "sí",
    "categoria": "sí"
  },
  "confianza": 1.0,
  "observaciones": "Documento de prueba perfectamente legible."
}
```
- `resultado.respuesta`:
```text
Decisión: APROBAR
Política: P01
Categoría: Gasolina (vehículo propio)
Cuenta: CTA-5100
Motivo: El gasto cumple con todas las reglas de la política P01 (Vehículos Propios). Presenta una boleta válida, se encuentra dentro del plazo de rendición (RG-03), el saldo del fondo FR-001 es suficiente (RG-08) y la clasificación de la política y categoría es correcta para un desplazamiento en vehículo propio con fines laborales (RG-02).

Verificación de la boleta (confianza 1.00): todos los campos coinciden con lo declarado.
```

## Comparación

| | Boleta inválida | Boleta válida |
|---|---|---|
| `id_ejecucion` | `e2c8d231-c3b4-468f-9b0b-d62d16c869cd` | `0d5d9d61-8902-4036-aa50-4f4c15be6d56` |
| `POST /chat` | 202 | 202 |
| `estado_final` | **`fallback`** | `ok` |
| Decisión | **OBSERVAR** | APROBAR |
| `verificacion.disponible` | `false` (`encargo_invalido`) | `true` |
| `hubo_a2a` | `true` | `true` |
| Pasos del ReAct | 4 | 4 |
| Duración | 7417 ms | 17549 ms |

## Observaciones

- **`hubo_a2a = true` aunque no se envió nada:** indica que el turno pasó por la delegación, no que el
  verificador haya recibido el encargo. Lo mismo con `delegar_verificador` en `herramientas_usadas`.
- **El mensaje a la persona** dice «no se pudo verificar la boleta con el agente verificador: la imagen no es
  base64 válido»: el motivo es claro, aunque el rechazo ocurre en el principal.
- **No repite:** la validación falla al instante, sin reintentos; la ejecución completa tardó 7.4 s, bajo el tope de 90 s.
- **Lo que el registro no dice:** si además algún modelo pasó al respaldo. La falta de verificación ya basta
  para el `fallback`; el log lo confirmaría.
- **Efecto en el registro de producción** (datos ficticios). La reposición de FR-001 pasó de **$52.800** (G-001, G-0101; `0e4dcdb1-3dba-48ed-9f1a-c4340147ba31`) a **$97.800** (G-001, G-0101, G-V01;
  `ae353d8c-6a9c-4941-8a69-4594eca43e6f`): `G-V01` no estaba aprobado y la corrida de control lo dejó aprobado.

## Cómo repetirlo

Con `URL`, `CLAVE`, las funciones `chat` y `registro`, y `GASTO_V01` de la sección 2 del
[README](../../README.md):
```bash
chat '{"texto":"Revisa este gasto y su boleta adjunta.","gasto":'"$GASTO_V01"',"imagen":{"mime_type":"image/png","datos_base64":"ESTO NO ES UNA IMAGEN: texto de prueba, no es base64 !!!"}}'
registro        # estado_final fallback, verificacion.tipo_fallo encargo_invalido
chat "$(cuerpo 'Revisa este gasto y su boleta adjunta.' "$GASTO_V01" datos/boletas/boleta-01-cuadra.png)"
registro        # control: ok / aprobar
```
Cada corrida escribe en el registro de veredictos (`G-V01` queda en observar o en aprobar, según la última).

## Extracto de heroku logs

pendiente: extracto de heroku logs de las ejecuciones `e2c8d231-c3b4-468f-9b0b-d62d16c869cd` y `0d5d9d61-8902-4036-aa50-4f4c15be6d56` (lo pega quien tenga la Heroku CLI,
sin claves ni IP). Qué debería verse:
- en `e2c8d231-c3b4-468f-9b0b-d62d16c869cd`: la línea `a2a · verificador no disponible · encargo_invalido` y **ninguna** `a2a · encargo →`;
- en `0d5d9d61-8902-4036-aa50-4f4c15be6d56`: `a2a · encargo →` y `a2a · respuesta ← verificador`.

```text
(pendiente)
```
