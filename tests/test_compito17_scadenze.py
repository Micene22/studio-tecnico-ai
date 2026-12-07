"""Compito 17, blocco 3, punto e: scadenze dello studio (DURC, polizze, iscrizioni, visure), soglia in Impostazioni,
avvisi in Bacheca e Calendario. Documenti FITTIZI, modello finto, nessuna rete."""
import json
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from gare import gioco_api as api
from gare import impostazioni as imp_mod
from gare.studio import archivio as arc
from gare.studio import estrazione as est
from gare.studio.archivio import ArchivioStudio
from gare.studio.estrazione import Estrattore
from gare.studio.scadenze import ScadenzaNonValida, Scadenziario
from tests.test_compito17_blocco3 import EmbedderFinto, pdf, scansione

OGGI = date(2026, 12, 7)


def v(valore):
    return {"valore": valore, "pagina": 1, "citazione": None}


class ClientFinto:
    modello = "modello-finto"

    def __init__(self):
        self.uscite = {}

    def estrai(self, categoria, testo):
        return next(u for chiave, u in self.uscite.items() if chiave in testo), {}


@pytest.fixture
def amb(tmp_path):
    archivio = ArchivioStudio(tmp_path / "studio", EmbedderFinto())
    client = ClientFinto()
    e = Estrattore(archivio.indice, client)
    return SimpleNamespace(archivio=archivio, client=client, e=e, sc=Scadenziario(e))


def documento(amb, categoria, etichetta, uscita, decidi=True):
    doc = amb.archivio.carica(categoria, pdf(f"{etichetta} - documento FITTIZIO"), f"{etichetta}.pdf").salvati[0]["id"]
    amb.client.uscite[etichetta] = uscita
    amb.e.estrai(doc)
    if decidi:
        for c in amb.e.campi(doc)["campi"]:
            if c["valore"] is not None:
                amb.e.decidi(c["proposta_id"], "confermata", "Prova")
    return doc


def durc(scadenza, esito="regolare"):
    return {"data_emissione": v("01/10/2026"), "scadenza": v(scadenza), "esito": v(esito)}


def polizza(numero, scadenza):
    return {"compagnia": v("Assicurazioni di Prova"), "numero": v(numero), "massimale": v("1.000.000"),
            "scadenza": v(scadenza)}


# ---------------------------------------------------------------- dai documenti

def test_due_durc_conta_il_piu_recente(amb):
    documento(amb, "durc", "DURC-VECCHIO", durc("20/12/2026"))
    documento(amb, "durc", "DURC-NUOVO", durc("29/03/2027"))
    [s] = [x for x in amb.sc.quadro(OGGI, 30)["scadenze"] if x["tipo"] == "durc"]
    assert s["data"] == "2027-03-29" and s["documento"] == "DURC-NUOVO.pdf" and s["urgenza"] == "normale"
    assert amb.sc.quadro(OGGI, 30)["avvisi"] == []                     # il vecchio in scadenza non avvisa più


def test_polizze_una_per_numero_e_soglia(amb):
    documento(amb, "polizze", "POL-A1", polizza("RCP-1", "31/12/2026"))
    documento(amb, "polizze", "POL-A2", polizza("RCP-1", "31/12/2027"))     # la stessa polizza rinnovata
    documento(amb, "polizze", "POL-B", polizza("RCP-2", "10/12/2026"))
    q = amb.sc.quadro(OGGI, 30)
    assert [(x["descrizione"], x["data"], x["urgenza"]) for x in q["scadenze"]] == [
        ("Polizza Assicurazioni di Prova n. RCP-2", "2026-12-10", "rossa"),
        ("Polizza Assicurazioni di Prova n. RCP-1", "2027-12-31", "normale")]
    assert [x["giorni"] for x in q["avvisi"]] == [3]


def test_solo_campi_confermati(amb):
    documento(amb, "durc", "DURC-PROPOSTO", durc("20/12/2026"), decidi=False)
    assert amb.sc.quadro(OGGI, 30)["scadenze"] == []


def test_urgenze_ai_bordi(amb):
    documento(amb, "durc", "DURC-1", durc("14/12/2026"))                  # 7 giorni: rossa
    assert amb.sc.quadro(OGGI, 30)["avvisi"][0]["urgenza"] == "rossa"
    sc = amb.sc.tutte()[0]
    assert sc.urgenza(date(2026, 12, 6), 30) == "ambra"                   # 8 giorni
    assert sc.urgenza(date(2026, 11, 14), 30) == "ambra"                  # 30 giorni: ancora dentro la soglia
    assert sc.urgenza(date(2026, 11, 13), 30) == "normale"                # 31 giorni
    assert sc.urgenza(date(2026, 12, 15), 30) == "passata"
    assert sc.urgenza(date(2026, 12, 13), 1) == "rossa" and sc.urgenza(date(2026, 12, 12), 1) == "normale"


