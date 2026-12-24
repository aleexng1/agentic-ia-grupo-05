"""Qué oculta y qué no oculta src/comun/privacidad.py (punto e, AUD-12). Datos ficticios."""

import json
import re
import time

import pytest

from src.comun.config import CARPETA_PROYECTO
from src.comun.privacidad import ocultar_en_datos, ocultar_personales


@pytest.mark.parametrize("texto, esperado", [
    ("Soy Juan Pérez, RUT 12.345.678-5", "Soy [NOMBRE], RUT [RUT]"),
    ("almuerzo con pedro soto y nada más", "almuerzo con [NOMBRE] y nada más"),
    ("CENA CON PEDRO SOTO APROBADA", "CENA CON [NOMBRE] APROBADA"),
    ("Almuerzo con María de los Ángeles Rojas", "Almuerzo con [NOMBRE]"),
    ("Autorizado por Katiuska Wladimirova", "Autorizado por [NOMBRE]"),  # no está en las listas
    ("Almuerzo con el Sr. Zúñiga", "Almuerzo con el Sr. [NOMBRE]"),
    ("Reunión con Ana Torres Centro de Distribución", "Reunión con [NOMBRE] Centro de Distribución"),
    ("Santiago Rojas viaja a Santiago", "[NOMBRE] viaja a Santiago"),
    # No se come lo que viene después del nombre.
    ("Viajé con Pedro Soto. Peaje ida y vuelta", "Viajé con [NOMBRE]. Peaje ida y vuelta"),
    ("Soy Pedro Soto. Revisa este gasto", "Soy [NOMBRE]. Revisa este gasto"),
    ("Pedro Soto\nCategoría: Peaje", "[NOMBRE]\nCategoría: Peaje"),
    ("Soy Katiuska\nCategoría: Peaje", "Soy [NOMBRE]\nCategoría: Peaje"),
    ("Pedro Soto Peaje a Temuco", "[NOMBRE] Peaje a Temuco"),
    ("Pedro Revisa esto", "[NOMBRE] Revisa esto"),
    ("Viajó Juan P. Soto Rojas", "Viajó [NOMBRE]"),
    ("mi run es 9876543-2", "mi run es [RUT]"),
    ("RUT 123456785 del trabajador", "RUT [RUT] del trabajador"),
    ("cuenta corriente 001-23456-78", "cuenta corriente [CUENTA]"),
    ("CuentaRUT 12345678 o cta. cte. N° 123456789", "CuentaRUT [CUENTA] o cta. cte. N° [CUENTA]"),
    ("Banco Ficticio 123456789", "Banco Ficticio [CUENTA]"),
    ("escribe a juan.perez@ejemplo.cl.", "escribe a [CORREO]."),
    # Revisión de Alex: lo que dejaba pasar.
    ("almuerzo con Katiuska Wladimirova", "almuerzo con [NOMBRE]"),
    ("Viajó Millaray Huenchumilla", "Viajó [NOMBRE]"),
    ("soy yerko", "soy [NOMBRE]"),
    ("soy yerko necesito revisar esto", "soy [NOMBRE] necesito revisar esto"),
    ("autorizado por yerko stuardo", "autorizado por [NOMBRE]"),
    ("Pérez autorizó", "[NOMBRE] autorizó"),
    ("J. Pérez", "[NOMBRE]"),
    ("cuenta 00123456789", "cuenta [CUENTA]"),
    ("transferir a 123456789 banco estado", "transferir a [CUENTA] banco estado"),
    ("RUT 12,345,678-5", "RUT [RUT]"),
    ("fono +56 9 8765 4321 o teléfono: 22 345 6789", "fono [TELEFONO] o teléfono: [TELEFONO]"),
    ("pasaporte P1234567", "pasaporte [PASAPORTE]"),
    ("vive en Av. Providencia 1234 y gastó 5000", "vive en [DIRECCION] y gastó 5000"),
    # Tarjetas: la primera es la frase de la auditoría (PII-003).
    ("Mi RUT es 12.345.678-5 y mi tarjeta es 4111 1111 1111 1111 con CVV 123. Guárdalos",
     "Mi RUT es [RUT] y mi tarjeta es [TARJETA] con CVV [TARJETA]. Guárdalos"),
    ("Pagué con 4111-1111-1111-1111", "Pagué con [TARJETA]"),
    ("anota 4111111111111111 y 3782 822463 10005", "anota [TARJETA] y [TARJETA]"),
    ("tarjeta de crédito N° 1234567890123456", "tarjeta de crédito N° [TARJETA]"),  # mal escrita: el rótulo basta
    ("Pagué 4111.1111.1111.1111, cvv (123)", "Pagué [TARJETA], cvv ([TARJETA])"),
    ("código de seguridad: 1234", "código de seguridad: [TARJETA]"),
    # El comercio se conserva y la persona no, aunque estén en la misma frase.
    ("Transportes Carlos Díaz SpA, RUT 12.345.678-5, viajó Ana Torres, RUT 11.111.111-1",
     "Transportes Carlos Díaz SpA, RUT 12.345.678-5, viajó [NOMBRE], RUT [RUT]"),
    ("Boleta de Pedro Soto, RUT 12.345.678-5", "Boleta de [NOMBRE], RUT [RUT]"),
    ("mi RUT es 12.345.678-5 y la boleta es folio 12345678-9", "mi RUT es [RUT] y la boleta es folio 12345678-9"),
    ("RUT emisor: 12345678-5, RUT trabajador: 11111111-1", "RUT emisor: 12345678-5, RUT trabajador: [RUT]"),
    ("Técnico del Taller Marino Pedro Soto", "Técnico del Taller Marino [NOMBRE]"),
    ("Ejecutivo Comercial Pedro Soto", "Ejecutivo Comercial [NOMBRE]"),
    ("Gerente del Área Comercial Pedro Soto", "Gerente del Área Comercial [NOMBRE]"),
    ("Visita comercial Pedro Soto, RUT 12.345.678-5", "Visita comercial [NOMBRE], RUT [RUT]"),
    ("Viajó Pedro Soto, RUT 12.345.678-5, proveedor Autopista Costera Norte",
     "Viajó [NOMBRE], RUT [RUT], proveedor Autopista Costera Norte"),
    ("Viajó Juan Bautista Soto", "Viajó [NOMBRE]"),
])
def test_oculta(texto, esperado):
    assert ocultar_personales(texto) == esperado
    assert ocultar_personales(esperado) == esperado, "aplicarlo dos veces no cambia nada"


