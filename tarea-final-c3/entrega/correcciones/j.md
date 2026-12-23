# Punto j · El mismo documento en dos gastos: observar

Responsable: Sebastián. Rama `c3tf/sebastian-registro`. Regla del caso de negocio: **AUD-09** (el mismo documento no
se aprueba dos veces). Fecha: 22 de diciembre de 2026.

La primera auditoría no lo detectó porque ninguna prueba envió un gasto completo. Lo encontró la revisión inicial del grupo.

## 1. Qué fallaba
La misma boleta se podía rendir dos veces con ids distintos: las dos quedaban aprobadas y las dos entraban a la reposición.

## 2. Causa
El RUT del emisor y el folio solo se usaban para comparar la foto de la boleta. No llegaban al registro, así que no había
con qué saber si el documento ya se había rendido.

## 3. Qué cambió
- `versiones_veredicto` guarda el RUT del emisor y el folio.
- Si otro gasto ya usó el mismo **RUT emisor + tipo + folio**, queda en «observar», salvo que las reglas exijan rechazar. El
  motivo nombra el gasto y el veredicto anteriores.
- El primero que usó el documento conserva su veredicto.
- Se comparan normalizados: «76.123.456-7» y «76123456-7», o «000123» y «N° 123», son lo mismo.
- Cambiar el RUT o el folio de un gasto cuenta como volver con otros datos ([punto k](k.md)). Omitirlos no es un cambio.
- Es un control del sistema, no una regla RG-11 de la política. El contrato está en `docs/contratos.md`, §§2, 8 y 15.

## 4. La misma prueba, antes y después

`tests/test_documento_duplicado.py`, con un Postgres local de prueba y sin Gemini. Entra por el grafo, como `/chat`. El
modelo está guionado y **siempre propone aprobar**. Es el mismo archivo en las dos corridas.

| Comprobación | Antes (`a12dee7`) | Después |
|---|---|---|
| Mismo documento en otro gasto, también con otro monto, otra escritura o como JSON en el texto | Aprueba los dos | Observa el segundo |
| El primero conserva su veredicto y el segundo sigue en «observar» | Falla | Pasa |
| Cambiar el folio de un gasto ya revisado | Aprueba | Observa |
| Omitir el documento al reenviar | Aprueba | Sigue en «observar» |
| Un gasto que agrega después un documento ya usado | Aprueba | Observa |
| Dos envíos a la vez: el registro no acepta el segundo «aprobar» | Falla | Lo impide |
| Otro emisor, otro folio u otro tipo | Aprueba | Aprueba |
| Falta el RUT o el folio | Aprueba | Aprueba: no se supone un duplicado |
| **Total** | **10 fallan, 8 pasan** | **18 pasan** |

Para repetirla:
```bash
TEST_DATABASE_URL=<Postgres de prueba, nunca el de Heroku> python -m pytest tests/test_documento_duplicado.py
```
**Falta la prueba en Heroku:** se hará al desplegar, cuando Alex avise.

## 5. Riesgo que queda
- **Sin RUT o folio no se detecta.** Son datos opcionales y el agente todavía no los exige.
- **Los veredictos anteriores no guardaron el documento**, así que no se comparan.
- **Se compara lo declarado.** Un folio mal escrito solo se nota si viene la foto y el verificador lo compara.
- **Del folio solo cuentan los dígitos**, igual que en el verificador: «A-123» y «B-123» del mismo emisor se observan.
- **Un folio mal escrito reserva ese documento:** si después llega el gasto correcto, queda en «observar».
- **El ejemplo de la web (`G-001`) y el del README (`G-V01`) usan la misma boleta ficticia:** el segundo que se envíe
  quedará en «observar». Para una demostración hay que cambiar el folio.
