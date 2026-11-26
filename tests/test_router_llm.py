import pytest

from gare.router_llm import Compito, Dove, RiservatoSenzaLocale, scegli


def test_standard_triage_locale_disciplinare_api():
    assert scegli(Compito.TRIAGE, "standard") == Dove.LOCALE
    assert scegli(Compito.EMBEDDING, "standard") == Dove.LOCALE
    assert scegli(Compito.SCHEDA_DISCIPLINARE, "standard") == Dove.API


def test_solo_api_usa_sempre_le_api():
    assert all(scegli(c, "solo_api") == Dove.API for c in Compito)


def test_riservato_va_sempre_in_locale():
    assert scegli(Compito.SINTESI, "standard", riservato=True) == Dove.LOCALE


def test_riservato_senza_modello_locale_si_ferma():
    with pytest.raises(RiservatoSenzaLocale):
        scegli(Compito.SINTESI, "solo_api", riservato=True)


def test_profilo_sconosciuto():
    with pytest.raises(ValueError):
        scegli(Compito.TRIAGE, "turbo")
