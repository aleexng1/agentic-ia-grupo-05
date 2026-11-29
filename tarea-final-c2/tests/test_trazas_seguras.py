"""MOSTRAR_TRAZAS=1 no imprime claves (Alex). Sin red ni Gemini.

registrar_traza pasa por ocultar_secretos: aunque una traza copie el texto de una excepción que
traiga una clave (por ejemplo una observación o «fondo_error»), en el log queda «[clave oculta]».
"""

from src.comun.config import registrar_traza

CLAVE_FALSA = "AIzaSyFALSA_de_prueba_0123456789abcdefgh"
TOKEN_FALSO = "token-a2a-falso-de-prueba-0123456789"
URL_FALSA = "postgresql://usuario:clave-falsa-123@db.invalid:5432/base"


def test_la_traza_oculta_claves_y_valores_de_variables(monkeypatch, capsys):
    monkeypatch.setenv("MOSTRAR_TRAZAS", "1")
    monkeypatch.setenv("TOKEN_A2A", TOKEN_FALSO)
    monkeypatch.setenv("DATABASE_URL", URL_FALSA)
    registrar_traza("observacion", {
        "herramienta": "consultar_fondo",
        "resultado": f"falló con api_key={CLAVE_FALSA}, Bearer {TOKEN_FALSO} y {URL_FALSA}",
    })
    salida = capsys.readouterr().out
    assert salida.startswith("── [observacion] ──")
    assert "consultar_fondo" in salida
    for secreto in (CLAVE_FALSA, TOKEN_FALSO, URL_FALSA, "clave-falsa-123"):
        assert secreto not in salida


def test_con_mostrar_trazas_0_no_imprime_nada(monkeypatch, capsys):
    monkeypatch.setenv("MOSTRAR_TRAZAS", "0")
    registrar_traza("llm", {"paso": 1})
    assert capsys.readouterr().out == ""
