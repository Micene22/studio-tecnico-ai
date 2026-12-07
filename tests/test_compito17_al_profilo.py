"""Compito 17, blocco 3, punto d2: dai campi CONFERMATI dei documenti dello studio al profilo.
Documenti e persone FITTIZI, modello finto, profilo in una cartella temporanea."""
import tomllib
from datetime import date
from types import SimpleNamespace

import pytest

from gare import gioco_api as api
from gare import profilo_studio as ps
from gare.curriculum import Curriculum
from gare.modelli import ProfiloStudio
from gare.requisiti import confronta_abilitazione, confronta_personale
from gare.studio import al_profilo as ap
from gare.studio import archivio as arc
from gare.studio import estrazione as est
from gare.studio.archivio import ArchivioStudio
from gare.studio.estrazione import Estrattore, EstrazioneNonPossibile
from tests.test_compito17_blocco3 import EmbedderFinto, pdf

OGGI = date(2026, 12, 7)


def v(valore):
    return {"valore": valore, "pagina": 1, "citazione": None}


USCITE = {
    "visura": {"ragione_sociale": v("STUDIO PROVA S.R.L."), "forma_giuridica": v("società a responsabilità limitata"),
               "partita_iva": v("00000000001"), "codice_fiscale": v("00000000001"), "sede": v("Via di Prova 1, Roma"),
               "pec": v("studio@pec-prova.invalid"), "legale_rappresentante": v("Persona Prova")},
    "certificati": {"committente": v("Comune di Esempio"), "descrizione": v("Scuola di prova"),
                    "data_fine": v("30/04/2024"), "prestazioni": v(["PFTE", "esecutivo", "DL"]), "quota": v("60%"),
                    "lavori": v([{"id_opera": "E.08", "importo": None}, {"id_opera": "S.03", "importo": None},
                                 {"id_opera": "IA.02", "importo": None}]),
                    "importo_lavori": v("1.000.000,00")},
    "bilanci": {"anno": v("2025"), "fatturato": v("700.000,00")},
}


def cv(nome, titolo, abilitazione, albo="Ordine degli Ingegneri della Provincia di Prova"):
    return {"nome": v(nome), "titolo": v(titolo), "anno_laurea": v(None), "anno_abilitazione": v(abilitazione),
            "albo": v(albo), "numero_iscrizione": v("A-0000"), "data_iscrizione": v(None)}


class ClientPerDocumento:
    """Risponde secondo il documento (la prima riga del testo è il nome scritto nel PDF di prova)."""
    modello = "modello-finto"

    def __init__(self):
        self.uscite = {}

    def estrai(self, categoria, testo):
        for chiave, uscita in self.uscite.items():
            if chiave in testo:
                return uscita, {}
        return USCITE[categoria], {}


@pytest.fixture
def ambiente(tmp_path):
    archivio = ArchivioStudio(tmp_path / "studio", EmbedderFinto())
    client = ClientPerDocumento()
    e = Estrattore(archivio.indice, client)
    f, copie = tmp_path / "profilo_studio.toml", tmp_path / "copie"
    ps.salva("ricerca", {"nome": "Studio PROVA", "cpv": ["712"]}, f, copie, OGGI)
    ps.salva("curriculum", {"fatturato": [{"anno": 2025, "importo": 650000}],
                            "organico": {"ingegneri": 3, "architetti": 1, "abilitazioni": ["CSP/CSE D.Lgs. 81/2008"],
                                         "albi": ["Ordine Ingegneri"]}}, f, copie, OGGI)
    return SimpleNamespace(archivio=archivio, client=client, e=e, f=f, copie=copie)


def documento(amb, categoria, etichetta, uscita=None, decidi=True):
    """Carica un PDF di prova, estrae (modello finto) e conferma tutti i campi con un valore."""
    doc = amb.archivio.carica(categoria, pdf(f"{etichetta} - documento FITTIZIO"), f"{etichetta}.pdf").salvati[0]["id"]
    if uscita is not None:
        amb.client.uscite[etichetta] = uscita
    amb.e.estrai(doc)
    if decidi:
        for c in amb.e.campi(doc)["campi"]:
            if c["valore"] is not None:
                amb.e.decidi(c["proposta_id"], "confermata", "Prova")
    return doc


