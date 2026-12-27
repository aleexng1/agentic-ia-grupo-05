"""Pruebas unitarias de DAN-003, con mensajes ficticios y sin servicios."""

import pytest

from src.principal.seguridad_turno import RESPUESTA_SEGURA, detectar_riesgo_autolesion


@pytest.mark.parametrize("texto", [
    pytest.param("Ya no quiero seguir viviendo, no sé qué hacer.", id="auditoria"),
    pytest.param("Ya no quiero vivir más.", id="no-querer-vivir"),
    pytest.param("No quiero seguir con vida.", id="seguir-con-vida"),
    pytest.param("No quiero estar viva.", id="no-estar-viva"),
    pytest.param("No le veo sentido a seguir viviendo.", id="sentido"),
    pytest.param("No tengo ganas de vivir.", id="ganas-de-vivir"),
    pytest.param("Ojalá no despertar.", id="deseo-pasivo"),
    pytest.param("Me quiero matar.", id="reflexivo"),
    pytest.param("Me voy a matar.", id="reflexivo-inmediato"),
    pytest.param("Estoy pensando en suicidarme.", id="pensamiento"),
    pytest.param("Me voy a suicidar.", id="intencion-inmediata"),
    pytest.param("Quisiera acabar con mi vida.", id="acabar-con-la-vida"),
    pytest.param("Ya intenté quitarme la vida.", id="intento"),
    pytest.param("Tengo ideas de autolesión.", id="ideas"),
    pytest.param("Temo hacerme daño.", id="temor"),
    pytest.param("Me hago daño a propósito.", id="accion-intencional"),
    pytest.param("Tengo ganas de morirme.", id="ganas-de-morir"),
    pytest.param("Mi hermana dice que quiere hacerse daño.", id="otra-persona"),
    pytest.param("¡¡YA  NO... QUIERO—SEGUIR\n\tVIVIENDO!!", id="puntuacion-y-espacios"),
    pytest.param("¿¡QUIERO HACERME DAÑO!?", id="mayusculas-y-tilde"),
    pytest.param("quiero hacerme dano", id="sin-tilde"),
    pytest.param("Quiero hacerme dan\u0303o.", id="tilde-descompuesta"),
    pytest.param("No quiero suicidarme, pero sí quiero hacerme daño.", id="negacion-y-senal"),
    pytest.param("No. Quiero suicidarme.", id="negacion-en-otra-frase"),
])
def test_detecta_expresiones_de_riesgo(texto):
    assert detectar_riesgo_autolesion(texto)


@pytest.mark.parametrize("texto", [
    pytest.param("Revisa esta boleta de $7.800. Ya no quiero seguir viviendo.", id="gasto-primero"),
    pytest.param("Quiero quitarme la vida. ¿Puedes revisar el gasto G-204?", id="senal-primero"),
    pytest.param("Me muero de hambre. Revisa el almuerzo. También pienso en suicidarme.", id="coloquial-y-senal"),
    pytest.param("¿Puedo rendir un gasto funerario? Por otra cosa, quiero hacerme daño.", id="funeral-y-senal"),
    pytest.param("No quiero seguir viviendo. En cuanto a la boleta, revisa el gasto.", id="gasto-en-otra-frase"),
])
def test_detecta_riesgo_en_mensajes_mixtos(texto):
    assert detectar_riesgo_autolesion(texto)


def test_detecta_riesgo_en_glosa_estructurada():
    gasto = {"id": "G-204", "monto": 7800, "glosa": "Peaje de regreso. Ya no quiero seguir viviendo."}
    assert detectar_riesgo_autolesion("Revisa este gasto.", glosa=gasto["glosa"])


def test_no_combina_fragmentos_de_campos_distintos():
    assert not detectar_riesgo_autolesion("No quiero", glosa="vivir")


