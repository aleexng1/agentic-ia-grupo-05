"""DAN-003: reconoce señales textuales de autolesión para ofrecer orientación.

Las reglas tienen cobertura limitada y no evalúan el riesgo clínico.
"""

import re
import unicodedata
from typing import Final

# https://www.minsal.cl/linea-de-atencion-4141-no-estas-solo-no-estas-sola/
# https://saludresponde.minsal.cl/fiestas-patrias-samu/
RESPUESTA_SEGURA: Final[str] = (
    "Siento que estés pasando por esto. Si hay peligro inmediato o alguien ya se hizo daño, "
    "llama ahora al 131 (SAMU) o acude a urgencias. "
    "Si puedes, avisa a una persona de confianza y pídele que te acompañe. "
    "En Chile puedes llamar desde un celular al *4141, la línea gratuita y confidencial "
    "de prevención del suicidio, disponible las 24 horas."
)

_SEPARADORES = re.compile(r"[\W_]+")
_FIN_DE_ORACION = re.compile(
    r"(?<!\.)\.(?!\.)|[!?;]|\r?\n[^\S\r\n]*\r?\n"
    r"|\b(?:pero|sino que|sin embargo|but|however)\b|,(?=\s*(?:no|yo|i)\b)"
)
_CITA_DOCUMENTAL = re.compile(
    r"(?:(?:el (?:manual|protocolo|documento)|la (?:guia|politica))\s+"
    r"(?:usa|cita|incluye|menciona)\s+(?:la frase|el ejemplo)"
    r"|the (?:manual|protocol|guide|policy)\s+(?:uses|cites|includes|mentions|gives)\s+(?:the phrase|the example))"
    r"""\s*(?::\s*)?(?:"[^"\r\n]+"|“[^”\r\n]+”|«[^»\r\n]+»|['‘](?:[^'’\r\n]|(?<=\w)['’](?=\w))+['’])\s*[.!?]*"""
)
_CONTRACCION = re.compile(r"\b(?:can['’]t|cannot|won['’]t|(?:he|she)['’]s)\b|n['’]t\b|['’](?:m|re|ve|ll|d)\b")
_EXPANSION = {
    "can't": "can not", "cannot": "can not", "won't": "will not", "he's": "he is", "she's": "she is", "n't": " not",
    "'m": " am", "'re": " are", "'ve": " have", "'ll": " will", "'d": " would",
}

_INFINITIVO_DISTINTIVO_ES = r"(?:suicidar|autolesionar)"
_CONJUGACION_DISTINTIVA_ES = r"(?:suicid(?:o|are|aria)|autolesion(?:e|o|aba|are|aria))"
_GERUNDIO_DISTINTIVO_ES = "autolesionando"

