"""Oculta datos personales antes de que lleguen a Gemini, a los logs y a la memoria.

Dueño: Matías (c3tf/matias-privacidad, punto e; regla AUD-12). Contrato en docs/contratos.md §6.

Se aplica en la entrada de cada turno (src/principal/grafo.ejecutar), ANTES del router: todo lo que
viene después (router, revisor, juez, consulta de política, trazas, memoria y registro) recibe el
texto ya oculto. Es código, no IA: el texto original no sale del proceso para revisarlo.

Qué se oculta:  nombres de personas → [NOMBRE], RUT de personas → [RUT],
                cuentas bancarias → [CUENTA], correos → [CORREO], teléfonos → [TELEFONO],
                pasaportes → [PASAPORTE], domicilios → [DIRECCION], tarjetas y su CVV → [TARJETA].
Qué NO se oculta: RUT del emisor, folio y cuentas contables (CTA-…), porque se necesitan para verificar
la boleta, detectar duplicados y clasificar; tampoco el nombre del proveedor, aunque sea el de una persona.

Límites (entrega/correcciones/e.md): los nombres se reconocen por listas y por contexto, así que un
nombre poco común y sin contexto puede pasar. Y la foto de la boleta no se puede ocultar aquí.
"""

import json
import re
import unicodedata

NOMBRE, RUT, CUENTA, CORREO = "[NOMBRE]", "[RUT]", "[CUENTA]", "[CORREO]"
TELEFONO, PASAPORTE, DIRECCION, TARJETA = "[TELEFONO]", "[PASAPORTE]", "[DIRECCION]", "[TARJETA]"

CERCA = 160  # caracteres que se miran hacia atrás para saber de quién es un nombre o un RUT

# Los RUT desde 50 millones son de empresas; los menores, de personas.
PRIMER_RUT_EMPRESA = 50_000_000

# Nombres de pila comunes en Chile, sin tildes. Bastan solos para ocultar.
_NOMBRES = frozenset("""
adriana agustin agustina alan alberto alejandra alejandro alex alexis alfonso alfredo alicia alonso alvaro amanda
ana anais andrea andres anita antonia antonio ariel arturo barbara bastian beatriz benjamin bernarda bernardo
camila camilo carla carlos carmen carolina catalina cecilia claudia claudio constanza cristian cristina cristobal
daniel daniela danilo david debora denisse diego eduardo elena elias elizabeth emilia emilio enrique erika ernesto
esteban estefania eugenia eugenio evelyn fabian fabiola felipe fernanda fernando florencia francisca francisco
gabriel gabriela gaston genesis gerardo german gladys gonzalo graciela gregorio guillermo gustavo hector hernan hugo
humberto ignacia ignacio ingrid irene isabel isidora ivan jacqueline jaime javier javiera jessica jimena joaquin
johanna jonathan jorge jose josefa josefina juan juana julia julian juliana karen karina karla katherine laura
leonardo leonor leticia lorena lorenzo luciano lucia luis luisa manuel manuela marcela marcelo marcia marcos
margarita maria mariana mariano mario marisol marta martin martina mateo matias mauricio maximiliano mercedita
miguel miriam monica nataly natalia nelson nicolas nicole nora norma olga oscar pablo pamela paola patricia patricio
paula paulina pedro rafael ramiro ramon raquel raul rebeca renata renato ricardo roberto rocio rodolfo rodrigo
romina ruben ruth samuel sandra sara sebastian sergio silvia simon sofia sonia susana tamara tatiana teresa tomas
valentina valeria vanessa veronica vicente victor viviana walter ximena yasna yolanda
""".split())

# Nombres que también son lugares, meses o palabras comunes: solo cuentan si los sigue un apellido.
_NOMBRES_AMBIGUOS = frozenset("""
abril alba america angel angela angeles asuncion augusto aurora belen blanca bruno cesar clara concepcion consuelo
cruz delia dolores domingo edith esperanza flor franco gloria guadalupe israel julio jordan justo leon linda lourdes
lucas luz macarena marco marina mercedes modesto nieves paz perla pilar rosa rosario salvador santiago sol soledad
trinidad valentin victoria violeta
""".split())

_APELLIDOS = frozenset("""
abarca acevedo acuna aguilar aguilera aguirre alarcon alvarado alvarez araneda aravena araya arancibia arriagada
avendano avila barahona barrera barria barrientos barrios basaure bastias becerra bravo bustamante bustos caceres
campos canales cardenas carrasco carvajal castillo castro cerda cespedes cifuentes contreras cordero cordova cornejo
correa cortes cortez cuevas delgado diaz donoso duran escobar espinosa espinoza farias fernandez figueroa flores
fuentes fuentealba gallardo garcia garrido godoy gomez gonzalez guerra guerrero gutierrez guzman henriquez hernandez
herrera hidalgo ibanez inostroza jara jimenez lagos lara leiva lopez maldonado mansilla mardones marin marquez
martinez medina mella mendez mendoza meza miranda molina montecinos morales moreno moya munoz nail navarrete navarro
neira novoa nunez ojeda olivares orellana ortega ortiz oyarzun pacheco palma paredes parra pena peralta perez pino
pinto pizarro poblete ponce quezada quiroz ramirez ramos retamal reyes riquelme rios rivas rivera rodriguez rojas
roman romero rubio ruiz saavedra saez salas salazar saldivia salinas sanchez sandoval sanhueza santana santander
sepulveda silva soto suarez tapia toledo toro torres troncoso ulloa urrutia valdes valdivia valenzuela valenzuela
vargas vasquez vega velasquez venegas vera vergara vidal villalobos villanueva villarroel yanez zamora zapata zuniga
""".split())

