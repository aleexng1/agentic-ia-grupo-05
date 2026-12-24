"""Configuración común de las pruebas: una clave de acceso falsa, nunca la real."""

import pytest


CLAVE_DE_PRUEBA = "clave-de-prueba-solo-para-pytest"


@pytest.fixture(autouse=True)
def clave_de_acceso_de_prueba(monkeypatch):
    """Define API_KEY_SERVICIO para cada prueba, sin depender del .env de quien las corre.

    Las pruebas que necesitan otro valor (vacío, por ejemplo) lo cambian con monkeypatch.
    """
    monkeypatch.setenv("API_KEY_SERVICIO", CLAVE_DE_PRUEBA)


@pytest.fixture(autouse=True)
def sin_limite_de_solicitudes(monkeypatch):
    """Las pruebas comparten la app y envían muchas solicitudes seguidas. test_proteccion_http.py pone sus límites."""
    monkeypatch.setenv("LIMITE_SOLICITUDES_10S", "0")
    monkeypatch.setenv("LIMITE_SOLICITUDES_HORA", "0")
