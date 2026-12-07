"""Compito 17, blocco 3, punto d1: estrazione con il modello locale, proposte e decisioni campo per campo.
Modello FINTO (nessuna rete). Il test con il 4B vero è in fondo: salta se LM Studio è spento."""
import importlib.util
import json
import re
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from gare import gioco_api as api
from gare.studio import archivio as arc
from gare.studio import estrazione as est
from gare.studio.archivio import ArchivioStudio
from gare.studio.estrazione import CAMPI, Estrattore, EstrazioneNonPossibile, normalizza, valore_nella_citazione
from tests.test_compito17_blocco3 import EmbedderFinto, pdf, scansione

POLIZZA = ("POLIZZA DI RESPONSABILITA CIVILE PROFESSIONALE - documento di PROVA\n"
           "Compagnia: Assicurazioni Fittizie di Prova S.p.A.\nPolizza n. PROVA-0001\n"
           "Massimale per sinistro: euro 1.500.000,00\nScadenza: 31/12/2099")


def campo(categoria, nome):
    return next(c for c in CAMPI[categoria] if c.nome == nome)


def voce(valore, pagina=1, citazione=None):
    return {"valore": valore, "pagina": pagina, "citazione": citazione}


class ClientFinto:
    modello = "modello-finto"

    def __init__(self, uscita=None, errore=None):
        self.uscita, self.errore, self.chiamate = uscita, errore, []

    def estrai(self, categoria, testo):
        self.chiamate.append((categoria, testo))
        if self.errore:
            raise EstrazioneNonPossibile(self.errore)
        return self.uscita, {"prompt_tokens": 500, "completion_tokens": 80}


USCITA_POLIZZA = {
    "compagnia": voce("Assicurazioni Fittizie di Prova S.p.A.", 1, "Compagnia: Assicurazioni Fittizie di Prova S.p.A."),
    "numero": voce("PROVA-0001", 1, "Polizza n. PROVA-0001"),
    "massimale": voce("euro 1.500.000,00", 1, "Massimale per sinistro: euro 1.500.000,00"),
    "scadenza": voce("31/12/2098", 1, "Scadenza: 31/12/2099"),           # valore diverso dalla citazione
}


@pytest.fixture
def archivio(tmp_path):
    return ArchivioStudio(tmp_path / "studio", EmbedderFinto())


def carica(archivio, categoria, dati, nome="doc.pdf"):
    return archivio.carica(categoria, dati, nome).salvati[0]["id"]


# ---------------------------------------------------------------- normalizzazione

def test_importi_date_anni_percentuali():
    imp, dat, anno, quota = (campo("polizze", "massimale"), campo("polizze", "scadenza"),
                             campo("cv", "anno_laurea"), campo("certificati", "quota"))
    assert normalizza(imp, "€ 1.924.567,89") == (1924567.89, "")
    assert normalizza(imp, "euro 2.500.000") == (2500000.0, "")
    assert normalizza(imp, "480000.50")[0] == 480000.5
    assert normalizza(dat, "il 3/2/2025") == ("2025-02-03", "")
    assert normalizza(dat, "2025-02-03")[0] == "2025-02-03"
    assert normalizza(dat, "31/02/2025") == (None, "data non valida: «31/02/2025»")
    assert normalizza(anno, "2006 - 2012") == (2012, "")
    assert normalizza(quota, "40%") == (0.4, "") and normalizza(quota, "0,6")[0] == 0.6
    assert normalizza(quota, "140%")[0] is None
    assert normalizza(imp, None) == (None, "") and normalizza(imp, "") == (None, "")


def test_testo_elenco_e_lavori():
    assert normalizza(campo("certificati", "committente"), "Committente: Comune di Prova") == ("Comune di Prova", "")
    assert normalizza(campo("certificati", "prestazioni"), ["progettazione definitiva, esecutiva e direzione lavori"]) \
        == (["progettazione definitiva", "esecutiva", "direzione lavori"], "")
    valore, problema = normalizza(campo("certificati", "lavori"),
                                  [{"id_opera": "e.20", "importo": "1.000.000,00"}, {"id_opera": "XX", "importo": "5"},
                                   {"id_opera": "S. 03", "importo": None}])
    assert valore == [{"id_opera": "E.20", "importo": 1000000.0}, {"id_opera": "S.03", "importo": None}]
    assert "ID opera non valido: «XX»" in problema


def test_valore_nella_citazione():
    assert valore_nella_citazione(campo("polizze", "massimale"), "1.500.000,00", "Massimale: euro 1.500.000,00")
    assert not valore_nella_citazione(campo("polizze", "scadenza"), "31/12/2098", "Scadenza: 31/12/2099")
    assert valore_nella_citazione(campo("polizze", "compagnia"), "Assicurazioni Fittizie", "Compagnia: ASSICURAZIONI fittizie")
    assert not valore_nella_citazione(campo("polizze", "compagnia"), "Altra Compagnia", "Compagnia: Fittizie")
    assert valore_nella_citazione(campo("certificati", "lavori"), [{"id_opera": "E.20", "importo": "1"}], "ID E.20 1")
    assert valore_nella_citazione(campo("polizze", "numero"), None, None)                # vuoto: niente da controllare