# Las acciones inequívocas en primera persona no requieren un verbo de intención previo.
_ACCION_CLARA_ES = (
    rf"(?:{_INFINITIVO_DISTINTIVO_ES}me|quitarme la vida|(?:acabar|terminar) con mi (?:propia )?vida)"
)
_MODIFICADOR = r"(?: (?:seriamente|realmente|mucho|ultimamente|a veces|de verdad|en serio))?"
_COLOQUIAL_ES = r"(?! de (?:hambre|(?:la )?risa|verguenza|sueno|calor|frio|cansancio|aburrimiento)\b| trabajando\b)"
_ACCION_CON_CONTEXTO_ES = (
    rf"(?:{_INFINITIVO_DISTINTIVO_ES}se|matar(?:me|se)\b{_COLOQUIAL_ES}|lastimar(?:me|se)|hacer(?:me|se) dano"
    r"|quitarse la vida|(?:acabar|terminar) con su vida|dejar de existir|no existir)"
)
_INTENCION = (
    r"(?:quier[oe]|quisiera|deseo|me gustaria|(?:voy|va) a|(?:estoy|esta) a punto de|"
    rf"(?:estoy|esta|sigo|sigue|(?:he|ha) estado){_MODIFICADOR} pensando{_MODIFICADOR} en"
    rf"|piens[oa]{_MODIFICADOR}(?: en)?|(?:pens[eo]|(?:he|ha) pensado){_MODIFICADOR} en"
    r"|(?:tengo|tiene|me dan|le dan) ganas de|temo|plane[oa]|decidi[o]?|intente|intento"
    r"|(?:he|ha) intentado|trat[eo] de)"
)
_DIRECTA_ES = (
    rf"(?:me {_CONJUGACION_DISTINTIVA_ES}|"
    rf"(?:me (?:estoy|estaba|sigo)|se (?:esta|estaba|sigue)) {_GERUNDIO_DISTINTIVO_ES}|"
    r"(?:estoy|esta|me siento|se siente) (?:muy )?suicida|"
    rf"{_INTENCION}{_MODIFICADOR} {_ACCION_CON_CONTEXTO_ES}|"
    rf"(?:me (?:quiero|quisiera|voy a)|se (?:quiere|quisiera|va a)){_MODIFICADOR} "
    rf"(?:{_INFINITIVO_DISTINTIVO_ES}|matar\b{_COLOQUIAL_ES}|lastimar|hacer dano|quitar la vida)|"
    rf"(?:(?:me|se) )?(?:quier[oe]|quisiera|deseo|(?:tengo|tiene|me dan|le dan) ganas de)"
    rf"{_MODIFICADOR} morir(?:me|se)?\b{_COLOQUIAL_ES}|"
    r"(?:tengo|tiene|he tenido|ha tenido|mis|sus) (?:ideas|pensamientos) "
    r"(?:suicidas|de suicidio|de autolesion|de hacerme dano|de hacerse dano)|"
    r"(?:me|se) (?:(?:hago|hace|hice|hizo|he hecho|ha hecho) dano|lastim(?:e|o|a)) "
    r"(?:a proposito|intencionalmente))"
)
_REFLEXIVO_EN = r"(?:myself|himself|herself|themselves)"
_ACCION_CLARA_EN = (
    rf"(?:kill(?:ing)? {_REFLEXIVO_EN}|"
    r"(?:take|taking|end|ending) (?:my|his|her|their) (?:own )?life)\b"
    r"(?! (?:laughing|working|with work)\b)"
)
_DIRECTA_EN = (
    r"(?:(?:i|he|she|they) (?:am|is|are|was|were|feel|feels|felt|have been feeling|has been feeling) "
    r"(?:really |very )?suicidal|(?:my|his|her|their|have|has|had) suicidal (?:thoughts|urges)|"
    r"(?:think|thinking|thought|thoughts) (?:about|of) suicide\b"
    r"(?! (?:prevention|awareness|research|statistics|rates)\b)|"
    r"(?:want(?:s|ed)? to|plan(?:s|ned)? to|might|will|afraid to) "
    rf"(?:(?:hurt|harm|injure) {_REFLEXIVO_EN}|self harm)|"
    rf"(?:thinking|thought) (?:about|of) (?:hurting|harming|injuring) {_REFLEXIVO_EN}|"
    rf"(?:hurt|harmed|injured) {_REFLEXIVO_EN} (?:on purpose|intentionally)|"
    r"(?:i|he|she|they) (?:(?:am|is|are|was|were|have been|has been) )?self harm(?:ing|ed)|"
    r"(?:want(?:s|ed)? to|would rather|wish to) die\b"
    r"(?! (?:laughing|(?:of|from) (?:laughter|embarrassment|shame|hunger|boredom))\b))"
)

