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
