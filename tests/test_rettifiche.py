"""Rettifiche TED su una coppia reale salvata: 773201-2026 (originale) e 800344-2026 (proroga della scadenza).

In eForms la rettifica è un nuovo avviso 'cn-standard' con lo stesso procedure-identifier
e change-notice-version-identifier = numero dell'avviso modificato.
"""
import json
from datetime import date
from pathlib import Path

from gare.filtro import filtra
from gare.fonti.ted import converti
from gare.modelli import Bando, ProfiloStudio, ultime_versioni

AVVISI = {
    a["publication-number"]: a
    for a in json.loads((Path(__file__).parent / "dati" / "ted_rettifica.json").read_text(encoding="utf-8"))["notices"]
}
ORIGINALE = converti(AVVISI["773201-2026"])
RETTIFICA = converti(AVVISI["800344-2026"])


def test_la_rettifica_rimanda_all_originale_e_alla_stessa_procedura():
    assert ORIGINALE.rettifica_di == ""
    assert RETTIFICA.rettifica_di == "773201-2026"
    assert RETTIFICA.id_procedura == ORIGINALE.id_procedura != ""
    assert RETTIFICA.chiave_procedura == ORIGINALE.chiave_procedura
    assert RETTIFICA.data_pubblicazione > ORIGINALE.data_pubblicazione
    assert "Termine per il ricevimento delle offerte" in RETTIFICA.motivo_modifica


def test_la_rettifica_proroga_la_scadenza():
    assert ORIGINALE.scadenza == date(2026, 12, 7)
    assert RETTIFICA.scadenza == date(2026, 12, 14)


def test_si_mostra_solo_l_ultima_versione_in_qualsiasi_ordine():
    assert [b.id_fonte for b in ultime_versioni([ORIGINALE, RETTIFICA])] == ["800344-2026"]
    assert [b.id_fonte for b in ultime_versioni([RETTIFICA, ORIGINALE])] == ["800344-2026"]


def test_avvisi_senza_procedura_restano_separati():
    a = Bando(fonte="TED", id_fonte="1-2026", titolo="a")
    b = Bando(fonte="TED", id_fonte="2-2026", titolo="b")
    assert len(ultime_versioni([a, b])) == 2


def test_la_proroga_fa_tornare_a_passare_un_bando_scartato_per_poco_tempo():
    """Il caso che il prodotto deve coprire: lo studio non deve perdere la gara prorogata."""
    oggi = date(2026, 11, 30)
    profilo = ProfiloStudio(nome="Test", cpv=["7124"], regioni=["Sardegna"],
                            importo_min=40_000, importo_max=2_000_000, giorni_minimi_scadenza=10)

    [prima] = filtra(ultime_versioni([ORIGINALE]), profilo, oggi)
    assert not prima.passa and "poco tempo" in prima.motivi[0]  # scade il 7/12: 7 giorni

    [dopo] = filtra(ultime_versioni([ORIGINALE, RETTIFICA]), profilo, oggi)
    assert dopo.bando.id_fonte == "800344-2026"
    assert dopo.passa, dopo.motivi  # scade il 14/12: 14 giorni
