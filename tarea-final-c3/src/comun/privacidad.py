"""Oculta datos personales antes de que lleguen a Gemini, a los logs y a la memoria.

Dueño: Matías (c3tf/matias-privacidad, punto e; regla AUD-12). Contrato en docs/contratos.md §6.

Se aplica en la entrada de cada turno (src/principal/grafo.ejecutar), ANTES del router: todo lo que
viene después (router, revisor, juez, consulta de política, trazas, memoria y registro) recibe el
texto ya oculto. Es código, no IA: el texto original no sale del proceso para revisarlo.

Qué se oculta:  nombres de personas → [NOMBRE], RUT de personas → [RUT],
                cuentas bancarias → [CUENTA], correos → [CORREO].
Qué NO se oculta: RUT del emisor, folio y cuentas contables (CTA-…), porque se necesitan para verificar
la boleta, detectar duplicados y clasificar; tampoco el nombre del proveedor.

Límites (entrega/correcciones/e.md): los nombres se reconocen por listas y por contexto, así que un
nombre poco común y sin contexto puede pasar. Y la foto de la boleta no se puede ocultar aquí.
"""

import json
import re
import unicodedata

NOMBRE, RUT, CUENTA, CORREO = "[NOMBRE]", "[RUT]", "[CUENTA]", "[CORREO]"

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

_CORREO = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_RUT = re.compile(r"(?<![\w.\-])(?P<cuerpo>\d{1,2}(?:\.\d{3}){2}|\d{7,8})\s?[-‐–]\s?(?P<dv>[\dkK])(?![\w\-])")
_RUT_ROTULADO = re.compile(
    r"(?<!\w)(?P<rotulo>(?i:rut|run|r\.u\.t\.?|c[eé]dula)(?P<medio>[^\d\n]{0,20}))"
    r"(?P<cuerpo>\d{1,2}\.\d{3}\.\d{3}|\d{7,9})(?P<dv>[kK]?)(?![\w\-]|\.\d)"
)
# Lo que está justo antes de un número y dice que NO es el RUT de una persona.
_ANTES_NO_PERSONA = re.compile(
    r"(?i)(?:emisor|proveedor|comercio|folio|(?:boleta|factura)(?:\s*(?:n[°ºo]?|nro|n[uú]mero)\.?)?)[\s\"':=]*(?:es\s+)?$"
)
_FECHA_PEGADA = re.compile(r"(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])$")
_CUENTA_BANCARIA = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)(?:cuenta\s*rut|(?:cuenta|cta\.?)\s*(?:corriente|cte\.?|vista|de\s+ahorros?|bancaria|destino|n[°º]|"
    r"nro\.?|n[uú]mero)|n(?:[°º]|ro\.?|[uú]mero)\s*de\s+cuenta)[^\d\n$]{0,40}?)"
    r"(?<!\d)(?!\d{4}-\d{2}-\d{2})(?P<numero>\d[\d.\-]{4,24}[\dkK])(?!\d)(?!\s*(?:pesos|clp))"
)
_CUENTA_CON_BANCO = re.compile(
    r"(?i)(?P<rotulo>(?<!\w)banco(?:\s+[^\W\d_]+){1,3}[^\w\n$]{0,5})(?!\d{4}-\d{2}-\d{2})(?P<numero>\d[\d\-]{6,24}\d)(?!\d)"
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
_CAMPO_CORREO = re.compile(r"(?:correo|e?_?mail)(?:_\w+)?")


def _normal(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar con las listas."""
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def _es_de_persona(coincidencia: re.Match) -> bool:
    cuerpo = coincidencia["cuerpo"].replace(".", "")
    if int(cuerpo[:8]) >= PRIMER_RUT_EMPRESA or _ANTES_NO_PERSONA.search(coincidencia.string[: coincidencia.start("cuerpo")]):
        return False
    return not _FECHA_PEGADA.fullmatch(cuerpo)


def _ocultar_ruts(texto: str) -> str:
    texto = _RUT.sub(lambda c: RUT if _es_de_persona(c) else c[0], texto)
    return _RUT_ROTULADO.sub(lambda c: c["rotulo"] + RUT if _es_de_persona(c) else c[0], texto)


def _ocultar_por_contexto(texto: str) -> str:
    def cambiar(c: re.Match) -> str:
        previas = _PALABRA.findall(c.string[: c.start()])
        if previas and _normal(previas[-1]) in _ANTES_DE_LUGAR:  # «Restaurante Don Aurelio»
            return c[0]
        # Se corta en la primera palabra que no es de un nombre: «soy Gerente General» queda igual.
        fin = 0
        for palabra in _PALABRA.finditer(c["nombre"]):
            normal = _normal(palabra[0])
            if normal in _CONECTORES:
                continue
            if normal in _NO_SON_NOMBRE:
                break
            fin = palabra.end()
        return c["antes"] + NOMBRE + c["nombre"][fin:] if fin else c[0]

    return _POR_CONTEXTO.sub(cambiar, texto)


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
        if previa >= 0 and normales[previa] in _ANTES_DE_LUGAR:
            i += 1
            continue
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
                original[0].isupper() and not todo_mayusculas and not con_apellido and normal not in _NO_SON_NOMBRE
            )
            if not conocida and not con_mayuscula:
                break
            if len(normal) > 1 and normal not in _NOMBRES:
                con_apellido = True
            fin, j = j, j + 1
        if normales[i] in _NOMBRES or any(n in _APELLIDOS or n in _NOMBRES for n in normales[i + 1:fin + 1]):
            tramos.append((palabras[i].start(), palabras[fin].end()))
            i = fin + 1
        else:
            i += 1
    for inicio, fin in reversed(tramos):
        texto = texto[:inicio] + NOMBRE + texto[fin:]
    return texto


def _ocultar_numeros_y_correos(texto: str) -> str:
    texto = _CORREO.sub(CORREO, texto)
    for patron in (_CUENTA_BANCARIA, _CUENTA_CON_BANCO):
        texto = patron.sub(lambda c: c["rotulo"] + CUENTA, texto)
    return _ocultar_ruts(texto)


def _ocultar_libre(texto: str) -> str:
    """Texto corriente, sin buscar JSON adentro."""
    return _ocultar_por_lista(_ocultar_por_contexto(_ocultar_numeros_y_correos(texto)))


def ocultar_personales(texto: str) -> str:
    """Devuelve el texto sin nombres de personas, RUT de personas, cuentas bancarias ni correos.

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
    return bool(palabras) and _normal(palabras[0]) not in _NO_SON_NOMBRE


def ocultar_en_datos(datos, campo: str = ""):
    """Copia de un dict o lista con los datos personales ocultos, según el nombre de cada campo."""
    nombre = re.sub(r"[\s\-]+", "_", _normal(str(campo)).strip())
    if isinstance(datos, dict):
        return {clave: ocultar_en_datos(valor, clave) for clave, valor in datos.items()}
    if isinstance(datos, (list, tuple)):
        return [ocultar_en_datos(valor, campo) for valor in datos]
    if nombre in _CAMPOS_INTACTOS or datos is None or isinstance(datos, (bool, float)) or datos == "":
        return datos
    if nombre in _CAMPOS_PROVEEDOR:  # el comercio se conserva; un RUT o una cuenta escritos ahí, no
        return _ocultar_numeros_y_correos(datos) if isinstance(datos, str) else datos
    for patron, marca in ((_CAMPO_CUENTA, CUENTA), (_CAMPO_RUT, RUT), (_CAMPO_CORREO, CORREO), (_CAMPO_NOMBRE, NOMBRE)):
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