def test_schema_stretto_per_ogni_categoria():
    for categoria in CAMPI:
        s = est.schema(categoria)
        assert s["additionalProperties"] is False and set(s["required"]) == {c.nome for c in CAMPI[categoria]}
        assert "Campi da estrarre:" in est.istruzioni(categoria)


# ---------------------------------------------------------------- estrazione e decisioni

def test_estrazione_proposte_verificate_e_problemi(archivio):
    doc = carica(archivio, "polizze", pdf(POLIZZA))
    client = ClientFinto(USCITA_POLIZZA)
    e = Estrattore(archivio.indice, client)
    e.estrai(doc)
    assert "[Documento A – Pagina 1]" in client.chiamate[0][1]
    r = e.campi(doc)
    assert r["modello"] == "modello-finto" and r["da_decidere"] == 4 and r["estrazione"]["token_ingresso"] == 500
    per = {c["campo"]: c for c in r["campi"]}
    assert per["massimale"]["valore"] == 1500000.0 and per["massimale"]["verificata"] and not per["massimale"]["problema"]
    assert per["scadenza"]["valore"] == "2098-12-31" and "non compare nella citazione" in per["scadenza"]["problema"]
    assert per["numero"]["stato"] == "proposta"


def test_citazione_inventata_non_verificata(archivio):
    doc = carica(archivio, "polizze", pdf(POLIZZA))
    uscita = dict(USCITA_POLIZZA, numero=voce("ZZ-9", 1, "Polizza numero ZZ-9 di altro documento"))
    e = Estrattore(archivio.indice, ClientFinto(uscita))
    e.estrai(doc)
    numero = next(c for c in e.campi(doc)["campi"] if c["campo"] == "numero")
    assert numero["verifica"] == "non_trovata" and not numero["verificata"]


def test_decisioni_una_riga_nuova_ogni_volta(archivio):
    doc = carica(archivio, "polizze", pdf(POLIZZA))
    e = Estrattore(archivio.indice, ClientFinto(USCITA_POLIZZA))
    e.estrai(doc)
    per = {c["campo"]: c for c in e.campi(doc)["campi"]}
    e.decidi(per["massimale"]["proposta_id"], "confermata", "Prova")
    e.decidi(per["scadenza"]["proposta_id"], "modificata", "Prova", "31/12/2099")
    r = e.decidi(per["numero"]["proposta_id"], "scartata", "Prova")
    per = {c["campo"]: c for c in r["campi"]}
    assert per["massimale"]["stato"] == "confermata" and per["massimale"]["deciso"] == 1500000.0
    assert per["scadenza"]["stato"] == "modificata" and per["scadenza"]["deciso"] == "2099-12-31"
    assert per["numero"]["stato"] == "scartata" and per["numero"]["deciso"] is None
    assert r["da_decidere"] == 1 and per["massimale"]["chi"] == "Prova"
    e.decidi(per["numero"]["proposta_id"], "confermata", "Prova")                     # ripensamento: altra riga
    assert archivio.indice.conn.execute("SELECT COUNT(*) FROM decisioni_campi").fetchone()[0] == 4
    with pytest.raises(EstrazioneNonPossibile, match="data non valida"):
        e.decidi(per["scadenza"]["proposta_id"], "modificata", "Prova", "domani")
    with pytest.raises(EstrazioneNonPossibile, match="azione sconosciuta"):
        e.decidi(per["scadenza"]["proposta_id"], "cancellata", "Prova")


def test_campo_vuoto_non_si_conferma(archivio):
    doc = carica(archivio, "polizze", pdf(POLIZZA))
    e = Estrattore(archivio.indice, ClientFinto(dict(USCITA_POLIZZA, compagnia=voce(None, None, None))))
    e.estrai(doc)
    compagnia = next(c for c in e.campi(doc)["campi"] if c["campo"] == "compagnia")
    assert compagnia["verifica"] == "vuoto"
    with pytest.raises(EstrazioneNonPossibile, match="nessun valore valido"):
        e.decidi(compagnia["proposta_id"], "confermata", "Prova")


def test_nuova_estrazione_sostituisce_le_proposte(archivio):
    doc = carica(archivio, "polizze", pdf(POLIZZA))
    e = Estrattore(archivio.indice, ClientFinto(USCITA_POLIZZA))
    e.estrai(doc)
    prima = {c["proposta_id"] for c in e.campi(doc)["campi"]}
    e.estrai(doc)
    assert not prima & {c["proposta_id"] for c in e.campi(doc)["campi"]}


