from datetime import date

from gare.filtro import filtra, valuta
from gare.modelli import Bando, ProfiloStudio, regione_da_nuts

OGGI = date(2026, 11, 26)
PROFILO = ProfiloStudio(
    nome="Test", cpv=["712", "713"], regioni=["Lazio", "Campania"],
    importo_min=40_000, importo_max=1_000_000, giorni_minimi_scadenza=10,
)


def bando(**campi) -> Bando:
    base = dict(fonte="TED", id_fonte="1", titolo="Progettazione", cpv=["71320000"],
                regioni=["Lazio"], importi_lotti=[200_000], scadenza=date(2026, 12, 31))
    return Bando(**(base | campi))


def test_bando_in_profilo_passa():
    esito = valuta(bando(), PROFILO, OGGI)
    assert esito.passa and esito.motivi == []


def test_cpv_fuori_profilo():
    assert "CPV fuori dal profilo" in valuta(bando(cpv=["45000000"]), PROFILO, OGGI).motivi


def test_regione_fuori_zona():
    esito = valuta(bando(regioni=["Veneto"]), PROFILO, OGGI)
    assert not esito.passa and "Regione" in esito.motivi[0]


def test_regione_non_indicata_non_scarta():
    assert valuta(bando(regioni=[]), PROFILO, OGGI).passa


def test_basta_un_lotto_nella_fascia_di_importo():
    assert valuta(bando(importi_lotti=[5_000_000, 300_000]), PROFILO, OGGI).passa


def test_tutti_i_lotti_fuori_fascia():
    assert "sopra" not in " ".join(valuta(bando(importi_lotti=[10_000]), PROFILO, OGGI).motivi)
    assert "sotto il minimo" in valuta(bando(importi_lotti=[10_000]), PROFILO, OGGI).motivi[0]
    assert "fuori fascia" in valuta(bando(importi_lotti=[5_000_000]), PROFILO, OGGI).motivi[0]


def test_scadenze():
    assert "Scaduto" in valuta(bando(scadenza=date(2026, 11, 1)), PROFILO, OGGI).motivi
    assert "poco tempo" in valuta(bando(scadenza=date(2026, 11, 30)), PROFILO, OGGI).motivi[0]
    assert valuta(bando(scadenza=None), PROFILO, OGGI).passa


def test_ordine_prima_chi_passa_poi_per_scadenza():
    esiti = filtra([
        bando(id_fonte="scartato", cpv=["45000000"]),
        bando(id_fonte="tardi", scadenza=date(2027, 2, 1)),
        bando(id_fonte="presto", scadenza=date(2026, 12, 10)),
    ], PROFILO, OGGI)
    assert [e.bando.id_fonte for e in esiti] == ["presto", "tardi", "scartato"]


def test_regione_da_nuts():
    assert regione_da_nuts("ITF47") == "Puglia"
    assert regione_da_nuts("ITI43") == "Lazio"
    assert regione_da_nuts("ITA") is None


def test_lotti_in_fascia():
    from gare.filtro import lotti_in_fascia
    assert lotti_in_fascia(bando(importi_lotti=[5_000_000, 240_000, 10_000]), PROFILO) == [240_000]
    assert lotti_in_fascia(bando(importi_lotti=[]), PROFILO) == []


def test_cerca_mostra_i_lotti_in_fascia_oltre_al_totale():
    """Il totale da solo inganna: 3 lotti per 3,6 M€, ma lo studio può puntare solo a quello da 240.000 €."""
    from gare.cerca import descrivi_importo
    tre_lotti = bando(importi_lotti=[2_000_000, 1_360_000, 240_000])
    assert descrivi_importo(tre_lotti, PROFILO) == "3 lotti, 1 in fascia: 240.000 € (totale 3.600.000 €)"
    assert descrivi_importo(bando(importi_lotti=[5_000_000, 3_000_000]), PROFILO) == \
        "2 lotti, 0 in fascia (totale 8.000.000 €)"
    assert descrivi_importo(bando(importi_lotti=[200_000]), PROFILO) == "200.000 €"
    assert descrivi_importo(bando(importi_lotti=[]), PROFILO) == "n.d."
