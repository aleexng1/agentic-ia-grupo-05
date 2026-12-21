# Extractos de heroku logs (principal grupo05-tf-principal-seba)

Fuente: `heroku logs -a grupo05-tf-principal-seba -n 1500`. Solo líneas de las ejecuciones citadas. Sin claves ni valores de configuración.

> Extracto aportado por Sebastián el 2026-11-30, de las ejecuciones de
> [03-fallo-provocado-heroku.md](03-fallo-provocado-heroku.md). Es un **extracto filtrado**: no trae las
> líneas del router ni la traza del ReAct. Al integrarlo (Alex) se redactó la dirección del verificador
> (`[REDACTADO]`), se quitaron del bloque de `e2c8d231` tres líneas que eran de `0d5d9d61` (ya están en su
> bloque) y se dejó fuera lo que no era de estas dos ejecuciones. Las horas son UTC.
>
> **Qué muestra:**
> - `e2c8d231` (boleta inválida): `encargo_invalido` y **ninguna** línea `a2a · encargo →` entre
>   «aceptado» y el cierre: no se llamó al verificador. Termina en `fallback`.
> - `0d5d9d61` (control): el encargo al verificador y su respuesta (confianza 1.00). Termina en `ok`.

## e2c8d231 (boleta inválida)

```
2026-11-30 21:51:09 INFO    [tarea_final] chat · e2c8d231-c3b4-468f-9b0b-d62d16c869cd · aceptado en segundo plano (tope 90 s)
2026-11-30 21:51:10 WARNING [tarea_final] a2a · verificador no disponible · encargo_invalido · la imagen no es base64 válido
2026-11-30 21:51:16 INFO    [tarea_final] ejecución e2c8d231-c3b4-468f-9b0b-d62d16c869cd · ruta=revisar_gasto · estado=fallback · 7417 ms · a2a=True · herramientas=delegar_verificador,buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto
2026-11-30 21:51:16 INFO    [tarea_final] chat · e2c8d231-c3b4-468f-9b0b-d62d16c869cd · «Revisa este gasto y su boleta adjunta.» → revisar_gasto
```

## 0d5d9d61 (control)

```
2026-11-30 21:51:23 INFO    [tarea_final] chat · 0d5d9d61-8902-4036-aa50-4f4c15be6d56 · aceptado en segundo plano (tope 90 s)
2026-11-30 21:51:24 INFO    [tarea_final] a2a · encargo → [REDACTADO] · imagen image/png 42579 bytes · tiempo límite 20 s
2026-11-30 21:51:35 INFO    [tarea_final] a2a · respuesta ← verificador · confianza=1.00 · no cuadra: -
2026-11-30 21:51:40 INFO    [tarea_final] ejecución 0d5d9d61-8902-4036-aa50-4f4c15be6d56 · ruta=revisar_gasto · estado=ok · 17549 ms · a2a=True · herramientas=delegar_verificador,buscar_politica,consultar_fondo,validar_gasto,emitir_veredicto
2026-11-30 21:51:41 INFO    [tarea_final] chat · 0d5d9d61-8902-4036-aa50-4f4c15be6d56 · «Revisa este gasto y su boleta adjunta.» → revisar_gasto
```