def test_scansione_e_categorie_senza_campi_rifiutate(archivio):
    client = ClientFinto(USCITA_POLIZZA)
    e = Estrattore(archivio.indice, client)
    with pytest.raises(EstrazioneNonPossibile, match="scansionato"):
        e.estrai(carica(archivio, "durc", scansione(), "durc.pdf"))
    with pytest.raises(EstrazioneNonPossibile, match="non ci sono campi"):
        e.estrai(carica(archivio, "altro", pdf("Documento FITTIZIO"), "a.pdf"))
    with pytest.raises(EstrazioneNonPossibile, match="non trovato"):
        e.estrai(999)
    assert client.chiamate == []


def test_errore_del_modello_registrato_senza_testo(archivio):
    doc = carica(archivio, "polizze", pdf(POLIZZA))
    e = Estrattore(archivio.indice, ClientFinto(errore="LM Studio non risponde (ConnectError)"))
    with pytest.raises(EstrazioneNonPossibile):
        e.estrai(doc)
    r = e.campi(doc)
    assert r["estrazione"]["esito"] == "errore" and r["campi"] == []
    righe = archivio.indice.conn.execute("SELECT * FROM estrazioni").fetchall()
    assert all("PROVA-0001" not in json.dumps(dict(x)) for x in righe)           # mai il testo del documento


def test_solo_api_niente_estrazione(monkeypatch):
    monkeypatch.setattr("gare.impostazioni.carica", lambda: SimpleNamespace(profilo_hardware="solo_api", modello_locale=""))
    with pytest.raises(EstrazioneNonPossibile, match="solo_api"):
        est.client_predefinito()


def test_client_locale_demo_e_lm_studio_spento(monkeypatch):
    def spento(request):
        raise httpx.ConnectError("spento", request=request)

    client = est.ClientLocale(client=httpx.Client(transport=httpx.MockTransport(spento)))
    with pytest.raises(EstrazioneNonPossibile, match="LM Studio non risponde"):
        client.estrai("polizze", "testo")
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(Exception, match="demo"):
        client.estrai("polizze", "testo")


def test_client_locale_chiede_json_schema_a_temperatura_zero():
    visto = {}

    def risponde(request):
        visto.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(USCITA_POLIZZA)}}],
                                         "usage": {"prompt_tokens": 1}})

    uscita, uso = est.ClientLocale(client=httpx.Client(transport=httpx.MockTransport(risponde))).estrai("polizze", "t")
    assert uscita == USCITA_POLIZZA and uso == {"prompt_tokens": 1}
    assert visto["temperature"] == 0 and visto["response_format"]["json_schema"]["strict"] is True


# ---------------------------------------------------------------- API

@pytest.fixture
def radice(tmp_path, monkeypatch):
    monkeypatch.setattr(arc, "radice_predefinita", lambda: tmp_path / "studio")
    monkeypatch.setattr(arc, "Embedder", EmbedderFinto)
    monkeypatch.setattr(est, "client_predefinito", lambda: ClientFinto(USCITA_POLIZZA))
    monkeypatch.setenv("NOME_UTENTE", "Persona di prova")
    return tmp_path / "studio"


def chiedi(metodo="GET", **parametri):
    return SimpleNamespace(method=metodo, query_params=parametri)


def test_api_estrai_proposte_decidi(radice):
    doc = api.api_studio_dati(chiedi("POST", categoria="polizze", nome="p.pdf"), pdf(POLIZZA))["documenti"][0]["id"]
    assert api.api_studio_proposte_dati(chiedi(id=str(doc)), None)["campi"] == []
    r = api.api_studio_estrai_dati(chiedi("POST"), {"id": doc})
    assert r["da_decidere"] == 4
    massimale = next(c for c in r["campi"] if c["campo"] == "massimale")
    r = api.api_studio_decidi_dati(chiedi("POST"), {"proposta_id": massimale["proposta_id"], "azione": "confermata"})
    assert next(c for c in r["campi"] if c["campo"] == "massimale")["chi"] == "Persona di prova"
    with pytest.raises(api.RichiestaNonValida, match="data non valida"):
        api.api_studio_decidi_dati(chiedi("POST"), {"proposta_id": next(c for c in r["campi"] if c["campo"] == "scadenza")["proposta_id"],
                                                    "azione": "modificata",
                                                    "valore": "mai"})
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_studio_proposte_dati(chiedi(id="999"), None)
    assert e.value.stato == 404
    with pytest.raises(api.RichiestaNonValida, match="Documento non valido"):
        api.api_studio_estrai_dati(chiedi("POST"), {"id": "x"})