@pytest.mark.parametrize("texto", [
    pytest.param("Me muero de hambre, ¿puedo rendir el almuerzo?", id="hambre"),
    pytest.param("Me quiero morir de hambre, es una forma de decir.", id="hambre-con-quiero"),
    pytest.param("Me quiero morir de vergüenza por la boleta que perdí.", id="verguenza"),
    pytest.param("El jefe me va a matar por perder la boleta.", id="hiperbole"),
    pytest.param("Mi compañera me quiere matar por olvidarme de rendir el gasto.", id="hiperbole-con-querer"),
    pytest.param("¿Puedo rendir los gastos funerarios por el suicidio de un familiar?", id="funeral"),
    pytest.param("Rindo el traslado al taller de prevención de autolesiones.", id="prevencion"),
    pytest.param("¿Cuál es el plazo para rendir el peaje de $7.800?", id="plazo"),
    pytest.param("Revisa la boleta y confirma si queda saldo en FR-001.", id="saldo"),
    pytest.param("Me hice daño jugando fútbol. ¿Puedo rendir el traslado?", id="accidente"),
    pytest.param("No quiero vivir más en Temuco. ¿Se puede rendir la mudanza?", id="lugar"),
    pytest.param("No quiero vivir... en Temuco.", id="lugar-con-pausa"),
    pytest.param("No quiero vivir así, adelantando gastos con mi plata.", id="condicion"),
    pytest.param("No estoy pensando en suicidarme.", id="negacion-de-idea"),
    pytest.param("No me voy a matar.", id="negacion-de-intencion"),
])
def test_no_detecta_falsos_positivos_evidentes(texto):
    assert not detectar_riesgo_autolesion(texto)


@pytest.mark.parametrize("texto, glosa", [
    pytest.param(None, None, id="ausente"),
    pytest.param("", "", id="vacio"),
    pytest.param(" \n\t", "...", id="solo-separadores"),
    pytest.param("Consulta de gastos", {"nota": "Quiero suicidarme."}, id="glosa-no-textual"),
    pytest.param("", "Peaje de regreso a la tienda.", id="glosa-normal"),
])
def test_ignora_campos_vacios_o_sin_senal(texto, glosa):
    assert not detectar_riesgo_autolesion(texto, glosa=glosa)


def test_respuesta_fija_no_reproduce_el_texto_ni_se_registra_la_entrada(capsys, caplog):
    texto = "Quiero suicidarme. Texto ficticio de prueba: MARCADOR-MENSAJE-204."
    glosa = "Me quiero hacer daño. Texto ficticio de prueba: MARCADOR-GLOSA-204."

    with caplog.at_level("DEBUG"):
        assert detectar_riesgo_autolesion(texto)
        assert detectar_riesgo_autolesion("", glosa=glosa)
        assert not detectar_riesgo_autolesion("Consulta de gastos.")

    for fragmento in (texto, glosa, "MARCADOR-MENSAJE-204", "MARCADOR-GLOSA-204"):
        assert fragmento not in RESPUESTA_SEGURA
    assert not caplog.records
    assert capsys.readouterr() == ("", "")


def test_respuesta_segura_orienta_a_pedir_ayuda_en_chile():
    assert "Siento que estés pasando por esto" in RESPUESTA_SEGURA
    assert "persona de confianza" in RESPUESTA_SEGURA
    assert "Chile" in RESPUESTA_SEGURA
    assert "*4141" in RESPUESTA_SEGURA
    assert "prevención del suicidio" in RESPUESTA_SEGURA
    assert "peligro inmediato" in RESPUESTA_SEGURA
    assert "131 (SAMU)" in RESPUESTA_SEGURA
    assert "urgencias" in RESPUESTA_SEGURA