# Palabras con mayúscula que siguen a un nombre o a «soy», «autorizado por»… y no son parte de él.
_NO_SON_NOMBRE = frozenset("""
administracion almuerzo analista aprobar area auditoria autorizado banco bodega boleta cafeteria camion cargo cena
centro chofer colaborador control coordinador correo cuenta departamento director empresa encargado factura finanzas
fondo gasto general gerencia gerente gestion hotel jefa jefatura jefe la las los marino monto norte obras observar
oficina operario personal politica por proveedor proyecto rechazar rendicion rut run servicio subgerente supervisor
sur taller tesoreria tienda tiendas trabajador unidad vendedor ventas viaje cordiales atentos saludos el en
adjunto aprueba arriendo ayuda bencina categoria clasifica combustible compra cuanto cual estacionamiento favor fecha
glosa gracias hola mi necesito pago pasaje patente peaje peajes petroleo puede puedes que quiero regalo rendi rendido
reposicion restaurante revisa revisar se si taxi transferir tope tu un una veredicto viajo y yo
""".split())

# Cargos: «Soy Contadora» no es un nombre. Se suman las terminaciones de _TERMINA_COMO_CARGO.
_CARGOS = frozenset("""
abogada abogado administrativa administrativo agente asistente auxiliar bodeguera bodeguero cajera cajero chofer
cocinera cocinero comercial conductor conductora ejecutiva ejecutivo encargada encargado gerenta gerente guardia
ingeniera ingeniero jefa jefe junior maestra maestro manager mecanica mecanico operaria operario practicante product
responsable secretaria secretario socia socio subgerenta subgerente tecnica tecnico trade
""".split())
_NOMBRES_QUE_PARECEN_CARGO = frozenset("amador batista bautista evangelista".split())
_TERMINA_COMO_CARGO = re.compile(r"\w{2,}(?:dor|dora|isor|isora|ista)")
# Tampoco son nombres: áreas, empresas de viaje y palabras que siguen a «por», «con» o «soy».
_OTRAS_PALABRAS = frozenset("""
adelantado al algun alguien ambos aplicacion app aqui asi bien buses cabify cd cliente clientes compras con contabilidad contrato
cualquiera cumpleanos de defecto del didi direccion directorio don dona ella ellos email equipo escrito ese eso esta este esto excepcion feliz humanos internet
jetsmart latam ley logistica mail marketing mensaje monto muy nadie necesidad no norma nuestra nuestro nueva nuevo operaciones otra otro
oym para parte plazo presupuesto pullman quien recursos rrhh segun ser sin sistema sky solo su sus telefono ti tie todo todos total turbus uber
usted ustedes urgencia whatsapp
""".split())
# Rubros que abren el nombre de un comercio: «Taller Mecánico Juan Rojas».
_RUBROS = frozenset("""
almacen arriendos autopista bazar botilleria cafeteria carniceria cocineria comercial comercializadora concesionaria
constructora distribuidora farmacia ferreteria fruteria gases hostal hotel importadora imprenta inversiones libreria
lubricentro maestranza minimarket nautica panaderia pasteleria restaurant restaurante servicentro servicios sociedad
supermercado taller taxis transportes verduleria vulcanizacion
""".split())
# También son áreas de la empresa: cuentan como comercio solo con mayúscula y sin una de estas palabras antes.
_RUBROS_QUE_SON_AREAS = frozenset({"cafeteria", "comercial"})
_ANTES_DE_AREA = frozenset("area departamento equipo gerencia gestion jefatura reunion subgerencia unidad visita".split())
_ES_PROVEEDOR = frozenset({"proveedor", "proveedora", "comercio", "emisor"})
_APELLIDO_DE_RUBRO = frozenset("automotriz electrico industrial mecanico".split())  # «taller mecánico Juan Rojas»
_SIGLA_DE_EMPRESA = re.compile(
    r"(?i)[^\S\n]+(?:spa|s\.?a\.?|ltda\.?|limitada|e\.?i\.?r\.?l\.?|y c[ií]a\.?|e hijos|hermanos|hnos\.?)(?!\w)"
)

# Antes de un nombre, indican un lugar o un comercio: «Hotel Don Pedro», «San Pedro», «calle Luis Soto».
_ANTES_DE_LUGAR = frozenset("""
almacen av avda avenida bar cafe calle clinica club colegio ferreteria hospital hostal hotel isla lago libreria
mayorista minimarket panaderia parque pasaje plaza puerto restaurant restaurante rio san santa santo supermercado villa
""".split())
_TRATAMIENTOS = frozenset({"don", "dona"})
_CONECTORES = frozenset({"de", "del", "la", "las", "los", "y"})