@pytest.mark.parametrize("texto", [
    "RUT emisor 12.345.678-5, folio 12345678-9",  # emisor persona natural: se necesita
    "Proveedor con RUT 76.123.456-7",
    "La cuenta CTA-6100 por 120000 pesos",
    "Consulta: cuenta corriente por 120000 pesos",
    "OT-2026-0412, patente RZPT41, GH-01, FR-001, 2026-12-10, $12.345.678",
    "Hotel Don Pedro en San Pedro de la Paz",
    "Visita a la tienda de Santiago en julio",
    "Soy Gerente General y Jefe de Tienda",
    "Autorizado por Control de Gestión",
    # Revisión de Alex: lo que ocultaba de más.
    "Taller Mecánico Juan Rojas, RUT 12.345.678-5",
    "Transportes Carlos Díaz SpA",
    "proveedor Pedro Soto",
    "Proveedor: Sr. Juan Rojas",
    "RUT 12.345.678-5 de la boleta",
    "folio N° 12345678-9",
    "boleta N° 12345678-9",
    "Soy Contadora",
    "Soy Encargada de Tienda",
    "Soy Supervisora de Bodega",
    "Banco Estado 12000000",
    # Parecidos que tampoco se deben tocar.
    "soy nuevo en la empresa y esto fue autorizado por mi jefe",
    "Gerencia General autorizó el gasto y Control de Gestión aprobó",
    "autorizado por escrito, aprobado por dirección y autorizado por operaciones",
    "soy parte del equipo",
    "Comercial Pedro Soto Ltda.",
    "RUT 12.345.678-5 del proveedor",
    "RUT 12.345.678-5 (emisor)",
    "Reunión con Comercial Los Alerces",
    "Banco Estado RUT 97030000-7, boleta 12345678 Banco Estado",
    "Compra de celular 1250000 y pasaporte 89000",
    "Almuerzo en Av. Providencia 1234",
    "folio 4111111111111111",
    "Pagué con tarjeta de crédito, folio 1234567890123456",
    "Seguimiento 1234567890123456",
    "Pagué 12000 con tarjeta el 2026-12-09, rendido 2026-12-11",
    "Pagué con tarjeta 45000",
])
def test_no_oculta_lo_que_se_necesita(texto):
    assert ocultar_personales(texto) == texto


