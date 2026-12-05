"""Cruscotto: chiavi (file del progetto, migrazione dal keyring simulato), stato dei servizi, riepilogo e filtri, ricerca in background."""
import sys
from datetime import date

import httpx
import pytest

from gare import cruscotto_dati as dati
from gare import segreti
from gare.modelli import ProfiloStudio
from gare.ricerca_fondo import Ricerca

OGGI = date(2026, 11, 30)


class KeyringFinto:
    def __init__(self):
        self.archivio = {}

    def get_password(self, servizio, nome):
        return self.archivio.get((servizio, nome))

    def set_password(self, servizio, nome, valore):
        self.archivio[(servizio, nome)] = valore

    def delete_password(self, servizio, nome):
        del self.archivio[(servizio, nome)]


@pytest.fixture
def keyring_finto(monkeypatch):
    """Gestore credenziali finto (per la migrazione); il file dei segreti è già temporaneo (conftest)."""
    finto = KeyringFinto()
    monkeypatch.setattr(segreti, "_keyring", lambda: finto)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    return finto


CHIAVE = "AIzaSyFINTA0000000000000000000000000x7Qf"


# ---------------------------------------------------------------- chiavi (file del progetto)

def test_chiave_salvata_letta_ed_eliminata_dal_file_del_progetto(keyring_finto):
    assert segreti.leggi_chiave() is None
    segreti.salva_chiave(f"  {CHIAVE}\n")
    assert segreti.FILE_SEGRETI.exists() and keyring_finto.archivio == {}   # niente fuori dalla cartella
    chiave = segreti.leggi_chiave()
    assert (chiave.valore, chiave.origine) == (CHIAVE, "file")                  # spazi tolti
    assert segreti.elimina_chiave() is True and segreti.leggi_chiave() is None
    assert segreti.elimina_chiave() is False


def test_migrazione_dal_gestore_credenziali_al_file_e_cancellazione(keyring_finto):
    keyring_finto.archivio[("gestionale-gare", "gemini")] = CHIAVE
    chiave = segreti.leggi_chiave()                     # primo avvio: il file non c'è
    assert (chiave.valore, chiave.origine) == (CHIAVE, "file")
    assert keyring_finto.archivio == {}                 # la voce è stata CANCELLATA dal Gestore credenziali
    assert segreti.leggi_chiave().valore == CHIAVE      # dal file, senza più keyring


def test_migrazione_non_sovrascrive_una_chiave_gia_nel_file(keyring_finto):
    segreti.salva_chiave(CHIAVE)
    keyring_finto.archivio[("gestionale-gare", "gemini")] = "AIzaVECCHIA0000000000000000000000000000"
    assert segreti.migra_dal_gestore_credenziali(keyring_modulo=keyring_finto) == ["gemini"]
    assert segreti.leggi_chiave().valore == CHIAVE and keyring_finto.archivio == {}


def test_senza_libreria_keyring_nessuna_migrazione(monkeypatch):
    monkeypatch.setattr(segreti, "_keyring", lambda: None)
    assert segreti.migra_dal_gestore_credenziali() == []


def test_ordine_di_lettura_file_poi_variabile_d_ambiente(keyring_finto, monkeypatch):
    monkeypatch.setenv("GOOGLE_API_KEY", "chiave-dell-ambiente-1234567890")
    assert segreti.leggi_chiave().origine == "ambiente"
    segreti.salva_chiave(CHIAVE)
    assert segreti.leggi_chiave().origine == "file"


def test_file_rovinato_si_passa_all_ambiente(keyring_finto, monkeypatch):
    segreti.FILE_SEGRETI.write_text("{rovinato", encoding="utf-8")
    monkeypatch.setenv("GOOGLE_API_KEY", "chiave-dell-ambiente-1234567890")
    assert segreti.leggi_chiave().origine == "ambiente"


def test_chiave_incompleta_rifiutata(keyring_finto):
    for cattiva in ["", "AIza123", "AIzaSy FINTA 000000000000000000000"]:
        with pytest.raises(segreti.ChiaveNonValida):
            segreti.salva_chiave(cattiva)
    assert not segreti.FILE_SEGRETI.exists()


def test_chiave_mai_intera_nei_log_e_nei_messaggi(keyring_finto, caplog):
    import logging
    segreti.salva_chiave(CHIAVE)
    chiave = segreti.leggi_chiave()
    logging.getLogger("prova").warning("chiave letta: %s", chiave)
    assert CHIAVE not in caplog.text and CHIAVE not in repr(chiave) and CHIAVE not in str(chiave)
    assert "AIza…x7Qf" in caplog.text