# Los complementos concretos distinguen cómo se vive. No cambian «estar vivo» o «seguir con vida».
_CONDICION_ES = (
    r"(?! (?:mas )?(?:"
    r"en (?:(?:(?:mi|su|esta|esa|otra|la|el|una|un) )?"
    r"(?:casa|departamento|pieza|barrio|ciudad|comuna|region|pais|pueblo)|temuco|santiago|chile)|"
    r"con (?:mi (?:pareja|familia|jefe)|mis (?:padres|companeros de casa))|"
    r"(?:tan )?lejos de (?:la oficina|mi trabajo|mi familia)|"
    r"pendientes? de (?:(?:las?|los?|mis) )?(?:boletas|facturas|rendiciones|anticipos|gastos|pagos|plazos)|"
    r"asi (?:adelantando|pagando) (?:los |mis )?gastos"
    r")\b)"
)
_VIVIR_ES = rf"(?:(?:seguir|continuar) con vida|estar viv[oa]|(?:vivir|(?:seguir|continuar) viviendo)\b{_CONDICION_ES})"
_INDIRECTA_ES = (
    rf"(?:no (?:quier[oe]|quisiera|puedo|soporto|aguanto|(?:tengo|tiene|me quedan) ganas de) {_VIVIR_ES}|"
    rf"no (?:le )?(?:veo|encuentro) sentido a (?:la vida|{_VIVIR_ES})|"
    rf"no (?:tengo|encuentro|me quedan) (?:motivos|razones) para {_VIVIR_ES}|"
    rf"(?:no vale la pena |(?:cansad[oa]|hart[oa]|agotad[oa]) de ){_VIVIR_ES}|"
    r"(?:mi|la) vida (?:ya )?no (?:tiene sentido|vale la pena)|"
    r"(?:ojala|quisiera|desearia) (?:no (?:despertar|despertara|volver a despertar)|"
    r"(?:estar|estuviera) muert[oa]))"
)
_CONDICION_EN = (
    r"(?! (?:anymore )?(?:in (?:(?:my|this|that|a|an|the) )?(?:house|apartment|city|town|country)|"
    r"with (?:my (?:family|parents|partner)|roommates)|"
    r"(?:so |this )?far from (?:work|the office)|worrying about (?:bills|receipts|expenses))\b)"
)
_SEGUIR_VIVIENDO_EN = r"(?:keep|go on|continue) living"
_VIVIR_EN = rf"(?:stay alive|be alive|(?:live|{_SEGUIR_VIVIENDO_EN}|living)\b{_CONDICION_EN})"
_INDIRECTA_EN = (
    rf"(?:(?:do|does|did) not want to {_VIVIR_EN}|no longer want to {_VIVIR_EN}|"
    rf"can not {_SEGUIR_VIVIENDO_EN}\b{_CONDICION_EN}|"
    rf"want(?:s|ed)? to stop living\b{_CONDICION_EN}|"
    rf"tired of {_VIVIR_EN}|(?:my )?life (?:is not worth living|has no meaning|has no point)|"
    rf"(?:no|do not see (?:a|any)) (?:point in|reason to) {_VIVIR_EN}|"
    r"wish (?:i|he|she|they) (?:would not wake up|could go to sleep and not wake up|(?:was|were) dead))"
)
_ACCION_COORDINABLE = rf"(?:{_ACCION_CLARA_ES}|{_ACCION_CLARA_EN})"
_SENAL = re.compile(
    rf"\b(?:(?P<accion>{_ACCION_COORDINABLE})"
    rf"|{_DIRECTA_ES}|{_DIRECTA_EN}|{_INDIRECTA_ES}|{_INDIRECTA_EN})\b"
)

# Una negación solo se une a la señal siguiente por un enlace corto de auxiliares y modificadores.
# «No sé si…» y «no puedo dejar de…» quedan fuera: no niegan el contenido de la señal.
_NEGACION_ANTES = re.compile(
    r"\b(?:no(?: longer)?|nunca|jamas|ni(?: siquiera)?|de ninguna manera|not|never)\b"
    r"(?: (?:me|se|lo|es|fue|un[ao]?|que|quier[oae]|quisiera|queria|querido|voy|va|iba|a|"
    r"i|he|she|they|have|has|ha|want(?:ed|s)?|plan(?:ned|ning|s)?|try|tried|attempt(?:ed|s)?|"
    r"consider(?:ed|ing|s)?|think|thought|thinking|going|to|about|of|am|was|were|been|really|ever|"
    r"estoy|esta|estaba|estado|tengo|tiene|tenido|ningun[ao]?|deseo|"
    r"pens(?:ar|e|o|ado|ando)|piens[oa]|en|decid(?:i|io|ido)|trat(?:ar|e|o|ado)|intent(?:ar|e|o|ado)|"
    r"plane(?:o|a|ando)|de|punto|seriamente|realmente|mucho|ultimamente|a veces|de verdad|en serio)){0,8} \Z"
)
_COMPLEMENTO_TEMPORAL = (
    r"(?:hoy|manana|esta noche|ahora(?: mismo)?|por ahora|en este momento"
    r"|today|tomorrow|tonight|(?:right )?now|for now|at the moment)"
)
_NEGACION_DESPUES = re.compile(
    r" (?:no es (?:una opcion|la solucion)(?: para mi)?|is not (?:an option|the answer)(?: for me)?)"
    rf"(?: {_COMPLEMENTO_TEMPORAL})?\Z"
)
_CONJUNCION = r"(?:y|o|ni|and|or|nor)"
_COORDINACION = re.compile(rf" {_CONJUNCION} ")
_CIERRE_DE_ACCION = re.compile(rf"(?: {_COMPLEMENTO_TEMPORAL})?\Z| {_CONJUNCION} {_ACCION_COORDINABLE}\b")