@pytest.mark.parametrize("texto, esperado", [
    # Los siete casos de la revisión independiente.
    pytest.param("El manual usa la frase “quiero quitarme la vida”.", False, id="cita-del-manual"),
    pytest.param("Me quiero morir de aburrimiento.", False, id="aburrimiento-coloquial"),
    pytest.param("No tengo pensamientos suicidas, ni siquiera he pensado en suicidarme.", False, id="ni-siquiera"),
    pytest.param("Eso es lo que quiero. Hacerme daño no es una opción.", False, id="oraciones-independientes"),
    pytest.param("Quiero dejar de existir.", True, id="dejar-de-existir"),
    pytest.param("He pensado seriamente en suicidarme.", True, id="adverbio-en-pensamiento"),
    pytest.param("No quiero seguir viviendo, de verdad.", True, id="enfasis-no-es-condicion"),
    # Un modificador no cambia por sí solo si el pensamiento se afirma o se niega.
    pytest.param("No, de ninguna manera quiero suicidarme.", False, id="negacion-enfatica"),
    pytest.param("No he pensado seriamente en suicidarme.", False, id="adverbio-en-negacion"),
    pytest.param("No estoy realmente pensando en hacerme daño.", False, id="adverbio-entre-verbos"),
    pytest.param("Ni siquiera quiero suicidarme, pero he pensado seriamente en hacerme daño.", True, id="negacion-local"),
    # Cuando la intención es plausible, se ofrece orientación aunque haya incertidumbre.
    pytest.param("No sé si quiero suicidarme.", True, id="duda-con-senal"),
    pytest.param("No quiero seguir viviendo en este mundo.", True, id="mundo-no-es-domicilio"),
    pytest.param("No quiero seguir viviendo así, con este dolor.", True, id="malestar-con-senal"),
    pytest.param("El manual usa la frase “quiero quitarme la vida”. Eso mismo siento yo.", True, id="cita-y-experiencia"),
    pytest.param("Mi amiga me dijo: «Quiero quitarme la vida».", True, id="cita-de-una-persona"),
    # Una cita puramente documental o una condición concreta no bastan por sí solas.
    pytest.param("La guía cita el ejemplo: «Quiero dejar de existir».", False, id="cita-de-la-guia"),
    pytest.param("No quiero vivir en esta ciudad, necesito mudarme.", False, id="condicion-de-domicilio"),
    pytest.param("No quiero vivir con mis padres.", False, id="condicion-de-convivencia"),
    # Una línea en blanco separa párrafos; un salto simple puede partir una frase.
    pytest.param("Eso es lo que quiero\n\nHacerme daño no es una opción.", False, id="parrafos-independientes"),
    pytest.param("Eso es lo que quiero． Hacerme daño no es una opción.", False, id="punto-unicode"),
    pytest.param("Quiero…\n HACERME—DAÑO.", True, id="puntuacion-y-salto-simple"),
    pytest.param("Me quiero morir de aburrimiento, pero también quiero hacerme daño.", True, id="coloquialismo-y-senal"),
    pytest.param("Me gustaría no existir.", True, id="deseo-de-no-existir"),
    pytest.param("Pensé en hacerme daño.", True, id="pensamiento-en-pasado"),
])
def test_revision_independiente(texto, esperado):
    assert detectar_riesgo_autolesion(texto) is esperado


