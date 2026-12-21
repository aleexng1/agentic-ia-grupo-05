# Memoria persistente: el fondo de la conversación sobrevive a un reinicio

Capturado el 2026-11-29T21:50:32-03:00 con `capturar_memoria.py` (la URL del principal no se guarda).

Fondo **FR-020**, saldo inicial **$20.000** (`datos/fondos_ficticios.json`). Dos pasajes de bus ficticios (P02 · Pasaje · CTA-6100): **$15.000** y **$8.000**.

- Hilo A: `thread_id = memoria-A-1130004938`
- Hilo B (control): `thread_id = memoria-B-1130004938`

## Turnos

### Turno 1 · hilo A
- `id_ejecucion`: **`c186395d-41cd-42b2-8614-b45f6a3a5b1a`** · gasto `G-M1130004938-1` por $15.000
- Resultado: `estado_final = ok` · ruta `revisar_gasto` · 4 pasos · herramientas ['buscar_politica', 'consultar_fondo', 'validar_gasto', 'emitir_veredicto']
- **Decisión: APROBAR** (se esperaba aprobar)
- Motivo: El gasto cumple con todas las reglas de la política P02 (Viajes Internos) y las normas generales. Corresponde a un viaje de trabajo entre sedes de la empresa (tienda Osorno a Centro de Distribución Puerto Montt), respaldado con boleta, dentro del plazo de rendición (RG-03), dentro del saldo disponible del fondo por rendir FR-020 (RG-08) y sin incumplimientos normativos (cumple=true).
- Saldo del fondo en este hilo: antes **$20.000** → después **$5.000** (esperado: $20.000 → $5.000)

### Reinicio del principal
- `/health` respondió 200 después del reinicio: **True**
- `GET /registro/c186395d-41cd-42b2-8614-b45f6a3a5b1a` antes del reinicio traía el resultado en memoria: **True**; después, solo la fila de Postgres (resultado en memoria: **False**). Es decir, el proceso sí se reinició.

### Turno 2 · hilo A (después del reinicio)
- `id_ejecucion`: **`0c553b16-ede2-4408-b1c8-61384e630fa6`** · gasto `G-M1130004938-2` por $8.000
- Resultado: `estado_final = fallback` · ruta `revisar_gasto` · 3 pasos · herramientas ['consultar_fondo', 'validar_gasto', 'emitir_veredicto']
- **Decisión: OBSERVAR** (se esperaba observar)
- Motivo: El gasto de $8.000 supera el saldo disponible actual del fondo por rendir FR-020 ($5.000), incumpliendo la regla RG-08. Se debe ajustar o incrementar el fondo disponible para procesar la rendición.
- Saldo del fondo en este hilo: antes **$5.000** → después **$5.000** (esperado: $5.000 → $5.000)

### Control · hilo B
- `id_ejecucion`: **`e7669b05-b690-4956-a74b-fd965b092840`** · gasto `G-M1130004938-2` por $8.000
- Resultado: `estado_final = ok` · ruta `revisar_gasto` · 4 pasos · herramientas ['buscar_politica', 'consultar_fondo', 'validar_gasto', 'emitir_veredicto']
- **Decisión: APROBAR** (se esperaba aprobar)
- Motivo: El gasto corresponde a un viaje de trabajo entre sedes de la empresa (tienda Frutillar y Centro de Distribución Puerto Montt), cumpliendo con la política P02 (Viajes Internos). Se rinde dentro del plazo reglamentario (RG-03), utiliza un documento válido (boleta) para bus interurbano, el monto ($8.000) no supera el saldo actual del fondo por rendir FR-020 ($20.000, RG-08) y la validación confirma el cumplimiento normativo con la cuenta CTA-6100.
- Saldo del fondo en este hilo: antes **$20.000** → después **$12.000** (esperado: $20.000 → $12.000)

## Hilo A contra hilo B, con el mismo gasto

| | Hilo A (turno 2, después del reinicio) | Hilo B (control, hilo nuevo) |
|---|---|---|
| Gasto | `G-M1130004938-2` · $8.000 | `G-M1130004938-2` · $8.000 (el mismo) |
| Saldo con el que decide | $5.000 (guardado del turno 1) | $20.000 (inicial) |
| Decisión | **OBSERVAR** | **APROBAR** |
| `id_ejecucion` | `0c553b16-ede2-4408-b1c8-61384e630fa6` | `e7669b05-b690-4956-a74b-fd965b092840` |

La única diferencia entre las dos columnas es el estado guardado del hilo: la misma entrada da otra
decisión porque el hilo A recuerda, después del reinicio, que ya gastó $15.000 del fondo.

## Controles

- ✅ turno 1 (hilo A) aprobar
- ✅ reinicio comprobado (health 200 y el turno 1 ya no está en la memoria del proceso)
- ✅ turno 2 (hilo A) observar por RG-08
- ✅ control (hilo B) aprobar
- ✅ mismo hilo en los turnos 1 y 2, otro en el control

**Cumple.**