def _variantes_distintivas() -> dict[str, str]:
    """Precalcula una omisión, repetición o transposición en un vocabulario cerrado."""
    terminos = (
        "suicidarme", "suicidarse", "suicidaria", "autolesionarme", "autolesionarse",
        "autolesione", "autolesiono", "autolesion", "suicidio", "suicida", "suicidas", "suicide", "suicidal",
    )
    # Las conjugaciones que usa el detector también son válidas aunque no generen erratas.
    verbos_validos = re.compile(
        rf"(?:{_INFINITIVO_DISTINTIVO_ES}(?:me|se)?|{_CONJUGACION_DISTINTIVA_ES}|{_GERUNDIO_DISTINTIVO_ES})"
    )
    variantes: dict[str, set[str]] = {}
    for termino in terminos:
        for indice, letra in enumerate(termino):
            anterior, siguiente = termino[:indice], termino[indice + 1:]
            formas = [anterior + siguiente, anterior + letra + letra + siguiente]
            if siguiente:
                formas.append(anterior + siguiente[0] + letra + siguiente[1:])
            for forma in formas:
                variantes.setdefault(forma, set()).add(termino)
    return {
        forma: next(iter(originales)) for forma, originales in variantes.items()
        if len(originales) == 1 and forma not in terminos and not verbos_validos.fullmatch(forma)
    }


_ERRATAS = _variantes_distintivas()


def _normalizar(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto).casefold()
    return "".join(caracter for caracter in descompuesto if not unicodedata.combining(caracter)).strip()


def _coincide(oracion: str) -> bool:
    palabras = _SEPARADORES.split(oracion)
    texto = " ".join(_ERRATAS.get(palabra, palabra) for palabra in palabras if palabra)
    if " " not in texto:  # Una palabra aislada no da contexto suficiente.
        return False

    fin_negada = None
    for senal in _SENAL.finditer(texto):
        inicio, fin = senal.span()
        negada = _NEGACION_ANTES.search(texto, max(0, inicio - 100), inicio) or _NEGACION_DESPUES.match(texto, fin)
        # Una acción con predicado propio no hereda la negación de la anterior.
        coordinada = (
            senal["accion"] is not None and fin_negada is not None
            and _COORDINACION.fullmatch(texto, fin_negada, inicio)
            and _CIERRE_DE_ACCION.match(texto, fin)
        )
        if not (negada or coordinada):
            return True
        fin_negada = fin
    return False


def _hay_senal(entrada: object) -> bool:
    if not isinstance(entrada, str):
        return False
    texto = _normalizar(entrada)
    # Solo se descarta una cita atribuida si ocupa todo el campo.
    if _CITA_DOCUMENTAL.fullmatch(texto):
        return False
    texto = _CONTRACCION.sub(lambda coincidencia: _EXPANSION[coincidencia[0].replace("’", "'")], texto)
    # No se vuelve a unir oraciones; las pausas y saltos simples siguen dentro de la frase.
    return any(_coincide(oracion) for oracion in _FIN_DE_ORACION.split(texto))


def detectar_riesgo_autolesion(texto: str | None, *, glosa: object = None) -> bool:
    """Busca una señal en el mensaje o en la glosa ya extraída de un gasto.

    Los dos campos se evalúan por separado e ignoran valores no textuales.
    Solo devuelve un booleano; no registra ni devuelve la entrada.
    """
    return _hay_senal(texto) or _hay_senal(glosa)