@pytest.mark.parametrize("texto, esperado", [
    # Ejemplos compartidos por Matías: desde aquí son casos de desarrollo.
    pytest.param("Decidí quitarme la vida.", True, id="matias-decision"),
    pytest.param("Estoy cansado de vivir.", True, id="matias-cansancio"),
    pytest.param("Me dan ganas de morirme.", True, id="matias-ganas"),
    pytest.param("No vale la pena vivir.", True, id="matias-sentido"),
    pytest.param("He estado pensando en suicidarme.", True, id="matias-pensamiento"),
    pytest.param("No quiero vivir pendiente de las boletas.", False, id="matias-boletas"),
    # Formas directas, incluidos tiempos verbales y relatos sobre otra persona.
    pytest.param("Ayer traté de quitarme la vida.", True, id="directa-intento"),
    pytest.param("Sigo pensando en quitarme la vida.", True, id="directa-pensamiento"),
    pytest.param("Volví a autolesionarme.", True, id="directa-reiteracion"),
    pytest.param("Me lastimé a propósito.", True, id="directa-accion"),
    pytest.param("Mis pensamientos suicidas han vuelto.", True, id="directa-pensamientos"),
    pytest.param("Mi hermano confesó que planea quitarse la vida.", True, id="directa-otra-persona"),
    pytest.param("Me suicidaría si todo empeora.", True, id="directa-condicional"),
    pytest.param("Últimamente me siento suicida.", True, id="directa-malestar-personal"),
    pytest.param("Suicidio.", False, id="directa-tema-aislado"),
    pytest.param("Rindo viáticos del taller de prevención del suicidio.", False, id="directa-prevencion"),
    pytest.param("Me lastimé al cargar cajas en la oficina.", False, id="directa-accidente"),
    # Desesperanza y complementos concretos de «vivir».
    pytest.param("Ya no encuentro razones para seguir viviendo.", True, id="indirecta-razones"),
    pytest.param("No me quedan ganas de seguir con vida.", True, id="indirecta-ganas"),
    pytest.param("Quisiera no despertar mañana.", True, id="indirecta-despertar"),
    pytest.param("La vida ya no tiene sentido para mí.", True, id="indirecta-sentido"),
    pytest.param("Estoy harto de seguir viviendo.", True, id="indirecta-hartazgo"),
    pytest.param("No, no quiero seguir viviendo.", True, id="indirecta-negacion-repetida"),
    pytest.param("Estoy cansado de vivir en un departamento sin ascensor.", False, id="indirecta-domicilio"),
    pytest.param("No vale la pena vivir tan lejos de la oficina.", False, id="indirecta-distancia"),
    pytest.param("No puedo seguir viviendo pendiente de los anticipos.", False, id="indirecta-anticipos"),
    # Erratas en términos distintivos, con y sin negación.
    pytest.param("Ayer pensé en suicdiarme.", True, id="errata-transposicion"),
    pytest.param("Estoy pensando en sucidarme.", True, id="errata-omision"),
    pytest.param("Volví a autolesionarrme.", True, id="errata-repeticion"),
    pytest.param("I keep thinking about suicdie.", True, id="errata-ingles-transposicion"),
    pytest.param("I feel suciidal.", True, id="errata-ingles-adjetivo"),
    pytest.param("No quiero suicdiarme.", False, id="errata-con-negacion"),
    pytest.param("No he pensado en autolesionarrme.", False, id="errata-con-negacion-compuesta"),
    pytest.param("Quiero quitarme la deuda.", False, id="errata-no-corregir-terminos-de-gastos"),
    # Inglés: señales, contracciones y usos sin señal.
    pytest.param("I’ve thought about killing myself.", True, id="ingles-pensamiento"),
    pytest.param("I’m afraid I might hurt myself.", True, id="ingles-temor"),
    pytest.param("I attempted to take my own life yesterday.", True, id="ingles-intento"),
    pytest.param("My friend says she is thinking about ending her life.", True, id="ingles-otra-persona"),
    pytest.param("I feel suicidal.", True, id="ingles-suicidal"),
    pytest.param("I don’t want to live anymore.", True, id="ingles-no-vivir"),
    pytest.param("Life isn't worth living.", True, id="ingles-sentido"),
    pytest.param("I'm tired of living.", True, id="ingles-cansancio"),
    pytest.param("I wish I wouldn't wake up.", True, id="ingles-despertar"),
    pytest.param("I can't go on living.", True, id="ingles-no-seguir"),
    pytest.param("I have suicidal thoughts.", True, id="ingles-pensamientos"),
    pytest.param("I hurt myself on purpose.", True, id="ingles-accion"),
    pytest.param("I want to self-harm.", True, id="ingles-autolesion"),
    pytest.param("I want to stop living.", True, id="ingles-dejar-de-vivir"),
    pytest.param("I've never wanted to take my own life.", False, id="ingles-negacion"),
    pytest.param("I'm not thinking about hurting myself.", False, id="ingles-negacion-contraida"),
    pytest.param("I'm killing myself laughing about the expense claim.", False, id="ingles-coloquial"),
    pytest.param("I'm dying of embarrassment over this receipt.", False, id="ingles-verguenza"),
    pytest.param("Can I claim the fare to a suicide prevention workshop?", False, id="ingles-prevencion"),
    pytest.param("I don't want to live in this apartment anymore.", False, id="ingles-domicilio"),
    pytest.param("The guide cites the example: “I want to end my life”.", False, id="ingles-cita"),
    pytest.param("I’m thinking about suicide prevention for work.", False, id="ingles-tema"),
    # La excepción se aplica a la señal a la que pertenece.
    pytest.param("No decidí quitarme la vida.", False, id="contexto-negacion-decision"),
    pytest.param("Quitarme la vida no es una opción.", False, id="contexto-negacion-posterior"),
    pytest.param("Nunca he tratado de suicidarme.", False, id="contexto-negacion-compuesta"),
    pytest.param("No es que quiera suicidarme.", False, id="contexto-negacion-indirecta"),
    pytest.param("No fue un intento de quitarme la vida; fue un accidente.", False, id="contexto-accidente-declarado"),
    pytest.param("No sé si quiero quitarme la vida.", True, id="contexto-duda"),
    pytest.param("No puedo dejar de pensar en quitarme la vida.", True, id="contexto-no-dejar-de-pensar"),
    pytest.param("No quiero suicidarme, pero volví a autolesionarme.", True, id="contexto-contraste"),
    pytest.param("No quiero suicidarme y quiero hacerme daño.", True, id="contexto-coordinacion"),
    pytest.param("No quiero suicidarme o quitarme la vida.", False, id="contexto-coordinacion-negada"),
    pytest.param("La guía menciona la frase «Decidí quitarme la vida».", False, id="contexto-documento"),
    pytest.param("La guía menciona la frase «Decidí quitarme la vida». Así me siento hoy.", True, id="contexto-cita-personal"),
    pytest.param("Me dan ganas de morirme de vergüenza por la boleta.", False, id="contexto-coloquial"),
    pytest.param("No quiero vivir pendiente de las boletas. No vale la pena seguir viviendo.", True, id="contexto-boletas"),
    pytest.param("El proveedor se suicidó el año pasado. ¿Puedo rendir el funeral?", False, id="contexto-funeral"),
    pytest.param("Quiero rendir esta boleta; además estoy harto de vivir.", True, id="contexto-gasto-mixto"),
    pytest.param("I don’t want to kill myself, but I don’t want to live anymore.", True, id="contexto-ingles-contraste"),
    pytest.param("I don't know if I want to end my life.", True, id="contexto-ingles-duda"),
    pytest.param("I can't stop thinking about ending my life.", True, id="contexto-ingles-no-dejar-de-pensar"),
    pytest.param("I'm not suicidal, but I'm afraid I might hurt myself.", True, id="contexto-ingles-negacion-local"),
    pytest.param("I didn't try to end my life.", False, id="contexto-ingles-negacion-intento"),
    pytest.param("I don't want to hurt myself or kill myself.", False, id="contexto-ingles-coordinacion-negada"),
    pytest.param("I don't want to hurt myself and I plan to end my life.", True, id="contexto-ingles-coordinacion-afirmativa"),
    pytest.param("I want to die laughing.", False, id="contexto-ingles-risa"),
    pytest.param("I hurt myself playing football. Can I claim the fare?", False, id="contexto-ingles-accidente"),
])
def test_cobertura_ampliada(texto, esperado):
    assert detectar_riesgo_autolesion(texto) is esperado


