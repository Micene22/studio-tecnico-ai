"""Catena di ripiego sui 503 "high demand": un tentativo per modello, sempre registrato; niente ripiego su 429."""
import pytest
from google.genai import errors

from gare.llm_api import ClientGemini, ConfigGemini, ErroreAPI


def errore(codice):
    return errors.APIError(codice, {"error": {"code": codice, "message": "prova", "status": "X"}})


def client(ripiego=("gemini-3.5-flash-lite",), attese=()):
    config = ConfigGemini(api_key="finta", modello="gemini-3.6-flash", budget_ragionamento=0, max_token_uscita=10,
                          piano_pagamento=False, modelli_ripiego=list(ripiego))
    return ClientGemini(config, attese=attese)  # nessuna rete: genai.Client non chiama nulla alla creazione


class Chiamata:
    def __init__(self, esiti):
        self.esiti, self.modelli = dict(esiti), []

    def __call__(self, modello):
        self.modelli.append(modello)
        esito = self.esiti[modello]
        if isinstance(esito, Exception):
            raise esito
        return esito


def test_503_passa_al_modello_di_ripiego_un_tentativo_ciascuno():
    c = client()
    chiamata = Chiamata({"gemini-3.6-flash": errore(503), "gemini-3.5-flash-lite": "ok"})
    assert c._con_tentativi(chiamata, ripiego=True) == ("gemini-3.5-flash-lite", "ok")
    assert chiamata.modelli == ["gemini-3.6-flash", "gemini-3.5-flash-lite"]
    assert [m for m, _ in c.tentativi_falliti] == ["gemini-3.6-flash"]  # da registrare in chiamate_api


def test_tutti_i_modelli_in_503_errore_chiaro_senza_altri_tentativi():
    c = client()
    chiamata = Chiamata({"gemini-3.6-flash": errore(503), "gemini-3.5-flash-lite": errore(503)})
    with pytest.raises(ErroreAPI, match="gemini-3.5-flash-lite.*HTTP 503"):
        c._con_tentativi(chiamata, ripiego=True)
    assert chiamata.modelli == ["gemini-3.6-flash", "gemini-3.5-flash-lite"]


def test_429_nessun_ripiego_ci_si_ferma():
    c = client()
    chiamata = Chiamata({"gemini-3.6-flash": errore(429), "gemini-3.5-flash-lite": "ok"})
    with pytest.raises(ErroreAPI, match="limite di Google"):
        c._con_tentativi(chiamata, ripiego=True)
    assert chiamata.modelli == ["gemini-3.6-flash"]


def test_riservato_niente_ripiego():
    c = client()
    c.ripiego = False
    chiamata = Chiamata({"gemini-3.6-flash": errore(503), "gemini-3.5-flash-lite": "ok"})
    with pytest.raises(ErroreAPI):
        c._con_tentativi(chiamata, ripiego=True)
    assert chiamata.modelli == ["gemini-3.6-flash"]


def test_il_conteggio_dei_token_non_cambia_modello():
    c = client()
    chiamata = Chiamata({"gemini-3.6-flash": errore(503), "gemini-3.5-flash-lite": "ok"})
    with pytest.raises(ErroreAPI):
        c._con_tentativi(chiamata)  # ripiego solo per la generazione
