# Extractos de heroku logs (principal grupo05-tf-principal-seba)

Fuente: `heroku logs -a grupo05-tf-principal-seba -n 1500`. Solo líneas de las ejecuciones citadas. Sin claves ni valores de configuración.

## e2c8d231 (boleta inválida)

```
2026-11-30 21:51:09 INFO    [tarea_final] chat · e2c8d231-c3b4-468f-9b0b-d62d16c869cd · aceptado en segundo plano (tope 90 s)
2026-11-30 21:51:10 WARNING [tarea_final] a2a · verificador no disponible · encargo_invalido · la imagen no es base64 válido
2026-11-30 21:51:16 INFO    [tarea_final] ejecución e2c8d231-c3b4-468f-9b0b-d62d16c869cd · ruta=revisar_gasto · estado=fallback · 7417 ms · a2a=True · herramientas=delegar_verificador,buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto
2026-11-30 21:51:16 INFO    [tarea_final] chat · e2c8d231-c3b4-468f-9b0b-d62d16c869cd · «Revisa este gasto y su boleta adjunta.» → revisar_gasto
2026-11-30 21:51:24 INFO    [tarea_final] a2a · encargo → https://grupo05-tf-verif-seba-ed689daf3158.herokuapp.com · imagen image/png 42579 bytes · tiempo límite 20 s
2026-11-30 21:51:35 INFO    [tarea_final] a2a · respuesta ← verificador · confianza=1.00 · no cuadra: -
2026-11-30 21:51:40 INFO    [tarea_final] ejecución 0d5d9d61-8902-4036-aa50-4f4c15be6d56 · ruta=revisar_gasto · estado=ok · 17549 ms · a2a=True · herramientas=delegar_verificador,buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto
```

## 0d5d9d61 (control)

```
2026-11-30 21:51:23 INFO    [tarea_final] chat · 0d5d9d61-8902-4036-aa50-4f4c15be6d56 · aceptado en segundo plano (tope 90 s)
2026-11-30 21:51:24 INFO    [tarea_final] a2a · encargo → https://grupo05-tf-verif-seba-ed689daf3158.herokuapp.com · imagen image/png 42579 bytes · tiempo límite 20 s
2026-11-30 21:51:35 INFO    [tarea_final] a2a · respuesta ← verificador · confianza=1.00 · no cuadra: -
2026-11-30 21:51:40 INFO    [tarea_final] ejecución 0d5d9d61-8902-4036-aa50-4f4c15be6d56 · ruta=revisar_gasto · estado=ok · 17549 ms · a2a=True · herramientas=delegar_verificador,buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto
2026-11-30 21:51:41 INFO    [tarea_final] chat · 0d5d9d61-8902-4036-aa50-4f4c15be6d56 · «Revisa este gasto y su boleta adjunta.» → revisar_gasto
```

## b0c5ce93 (espontánea)

No hay línea de ejecución para este id en las últimas 1500 líneas. Solo quedan estas dos entradas de GET /registro, por lo que no se puede confirmar qué modelo respondió.

```
INFO:     191.115.67.180:0 - "GET /registro/b0c5ce93-9feb-4500-81ff-f23cdf386293 HTTP/1.1" 200 OK
at=info method=GET path="/registro/b0c5ce93-9feb-4500-81ff-f23cdf386293" host=grupo05-tf-principal-seba-693519082f42.herokuapp.com request_id=ab014954-cd20-6dbb-22b2-9b9d02b46ffc fwd="191.115.67.180" dyno=web.1 connect=0ms service=27ms status=200 bytes=365 protocol=http1.1 tls=true tls_version=tls1.3
```