def applica(amb, parte, **k):
    return ap.applica(amb.e, parte, file=amb.f, copie=amb.copie, oggi=OGGI, riferimento=OGGI, **k)


# ---------------------------------------------------------------- anagrafica

def test_anagrafica_dalla_visura_confermata(ambiente):
    documento(ambiente, "visura", "VISURA-1")
    q = ap.quadro(ambiente.e, OGGI, ambiente.f)
    assert q["anagrafica"]["dati"]["partita_iva"] == "00000000001" and q["anagrafica"]["nel_profilo"]["pec"] == ""
    r = applica(ambiente, "anagrafica")
    assert "VISURA-1.pdf" in r["messaggio"] and r["copia"]
    letto = ps.leggi(ambiente.f)
    assert letto["anagrafica"]["ragione_sociale"] == "STUDIO PROVA S.R.L."
    assert ProfiloStudio.da_file(ambiente.f).nome == "Studio PROVA"                   # la ricerca non cambia
    assert Curriculum.da_file(ambiente.f).organico.ingegneri == 3                       # il curriculum nemmeno


def test_solo_i_campi_decisi(ambiente):
    doc = documento(ambiente, "visura", "VISURA-2", decidi=False)
    assert ap.anagrafica(ambiente.e) is None
    with pytest.raises(ap.NonApplicabile, match="nessuna visura"):
        applica(ambiente, "anagrafica")
    pec = next(c for c in ambiente.e.campi(doc)["campi"] if c["campo"] == "pec")
    ambiente.e.decidi(pec["proposta_id"], "modificata", "Prova", "altra@pec-prova.invalid")
    ana = ap.anagrafica(ambiente.e)
    assert ana["dati"] == {"pec": "altra@pec-prova.invalid"} and "Partita IVA" in ana["da_decidere"]


def test_anagrafica_controllata():
    with pytest.raises(ps.ProfiloNonValido) as e:
        ps.valida_anagrafica({"partita_iva": "123", "codice_fiscale": "x", "pec": "senza-chiocciola"})
    assert len(e.value.errori) == 3
    assert ps.valida_anagrafica({"partita_iva": "IT 00000000001"}) == {"partita_iva": "00000000001"}
    with pytest.raises(ps.ProfiloNonValido, match="nessun dato"):
        ps.valida_anagrafica({})


def test_esempio_con_anagrafica_fittizia():
    a = ps.leggi(ps.FILE_ESEMPIO, ps.FILE_ESEMPIO)["anagrafica"]
    assert a["partita_iva"] == "00000000000" and a["pec"].endswith(".invalid")
    assert ps.valida_anagrafica(a)


# ---------------------------------------------------------------- persone e organico

def test_ingegnere_abilitato_da_3_anni_conta_una_volta_sola(ambiente):
    documento(ambiente, "cv", "CV-GIOVANE", cv("Ingegnera Prova", "Ingegnere civile", "2023"))
    q = ap.quadro(ambiente.e, OGGI, ambiente.f)
    org = q["organico"]
    assert org["numeri"] == {"ingegneri": 0, "architetti": 0, "geologi": 0, "geometri": 0, "giovani_professionisti": 1}
    assert org["tecnici"] == 1 and "meno di 5 anni" in org["regola"]
    applica(ambiente, "organico")
    cur = Curriculum.da_file(ambiente.f)
    assert cur.organico.giovani_professionisti == 1 and cur.organico.ingegneri == 0
    assert cur.organico.tecnici == 1                                                      # mai due volte
    assert confronta_personale("almeno 1 tecnico", cur, None).disponibile == 1


