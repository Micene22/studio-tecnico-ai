"""Citazioni abbreviate con "..." (Flash Lite, 01/12/2026): verificate pezzo per pezzo. E percorso dei file di collaudo."""
import json
from pathlib import Path

import pytest

from gare.documenti import Documento, cerca_citazione, pezzi_in_ordine

DATI = json.loads((Path(__file__).parent / "dati" / "citazioni_abbreviate_795324.json").read_text(encoding="utf-8"))
ULTIMA = max(int(n) for n in DATI["pagine"])
DOC = Documento("A", "disciplinare.pdf", "x", [DATI["pagine"].get(str(n), "") for n in range(1, ULTIMA + 1)])


@pytest.mark.parametrize("caso", DATI["citazioni"], ids=lambda c: c["citazione"][:40])
def test_citazioni_reali_di_flash_lite_verificate_abbreviate(caso):
    esito = cerca_citazione(caso["citazione"], DOC, caso["pagina"])
    assert esito.stato == "verificata_abbreviata", caso


def test_un_pezzo_inventato_non_passa():
    caso = DATI["citazioni"][0]["citazione"]  # "Elenco di servizi ... almeno pari all'importo stimato dei lavori"
    inventata = caso.replace("almeno pari", "almeno doppio")
    assert cerca_citazione(inventata, DOC, DATI["citazioni"][0]["pagina"]).stato == "non_trovata"


def test_pezzi_fuori_ordine_non_passano():
    assert pezzi_in_ordine(["alfa", "beta"], "xxalfayybetazz")
    assert not pezzi_in_ordine(["beta", "alfa"], "xxalfayybetazz")


def test_pezzo_corto_solo_vicino_al_precedente():
    """Il "7" di "B.1 Valutazione ... 7" non può essere un 7 qualsiasi trovato tre pagine dopo."""
    testo = "b1valutazionequalitativa" + "x" * 500 + "7"
    assert not pezzi_in_ordine(["b1valutazione", "7"], testo)
    assert pezzi_in_ordine(["b1valutazione", "7"], "b1valutazionequalitativadellaproposta7")


def test_citazione_continua_resta_verificata():
    doc = Documento("A", "d.pdf", "x", ["L'importo a base di gara è pari a euro 120.000,00 al netto di IVA."])
    assert cerca_citazione("importo a base di gara è pari a euro 120.000,00", doc, 1).stato == "verificata"
    assert cerca_citazione("importo a base … euro 120.000,00", doc, 1).stato == "verificata_abbreviata"
    assert cerca_citazione("importo a base [...] euro 999.000,00", doc, 1).stato == "non_trovata"


def test_abbreviata_su_un_altra_pagina():
    doc = Documento("A", "d.pdf", "x", ["pagina uno senza dati utili qui", "Il fatturato globale minimo richiesto e' "
                                        "pari a euro 300.000,00 nel triennio"])
    esito = cerca_citazione("fatturato globale minimo ... euro 300.000,00", doc, 1)
    assert (esito.stato, esito.pagina_trovata) == ("altra_pagina", 2)


def test_file_di_collaudo_sempre_in_gestionaleing_collaudo():
    from gare import scheda, valuta_requisiti
    from gare.percorsi import CARTELLA_COLLAUDO, file_collaudo

    assert CARTELLA_COLLAUDO.name == "collaudo" and CARTELLA_COLLAUDO.parent.name != "CodeMVP"
    assert file_collaudo("scheda_x.md").parent == CARTELLA_COLLAUDO
    for modulo in (scheda, valuta_requisiti):
        testo = Path(modulo.__file__).read_text(encoding="utf-8")
        assert 'CARTELLA_PROGETTO / "collaudo"' not in testo  # il vecchio percorso dentro CodeMVP