# ---------------------------------------------------------------- a mano

def test_a_mano_iscrizioni_visure_e_chiusura(amb):
    i = amb.sc.aggiungi("iscrizione", "Iscrizione white list Prefettura di Prova", "2026-12-20", "Prova")
    amb.sc.aggiungi("visura", "Visura camerale: rifarla (data + 6 mesi)", "2027-05-01", "Prova")
    q = amb.sc.quadro(OGGI, 30)
    assert [x["tipo_nome"] for x in q["scadenze"]] == ["Iscrizione", "Visura"]
    assert q["avvisi"][0]["origine"] == "a mano" and q["avvisi"][0]["manuale_id"] == i
    amb.sc.chiudi(i, "Prova", "rinnovata", adesso=datetime(2026, 12, 8, 9, 0))
    q = amb.sc.quadro(OGGI, 30)
    assert q["avvisi"] == [] and [x["tipo"] for x in q["scadenze"]] == ["visura"]   # chiusa: nessun avviso
    [chiusa] = q["chiuse"]                                                           # ma resta nello storico
    assert chiusa["chiusa_da"] == "Prova" and chiusa["nota"] == "rinnovata" and chiusa["chiusa"].startswith("2026-12-08")
    with pytest.raises(ScadenzaNonValida, match="già chiusa"):
        amb.sc.chiudi(i, "Prova")


def test_a_mano_controlli(amb):
    for tipo, descrizione, data, testo in (("passaporto", "x", "2027-01-01", "tipo non valido"),
                                           ("iscrizione", "  ", "2027-01-01", "descrizione obbligatoria"),
                                           ("iscrizione", "x", "01/01/2027", "data non valida")):
        with pytest.raises(ScadenzaNonValida, match=testo):
            amb.sc.aggiungi(tipo, descrizione, data, "Prova")
    with pytest.raises(ScadenzaNonValida, match="documento non trovato"):
        amb.sc.aggiungi("durc", "DURC", "2027-01-01", "Prova", documento_id=99)
    with pytest.raises(ScadenzaNonValida, match="non trovata"):
        amb.sc.chiudi(99, "Prova")


def test_durc_scansionato_chiede_la_data_a_mano(amb):
    doc = amb.archivio.carica("durc", scansione(), "durc_scansionato.pdf").salvati[0]["id"]
    assert amb.sc.quadro(OGGI, 30)["da_inserire"] == [{"documento_id": doc, "documento": "durc_scansionato.pdf",
                                                       "categoria": "durc"}]
    amb.sc.aggiungi("durc", "DURC (dalla scansione)", "2027-01-02", "Prova", documento_id=doc)
    q = amb.sc.quadro(OGGI, 30)
    assert q["da_inserire"] == [] and q["avvisi"][0]["documento"] == "durc_scansionato.pdf"


# ---------------------------------------------------------------- soglia nelle Impostazioni

@pytest.mark.parametrize("giorni", [1, 365])
def test_soglia_ai_bordi_accettata(tmp_path, giorni):
    f = tmp_path / "impostazioni.json"
    imp_mod.salva(imp_mod.Impostazioni(giorni_avviso_studio=giorni), f)
    assert imp_mod.carica(f).giorni_avviso_studio == giorni


@pytest.mark.parametrize("giorni", [0, 366, True, 30.5])
def test_soglia_fuori_dai_bordi_rifiutata(tmp_path, giorni):
    with pytest.raises(ValueError, match="da 1 a 365"):
        imp_mod.salva(imp_mod.Impostazioni(giorni_avviso_studio=giorni), tmp_path / "impostazioni.json")


def test_soglia_predefinita_e_file_rovinato(tmp_path):
    f = tmp_path / "impostazioni.json"
    assert imp_mod.carica(f).giorni_avviso_studio == 30
    f.write_text(json.dumps({"giorni_avviso_studio": 0}), encoding="utf-8")
    assert imp_mod.carica(f).giorni_avviso_studio == 30


def test_api_impostazioni_soglia(tmp_path, monkeypatch):
    monkeypatch.setattr(imp_mod, "FILE_IMPOSTAZIONI", tmp_path / "impostazioni.json")
    monkeypatch.setattr(api, "api_menu_dati", lambda: {"impostazioni": {}})
    api.api_impostazioni_dati(None, {"giorni_avviso_studio": 45})
    assert imp_mod.carica().giorni_avviso_studio == 45
    for sbagliato, testo in ((366, "da 1 a 365"), (0, "da 1 a 365"), ("30", "intero"), (7.5, "intero")):
        with pytest.raises(api.RichiestaNonValida, match=testo):
            api.api_impostazioni_dati(None, {"giorni_avviso_studio": sbagliato})