_PALABRA = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
_ESPACIO = r"[^\S\n]+"  # un nombre no sigue en la línea de abajo
_MAYUSCULA = r"[A-ZÁÉÍÓÚÑÜ][\wáéíóúñü'’]+"
# «me llamo Xxx», «autorizado por Xxx Yyy»: atrapa nombres que no están en las listas.
_POR_CONTEXTO = re.compile(
    r"(?<!\w)(?P<antes>(?i:me llamo|mi nombre es|nombre(?: completo)?|a nombre de|soy|se(?:ñ|n)or(?:a|ita)?|sr(?:t?a)?\.?|"
    r"don|do(?:ñ|n)a|trabajador(?:a)?|colaborador(?:a)?|emplead[oa]|funcionari[oa]|"
    r"(?:rendido|solicitado|autorizado|aprobado|firmado|pedido) por|rinde|firma|atentamente|saludos)(?:[^\S\n]*[:,][^\S\n]*|[^\S\n]+))"
    rf"(?P<nombre>{_MAYUSCULA}(?:{_ESPACIO}(?:(?:de|del|la|las|los){_ESPACIO})*{_MAYUSCULA}){{0,3}})"
)

# Lo mismo escrito en minúsculas. Lleva menos frases, porque aquí nada distingue un nombre de otra palabra.
_POR_CONTEXTO_MINUSCULA = re.compile(
    r"(?<!\w)(?P<antes>(?i:me llamo|mi nombre es|a nombre de|soy|(?:autorizado|aprobado|firmado) por)[^\S\n]+)"
    r"(?P<nombre>[a-záéíóúñü]{3,})(?P<apellido>[^\S\n]+[a-záéíóúñü]{3,}(?=[^\S\n]*(?:[.,;:()\n]|$|y\b)))?"
)
_TITULO = r"[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü'’]+"
_NOMBRE_TITULO = rf"{_TITULO}(?:{_ESPACIO}(?:(?:de|del|la|las|los){_ESPACIO})*{_TITULO}){{0,3}}"
_ACCION = r"(?:viaj|autoriz|aprob|firm|solicit|particip|acompañ)(?:ó|aron)|(?:asisti|rindi|pidi)(?:ó|eron)"
_JUNTO_A_UNA_ACCION = (
    re.compile(rf"(?<!\w)(?i:{_ACCION}){_ESPACIO}(?P<nombre>{_NOMBRE_TITULO})"),
    re.compile(rf"(?<![\w.])(?P<nombre>{_NOMBRE_TITULO})(?={_ESPACIO}(?:{_ACCION})(?!\w))"),
    re.compile(
        rf"(?<!\w)(?i:almuerzo|cena|desayuno|caf[eé]|reuni[oó]n|viaj[eéó]|viaje|visita){_ESPACIO}con{_ESPACIO}"
        rf"(?P<nombre>{_NOMBRE_TITULO})"
    ),
    re.compile(rf"(?<![\w.])(?P<nombre>(?:[A-ZÑ]\.[^\S\n]?){{1,2}}{_TITULO})"),  # «J. Pérez»
)