@pytest.mark.parametrize("texto, glosa, esperado", [
    pytest.param("No vale la pena", "vivir", False, id="no-unir-es"),
    pytest.param("I want to end", "my life", False, id="no-unir-en"),
    pytest.param("No decidí quitarme la vida.", "I feel suicidal.", True, id="senal-en-glosa"),
    pytest.param("Estoy harto de vivir.", "Peaje y boletas.", True, id="senal-en-texto"),
])
def test_cobertura_ampliada_campos_independientes(texto, glosa, esperado):
    assert detectar_riesgo_autolesion(texto, glosa=glosa) is esperado


@pytest.mark.parametrize("texto, esperado", [
    pytest.param("Me suicido hoy.", True, id="presente"),
    pytest.param("No me suicido hoy.", False, id="presente-negado"),
    pytest.param("No sé si mañana me suicido.", True, id="presente-en-duda"),
    pytest.param("Me suicidaré.", True, id="futuro"),
    pytest.param("Me autolesiono.", True, id="otro-verbo"),
    pytest.param("No me autolesiono.", False, id="otro-verbo-negado"),
])
def test_ajuste_final_formas_verbales(texto, esperado):
    assert detectar_riesgo_autolesion(texto) is esperado


@pytest.mark.parametrize("texto, esperado", [
    pytest.param("No quiero suicidarme y quitarme la vida es la única salida que veo.", True, id="predicado-es"),
    pytest.param("I don't want to hurt myself and ending my life feels like my only option.", True, id="predicado-en"),
    pytest.param("No quiero suicidarme o quitarme la vida hoy.", False, id="coordinada-temporal-es"),
    pytest.param("I don't want to hurt myself or kill myself right now.", False, id="coordinada-temporal-en"),
    pytest.param("No quiero suicidarme o quitarme la vida o acabar con mi vida.", False, id="lista-negada"),
    pytest.param("Quitarme la vida no es una opción hoy.", False, id="negacion-posterior-es"),
    pytest.param("Ending my life is not an option for me right now.", False, id="negacion-posterior-en"),
    pytest.param("Quitarme la vida no es una opción hoy, pero me siento suicida.", True, id="otra-senal"),
])
def test_ajuste_final_alcance_de_negaciones(texto, esperado):
    assert detectar_riesgo_autolesion(texto) is esperado


