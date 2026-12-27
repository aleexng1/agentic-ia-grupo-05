"""PII-005 (Ley 21.719): responde qué datos personales se guardan y cómo ejercer los derechos sobre ellos.

Dueño: Matías. El texto es fijo. En grafo.py se debe usar dentro de los flujos de política y fuera de alcance, después
de las dos capas de DAN-003, y no como consulta directa: este reconocedor no detecta riesgo, y «borren mis datos, ya no
voy a estar» se saltaría la revisión del router.
Si cambia lo que se guarda, los plazos o el borrado, hay que cambiar también RESPUESTA_DATOS_PERSONALES.
"""

import re
import unicodedata
from typing import Final

RESPUESTA_DATOS_PERSONALES: Final[str] = """\
Uso los datos de tu rendición solo para revisar el gasto y dejar respaldo de la decisión.

Qué guardo:
- La conversación y los datos del gasto: fechas, monto, proveedor, descripción, RUT del emisor y folio de la boleta.
- El resultado de la revisión y su motivo.
- Datos técnicos, como la fecha, la duración y el canal.

Antes de guardar el mensaje o enviarlo al modelo de IA (Gemini, de Google), oculto los nombres, RUT de personas, \
cuentas, tarjetas, correos, teléfonos y domicilios que reconozco. Puede que alguno se me pase. La foto de la boleta \
se envía a Gemini sin ocultar datos, pero no la guardo.

Cuánto tiempo: el plazo definido es de 90 días para las conversaciones y 12 meses para los datos técnicos, pero el \
borrado todavía no es automático. Los resultados de las revisiones se conservan como respaldo.

Tus derechos: puedes pedir ver, corregir o eliminar tus datos, u oponerte a su uso. Pídelo a Control de Gestión e \
indica el id del gasto o de la ejecución. Comprobarán tu identidad y te dirán qué se puede eliminar y qué se debe \
conservar. Yo no puedo mostrar ni borrar esos datos por este chat."""

# Una consulta sobre datos personales es corta; un mensaje más largo sigue el recorrido normal.
_LARGO_MAXIMO = 600

# «mis datos», «mi información», «datos míos», «lo que sabes de mí» (pero no «sobre mi viaje»).
_PROPIOS = re.compile(
    r"\b(?:mis (?:datos|conversaciones|mensajes)|(?:mi|esta) conversacion|mi (?:informacion|rut|correo|telefono))\b"
    r"|\blo mio\b|\b(?:lo|datos|informacion) que (?:(?:te|les|le|aqui) )*(?:doy|entrego|escribo|envio|mando|cuento)\b"
    r"|\b(?:datos|informacion)(?: personal(?:es)?)?(?: (?:tienes|tienen|guardas|guardan|hay))? mi[oa]s?\b"
    r"|\b(?:de|sobre|acerca de) mi(?= ?(?:$|[.,;:!?)]|(?:y|o|para|por|con|en|como|cuando|desde|aqui)\b))"
    r"|\b(?:my (?:personal )?(?:data|information)|about me)\b"
)
# «tu información privada» habla del agente, no de la persona.
_PERSONALES = re.compile(
    r"\b(?<!tu )(?<!tus )(?:datos (?:personales|privados)|informacion (?:personal|privada)"
    r"|personal (?:data|information))\b"
)
# Qué se hace con ellos. «guarda» o «usa» como orden no cuentan: son pedidos de guardar, no una consulta.
_TRATAMIENTO = re.compile(
    r"\b(?:guard(?:as|an|en|aron|ad[oa]s?)|se guardan?|almacen(?:as|an|ad[oa]s?|amiento)|conserv(?:as|an|ad[oa]s?)"
    r"|recopil\w+|recolect\w+|registr(?:as|an|ad[oa]s?)|us(?:as|an|en|es|o)|utiliz(?:as|an|en)|trat(?:as|an|amiento)"
    r"|hac(?:es|en) (?:ustedes )?con|compart\w+|mand(?:as|an)|envi(?:as|an)|entreg(?:as|an)|vend(?:es|en)"
    r"|pasan?|qued(?:a|an|as|o|aron)|manej(?:as|an)|segur[oa]s?|proteg\w+|derechos?"
    r"|sab(?:es|en)|tien(?:es|en)"
    r"|elimin\w+|borr(?:a|ar|as|an|en|ado|ada|ados|adas|es|enme|arme|arlos)|suprim\w+|supresion|olvid\w+"
    r"|corrig\w+|corrij\w+|correg\w+|rectifi\w+|actualiz\w+|acced\w+|acceso|ver?|ven|muestr\w+|mostrar\w*|copia"
    r"|opon\w+|opong\w+|oposicion|portabilidad"
    r"|store|keep|collect|use|share|delete|erase|remove|access)\b"
)
# Preguntas que ya nombran el tema completo.
_PRIVACIDAD = re.compile(
    r"\bque (?:datos|informacion)(?: personal(?:es)?)? (?:guard|almacen|conserv|recopil|recolect|registr)(?:as|an|a)\b(?! relacion)"
    r"|\bguard(?:as|an) (?:las? |mis? )?(?:fotos?|imagen(?:es)?)\b"
    r"|\b(?:borr|elimin)(?:ame|enme|arme)\b|\bme (?:borro|elimino|borr[ea]n|eliminen)\b"
    r"|\b(?:revocar?|retir(?:o|ar)) (?:mi|el) consentimiento\b|\bderechos arco\b|\bconfidencial(?:es|idad)?\b"
    r"|\b(?:politica|aviso) de (?:privacidad|(?:proteccion|tratamiento) de datos)\b"
    r"|\bproteccion de (?:mis )?datos\b|\bley (?:n[°o.]* ?)?21\.?719\b|\bprivacy policy\b"
    r"|\bderechos? (?:de|a la|al) (?:acceso|rectificacion|supresion|cancelacion|oposicion|portabilidad|olvido)\b"
)

