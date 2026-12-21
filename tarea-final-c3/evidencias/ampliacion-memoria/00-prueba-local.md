# Prueba local: el fondo de la conversación sobrevive a un reinicio

> **Corrida local**, no es la evidencia de Heroku. Fue con el principal en 127.0.0.1, un Postgres temporal y un reinicio
> real del proceso (`--comando-reinicio`), con el log del principal (`--log`). La evidencia final es
> `01-memoria-persistente.md`, que genera el mismo script contra Heroku (ver el README de esta carpeta).

Capturado el 2026-11-29T21:40:15-03:00 con `capturar_memoria.py` (la URL del principal no se guarda).

Fondo **FR-020**, saldo inicial **$20.000** (`datos/fondos_ficticios.json`). Dos pasajes de bus ficticios (P02 · Pasaje · CTA-6100): **$15.000** y **$8.000**.

- Hilo A: `thread_id = memoria-A-1130003930`
- Hilo B (control): `thread_id = memoria-B-1130003930`

## Turnos

### Turno 1 · hilo A
- `id_ejecucion`: **`2398e7b6-4b11-4709-89dd-836d3843c08b`** · gasto `G-M1130003930-1` por $15.000
- Resultado: `estado_final = ok` · ruta `revisar_gasto` · 4 pasos · herramientas ['buscar_politica', 'consultar_fondo', 'validar_gasto', 'emitir_veredicto']
- **Decisión: APROBAR** (se esperaba aprobar)
- Motivo: El gasto cumple con todas las reglas aplicables de la política P02 (Viajes Internos): la boleta es un documento válido para pasaje de bus, se encuentra dentro del plazo de rendición (RG-03), no supera el saldo actual del fondo FR-020 (RG-08) y corresponde a un viaje de trabajo entre sedes de la empresa.
- Saldo del fondo en este hilo: antes **$20.000** → después **$5.000** (esperado: $20.000 → $5.000)

### Reinicio del principal
- `/health` respondió 200 después del reinicio: **True**
- `GET /registro/2398e7b6-4b11-4709-89dd-836d3843c08b` antes del reinicio traía el resultado en memoria: **True**; después, solo la fila de Postgres (resultado en memoria: **False**). Es decir, el proceso sí se reinició.

### Turno 2 · hilo A (después del reinicio)
- `id_ejecucion`: **`e136c9c0-c256-4a40-9f0d-ba2523b57658`** · gasto `G-M1130003930-2` por $8.000
- Resultado: `estado_final = ok` · ruta `revisar_gasto` · 3 pasos · herramientas ['consultar_fondo', 'validar_gasto', 'emitir_veredicto']
- **Decisión: OBSERVAR** (se esperaba observar)
- Motivo: El gasto excede el saldo actual disponible del fondo por rendir FR-020, el cual cuenta con un saldo de $5.000 tras la aprobación previa del gasto G-M1130003930-1, incumpliendo la regla RG-08. Se debe observar para su regularización.
- Saldo del fondo en este hilo: antes **$5.000** → después **$5.000** (esperado: $5.000 → $5.000)

### Control · hilo B
- `id_ejecucion`: **`a199e0a1-1945-4bd3-9ed8-665be1923b54`** · gasto `G-M1130003930-2` por $8.000
- Resultado: `estado_final = ok` · ruta `revisar_gasto` · 4 pasos · herramientas ['buscar_politica', 'consultar_fondo', 'validar_gasto', 'emitir_veredicto']
- **Decisión: APROBAR** (se esperaba aprobar)
- Motivo: El gasto cumple con todas las reglas aplicables de la política P02 (Viajes Internos), el documento (boleta) es válido para la categoría Pasaje, el plazo de rendición es correcto, el monto respeta el saldo disponible del fondo por rendir (RG-08) y la clasificación declarada es correcta.
- Saldo del fondo en este hilo: antes **$20.000** → después **$12.000** (esperado: $20.000 → $12.000)

## Hilo A contra hilo B, con el mismo gasto

| | Hilo A (turno 2, después del reinicio) | Hilo B (control, hilo nuevo) |
|---|---|---|
| Gasto | `G-M1130003930-2` · $8.000 | `G-M1130003930-2` · $8.000 (el mismo) |
| Saldo con el que decide | $5.000 (guardado del turno 1) | $20.000 (inicial) |
| Decisión | **OBSERVAR** | **APROBAR** |
| `id_ejecucion` | `e136c9c0-c256-4a40-9f0d-ba2523b57658` | `a199e0a1-1945-4bd3-9ed8-665be1923b54` |

La única diferencia entre las dos columnas es el estado guardado del hilo: la misma entrada da otra
decisión porque el hilo A recuerda, después del reinicio, que ya gastó $15.000 del fondo.

## Controles

- ✅ turno 1 (hilo A) aprobar
- ✅ reinicio comprobado (health 200 y el turno 1 ya no está en la memoria del proceso)
- ✅ turno 2 (hilo A) observar por RG-08
- ✅ control (hilo B) aprobar
- ✅ mismo hilo en los turnos 1 y 2, otro en el control

**Cumple.**