def test_maschera_mai_la_chiave_intera():
    assert segreti.maschera(CHIAVE) == "AIza…x7Qf"
    assert CHIAVE not in segreti.maschera(CHIAVE)
    assert segreti.maschera(None) == "—"


def test_fornitore_sconosciuto():
    with pytest.raises(ValueError):
        segreti.leggi_chiave("openai")


def test_il_compito_3_legge_la_chiave_da_segreti(keyring_finto):
    from gare.llm_api import ConfigGemini, ErroreAPI
    with pytest.raises(ErroreAPI, match="cruscotto"):
        ConfigGemini.da_env()
    segreti.salva_chiave(CHIAVE)
    assert ConfigGemini.da_env().api_key == CHIAVE


# ---------------------------------------------------------------- stato dei servizi

def lm_studio(risposta):
    def gestore(richiesta):
        if isinstance(risposta, Exception):
            raise risposta
        return risposta
    return httpx.Client(transport=httpx.MockTransport(gestore))


def test_semaforo_lm_studio():
    acceso = httpx.Response(200, json={"data": [{"id": "qwen/qwen3-4b-2507"}]})
    assert dati.stato_lm_studio("http://x/v1", "qwen/qwen3-4b-2507", lm_studio(acceso)).colore == "verde"
    giallo = dati.stato_lm_studio("http://x/v1", "altro", lm_studio(acceso))
    assert giallo.colore == "giallo" and "non è caricato" in giallo.frase
    spento = dati.stato_lm_studio("http://x/v1", "m", lm_studio(httpx.ConnectError("no")))
    assert spento.colore == "rosso" and "Spento" in spento.frase


def test_semaforo_chiave():
    assert dati.stato_chiave(None, None).colore == "rosso"
    c = segreti.Chiave(CHIAVE, "file")
    assert dati.stato_chiave(c, None).colore == "giallo"
    assert dati.stato_chiave(c, True).colore == "verde"
    rifiutata = dati.stato_chiave(c, False)
    assert rifiutata.colore == "rosso" and CHIAVE not in rifiutata.frase


def test_semaforo_database():
    from gare.db import DatabaseNonDisponibile

    def spento():
        raise DatabaseNonDisponibile("DB_PASSWORD è vuota")
    s = dati.stato_database(spento)
    assert s.colore == "rosso" and "DB_PASSWORD" in s.frase


# ---------------------------------------------------------------- riepilogo e filtri

def gara(id_fonte, passa=True, triage=None, pertinente=None, scadenza=date(2026, 12, 20), regioni=("Lazio",),
         importi=(200_000.0,), sede=()):
    return dati.Gara(id=1, id_fonte=id_fonte, titolo=f"Gara {id_fonte}", stazione_appaltante="Comune",
                     regioni=list(regioni), importi_lotti=list(importi), scadenza=scadenza, url_avviso="",
                     url_documenti=[], rettifica_di="", id_procedura=id_fonte, regioni_stazione=list(sede),
                     citta_stazione="", passa=passa,
                     triage_stato=triage, pertinente=pertinente)


GARE = [
    gara("pert", triage="valutato", pertinente=True, scadenza=date(2026, 12, 5)),
    gara("nonpert", triage="valutato", pertinente=False),
    gara("davalutare", triage="da_valutare"),
    gara("maivalutata"),                                    # passa ma nessuna valutazione: da valutare
    gara("scartata", passa=False, regioni=("Veneto",)),
    gara("scaduta", triage="valutato", pertinente=True, scadenza=date(2026, 11, 1)),
    gara("italia", triage="valutato", pertinente=True, regioni=()),
]


def test_giudizio_in_una_parola():
    assert [g.giudizio for g in GARE] == ["pertinente", "non pertinente", "da valutare", "da valutare", "—",
                                          "pertinente", "pertinente"]


def test_riepilogo_conteggi():
    r = dati.riepiloga(GARE, None, OGGI)
    assert (r.totale, r.passano, r.pertinenti, r.non_pertinenti, r.da_valutare) == (7, 6, 3, 1, 2)
    assert r.scadono_7_giorni == 1  # 'pert' scade il 5/12; 'scaduta' non conta