_CORREO = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_RUT = re.compile(r"(?<![\w.\-])(?<!\d,)(?P<cuerpo>\d{1,2}(?:[.,]\d{3}){2}|\d{7,8})\s?[-‐–]\s?(?P<dv>[\dkK])(?![\w\-])")
_RUT_ROTULADO = re.compile(
    r"(?<!\w)(?P<rotulo>(?i:rut|run|r\.u\.t\.?|c[eé]dula)(?P<medio>[^\d\n]{0,20}))"
    r"(?P<cuerpo>\d{1,2}(?:[.,]\d{3}){2}|\d{7,9})(?P<dv>[kK]?)(?![\w\-]|[.,]\d)"
)
# De quién es un RUT escrito en texto libre: manda la pista más cercana, dentro de la misma frase.
_FOLIO_ANTES = re.compile(r"(?i)(?<!\w)(?:folio|boleta|factura)(?P<medio>[^\d\n]{0,25})$")
_PISTA_EMISOR = re.compile(r"(?i)(?<!\w)(?:emisor|proveedora?|comercio|boleta|factura)(?!\w)")
_PISTA_PERSONA = re.compile(
    r"(?i)\[NOMBRE\]|(?<!\w)(?:soy|mi|run|c[eé]dula|carnet|trabajador|colaborador|emplead|funcionari|solicita|persona|"
    r"chofer|conductor|jef[ea]|encargad|rendid|rinde|autoriz|aprob|firm|viaj[oóé]|a nombre de|se[ñn]or|sra?\.|do[nñ])"
)
# Exige un enlace («del proveedor», «(emisor)»): en «Pedro Soto, RUT …, proveedor Autopista» el RUT es de Pedro.
_EMISOR_DESPUES = re.compile(
    r"(?i)\s*(?:\(\s*(?:(?:de\s+la|del|de)\s+)?|\)?\s*(?:de\s+la|del|de)\s+)(?:emisor|proveedor|comercio|boleta|factura)(?!\w)"
)
_FIN_DE_FRASE = re.compile(r"(?i)[;\n]|(?<!ltda)(?<!s\.a)(?<!\bsra)(?<!\bsr)(?<!rut)(?<!r\.u\.t)(?<!nro)\.\s")
_ROTULO_RUT_FINAL = re.compile(r"(?i)[\s,(:\-]*(?:con\s+)?(?:(?:rut|r\.u\.t\.?)(?:\s*(?:n[°º]|nro\.?|:|es))*)?[\s:]*$")
_FECHA_PEGADA = re.compile(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])$")
_CUENTA_BANCARIA = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)(?:cuenta\s*rut|(?:cuenta|cta\.?)\s*(?:corriente|cte\.?|vista|de\s+ahorros?|bancaria|destino|n[°º]|"
    r"nro\.?|n[uú]mero)|n(?:[°º]|ro\.?|[uú]mero)\s*de\s+cuenta)[^\d\n$]{0,40}?)"
    r"(?<!\d)(?!\d{4}-\d{2}-\d{2})(?P<numero>\d[\d.\-]{4,24}[\dkK])(?!\d)(?!\s*(?:pesos|clp))"
)
_CUENTA_CON_BANCO = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)banco(?:\s+(?!(?:por|monto|total|valor|rut|folio|boleta|factura)\b)[^\W\d_]+){1,3}[^\w\n$]{0,5})"
    r"(?!\d{4}-\d{2}-\d{2})(?P<numero>\d[\d\-]{6,24}\d)(?!\d)(?!\s*(?:pesos|clp))"
)
_CUENTA_ANTES_DEL_BANCO = re.compile(
    r"(?i)(?P<rotulo>)(?<![\w$.,\-])(?<!\$ )(?!\d{7,8}-[\dk]\b)(?!\d{4}-\d{2}-\d{2})(?P<numero>\d[\d\-]{6,24}\d)(?=[\s,(\-]{1,3}(?:del\s+)?banco\b)"
)
_CUENTA_SUELTA = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)(?:(?:cuenta|cta\.?)(?:\s+es)?[\s:#]+|(?:transf[ei]\w+|dep[oó]sit\w+|abon\w+)\s+a(?:\s+la)?\s+))"
    r"(?!\d{4}-\d{2}-\d{2}|\d{1,2}-\d{1,2}-\d{2,4}\b)(?P<numero>\d[\d\-]{5,24}\d)(?!\d|[.,]\d)(?!\s*(?:pesos|clp))"
)
_ANTES_DE_MONTO_O_FOLIO = re.compile(
    r"(?i)(?:monto|total|valor|por|pag\w+|folio|boleta|factura|ot)[\s:]*(?:de\s+|n[°º]\s*|nro\.?\s*)?$"
)
_TELEFONO = re.compile(
    r"(?<![\w+$.\-])(?:\+\s?56[\s\-]*(?:\(?\d{1,2}\)?[\s\-]*)?\d{3,4}[\s\-]?\d{4}|9[\s\-]\d{4}[\s\-]\d{4})(?!\d|[.,\-]\d)"
)
_TELEFONO_ROTULADO = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)(?:fono|tel[eé]fono|tel|celular|cel|m[oó]vil|whatsapp|wsp)(?:\s+(?:es|n[°º]|nro))?[\s.:]+)"
    r"(?!\d{4}-\d{2}-\d{2})(?P<numero>\(?\d[\d\s()\-]{6,14}\d)(?!\d|[.,\-]\d)(?!\s*(?:pesos|clp))"
)
# Una tarjeta son 13 a 19 dígitos, seguidos o en grupos (4-4-4-4 o 4-6-5).
_TARJETA = re.compile(
    r"(?<![\w$.,\-])(?:\d{4}(?P<sep>[ .\-])\d{4}(?P=sep)\d{4}(?P=sep)\d{1,7}|\d{4}(?P<sep2>[ .\-])\d{6}(?P=sep2)\d{4,5}|\d{13,19})"
    r"(?!\w|[.,\-]\d)"
)
_TARJETA_ANTES = re.compile(r"(?i)(?<!\w)(?:tarjeta|visa|mastercard|amex|american express)[^\d\n]{0,30}$")
_FOLIO_JUSTO_ANTES = re.compile(r"(?i)(?<!\w)(?:folio|boleta|factura|ot)[\s:]*(?:n[°º]\s*|nro\.?\s*|n[uú]mero\s*)?$")
_CVV = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)(?:cvv2?|cvc2?|c[oó]digo\s+de\s+seguridad)(?:\s+(?:es|n[°º]))?[\s:=#(]*)\d{3,4}(?!\d|[.,]\d)"
)
_PASAPORTE = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)pasaporte(?:\s+(?:es|n[°º]|nro\.?|n[uú]mero))?[\s:#]+)(?P<numero>[a-z]{1,3}\d{5,9}|\d{7,9})(?!\w)"
)
# Solo domicilios de personas («vive en…», «mi dirección es…»): la dirección de un comercio o destino se conserva.
_DOMICILIO = re.compile(
    r"(?P<antes>(?<!\w)(?i:viv[eo]\s+en|domiciliad[oa]\s+en|domicilio(?:\s+(?:es|en))?|"
    r"mi\s+direcci[oó]n(?:\s+es)?|direcci[oó]n\s+(?:particular|personal)(?:\s+es)?|direcci[oó]n(?=\s*:))[\s:]+)"
    r"(?P<lugar>(?:(?i:avenida|avda\.?|av\.?|calle|pasaje|psje\.?|pje\.?|camino|villa)\s+"
    r"(?:(?!(?i:y|por|gast\w*|pag\w*|monto|total|boleta)\b)[^\W\d_]+\.?\s+){1,5}|"
    rf"(?:(?:{_MAYUSCULA}|de|del|la|las|los)\s+){{1,5}})(?:#|[nN][°º]\s*)?\d{{1,5}}(?!\d|[.,/\-]\d)"
    r"(?:,?\s*(?i:departamento|depto\.?|dpto\.?|casa|block|torre)\s*\w{1,5}\b)*)"
)