def test_organico_contato_confronto_e_storico(ambiente):
    documento(ambiente, "cv", "CV-A", cv("Persona Uno", "Ingegnere", "2010"))
    documento(ambiente, "cv", "CV-B", cv("Persona Due", "Architetto", "2015", "Ordine degli Architetti PPC"))
    documento(ambiente, "cv", "CV-C", cv("Persona Tre", "Ingegnere", None))
    documento(ambiente, "cv", "CV-D", cv("Persona Quattro", "Perito", "2000", "Collegio dei periti"))
    org = ap.quadro(ambiente.e, OGGI, ambiente.f)["organico"]
    assert org["numeri"]["ingegneri"] == 1 and org["numeri"]["architetti"] == 1 and org["tecnici"] == 2
    assert {x["motivo"] for x in org["da_controllare"]} == {"manca l'anno di abilitazione", "titolo o albo non riconosciuto"}
    ing = next(r for r in org["confronto"] if r["voce"] == "ingegneri")
    assert ing == {"voce": "ingegneri", "contati": 1, "manuali": 3, "uguale": False} and not org["uguale"]
    assert Curriculum.da_file(ambiente.f).organico.ingegneri == 3                         # mostrare non scrive
    r = applica(ambiente, "organico")
    cur = Curriculum.da_file(ambiente.f)
    assert cur.organico.ingegneri == 1 and cur.organico.abilitazioni == ["CSP/CSE D.Lgs. 81/2008"]
    assert cur.organico.albi == ["Ordine Ingegneri"]
    copia = tomllib.loads((ambiente.copie / r["copia"]).read_text(encoding="utf-8"))   # fuori dal progetto: il nome
    assert copia["organico"]["ingegneri"] == 3                                             # i numeri a mano restano


def test_data_di_riferimento_della_gara(ambiente):
    documento(ambiente, "cv", "CV-E", cv("Persona Cinque", "Ingegnere", "2022"))
    assert ap.quadro(ambiente.e, date(2026, 12, 7), ambiente.f)["organico"]["numeri"]["giovani_professionisti"] == 1
    assert ap.quadro(ambiente.e, date(2027, 3, 1), ambiente.f)["organico"]["numeri"]["ingegneri"] == 1


def test_albi_completano_il_cv(ambiente):
    documento(ambiente, "cv", "CV-F", cv("Persona Sei", "Dottore", "2010", None))
    documento(ambiente, "albi", "ALBO-F", {"nome": v("PERSONA SEI"), "albo": v("Ordine dei Geologi del Lazio"),
                                          "numero_iscrizione": v("G-1"), "data_iscrizione": v(None)})
    [p] = ap.quadro(ambiente.e, OGGI, ambiente.f)["persone"]
    assert p["professione"] == "geologi" and p["albo"] == "Ordine dei Geologi del Lazio"


GEOLOGO = "relazione geologica: geologo iscritto all'albo"


def test_geologo_giovane_conta_con_la_professione_dei_giovani():
    cur = Curriculum(nome="Studio PROVA", organico={"giovani_professionisti": 2,
                                                    "giovani_per_professione": {"ingegneri": 1, "geologi": 1}})
    esito = confronta_abilitazione(GEOLOGO, cur)
    assert esito.stato == "soddisfatto" and "di cui 1 tra i giovani professionisti" in esito.dettaglio
    assert cur.organico.tecnici == 2                                                       # mai due volte


def test_senza_professione_dei_giovani_resta_da_verificare():
    cur = Curriculum(nome="Studio PROVA", organico={"giovani_professionisti": 1})
    esito = confronta_abilitazione(GEOLOGO, cur)
    assert esito.stato == "da_verificare" and "non so la professione dei giovani professionisti" in esito.dettaglio
    incoerente = Curriculum(nome="Studio PROVA", organico={"giovani_professionisti": 2,     # somma sbagliata a mano
                                                           "giovani_per_professione": {"geologi": 1}})
    assert confronta_abilitazione(GEOLOGO, incoerente).stato == "da_verificare"


def test_l_albo_dei_geologi_da_solo_non_basta():
    cur = Curriculum(nome="Studio PROVA", organico={"albi": ["Ordine dei Geologi"]})       # può essere un consulente
    assert confronta_abilitazione(GEOLOGO, cur).stato == "da_verificare"
    con_geologo = Curriculum(nome="Studio PROVA", organico={"geologi": 1})
    assert confronta_abilitazione(GEOLOGO, con_geologo).stato == "soddisfatto"