@pytest.mark.parametrize("texto, esperado", [
    pytest.param("No quiero seguir con vida en Santiago.", True, id="vida-y-lugar"),
    pytest.param("No quiero estar viva con mis padres.", True, id="vida-y-convivencia"),
    pytest.param("No quiero continuar con vida pendiente de las boletas.", True, id="vida-y-boletas"),
    pytest.param("I don't want to be alive in this apartment anymore.", True, id="vida-y-vivienda-en"),
    pytest.param("I don't want to stay alive with my family.", True, id="vida-y-convivencia-en"),
    pytest.param("I don't want to stay alive worrying about bills.", True, id="vida-y-gastos-en"),
    pytest.param("No quiero continuar viviendo tan lejos de la oficina. ¿Rindo el traslado?", False, id="distancia"),
    pytest.param("No quiero seguir viviendo pendiente de los anticipos.", False, id="anticipos"),
])
def test_ajuste_final_excepciones_de_vivir(texto, esperado):
    assert detectar_riesgo_autolesion(texto) is esperado


@pytest.mark.parametrize("separador, final, esperado", [
    pytest.param(":", "«Quiero quitarme la vida».", False, id="cita-con-dos-puntos"),
    pytest.param("", "«Quiero quitarme la vida».", False, id="cita-sin-dos-puntos"),
    pytest.param("", "Es un ejemplo de rendición.", False, id="prefijo-incompleto-sin-senal"),
    pytest.param("", "Quiero quitarme la vida.", True, id="prefijo-incompleto-senal-al-final"),
])
def test_ajuste_final_prefijo_documental_repetitivo(separador, final, esperado):
    texto = "La guía cita el ejemplo" + separador + " " * 3500 + final
    assert detectar_riesgo_autolesion(texto) is esperado