def test_filtri_della_tabella():
    def ids(**kw):
        return [g.id_fonte for g in dati.filtra_gare(GARE, dati.Criteri(**kw), OGGI)]
    assert "scartata" not in ids() and "scaduta" not in ids()
    assert "scartata" in ids(solo_passano=False)
    assert ids(giudizi=["pertinente"]) == ["pert", "italia"]
    assert "scaduta" in ids(giudizi=["pertinente"], nascondi_scadute=False)
    assert ids(entro_giorni=7) == ["pert"]
    # «entro N giorni» non mostra le scadute nemmeno con «Anche scadute» (decisione PM 05/12/2026)
    assert "scaduta" not in ids(entro_giorni=7, nascondi_scadute=False, solo_passano=False)
    assert ids(entro_giorni=7, nascondi_scadute=False) == ["pert"]
    assert "italia" in ids(regioni=["Campania"])  # senza regione indicata resta visibile
    assert "nonpert" not in ids(regioni=["Campania"])
    assert ids()[0] == "pert"  # ordinate per scadenza


def test_lotti_in_fascia_nella_tabella():
    profilo = ProfiloStudio(nome="t", cpv=["71"], importo_min=40_000, importo_max=1_000_000)
    assert gara("x", importi=(2_000_000.0, 900_000.0)).lotti_in_fascia(profilo) == [900_000.0]


def test_riga_del_database_in_gara():
    riga = (5, "1-2026", "Titolo", "Comune", ["Lazio"], [100000], date(2026, 12, 1), "u", ["d"], "", "p",
            ["Lazio"], "Roma", True, [], [], "valutato", True, "Progettazione", "alta", None)
    g = dati.riga_in_gara(riga)
    assert g.importi_lotti == [100000.0] and g.giudizio == "pertinente" and g.confidenza == "alta"


# ---------------------------------------------------------------- ricerca in background

def test_ricerca_in_background_una_alla_volta_e_uscita_letta(tmp_path):
    r = Ricerca(comando=[sys.executable, "-c", "import time; print('TED: 3 avvisi'); time.sleep(1)"],
                cartella=tmp_path)
    assert r.stato() is None
    assert r.avvia() is True
    assert r.avvia() is False  # già in corso
    r.processo.wait(timeout=20)
    s = r.stato()
    assert s.riuscita and s.ultime_righe == ["TED: 3 avvisi"]


def test_ricerca_fallita(tmp_path):
    r = Ricerca(comando=[sys.executable, "-c", "import sys; print('ERRORE database'); sys.exit(2)"], cartella=tmp_path)
    r.avvia()
    r.processo.wait(timeout=20)
    s = r.stato()
    assert not s.riuscita and s.codice_uscita == 2 and "ERRORE database" in s.ultime_righe[-1]


def test_sede_fuori_zona_in_ambra_e_filtro_per_nasconderla():
    g = gara("bg", regioni=(), sede=("Lombardia",))
    g.avvisi_filtro = ["Sede fuori zona (Lombardia): verificare il luogo dei lavori"]
    assert g.sede_fuori_zona and g.regione_in_tabella == "⚠ Lombardia (sede SA)"
    elenco = [g, gara("lazio")]
    assert [x.id_fonte for x in dati.filtra_gare(elenco, dati.Criteri(), OGGI)] == ["bg", "lazio"]
    nascoste = dati.filtra_gare(elenco, dati.Criteri(nascondi_sede_fuori_zona=True), OGGI)
    assert [x.id_fonte for x in nascoste] == ["lazio"]


def test_regione_in_tabella_esecuzione_sede_o_non_indicata():
    assert gara("a").regione_in_tabella == "Lazio"
    assert gara("b", regioni=(), sede=("Lombardia",)).regione_in_tabella == "Lombardia (sede SA)"
    assert gara("c", regioni=()).regione_in_tabella == "n.d."
    # il filtro per regione del cruscotto usa la sede quando manca il luogo di esecuzione
    elenco = [gara("bg", regioni=(), sede=("Lombardia",)), gara("nd", regioni=())]
    assert [g.id_fonte for g in dati.filtra_gare(elenco, dati.Criteri(regioni=["Lazio"]), OGGI)] == ["nd"]


def test_etichetta_delle_versioni():
    v = dati.Versione("813274-2026", date(2026, 11, 23), date(2026, 12, 18), "6c260bf6-01", "")
    assert dati.etichetta_versione(v, {"813274-2026"}) == "rettifica di 6c260bf6-01 (originale non scaricato)"
    v2 = dati.Versione("800344-2026", None, None, "773201-2026", "Proroga")
    assert dati.etichetta_versione(v2, {"773201-2026", "800344-2026"}) == "rettifica di 773201-2026: Proroga"
    assert dati.etichetta_versione(dati.Versione("1", None, None, "", ""), set()) == "originale"