# ---------------------------------------------------------------- API, Bacheca e Calendario

@pytest.fixture
def radice(tmp_path, monkeypatch):
    monkeypatch.setattr(arc, "radice_predefinita", lambda: tmp_path / "studio")
    monkeypatch.setattr(arc, "Embedder", EmbedderFinto)
    monkeypatch.setattr(imp_mod, "FILE_IMPOSTAZIONI", tmp_path / "impostazioni.json")
    monkeypatch.setenv("NOME_UTENTE", "Persona di prova")
    return tmp_path / "studio"


def chiedi(metodo="GET"):
    return SimpleNamespace(method=metodo, query_params={})


def test_api_scadenze_aggiungi_chiudi(radice):
    oggi = date.today().isoformat()
    r = api.api_studio_scadenze_dati(chiedi("POST"), {"azione": "aggiungi", "tipo": "iscrizione",
                                                       "descrizione": "Elenco professionisti di prova", "data": oggi})
    assert r["messaggio"] == "Scadenza aggiunta" and r["avvisi"][0]["urgenza"] == "rossa" and r["soglia"] == 30
    r = api.api_studio_scadenze_dati(chiedi("POST"), {"azione": "chiudi", "id": r["scadenze"][0]["manuale_id"]})
    assert r["avvisi"] == [] and r["chiuse"][0]["chiusa_da"] == "Persona di prova"
    with pytest.raises(api.RichiestaNonValida, match="azione"):
        api.api_studio_scadenze_dati(chiedi("POST"), {"azione": "cancella"})
    with pytest.raises(api.RichiestaNonValida, match="data non valida"):
        api.api_studio_scadenze_dati(chiedi("POST"), {"azione": "aggiungi", "tipo": "visura", "descrizione": "x",
                                                      "data": "domani"})


def test_api_post_bloccato_in_demo(radice, monkeypatch):
    monkeypatch.setenv("MODALITA_DEMO", "1")
    for corpo in ({"azione": "aggiungi", "tipo": "visura", "descrizione": "x", "data": "2027-01-01"},
                  {"azione": "chiudi", "id": 1}):
        with pytest.raises(api.RichiestaNonValida) as e:
            api.api_studio_scadenze_dati(chiedi("POST"), corpo)
        assert e.value.stato == 403


def test_senza_archivio_niente_avvisi_e_niente_file(radice):
    assert api.scadenze_studio(OGGI)["avvisi"] == [] and not radice.exists()      # leggere non crea l'archivio


def test_bacheca_intatta_con_indice_illeggibile(radice):
    radice.mkdir(parents=True)
    (radice / "indice.db").write_bytes(b"questo non e' un database sqlite " * 100)
    q = api.scadenze_studio(OGGI)
    assert q["avvisi"] == [] and q["scadenze"] == [] and "non leggibile" in q["errore"]


def test_luoghi_portano_gli_avvisi_dello_studio(radice, monkeypatch):
    api.api_studio_scadenze_dati(chiedi("POST"), {"azione": "aggiungi", "tipo": "polizza", "descrizione": "RC di prova",
                                                  "data": date.today().isoformat()})
    d = {"oggi": date.today(), "gare": [], "ultima": None, "decisioni": {}, "schede": {}, "scadenze": [],
         "proroghe": [], "checklist": []}
    monkeypatch.setattr(api, "_leggi_tutto", lambda: d)
    monkeypatch.setattr(api, "bacheca", lambda d, s: {})
    monkeypatch.setattr(api, "servizi", lambda: [])
    monkeypatch.setattr(api, "cantiere", lambda d: {})
    monkeypatch.setattr(api, "eventi", lambda *a, **k: [])
    monkeypatch.setattr(api, "_creati_bandi", lambda conn, gare: {})

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(api.db, "connetti", Conn)
    monkeypatch.setattr(api.automazione, "leggi_ultimi_giri", lambda: {})
    monkeypatch.setattr(api.avvio_manuale, "leggi_avanzamento", lambda: None)
    r = api.api_luoghi_dati()
    assert r["bacheca"]["studio"][0]["descrizione"] == "RC di prova"
    assert r["calendario"]["studio"][0]["tipo_nome"] == "Polizza" and r["calendario"]["studio_soglia"] == 30


def test_rotta_delle_scadenze_protetta():
    import re

    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    assert re.search(r"api\.api_studio_scadenze[,)]", codice)
    assert api.api_studio_scadenze.__wrapped__ is api.api_studio_scadenze_dati