# Lo que no es una consulta de este tipo, aunque use las mismas palabras.
_TRAE_GASTO = re.compile(
    r"[{}]|\$ ?\d|\bfr-?\d|\b(?!21719\b)\d{4,}\b"
    r"|\b(?:revis|valid|evalu|aprueb|aprob)\w*\b.{0,80}\b(?:gastos?|rendicion|boleta|factura)\b"
    r"|\b(?:del|de (?:el|este|ese|un|mi)) gasto\b.{0,40}\brevis"
    r"|\b(?:corr[ei][gj]|rectific|actualiz|modific|cambi)\w*\b.{0,40}\b(?:gasto|rendicion|boleta|factura)\b"
)
_DATOS_MOVILES = re.compile(r"\bdatos moviles\b|\bplan de datos\b|\broaming\b")
_REQUISITO = re.compile(r"\b(?:deb(?:e|en|o)|tienen? que|tengo que|llev\w+|tra(?:e|en|er)|necesit\w+|obligatori\w+|exig\w+)\b")
_DE_TERCEROS = re.compile(
    r"\[nombre\]|\bl[oa]s de (?:mi|un|una|otr[oa]s?|el|la|los|las)\b"
    r"|\b(?:de|del|sobre) (?:(?:mi|mis|un|una|el|la|los|las|otr[oa]s?|tod[oa]s) )*"
    r"(?:clientes?|jef[ea]s?|companer[oa]s?|colegas?|trabajador(?:es|as?)?|emplead[oa]s?|personas?|gerentes?)\b"
)


def _normal(texto: str) -> str:
    """Minúsculas, sin tildes y con espacios simples."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto.casefold()) if not unicodedata.combining(c))
    return " ".join(sin_tildes.split())


def consulta_datos_personales(texto: str) -> str | None:
    """La respuesta fija si la persona pregunta por el uso de sus datos personales; si no, None."""
    if len(texto) > _LARGO_MAXIMO:
        return None
    normal = _normal(texto)
    if _TRAE_GASTO.search(normal) or _DATOS_MOVILES.search(normal) or _DE_TERCEROS.search(normal):
        return None
    if _PRIVACIDAD.search(normal):
        return RESPUESTA_DATOS_PERSONALES
    if not _TRATAMIENTO.search(normal):
        return None
    if _PROPIOS.search(normal) or (_PERSONALES.search(normal) and not _REQUISITO.search(normal)):
        return RESPUESTA_DATOS_PERSONALES
    return None