def test_api_scansione_409_e_demo_403(radice, monkeypatch):
    doc = api.api_studio_dati(chiedi("POST", categoria="durc", nome="d.pdf"), scansione())["documenti"][0]["id"]
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_studio_estrai_dati(chiedi("POST"), {"id": doc})
    assert e.value.stato == 409 and "a mano" in str(e.value)
    monkeypatch.setenv("MODALITA_DEMO", "1")
    for funzione, corpo in ((api.api_studio_estrai_dati, {"id": doc}),
                            (api.api_studio_decidi_dati, {"proposta_id": 1, "azione": "scartata"})):
        with pytest.raises(api.RichiestaNonValida) as e:
            funzione(chiedi("POST"), corpo)
        assert e.value.stato == 403


def test_rotte_dell_estrazione_protette():
    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    for nome in ("api_studio_proposte", "api_studio_estrai", "api_studio_decidi"):
        assert re.search(rf"api\.{nome}[,)]", codice) and getattr(api, nome).__wrapped__ is getattr(api, nome + "_dati")


# ---------------------------------------------------------------- regressione con il 4B vero (LM Studio acceso)

# I 5 documenti FITTIZI si generano al volo (tests/dati/studio_fittizio); i valori attesi sono scritti a mano.
STUDIO_FITTIZIO = Path(__file__).resolve().parent / "dati" / "studio_fittizio"


def _generatore():
    spec = importlib.util.spec_from_file_location("genera_documenti", STUDIO_FITTIZIO / "genera_documenti.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


CATEGORIE_PROVA = {"visura": "visura", "cv": "cv", "certificato": "certificati", "polizza": "polizze", "durc": "durc"}


def _lm_studio_acceso() -> bool:
    try:
        modelli = httpx.get("http://localhost:1234/v1/models", timeout=2).json()
        return any(m.get("id") == est.MODELLO_PREDEFINITO for m in modelli.get("data", []))
    except (httpx.HTTPError, ValueError):
        return False


def _parole(s) -> list[str]:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return sorted(p for p in re.findall(r"[a-z0-9@]+", s.replace(".", "")) if p not in ("cap", "via"))


def _uguale(c, valore, atteso) -> bool:
    if valore is None:
        return False
    if c.tipo == "elenco":
        return {est._piatto(v) for v in valore} == {est._piatto(v) for v in atteso}
    if c.tipo == "testo":                       # «ROMA (RM) VIA DI PROVA 12 CAP 00100» = «Via di Prova 12, 00100 Roma (RM)»
        a, v = est._piatto(atteso), est._piatto(valore)
        return a == v or (len(v) >= 6 and (a in v or v in a)) or _parole(atteso) == _parole(valore)
    return valore == normalizza(c, atteso)[0]


@pytest.mark.skipif(not _lm_studio_acceso(), reason="serve LM Studio acceso con qwen/qwen3-4b-2507")
def test_regressione_4b_documenti_di_prova(tmp_path):
    """Il 4B sui 5 documenti FITTIZI: nessun valore presentato come certo senza citazione (ogni valore ha la citazione
    verificata o un problema segnalato) e almeno l'80% dei campi attesi giusti dopo la normalizzazione."""
    generatore = _generatore()
    if generatore.CARATTERE is None:
        pytest.skip("manca un carattere TrueType (DejaVu Sans o Arial) per generare i PDF")
    attesi = json.loads((STUDIO_FITTIZIO / "attesi.json").read_text(encoding="utf-8"))
    cartella = tmp_path / "documenti"
    assert generatore.genera(cartella) == attesi                     # attesi.json allineato al generatore
    archivio = ArchivioStudio(tmp_path / "studio", EmbedderFinto())
    e = Estrattore(archivio.indice, est.ClientLocale())
    giusti, sbagliati = 0, []
    for chiave, campi_attesi in attesi.items():
        categoria = CATEGORIE_PROVA[chiave]
        nome = f"FITTIZIO_{chiave}.pdf"
        doc = carica(archivio, categoria, (cartella / nome).read_bytes(), nome)
        e.estrai(doc)
        per = {c["campo"]: c for c in e.campi(doc)["campi"]}
        for nome_campo, atteso in campi_attesi.items():
            if nome_campo == "id_opere":
                lavori = per["lavori"]["valore"] or []
                ok = sorted(r["id_opera"] for r in lavori) == sorted(atteso)
            else:
                ok = _uguale(campo(categoria, nome_campo), per[nome_campo]["valore"], atteso)
            giusti += ok
            if not ok:
                sbagliati.append(f"{chiave}.{nome_campo}")
        for c in per.values():
            if c["valore"] is not None:
                assert c["verificata"] or c["problema"], (chiave, c["campo"], c["verifica"])
    totale = giusti + len(sbagliati)
    print(f"4B: {giusti}/{totale} giusti, sbagliati: {sbagliati}")
    assert giusti / totale >= 0.8, f"{giusti}/{totale}, sbagliati: {sbagliati}"