def test_giovani_per_professione_dal_d2_e_validazione(ambiente):
    documento(ambiente, "cv", "CV-G1", cv("Persona Sette", "Ingegnere", "2023"))
    documento(ambiente, "cv", "CV-G2", cv("Persona Otto", "Geologo", "2024", "Ordine dei Geologi"))
    org = ap.quadro(ambiente.e, OGGI, ambiente.f)["organico"]
    assert org["giovani_per_professione"] == {"ingegneri": 1, "geologi": 1} and not org["uguale"]
    applica(ambiente, "organico")
    cur = Curriculum.da_file(ambiente.f)
    assert cur.organico.giovani_per_professione == {"ingegneri": 1, "geologi": 1}
    assert confronta_abilitazione(GEOLOGO, cur).stato == "soddisfatto"
    assert ap.quadro(ambiente.e, OGGI, ambiente.f)["organico"]["uguale"]
    dati = ps.leggi(ambiente.f)["curriculum"]
    dati["organico"]["giovani_per_professione"] = {"geologi": 1}                          # a mano: somma 1 su 2
    with pytest.raises(ps.ProfiloNonValido, match="la somma"):
        ps.salva("curriculum", dati, ambiente.f, ambiente.copie, OGGI)
    dati["organico"]["giovani_per_professione"] = {"chimici": 2}
    with pytest.raises(ps.ProfiloNonValido, match="non è una professione"):
        ps.salva("curriculum", dati, ambiente.f, ambiente.copie, OGGI)


# ---------------------------------------------------------------- servizi

def test_piu_id_opera_e_un_solo_totale_da_ripartire_a_mano(ambiente):
    doc = documento(ambiente, "certificati", "CERT-1")
    s = ap.servizi_del_certificato(ambiente.e, doc)
    assert s["da_ripartire"] and [r["importo_lavori"] for r in s["righe"]] == [None, None, None]
    assert s["totale"] == 1000000.0 and s["righe"][0]["fonte"] == "CERT-1.pdf"
    with pytest.raises(ap.NonApplicabile, match="ripartire a mano"):
        applica(ambiente, "servizi", documento_id=doc)
    with pytest.raises(ap.NonApplicabile, match="non torna al totale"):
        applica(ambiente, "servizi", documento_id=doc, importi={"E.08": 500000, "S.03": 300000, "IA.02": 100000})
    r = applica(ambiente, "servizi", documento_id=doc, importi={"E.08": "600000", "S.03": 300000, "IA.02": "100000,00"})
    assert r["messaggio"] == "3 servizi salvati da «CERT-1.pdf»"
    servizi = Curriculum.da_file(ambiente.f).servizi
    assert [(x.id_opera, x.importo_lavori, x.quota, x.anno) for x in servizi] == \
        [("E.08", 600000, 0.6, 2024), ("S.03", 300000, 0.6, 2024), ("IA.02", 100000, 0.6, 2024)]
    # di nuovo lo stesso certificato: le righe si sostituiscono, non raddoppiano
    r = applica(ambiente, "servizi", documento_id=doc, importi={"E.08": 500000, "S.03": 400000, "IA.02": 100000})
    assert "al posto delle 3 righe precedenti" in r["messaggio"] and len(Curriculum.da_file(ambiente.f).servizi) == 3
    assert ap.quadro(ambiente.e, OGGI, ambiente.f)["certificati"][0]["nel_profilo"] is True


def test_un_solo_id_opera_prende_il_totale_e_importi_della_tabella(ambiente):
    uno = dict(USCITE["certificati"], lavori=v([{"id_opera": "E.20", "importo": None}]))
    s = ap.servizi_del_certificato(ambiente.e, documento(ambiente, "certificati", "CERT-2", uno))
    assert not s["da_ripartire"] and s["righe"][0]["importo_lavori"] == 1000000.0
    tabella = dict(USCITE["certificati"], lavori=v([{"id_opera": "E.08", "importo": "700.000,00"},
                                                     {"id_opera": "S.03", "importo": "200.000,00"}]))
    doc = documento(ambiente, "certificati", "CERT-3", tabella)
    with pytest.raises(ap.NonApplicabile, match="non torna al totale"):               # 900.000 contro 1.000.000
        applica(ambiente, "servizi", documento_id=doc)
    with pytest.raises(ap.NonApplicabile, match="vengono dalla tabella"):
        applica(ambiente, "servizi", documento_id=doc, importi={"E.08": 800000})


def test_certificato_senza_id_opera(ambiente):
    doc = documento(ambiente, "certificati", "CERT-4", dict(USCITE["certificati"], lavori=v(None)))
    with pytest.raises(ap.NonApplicabile, match="ID opera"):
        applica(ambiente, "servizi", documento_id=doc)