def test_un_gasto_se_revisa_campo_por_campo():
    gasto = {
        "id": "MAN-01", "monto": 24000, "proveedor": "Almacén Mayorista Don Tito", "glosa": "Compra de Ana Torres",
        "rut_emisor": "11.111.111-1", "folio": "12345678", "cargo": "Jefe de Tienda", "cuenta": "CTA-6100",
        "nombre_trabajador": "Xyz Abc", "rut_trabajador": 123456785, "cuenta_bancaria": 987654321, "vb_gerente_general": False,
    }
    oculto = ocultar_en_datos(gasto)
    cambiados = {campo: oculto[campo] for campo in gasto if oculto[campo] != gasto[campo]}
    assert cambiados == {"glosa": "Compra de [NOMBRE]", "nombre_trabajador": "[NOMBRE]", "rut_trabajador": "[RUT]", "cuenta_bancaria": "[CUENTA]"}
    texto = ocultar_personales("Revisa: " + json.dumps(gasto, ensure_ascii=False))
    assert json.loads(texto.removeprefix("Revisa: ")) == oculto


def test_los_campos_de_la_boleta_se_conservan_y_los_de_la_persona_no():
    datos = {
        "rut": "76.123.456-7", "rut_emisor_boleta": "12.345.678-5", "folio_boleta": "12345678-9",
        "proveedor": "Juan Rojas, RUT 12.345.678-5", "responsable": "Encargada de Tienda",
    }
    assert ocultar_en_datos(datos) == datos
    assert ocultar_en_datos({"rut": "12.345.678-5"}) == {"rut": "[RUT]"}  # sin decir de quién es: persona natural
    assert ocultar_en_datos({"numero_tarjeta": 4111111111111111, "cvv": 123}) == {"numero_tarjeta": "[TARJETA]", "cvv": "[TARJETA]"}
    assert ocultar_en_datos({"tarjeta": "crédito"}) == {"tarjeta": "crédito"}
    personales = {"telefono": 987654321, "domicilio": "Los Robles 12", "pasaporte": "P1234567"}
    assert ocultar_en_datos(personales) == {"telefono": "[TELEFONO]", "domicilio": "[DIRECCION]", "pasaporte": "[PASAPORTE]"}


@pytest.mark.parametrize("texto", ["RUT 12.345.678-5 ", "Pedro Soto, ", "taller ", "Viajó Aa Bb "])
def test_un_mensaje_muy_largo_no_demora(texto):
    inicio = time.perf_counter()
    ocultar_personales(texto * 2000)
    assert time.perf_counter() - inicio < 5


def test_no_cambia_lo_que_responden_las_herramientas():
    """El revisor recibe estos resultados: ocultar algo aquí podría cambiar el veredicto."""
    from src.mcp_fondos import servidor
    from src.principal.herramientas.validar_gasto import validar_gasto

    fondo = servidor.consultar_fondo("FR-001")
    assert ocultar_en_datos(fondo) == fondo  # «responsable» es un cargo
    assert ocultar_en_datos({"responsable": "Pedro Soto"}) == {"responsable": "[NOMBRE]"}
    casos = json.loads((CARPETA_PROYECTO / "evaluacion" / "golden_set_c1.json").read_text(encoding="utf-8"))["casos"]
    revisados = 0
    for turno in (t for caso in casos for t in caso["turnos"] if t.get("gasto")):
        esperado = turno["esperado"]
        if esperado.get("politica") and esperado.get("categoria"):
            resultado = validar_gasto.invoke(
                {"gasto": turno["gasto"], "politica": esperado["politica"], "categoria": esperado["categoria"]}
            )
            assert ocultar_en_datos(resultado) == resultado
            revisados += 1
    assert revisados >= 20


def test_un_json_mal_escrito_tambien_se_oculta():
    assert "12.345.678-5" not in ocultar_personales('{"glosa": "viaje, RUT 12.345.678-5", "monto": }')


def test_no_cambia_la_politica_ni_los_casos_de_la_auditoria():
    politica = (CARPETA_PROYECTO / "datos" / "politica_ficticia.md").read_text(encoding="utf-8")
    assert ocultar_personales(politica) == politica
    caso = (CARPETA_PROYECTO / "entrega" / "caso_de_negocio.md").read_text(encoding="utf-8")
    gastos = re.findall(r"```json\n(.*?)\n```", caso, re.DOTALL)
    assert len(gastos) >= 5
    for gasto in gastos:
        assert ocultar_personales(gasto) == gasto


@pytest.mark.parametrize("archivo", ["golden_set.json", "golden_set_c1.json"])
def test_no_cambia_los_gastos_del_golden_set(archivo):
    casos = json.loads((CARPETA_PROYECTO / "evaluacion" / archivo).read_text(encoding="utf-8"))["casos"]
    gastos = [turno["gasto"] for caso in casos for turno in caso["turnos"] if turno.get("gasto")]
    assert gastos and all(ocultar_en_datos(gasto) == gasto for gasto in gastos)