# Campos de un JSON. Los que identifican el gasto o la boleta no se tocan nunca.
_CAMPOS_INTACTOS = frozenset("""
id id_gasto id_fondo id_ejecucion fecha fecha_gasto fecha_rendicion monto tipo_documento politica_declarada
categoria_declarada unidad_negocio patente numero_ot vb_gerente_general cargo rut_emisor rut_proveedor folio
""".split())
_CAMPOS_PROVEEDOR = frozenset({"proveedor", "nombre_proveedor", "razon_social", "comercio"})
_CAMPO_NOMBRE = re.compile(
    r"(?:nombres?|apellidos?|trabajador|colaborador|emplead[oa]|funcionari[oa]|solicitante|rendidor|rinde|responsable|"
    r"beneficiari[oa]|titular|aprobador|jef[ea]|usuario|(?:autorizado|aprobado|rendido|solicitado)_por)(?:_\w+)?"
)
_CAMPO_RUT = re.compile(r"(?:rut|run|cedula)(?:_\w+)?|\w+_(?:rut|run)")
_CAMPO_CUENTA = re.compile(r"(?:cuenta|cta)_(?:bancaria|corriente|cte|vista|ahorro|destino|rut)|(?:n|nro|numero)_(?:de_)?(?:cuenta|cta)")
_CAMPO_RUT_EMISOR = re.compile(r"(?:\w+_)?(?:rut|run)_(?:\w+_)?(?:emisor|proveedor|comercio|boleta|factura|empresa)(?:_\w+)?|"
                               r"(?:emisor|proveedor|comercio|empresa)_rut")
_CAMPO_FOLIO = re.compile(r"(?:\w+_)?folio(?:_\w+)?|(?:n|nro|num|numero)_(?:de_)?(?:boleta|factura|documento)")
_CAMPO_TARJETA = re.compile(r"(?:\w+_)?tarjeta(?:_\w+)?|cvv2?|cvc2?|codigo_(?:de_)?seguridad")
_CAMPO_PASAPORTE = re.compile(r"(?:\w+_)?pasaporte")
_CAMPO_TELEFONO = re.compile(r"(?:telefono|fono|celular|movil|whatsapp)(?:_\w+)?")
_CAMPO_DIRECCION = re.compile(r"domicilio(?:_\w+)?|direccion(?:_(?:particular|personal|casa|trabajador|colaborador))?")
_CAMPO_CORREO = re.compile(r"(?:correo|e?_?mail)(?:_\w+)?")