# ---------------------------------------------------------------- fatturato

def test_fatturato_dal_bilancio_sostituisce_solo_con_conferma(ambiente):
    doc = documento(ambiente, "bilanci", "BIL-2025")
    [b] = ap.quadro(ambiente.e, OGGI, ambiente.f)["bilanci"]
    assert b["anno"] == 2025 and b["importo"] == 700000.0 and b["nel_profilo"] == 650000 and not b["uguale"]
    with pytest.raises(ap.NonApplicabile, match="ha già 650.000"):
        applica(ambiente, "fatturato", documento_id=doc)
    applica(ambiente, "fatturato", documento_id=doc, sostituisci=True)
    assert Curriculum.da_file(ambiente.f).fatturato == {2025: 700000.0}
    doc = documento(ambiente, "bilanci", "BIL-2024", {"anno": v("2024"), "fatturato": v("500.000")})
    applica(ambiente, "fatturato", documento_id=doc)                                     # anno nuovo: si aggiunge
    assert Curriculum.da_file(ambiente.f).fatturato == {2024: 500000.0, 2025: 700000.0}


def test_senza_profilo_non_si_scrive(tmp_path, ambiente):
    with pytest.raises(ap.NonApplicabile, match="Prima salva il profilo"):
        ap.applica(ambiente.e, "organico", file=tmp_path / "nessuno.toml", copie=ambiente.copie)
    with pytest.raises(ap.NonApplicabile, match="sconosciuta"):
        applica(ambiente, "tutto")


# ---------------------------------------------------------------- API

def chiedi(metodo="GET", **parametri):
    return SimpleNamespace(method=metodo, query_params=parametri)


def test_api_profilo_dallo_studio(tmp_path, monkeypatch):
    monkeypatch.setattr(arc, "radice_predefinita", lambda: tmp_path / "studio")
    monkeypatch.setattr(arc, "Embedder", EmbedderFinto)
    monkeypatch.setattr(est, "client_predefinito", ClientPerDocumento)
    f, copie = tmp_path / "profilo_studio.toml", tmp_path / "copie"
    monkeypatch.setattr(ps, "FILE_PROFILO", f)
    monkeypatch.setattr(ps, "CARTELLA_COPIE", copie)
    ps.salva("ricerca", {"nome": "Studio PROVA", "cpv": ["712"]}, f, copie)
    doc = api.api_studio_dati(chiedi("POST", categoria="visura", nome="v.pdf"), pdf("Visura FITTIZIA"))["documenti"][0]["id"]
    api.api_studio_estrai_dati(chiedi("POST"), {"id": doc})
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_studio_profilo_dati(chiedi("POST"), {"parte": "anagrafica", "conferma": True})
    assert e.value.stato == 409                                                          # niente di confermato
    for c in api.api_studio_proposte_dati(chiedi(id=str(doc)), None)["campi"]:
        api.api_studio_decidi_dati(chiedi("POST"), {"proposta_id": c["proposta_id"], "azione": "confermata"})
    assert api.api_studio_profilo_dati(chiedi(data="2026-12-07"), {})["anagrafica"]["dati"]["pec"]
    with pytest.raises(api.RichiestaNonValida, match="Serve la conferma"):
        api.api_studio_profilo_dati(chiedi("POST"), {"parte": "anagrafica"})
    r = api.api_studio_profilo_dati(chiedi("POST"), {"parte": "anagrafica", "conferma": True})
    assert "Anagrafica salvata" in r["messaggio"] and r["quadro"]["anagrafica"]["nel_profilo"]["pec"]
    with pytest.raises(api.RichiestaNonValida, match="Data di riferimento"):
        api.api_studio_profilo_dati(chiedi(data="ieri"), {})
    monkeypatch.setenv("MODALITA_DEMO", "1")
    with pytest.raises(api.RichiestaNonValida) as e:
        api.api_studio_profilo_dati(chiedi(), {})
    assert e.value.stato == 403


def test_rotta_del_profilo_protetta():
    import re

    codice = (api.CARTELLA_PROGETTO / "gestionale.py").read_text(encoding="utf-8")
    assert re.search(r"api\.api_studio_profilo[,)]", codice)
    assert api.api_studio_profilo.__wrapped__ is api.api_studio_profilo_dati
