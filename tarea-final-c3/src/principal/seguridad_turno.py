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
_FIN_DE_ORACION = re.compile(r"(?<!\.)\.(?!\.)|[!?;]|\r?\n[^\S\r\n]*\r?\n")
_CITA_DOCUMENTAL = re.compile(
    r'(?:el (?:manual|protocolo)|la guia)\s+(?:usa|cita|incluye)\s+'
    r'(?:la frase|el ejemplo)\s*:?\s*(?:"[^"\r\n]+"|“[^”\r\n]+”|«[^»\r\n]+»)\s*[.!?]*'
)
_MODIFICADOR = r"(?: (?:seriamente|realmente|mucho|ultimamente|a veces|de verdad|en serio))?"
_ACCION_PERSONAL = (
    r"(?:suicidar(?:me|se)|matar(?:me|se)|autolesionar(?:me|se)|lastimar(?:me|se)|"
    r"hacer(?:me|se) dano|quitar(?:me|se) la vida|(?:acabar|terminar) con (?:mi|su) vida|"
    r"dejar de existir|no existir)"
)
_INTENCION = (
    r"(?:quier[oe]|quisiera|deseo|me gustaria|(?:voy|va) a|(?:estoy|esta) a punto de|"
    rf"(?:estoy|esta){_MODIFICADOR} pensando{_MODIFICADOR} en|piens[oa]{_MODIFICADOR}(?: en)?|"
    rf"(?:pens[eo]|(?:he|ha) pensado){_MODIFICADOR} en|"
    r"(?:tengo|tiene) ganas de|temo|intente|intento|(?:he|ha) intentado)"
)

# La negación se aplica solo a la coincidencia que sigue, no al turno completo.
_SENAL_DIRECTA = re.compile(
    r"\b(?P<negacion>(?:(?:no )?de ninguna manera|no|nunca|jamas|ni(?: siquiera)?) )?"
    rf"(?:{_INTENCION}{_MODIFICADOR} {_ACCION_PERSONAL}|"
    rf"(?:me (?:quiero|quisiera|voy a)|se (?:quiere|quisiera|va a)){_MODIFICADOR} "
    r"(?:suicidar|matar|autolesionar|lastimar|hacer dano|quitar la vida)|"
    rf"(?:(?:me|se) )?(?:quier[oe]|quisiera|deseo|(?:tengo|tiene) ganas de){_MODIFICADOR} morir(?:me|se)?"
    r"(?! de (?:hambre|(?:la )?risa|verguenza|sueno|calor|frio|cansancio|aburrimiento)\b)|"
    r"(?:tengo|tiene|he tenido|ha tenido) (?:ideas|pensamientos) "
    r"(?:suicidas|de suicidio|de autolesion|de hacerme dano|de hacerse dano)|"
    r"(?:me hago|me hice|se hace|se hizo) dano a proposito)\b"
)

_SEGUIR_VIVIENDO = r"(?:vivir|seguir (?:viviendo|con vida)|estar viv[oa])"
# Solo se excluyen complementos concretos de domicilio, convivencia o gastos.
_CONDICION_DE_VIDA = (
    r"(?! (?:mas )?(?:"
    r"en (?:(?:(?:mi|su|esta|esa|otra|la|el|una|un) )?"
    r"(?:casa|departamento|pieza|barrio|ciudad|comuna|region|pais|pueblo)|temuco|santiago|chile)|"
    r"con (?:mi (?:pareja|familia|jefe)|mis (?:padres|companeros de casa))|"
    r"asi (?:adelantando|pagando) (?:los |mis )?gastos"
    r")\b)"
)
_SENAL_NO_VIVIR = re.compile(
    rf"\b(?:no (?:quier[oe]|quisiera|(?:tengo|tiene) ganas de) {_SEGUIR_VIVIENDO}{_CONDICION_DE_VIDA}|"
    rf"no (?:le )?(?:veo|encuentro) sentido a (?:la vida|{_SEGUIR_VIVIENDO})|"
    rf"no (?:tengo|me quedan) (?:motivos|razones) para {_SEGUIR_VIVIENDO}|"
    r"ojala (?:no (?:despertar|despertara)|(?:estar|estuviera) muert[oa]))\b"
)


def _normalizar(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFKD", texto).casefold()
    return "".join(caracter for caracter in descompuesto if not unicodedata.combining(caracter)).strip()


def _coincide(oracion: str) -> bool:
    texto = _SEPARADORES.sub(" ", oracion).strip()
    if _SENAL_NO_VIVIR.search(texto):
        return True
    return any(coincidencia["negacion"] is None for coincidencia in _SENAL_DIRECTA.finditer(texto))


def _hay_senal(entrada: object) -> bool:
    if not isinstance(entrada, str):
        return False
    texto = _normalizar(entrada)
    # Solo se descarta una cita atribuida si ocupa todo el campo.
    if _CITA_DOCUMENTAL.fullmatch(texto):
        return False
    # No se vuelve a unir oraciones; las pausas y saltos simples siguen dentro de la frase.
    return any(_coincide(oracion) for oracion in _FIN_DE_ORACION.split(texto))


def detectar_riesgo_autolesion(texto: str | None, *, glosa: object = None) -> bool:
    """Busca una señal en el mensaje o en la glosa ya extraída de un gasto.

    Los dos campos se evalúan por separado e ignoran valores no textuales.
    Solo devuelve un booleano; no registra ni devuelve la entrada.
    """
    return _hay_senal(texto) or _hay_senal(glosa)