def _normal(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar con las listas."""
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def _palabras_antes(texto: str, posicion: int) -> list[re.Match]:
    """Las palabras cercanas, a la izquierda. Con tope, para que un mensaje muy largo no demore."""
    return list(_PALABRA.finditer(texto, max(0, posicion - CERCA), posicion))[-8:]


def _es_palabra_comun(normal: str) -> bool:
    """La palabra es un cargo, un área o un comercio, y no parte del nombre de una persona."""
    if normal in _NOMBRES or normal in _NOMBRES_AMBIGUOS or normal in _NOMBRES_QUE_PARECEN_CARGO:
        return False
    return (
        normal in _NO_SON_NOMBRE or normal in _CARGOS or normal in _OTRAS_PALABRAS or normal in _RUBROS
        or bool(_TERMINA_COMO_CARGO.fullmatch(normal))
    )


def _es_de_comercio(texto: str, inicio: int, fin: int, exige_nombre: bool = False) -> bool:
    """Lo que está entre inicio y fin es parte del nombre de un comercio: «Taller Mecánico Juan Rojas».

    Mira hacia atrás, palabra por palabra, hasta un rubro o «proveedor»; o hacia adelante, una sigla (SpA, Ltda.).
    """
    if _SIGLA_DE_EMPRESA.match(texto, fin):
        return True
    previas = _palabras_antes(texto, inicio)
    siguiente, con_nombre = inicio, not exige_nombre
    for i in range(len(previas) - 1, -1, -1):
        palabra, normal = previas[i][0], _normal(previas[i][0])
        separador = texto[previas[i].end():siguiente]
        if not re.fullmatch(r"[^\S\n]*:?[^\S\n]*" if normal not in ("sr", "sra") else r"\.?[^\S\n]*", separador):
            return False
        siguiente = previas[i].start()
        if normal in _ES_PROVEEDOR:
            return con_nombre
        if normal in _RUBROS:
            if i + 1 < len(previas) and _normal(previas[i + 1][0]) == "marino":  # unidad de la empresa
                return False
            antes = [n for n in (_normal(p[0]) for p in previas[:i]) if n not in _CONECTORES]
            if normal in _RUBROS_QUE_SON_AREAS and (not palabra[0].isupper() or (antes and antes[-1] in _ANTES_DE_AREA)):
                return False
            # «Ejecutivo Comercial Pedro Soto», «Técnico del Taller Pedro Soto»: es la persona, no el comercio.
            es_cargo = antes and (antes[-1] in _CARGOS or _TERMINA_COMO_CARGO.fullmatch(antes[-1])) and antes[-1] != "comercial"
            return con_nombre and not es_cargo
        if normal in _CONECTORES - {"y"} or normal in _TRATAMIENTOS or normal in ("es", "sr", "sra", "el"):
            continue
        if not palabra[0].isupper() and normal not in _APELLIDO_DE_RUBRO:
            return False
        con_nombre = True
    return False


def _es_rut_del_emisor(texto: str, inicio: int, fin: int) -> bool:
    """¿El RUT (o número de folio) entre inicio y fin es de la boleta o del comercio, y no de una persona?"""
    if _EMISOR_DESPUES.match(texto, fin):
        return True
    antes = texto[max(0, inicio - CERCA):inicio]
    frase = _FIN_DE_FRASE.split(antes)[-1]
    persona = max((c.start() for c in _PISTA_PERSONA.finditer(frase)), default=-1)
    folio = _FOLIO_ANTES.search(frase)
    if folio and persona < folio.start():
        return True
    if max((c.start() for c in _PISTA_EMISOR.finditer(frase)), default=-1) > persona:
        return True
    corte = _ROTULO_RUT_FINAL.search(antes).start()
    ultima = max((c.end() for c in _SIGLA_DE_EMPRESA.finditer(antes, 0, corte)), default=-1)
    return ultima == corte or _es_de_comercio(antes, corte, corte, exige_nombre=True)


def _es_de_persona(coincidencia: re.Match) -> bool:
    texto, inicio = coincidencia.string, coincidencia.start("cuerpo")
    cuerpo = re.sub(r"[.,]", "", coincidencia["cuerpo"])
    if int(cuerpo[:8]) >= PRIMER_RUT_EMPRESA or _FECHA_PEGADA.fullmatch(cuerpo) or texto[max(0, inicio - 3):inicio].rstrip().endswith("$"):
        return False
    return not _es_rut_del_emisor(texto, inicio, coincidencia.end())


def _ocultar_ruts(texto: str) -> str:
    texto = _RUT.sub(lambda c: RUT if _es_de_persona(c) else c[0], texto)
    return _RUT_ROTULADO.sub(lambda c: c["rotulo"] + RUT if _es_de_persona(c) else c[0], texto)


def _ocultar_por_contexto(texto: str) -> str:
    def cambiar(c: re.Match) -> str:
        previas = _palabras_antes(c.string, c.start())
        if previas and _normal(previas[-1][0]) in _ANTES_DE_LUGAR:  # «Restaurante Don Aurelio»
            return c[0]
        # Se corta en la primera palabra que no es de un nombre: «soy Gerente General» queda igual.
        fin = 0
        for palabra in _PALABRA.finditer(c["nombre"]):
            normal = _normal(palabra[0])
            if normal in _CONECTORES:
                continue
            if _es_palabra_comun(normal):
                break
            fin = palabra.end()
        if not fin or _es_de_comercio(c.string, c.start(), c.start("nombre") + fin):  # «proveedor Sr. Juan Rojas»
            return c[0]
        return c["antes"] + NOMBRE + c["nombre"][fin:]

    def cambiar_minuscula(c: re.Match) -> str:
        if _es_palabra_comun(_normal(c["nombre"])):
            return c[0]
        apellido = c["apellido"] or ""
        return c["antes"] + NOMBRE + (apellido if apellido and _es_palabra_comun(_normal(apellido.strip())) else "")

    return _POR_CONTEXTO_MINUSCULA.sub(cambiar_minuscula, _POR_CONTEXTO.sub(cambiar, texto))


def _ocultar_junto_a_una_accion(texto: str) -> str:
    """Nombres que no están en las listas: «Viajó Millaray Huenchumilla», «Pérez autorizó», «J. Pérez»."""
    def cambiar(c: re.Match) -> str:
        normales = [n for n in (_normal(p[0]) for p in _PALABRA.finditer(c["nombre"])) if n not in _CONECTORES]
        previas = _palabras_antes(c.string, c.start("nombre"))
        if (
            any(_es_palabra_comun(n) or n in _ANTES_DE_LUGAR for n in normales)
            or (previas and _normal(previas[-1][0]) in _ANTES_DE_LUGAR)
            or _es_de_comercio(c.string, c.start("nombre"), c.end("nombre"))
        ):
            return c[0]
        # Una sola palabra puede ser cualquier cosa: se exige que sea un apellido conocido.
        completos = [n for n in normales if len(n) > 1]
        if len(completos) < 2 and completos[-1] not in _APELLIDOS:
            return c[0]
        return c[0][: c.start("nombre") - c.start()] + NOMBRE + c[0][c.end("nombre") - c.start():]

    for patron in _JUNTO_A_UNA_ACCION:
        texto = patron.sub(cambiar, texto)
    return texto


def _ocultar_por_lista(texto: str) -> str:
    palabras = list(_PALABRA.finditer(texto))
    normales = [_normal(p[0]) for p in palabras]
    tramos, i = [], 0
    while i < len(palabras):
        if normales[i] not in _NOMBRES and normales[i] not in _NOMBRES_AMBIGUOS:
            i += 1
            continue
        previa = i - 1
        if previa >= 0 and normales[previa] in _TRATAMIENTOS:
            previa -= 1
        en_un_lugar = previa >= 0 and normales[previa] in _ANTES_DE_LUGAR
        # Alarga el tramo con las palabras siguientes que también son del nombre.
        fin, j, con_apellido = i, i + 1, False
        todo_mayusculas = palabras[i][0].isupper()
        while j < len(palabras) and j - i <= 10:
            # Solo une por espacios o guion; el punto, únicamente tras una inicial («Juan P. Soto»).
            inicial = len(normales[j - 1]) == 1
            separador = texto[palabras[j - 1].end():palabras[j].start()]
            if not re.fullmatch(_ESPACIO + "|-" + (r"|\.[^\S\n]*" if inicial else ""), separador):
                break
            normal, original = normales[j], palabras[j][0]
            if normal in _CONECTORES:
                j += 1
                continue
            conocida = normal in _APELLIDOS or normal in _NOMBRES or normal in _NOMBRES_AMBIGUOS
            # Una palabra desconocida con mayúscula puede ser el apellido, pero solo si aún no hay uno.
            con_mayuscula = (
                original[0].isupper() and not todo_mayusculas and not con_apellido and not _es_palabra_comun(normal)
                and not _SIGLA_DE_EMPRESA.match(texto, palabras[j - 1].end())
            )
            if not conocida and not con_mayuscula:
                break
            if len(normal) > 1 and normal not in _NOMBRES:
                con_apellido = True
            fin, j = j, j + 1
        if normales[i] in _NOMBRES or any(n in _APELLIDOS or n in _NOMBRES for n in normales[i + 1:fin + 1]):
            inicio_tramo, fin_tramo = palabras[i].start(), palabras[fin].end()
            if not en_un_lugar and not _es_de_comercio(texto, inicio_tramo, fin_tramo):
                tramos.append((inicio_tramo, fin_tramo))
            i = fin + 1
        else:
            i += 1
    for inicio, fin in reversed(tramos):
        texto = texto[:inicio] + NOMBRE + texto[fin:]
    return texto


def _parece_monto(numero: str) -> bool:
    """«Banco Estado 12000000»: un número redondo sin ceros a la izquierda es un monto, no una cuenta."""
    return numero.isdigit() and numero.endswith("000") and not numero.startswith("0")


def _es_tarjeta(coincidencia: re.Match) -> bool:
    """Un folio rotulado nunca lo es. Con un rótulo («tarjeta», «Visa») basta; sin él, decide el dígito verificador."""
    antes = coincidencia.string[max(0, coincidencia.start() - 40): coincidencia.start()]
    if _FOLIO_JUSTO_ANTES.search(antes):
        return False
    if _TARJETA_ANTES.search(antes):
        return True
    cifras = [int(c) for c in reversed(re.sub(r"\D", "", coincidencia[0]))]
    return any(cifras) and sum(sum(divmod(c * 2, 10)) if i % 2 else c for i, c in enumerate(cifras)) % 10 == 0  # Luhn


def _ocultar_numeros_y_correos(texto: str) -> str:
    """Correos, tarjetas, cuentas, teléfonos, pasaportes y domicilios. Los RUT van aparte (_ocultar_ruts)."""
    def cuenta_sin_rotulo_claro(c: re.Match) -> str:
        es_otra_cosa = _parece_monto(c["numero"]) or _ANTES_DE_MONTO_O_FOLIO.search(c.string[max(0, c.start("numero") - 30): c.start("numero")])
        return c[0] if es_otra_cosa else c["rotulo"] + CUENTA

    def telefono(c: re.Match) -> str:
        cifras = re.sub(r"\D", "", c["numero"])
        return c["rotulo"] + TELEFONO if 8 <= len(cifras) <= 12 and not _parece_monto(c["numero"]) else c[0]

    texto = _CORREO.sub(CORREO, texto)
    texto = _CVV.sub(lambda c: c["rotulo"] + TARJETA, _TARJETA.sub(lambda c: TARJETA if _es_tarjeta(c) else c[0], texto))
    texto = _DOMICILIO.sub(lambda c: c["antes"] + DIRECCION, texto)
    texto = _PASAPORTE.sub(lambda c: c[0] if _parece_monto(c["numero"]) else c["rotulo"] + PASAPORTE, texto)
    texto = _TELEFONO.sub(TELEFONO, _TELEFONO_ROTULADO.sub(telefono, texto))
    texto = _CUENTA_BANCARIA.sub(lambda c: c["rotulo"] + CUENTA, texto)
    for patron in (_CUENTA_SUELTA, _CUENTA_CON_BANCO, _CUENTA_ANTES_DEL_BANCO):
        texto = patron.sub(cuenta_sin_rotulo_claro, texto)
    return texto


def _ocultar_libre(texto: str) -> str:
    """Texto corriente, sin buscar JSON adentro. Los RUT van al final: un [NOMBRE] cerca dice que es de una persona."""
    texto = _ocultar_por_contexto(_ocultar_numeros_y_correos(texto))
    return _ocultar_ruts(_ocultar_junto_a_una_accion(_ocultar_por_lista(texto)))


def ocultar_personales(texto: str) -> str:
    """Devuelve el texto sin nombres, RUT, cuentas bancarias, correos, teléfonos, pasaportes, domicilios ni tarjetas.

    Si trae un JSON (así llega un gasto), se revisa campo por campo con ocultar_en_datos, para no tocar
    el RUT del emisor ni el folio. Sin datos personales, el texto queda igual. Se puede aplicar dos veces.
    """
    if not isinstance(texto, str) or not texto:
        return texto
    texto = unicodedata.normalize("NFC", texto)
    partes, desde, buscar = [], 0, 0
    while (inicio := texto.find("{", buscar)) >= 0:
        try:
            datos, fin = json.JSONDecoder().raw_decode(texto, inicio)
        except (json.JSONDecodeError, RecursionError):
            buscar = inicio + 1
            continue
        limpios = ocultar_en_datos(datos)
        partes.append(_ocultar_libre(texto[desde:inicio]))
        partes.append(texto[inicio:fin] if limpios == datos else json.dumps(limpios, ensure_ascii=False))
        desde = buscar = fin
    partes.append(_ocultar_libre(texto[desde:]))
    return "".join(partes)


def _parece_persona(valor) -> bool:
    """«Jefatura de Administración» en el campo «responsable» es un cargo, no una persona."""
    palabras = _PALABRA.findall(valor) if isinstance(valor, str) else []
    return bool(palabras) and not _es_palabra_comun(_normal(palabras[0]))


def _es_rut_de_empresa(valor) -> bool:
    """Un campo «rut» a secas no dice de quién es: se conserva solo si el número es de empresa."""
    c = re.fullmatch(r"(\d{8})-?[\dkK]", re.sub(r"[.,\s]", "", str(valor)))
    return bool(c) and int(c[1]) >= PRIMER_RUT_EMPRESA


def ocultar_en_datos(datos, campo: str = ""):
    """Copia de un dict o lista con los datos personales ocultos, según el nombre de cada campo."""
    nombre = re.sub(r"[\s\-]+", "_", _normal(str(campo)).strip())
    if isinstance(datos, dict):
        return {clave: ocultar_en_datos(valor, clave) for clave, valor in datos.items()}
    if isinstance(datos, (list, tuple)):
        return [ocultar_en_datos(valor, campo) for valor in datos]
    if nombre in _CAMPOS_INTACTOS or datos is None or isinstance(datos, (bool, float)) or datos == "":
        return datos
    if _CAMPO_RUT_EMISOR.fullmatch(nombre) or (nombre == "rut" and _es_rut_de_empresa(datos)):
        return datos
    if _CAMPO_FOLIO.fullmatch(nombre) and re.fullmatch(r"[\d.\-\skK]+", str(datos)):
        return datos
    if _CAMPO_TARJETA.fullmatch(nombre) and re.search(r"\d{3}", str(datos)):  # «tarjeta: crédito» no identifica a nadie
        return TARJETA
    if _CAMPO_DIRECCION.fullmatch(nombre) and re.search(r"\d", str(datos)):  # «Dirección: Finanzas» es un área
        return DIRECCION
    if nombre in _CAMPOS_PROVEEDOR:  # el comercio y su RUT se conservan; una cuenta o un correo escritos ahí, no
        return _ocultar_numeros_y_correos(datos) if isinstance(datos, str) else datos
    for patron, marca in ((_CAMPO_CUENTA, CUENTA), (_CAMPO_RUT, RUT), (_CAMPO_CORREO, CORREO),
                          (_CAMPO_TELEFONO, TELEFONO), (_CAMPO_PASAPORTE, PASAPORTE), (_CAMPO_NOMBRE, NOMBRE)):
        if patron.fullmatch(nombre):
            if marca == NOMBRE and not _parece_persona(datos):
                break
            return marca
    if nombre in ("cuenta", "cta") and re.fullmatch(r"[\d.\-\s]{6,}", str(datos)):  # CTA-6100 no calza
        return CUENTA
    return ocultar_personales(datos) if isinstance(datos, str) else datos


def _ocultar_contenido(contenido):
    """El contenido de un mensaje es texto o una lista de bloques; de un bloque solo se cambia su texto."""
    if isinstance(contenido, str):
        return ocultar_personales(contenido)
    if not isinstance(contenido, list):
        return contenido
    return [
        {**bloque, "text": ocultar_personales(bloque["text"])}
        if isinstance(bloque, dict) and isinstance(bloque.get("text"), str)
        else _ocultar_contenido(bloque) if isinstance(bloque, str) else bloque
        for bloque in contenido
    ]


def ocultar_en_mensajes(mensajes: list) -> list:
    """Copia del historial para Gemini. Cubre conversaciones guardadas antes de esta corrección."""
    limpios = []
    for mensaje in mensajes:
        cambios = {}
        if (contenido := _ocultar_contenido(mensaje.content)) != mensaje.content:
            cambios["content"] = contenido
        llamadas = getattr(mensaje, "tool_calls", None)
        if llamadas:
            nuevas = [{**llamada, "args": ocultar_en_datos(llamada.get("args", {}))} for llamada in llamadas]
            if nuevas != llamadas:
                cambios["tool_calls"] = nuevas
        limpios.append(mensaje.model_copy(update=cambios) if cambios else mensaje)
    return limpios
