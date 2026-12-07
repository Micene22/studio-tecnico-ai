"""Scheda del disciplinare: PDF di prova generati qui, Gemini simulato, nessuna rete né API."""
import contextlib
import json
from datetime import datetime

import pytest

from gare.calcoli import calcola
from gare.costi import ConfigurazioneCosti, Prezzo, Tetti, controlla_tetti, costo_usd, prezzo_modello
from gare.db import file_migrazioni
from gare.documenti import DocumentoNonLeggibile, cerca_citazione, leggi_pdf, normalizza
from gare.llm_api import ErroreAPI, RispostaLLM
from gare.scheda import EsitoScheda, SchedaNonPossibile, chiave_documenti, in_markdown, prepara_scheda
from gare.scheda_gara import SchedaGara, schema_json, tutte_le_fonti
from pdf_prova import scrivi_pdf

PAGINA_1 = """DISCIPLINARE DI GARA - Servizi di ingegneria
Art. 3 - L'importo a base di gara del servizio e' pari a euro 120.000,00 al netto di IVA.
La progettazione esecutiva riguarda le seguenti opere: ID opere E.20 - Edilizia - importo
dei lavori euro 800.000,00; ID opere S.03 - Strutture - importo dei lavori euro 400.000,00."""
PAGINA_2 = """Art. 7 - Requisiti: servizi di punta relativi all'ID E.20 per un importo pari a 0,40 volte
l'importo dei lavori. Offerta tecnica: punti 70. Offerta economica: punti 30.
Il termine per la presentazione delle offerte e' fissato al 15/01/2027 ore 12:00."""


@pytest.fixture
def disciplinare(tmp_path):
    return leggi_pdf(scrivi_pdf(tmp_path / "disciplinare.pdf", [PAGINA_1, PAGINA_2]), lettera="A")


def fonte(pagina, citazione, documento="A"):
    return {"documento": documento, "pagina": pagina, "citazione": citazione}


def dato(valore=None, f=None):
    return {"valore": valore, "fonte": f}


def scheda_dict(**sostituzioni) -> dict:
    """Scheda come la restituirebbe il modello leggendo il disciplinare di prova."""
    base = {
        "oggetto": dato("Servizi di ingegneria", fonte(1, "DISCIPLINARE DI GARA - Servizi di ingegneria")),
        "stazione_appaltante": dato(), "cup": dato(),
        "procedura": dato(), "criterio_aggiudicazione": dato(),
        "lotti": [{"numero": "1", "descrizione": None, "cig": dato(), "voci_accessorie": [],
                   "importo_servizio": dato(120000.0, fonte(1, "importo a base di gara del servizio e' pari a euro 120.000,00"))}],
        "id_opere": [
            {"lotto": None, "codice": "E.20", "categoria": "Edilizia", "destinazione": None, "grado_complessita": None,
             "importo_lavori": 800000.0, "fonte": fonte(1, "ID opere E.20 - Edilizia - importo dei lavori euro 800.000,00")},
            {"lotto": None, "codice": "S.03", "categoria": "Strutture", "destinazione": None, "grado_complessita": None,
             "importo_lavori": 400000.0, "fonte": fonte(1, "ID opere S.03 - Strutture - importo dei lavori euro 400.000,00")},
        ],
        "requisiti": [{
            "lotto": None, "fatturato_globale": dato(), "fatturato_periodo": dato(),
            "servizi": [{"tipo": "di_punta", "id_opera": "E.20", "coefficiente": 0.4, "importo_richiesto": None,
                         "numero_servizi": None, "periodo_anni": None, "prestazioni_ammesse": None,
                         "fonte": fonte(2, "servizi di punta relativi all'ID E.20 per un importo pari a 0,40 volte")}],
            "unico_servizio_ammesso": dato(), "personale": dato(),
        }],
        "requisiti_generali": {"giovane_professionista": dato(), "iscrizioni_abilitazioni": [],
                               "raggruppamenti_ammessi": dato(), "regola_equivalenza": dato(),
                               "regola_servizi_in_raggruppamento": dato()},
        "valutazione": {"punti_tecnica": dato(70, fonte(2, "Offerta tecnica: punti 70")),
                        "punti_economica": dato(30, fonte(2, "Offerta economica: punti 30")),
                        "subcriteri": [], "riparametrazione": dato(), "soglia_sbarramento": dato()},
        "scadenze": {"offerta": dato("2027-01-15 12:00", fonte(2, "presentazione delle offerte e' fissato al 15/01/2027 ore 12:00")),
                     "chiarimenti": dato(), "chiarimenti_relativo": {"giorni_prima_offerta": None, "fonte": None},
                     "sopralluogo_obbligatorio": dato(), "sopralluogo_entro": dato(),
                     "sopralluogo_relativo": {"giorni_prima_offerta": None, "fonte": None}},
        "garanzie": {"provvisoria": dato(), "definitiva": dato(), "polizza_professionale": dato()},
        "documenti_richiesti": [], "punti_attenzione": [],
    }
    return base | sostituzioni


# ---------------------------------------------------------------- documenti e citazioni

def test_pdf_letto_per_pagina_con_segnaposto_e_hash(disciplinare):
    assert len(disciplinare.pagine) == 2 and len(disciplinare.hash) == 64
    testo = disciplinare.testo_per_llm()
    assert testo.startswith("[Documento A – Pagina 1]\nDISCIPLINARE") and "[Documento A – Pagina 2]" in testo


def test_pdf_scansionato_rifiutato_con_messaggio_chiaro(tmp_path):
    percorso = scrivi_pdf(tmp_path / "scansione.pdf", ["", "", PAGINA_1])
    with pytest.raises(DocumentoNonLeggibile, match="scansione"):
        leggi_pdf(percorso)


def test_pagina_vuota_isolata_solo_avviso(tmp_path):
    doc = leggi_pdf(scrivi_pdf(tmp_path / "d.pdf", [PAGINA_1, "", PAGINA_2]))
    assert doc.avvisi and "2" in doc.avvisi[0]


def test_file_non_pdf_o_mancante(tmp_path):
    (tmp_path / "a.docx").write_text("x")
    with pytest.raises(DocumentoNonLeggibile, match="solo PDF"):
        leggi_pdf(tmp_path / "a.docx")
    with pytest.raises(DocumentoNonLeggibile, match="non trovato"):
        leggi_pdf(tmp_path / "manca.pdf")


def test_normalizzazione_dei_difetti_di_pypdf():
    estratto = "la progetta-\nzione  esecutiva e l’importo  «a base»\ndi gara"
    assert normalizza(estratto) == normalizza("la progettazione esecutiva e l'importo \"a base\" di gara")


def test_citazioni_verificata_altra_pagina_inventata(disciplinare):
    assert cerca_citazione("pari a euro 120.000,00", disciplinare, 1).stato == "verificata"
    esito = cerca_citazione("Offerta tecnica: punti 70", disciplinare, 1)
    assert (esito.stato, esito.pagina_trovata) == ("altra_pagina", 2)
    assert cerca_citazione("importo pari a euro 999.999,00", disciplinare, 1).stato == "non_trovata"
    assert cerca_citazione("", disciplinare, 1).stato == "senza_fonte"


def test_citazione_a_cavallo_tra_due_pagine(disciplinare):
    assert cerca_citazione("euro 400.000,00. Art. 7 - Requisiti", disciplinare, 1).stato == "verificata"


# ---------------------------------------------------------------- schema

def test_schema_senza_riferimenti_e_valido_per_l_output_strutturato():
    testo = json.dumps(schema_json())
    assert "$ref" not in testo and "$defs" not in testo
    assert "citazione" in testo and "importo_lavori" in testo


def test_tutte_le_fonti_elenca_solo_i_dati_presenti():
    campi = [c for c, _, _ in tutte_le_fonti(SchedaGara.model_validate(scheda_dict()))]
    assert "oggetto" in campi and "lotti[0].importo_servizio" in campi and "id_opere[1]" in campi
    assert "cup" not in campi  # null: nessuna fonte da controllare


# ---------------------------------------------------------------- calcoli in codice

def test_calcoli_somme_coefficienti_e_punti():
    k = calcola(SchedaGara.model_validate(scheda_dict()), oggi=datetime(2026, 12, 1))
    assert k.totale_servizio == 120_000 and k.totale_lavori == 1_200_000
    assert k.lavori_per_id == {"E.20": 800_000, "S.03": 400_000}
    assert k.servizi_richiesti[0].importo_calcolato == 320_000  # 0,40 × 800.000
    assert k.totale_punti == 100 and k.giorni_alla_scadenza == 45
    assert k.da_verificare == []


def test_calcoli_segnalano_le_incongruenze_senza_correggerle():
    s = scheda_dict()
    s["valutazione"]["punti_economica"] = dato(20, fonte(2, "Offerta economica: punti 30"))
    s["requisiti"][0]["servizi"][0]["importo_richiesto"] = 500_000
    s["requisiti"][0]["servizi"].append(dict(s["requisiti"][0]["servizi"][0], id_opera="IA.02"))
    s["lotti"][0]["importo_servizio"] = dato(5_000_000, fonte(1, "x"))
    avvisi = " | ".join(calcola(SchedaGara.model_validate(s)).da_verificare)
    assert "non 100" in avvisi and "calcolato 320,000.00" in avvisi and "IA.02" in avvisi
    assert "scambiati" in avvisi


# ---------------------------------------------------------------- costi e tetto

PREZZO = Prezzo(usd_ingresso=0.30, usd_uscita=2.50)
TETTO = Tetti(giorno=None, settimana=None, mese=10.0, cambio_usd_eur=0.9, piano="pagamento")


def test_costo_con_ragionamento_pagato_come_uscita_e_fascia_oltre_soglia():
    assert costo_usd(PREZZO, 1_000_000, 0) == pytest.approx(0.30)
    assert costo_usd(PREZZO, 100_000, 10_000) == pytest.approx(0.03 + 0.025)
    lungo = Prezzo(1.25, 10.0, soglia_token=200_000, usd_ingresso_oltre=2.5, usd_uscita_oltre=15.0)
    assert costo_usd(lungo, 300_000, 0) == pytest.approx(0.75)


def mese(speso):
    return {"giorno": 0.0, "settimana": 0.0, "mese": speso}


def test_tetto_ok_avviso_blocco():
    assert controlla_tetti(mese(1.0), 1.0, TETTO).stato == "ok"
    assert controlla_tetti(mese(7.5), 0.6, TETTO).stato == "avviso"
    blocco = controlla_tetti(mese(9.8), 0.5, TETTO)
    assert blocco.stato == "blocco" and "9.80" in blocco.messaggio and "10.00" in blocco.messaggio


def test_prezzo_mancante():
    with pytest.raises(ConfigurazioneCosti, match="non ha un prezzo"):
        prezzo_modello("modello-inesistente")


# ---------------------------------------------------------------- flusso completo, LLM simulato

class GeminiFinto:
    modello = "gemini-finto"

    def __init__(self, *risposte, token=50_000):
        self.risposte = list(risposte)
        self.token = token
        self.chiamate = 0

    def conta_token(self, istruzioni, testo):
        return self.token

    def genera(self, istruzioni, testo, schema):
        self.chiamate += 1
        r = self.risposte.pop(0) if len(self.risposte) > 1 else self.risposte[0]
        if isinstance(r, Exception):
            raise r
        return RispostaLLM(testo=r, token_ingresso=self.token, token_uscita=3_000, token_ragionamento=2_000)


class ArchivioFinto:
    def __init__(self, spesa_mese=0.0):
        self.spesa = spesa_mese
        self.documenti, self.schede, self.chiamate = [], [], []

    def transazione(self):
        return contextlib.nullcontext()

    def bando_corrente(self, id_fonte):
        return {"800344-2026": (2, "800344-2026"), "773201-2026": (2, "800344-2026")}.get(id_fonte)

    def salva_documento(self, bando_id, doc):
        self.documenti.append((bando_id, doc.hash))

    def scheda_esistente(self, bando_id, chiave, modello, versione):
        for s in self.schede:
            if (s["bando_id"], s["chiave"], s["modello"], s["versione"], s["stato"]) == (bando_id, chiave, modello, versione, "completa"):
                return s
        return None

    def sostituisci_schede(self, bando_id, chiave, modello, versione):
        for s in self.schede:
            if s["stato"] == "completa" and (s["bando_id"], s["chiave"]) == (bando_id, chiave):
                s["stato"] = "sostituita"

    def spese_periodi(self, inizi):
        totale = self.spesa + sum(c["eur"] for c in self.chiamate)
        return {periodo: totale for periodo in inizi}

    def registra_chiamata(self, compito, modello, versione, bando_id, tin, tout, tthink, usd, tetto, secondi, esito, errore):
        self.chiamate.append({"compito": compito, "tin": tin, "tout": tout, "tthink": tthink, "usd": usd,
                              "eur": tetto.in_eur(usd), "esito": esito, "errore": errore})
        return len(self.chiamate)

    def salva_scheda(self, bando_id, chiave, modello, versione, stato, *, scheda=None, calcoli=None,
                     verifiche=None, chiamata_id=None, errore=None, qualita="piena"):
        self.schede.append({"bando_id": bando_id, "chiave": chiave, "modello": modello, "versione": versione,
                            "stato": stato, "scheda": scheda, "calcoli": calcoli, "verifiche": verifiche,
                            "errore": errore, "qualita": qualita, "id": len(self.schede) + 1})
        return len(self.schede)

    PROCEDURE = {1: "P", 2: "P", 3: "Q"}                         # bando 1 è la versione vecchia di 2; 3 è un'altra gara

    def chiudi_tentativi_superati(self, bando_id, scheda_id):
        stessa = {b for b, p in self.PROCEDURE.items() if p == self.PROCEDURE[bando_id]}
        for s in self.schede:
            if s["stato"] == "da_fare" and s["id"] < scheda_id and s["bando_id"] in stessa:
                s["stato"] = "sostituita"


def esegui(archivio, client, documenti, **kw):
    parametri = dict(profilo_hardware="standard", tetti=TETTO, prezzo=PREZZO, max_token_uscita=36_000)
    return prepara_scheda(archivio, client, "800344-2026", documenti, **(parametri | kw))


def test_scheda_completa_con_citazioni_verificate_calcoli_e_costo(disciplinare):
    archivio, client = ArchivioFinto(), GeminiFinto(json.dumps(scheda_dict()))
    esito = esegui(archivio, client, [disciplinare])
    assert esito.stato == "completa" and esito.non_verificate == 0
    assert esito.calcoli.totale_lavori == 1_200_000
    c = archivio.chiamate[0]
    assert c["esito"] == "ok" and c["tthink"] == 2_000
    assert c["usd"] == pytest.approx(costo_usd(PREZZO, 50_000, 5_000))  # ragionamento pagato come uscita
    assert esito.costo.eur == pytest.approx(c["usd"] * 0.9)
    assert archivio.schede[-1]["stato"] == "completa"
    md = in_markdown(esito, "Titolo")
    assert "citazioni non verificate: 0" in md and "Lavori E.20" in md


def test_dato_inventato_risulta_non_verificato(disciplinare):
    s = scheda_dict()
    s["stazione_appaltante"] = dato("Comune di Nessundove", fonte(1, "Stazione appaltante: Comune di Nessundove"))
    esito = esegui(ArchivioFinto(), GeminiFinto(json.dumps(s)), [disciplinare])
    [v] = [v for v in esito.verifiche if v.campo == "stazione_appaltante"]
    assert v.stato == "non_trovata" and esito.non_verificate == 1
    assert "✘ | stazione_appaltante" in in_markdown(esito)


def test_stessi_documenti_nessuna_seconda_chiamata_forza_la_rifa(disciplinare):
    archivio, client = ArchivioFinto(), GeminiFinto(json.dumps(scheda_dict()))
    esegui(archivio, client, [disciplinare])
    secondo = esegui(archivio, client, [disciplinare])
    assert secondo.stato == "gia_presente" and client.chiamate == 1
    terzo = esegui(archivio, client, [disciplinare], forza=True)
    assert terzo.stato == "completa" and client.chiamate == 2
    assert [s["stato"] for s in archivio.schede] == ["sostituita", "completa"]


def test_scheda_sulla_versione_corrente_del_bando(disciplinare):
    esito = prepara_scheda(ArchivioFinto(), GeminiFinto(json.dumps(scheda_dict())), "773201-2026", [disciplinare],
                           profilo_hardware="standard", tetti=TETTO, prezzo=PREZZO, max_token_uscita=36_000)
    assert esito.id_fonte == "800344-2026" and "versione più recente" in esito.avvisi[0]


def test_tetto_superato_nessuna_chiamata_scheda_da_fare(disciplinare):
    archivio, client = ArchivioFinto(spesa_mese=9.99), GeminiFinto(json.dumps(scheda_dict()))
    esito = esegui(archivio, client, [disciplinare])
    assert esito.stato == "da_fare" and client.chiamate == 0 and archivio.chiamate == []
    assert "Tetto" in esito.messaggio and archivio.schede[-1]["stato"] == "da_fare"


def test_piano_gratuito_tetto_superato_la_scheda_si_fa_lo_stesso(disciplinare):
    gratuito = Tetti(giorno=None, settimana=None, mese=10.0, cambio_usd_eur=0.9, piano="gratuito")
    client = GeminiFinto(json.dumps(scheda_dict()))
    esito = esegui(ArchivioFinto(spesa_mese=9.99), client, [disciplinare], tetti=gratuito)
    assert esito.stato == "completa" and client.chiamate == 1
    assert any("non bloccano" in a for a in esito.avvisi)


def test_avviso_oltre_l_80_per_cento(disciplinare):
    esito = esegui(ArchivioFinto(spesa_mese=8.0), GeminiFinto(json.dumps(scheda_dict())), [disciplinare])
    assert esito.stato == "completa" and any("80%" in a for a in esito.avvisi)


def test_risposta_non_valida_un_nuovo_tentativo_poi_da_fare(disciplinare):
    archivio, client = ArchivioFinto(), GeminiFinto('{"oggetto": "manca tutto"}')
    esito = esegui(archivio, client, [disciplinare])
    assert esito.stato == "da_fare" and client.chiamate == 2
    assert [c["esito"] for c in archivio.chiamate] == ["errore", "errore"]  # costi registrati comunque
    assert esito.costo.chiamate == 2

    archivio, client = ArchivioFinto(), GeminiFinto("non json", json.dumps(scheda_dict()))
    assert esegui(archivio, client, [disciplinare]).stato == "completa" and client.chiamate == 2


def test_errore_api_dopo_i_tentativi_scheda_da_fare_senza_crash(disciplinare):
    archivio = ArchivioFinto()
    esito = esegui(archivio, GeminiFinto(ErroreAPI("Gemini: limite di richieste (HTTP 429) dopo 5 tentativi")),
                   [disciplinare])
    assert esito.stato == "da_fare" and "429" in esito.messaggio
    assert archivio.chiamate[0]["esito"] == "errore"


def test_profilo_dati_in_casa_non_supportato_in_locale(disciplinare):
    client = GeminiFinto(json.dumps(scheda_dict()))
    with pytest.raises(SchedaNonPossibile, match="non è supportata"):
        esegui(ArchivioFinto(), client, [disciplinare], profilo_hardware="dati_in_casa")
    assert client.chiamate == 0


def test_documento_riservato_mai_alle_api(disciplinare):
    disciplinare.riservato = True
    with pytest.raises(SchedaNonPossibile):  # il router lo manda in locale: non supportato
        esegui(ArchivioFinto(), GeminiFinto("{}"), [disciplinare])
    from gare.llm_api import RiservatoSuPianoGratuito, controlla_riservatezza
    with pytest.raises(RiservatoSuPianoGratuito):
        controlla_riservatezza(riservato=True, piano_pagamento=False)
    controlla_riservatezza(riservato=True, piano_pagamento=True)


def test_bando_non_nel_database(disciplinare):
    with pytest.raises(SchedaNonPossibile, match="non è nel database"):
        prepara_scheda(ArchivioFinto(), GeminiFinto("{}"), "1-2026", [disciplinare], profilo_hardware="standard",
                       tetti=TETTO, prezzo=PREZZO, max_token_uscita=1)


def test_chiave_documenti_indipendente_dall_ordine(tmp_path, disciplinare):
    altro = leggi_pdf(scrivi_pdf(tmp_path / "capitolato.pdf", [PAGINA_2]), lettera="B")
    assert chiave_documenti([disciplinare, altro]) == chiave_documenti([altro, disciplinare])


def test_migrazione_003():
    nomi = [p.name for p in file_migrazioni()]
    assert nomi[2] == "003_documenti_schede.sql"
    sql = file_migrazioni()[2].read_text(encoding="utf-8")
    for testo in ["CREATE TABLE documenti", "riservato", "CREATE TABLE schede_gara", "CREATE TABLE chiamate_api",
                  "costo_usd", "costo_eur", "token_ragionamento", "UNIQUE (bando_id, hash)"]:
        assert testo in sql


# ---------------------------------------------------------------- quota quasi finita

def test_una_chiamata_niente_conteggio_token_e_niente_secondo_tentativo(disciplinare):
    client = GeminiFinto('{"oggetto": "risposta non valida"}')
    contati = []
    client.conta_token = lambda istruzioni, testo: contati.append(1) or 0
    esito = esegui(ArchivioFinto(), client, [disciplinare], una_chiamata=True)
    assert esito.stato == "da_fare" and client.chiamate == 1 and contati == []


def test_i_tentativi_falliti_si_registrano_tutti(disciplinare):
    """Google conta anche le richieste fallite (503): il contatore locale deve fare lo stesso."""
    client = GeminiFinto(json.dumps(scheda_dict()))
    client.tentativi_falliti = ["Gemini: modello sovraccarico (HTTP 503) al tentativo 1",
                                "Gemini: modello sovraccarico (HTTP 503) al tentativo 2"]
    archivio = ArchivioFinto()
    assert esegui(archivio, client, [disciplinare]).stato == "completa"
    assert [c["esito"] for c in archivio.chiamate] == ["errore", "errore", "ok"]


def test_scheda_fatta_dal_modello_di_ripiego_registra_quale(disciplinare):
    class GeminiConRipiego(GeminiFinto):
        def genera(self, istruzioni, testo, schema):
            r = super().genera(istruzioni, testo, schema)
            r.modello = "gemini-3.5-flash-lite"
            return r

    client = GeminiConRipiego(json.dumps(scheda_dict()))
    client.tentativi_falliti = [("gemini-finto", "Gemini gemini-finto: modello sovraccarico (HTTP 503)")]
    archivio = ArchivioFinto()
    esito = esegui(archivio, client, [disciplinare])
    assert esito.stato == "completa" and esito.modello == "gemini-3.5-flash-lite"
    assert archivio.schede[-1]["modello"] == "gemini-3.5-flash-lite"
    assert any("ripiego" in a for a in esito.avvisi)
    assert "Modello: gemini-3.5-flash-lite" in in_markdown(esito)


# ---------------------------------------------------------------- correzioni dopo le schede reali (30/11/2026)

def test_citazione_a_cavallo_con_il_numero_di_pagina_in_testa(tmp_path):
    """Caso reale 771601 capitolato p. 45-46: la frase continua dopo il numero '46' in testa alla pagina."""
    doc = leggi_pdf(scrivi_pdf(tmp_path / "c.pdf", [
        "Art. 36 - Penali\nPer ogni giorno di ritardo e' applicata una penale pari all'1 per mille dell'importo",
        "46\nnetto della prestazione interessata. Il contratto attuativo puo' stabilire altro.",
    ]), lettera="B")
    citazione = "una penale pari all'1 per mille dell'importo netto della prestazione interessata"
    assert cerca_citazione(citazione, doc, 1).stato == "verificata"


def test_requisito_di_punta_riconosciuto_sul_singolo_lotto():
    """Caso reale 771601: 0,40 x lavori E.20 del lotto 1 (2.021.276,89) = 808.510,76, non sul totale dei lotti."""
    s = scheda_dict()
    s["id_opere"] = [
        {"lotto": "1", "codice": "E.20", "categoria": "Edilizia", "destinazione": None, "grado_complessita": None,
         "importo_lavori": 2_021_276.89, "fonte": fonte(1, "x")},
        {"lotto": "2", "codice": "E.20", "categoria": "Edilizia", "destinazione": None, "grado_complessita": None,
         "importo_lavori": 3_450_000.0, "fonte": fonte(1, "x")},
    ]
    s["requisiti"][0]["servizi"] = [{"tipo": "di_punta", "id_opera": "E.20", "coefficiente": 0.4,
                                  "importo_richiesto": 808_510.76, "numero_servizi": 2, "periodo_anni": 10,
                                  "prestazioni_ammesse": None,
                                  "fonte": fonte(2, "x")}]
    k = calcola(SchedaGara.model_validate(s))
    [servizio] = k.servizi_richiesti
    assert servizio.lotto == "1" and servizio.importo_calcolato == 808_510.76
    assert not any("Servizi" in a for a in k.da_verificare)
    s["requisiti"][0]["servizi"][0]["importo_richiesto"] = 999_999.0  # nessun lotto torna: si segnala
    assert any("Servizi di_punta E.20" in a for a in calcola(SchedaGara.model_validate(s)).da_verificare)


def test_riverifica_senza_chiamate(disciplinare):
    from gare.scheda import riverifica

    class ArchivioRiverifica(ArchivioFinto):
        def ultima_scheda(self, bando_id, chiave, versione_prompt=None):
            return {"id": 7, "modello": "gemini-3.6-flash", "scheda": SchedaGara.model_validate(scheda_dict()),
                    "costo": [100, 10, 5, 0.01, 0.009, 3.0]}

        def aggiorna_verifiche(self, scheda_id, calcoli, verifiche):
            self.aggiornata = (scheda_id, len(verifiche))

    archivio = ArchivioRiverifica()
    esito = riverifica(archivio, "800344-2026", [disciplinare])
    assert esito.stato == "completa" and esito.non_verificate == 0 and archivio.aggiornata[0] == 7
    assert esito.modello == "gemini-3.6-flash" and archivio.chiamate == []  # nessuna chiamata registrata



# ---------------------------------------------------------------- scheda_v2 (dopo il collaudo del 30/11/2026)

def lotto_req(lotto, fatturato, servizi=(), unico=None):
    return {"lotto": lotto, "fatturato_globale": dato(fatturato, fonte(1, "x")), "fatturato_periodo": dato(),
            "servizi": list(servizi), "unico_servizio_ammesso": dato(unico, fonte(2, "x") if unico is not None else None),
            "personale": dato()}


def punta(id_opera, coeff, importo):
    return {"tipo": "di_punta", "id_opera": id_opera, "coefficiente": coeff, "importo_richiesto": importo,
            "numero_servizi": 2, "periodo_anni": 10, "prestazioni_ammesse": None, "fonte": fonte(2, "x")}


def test_requisiti_per_lotto_calcolati_sui_lavori_del_lotto():
    """Caso 771601: ogni lotto ha i suoi servizi di punta sugli ID del proprio lotto."""
    s = scheda_dict()
    s["lotti"] = [{"numero": n, "descrizione": None, "cig": dato(), "voci_accessorie": [],
                   "importo_servizio": dato(v, fonte(1, "x"))} for n, v in (("1", 2_180_000.0), ("2", 4_806_000.0))]
    s["id_opere"] = [
        {"lotto": "1", "codice": "E.20", "categoria": "Edilizia", "destinazione": None, "grado_complessita": None,
         "importo_lavori": 2_021_276.89, "fonte": fonte(1, "x")},
        {"lotto": "2", "codice": "E.20", "categoria": "Edilizia", "destinazione": None, "grado_complessita": None,
         "importo_lavori": 3_450_000.0, "fonte": fonte(1, "x")},
    ]
    s["requisiti"] = [lotto_req("1", 551_667.03, [punta("E.20", 0.4, 808_510.76)]),
                      lotto_req("2", 244_200.22, [punta("E.20", 0.4, 1_380_000.0)])]
    k = calcola(SchedaGara.model_validate(s))
    assert [(x.lotto, x.importo_calcolato) for x in k.servizi_richiesti] == [("1", 808_510.76), ("2", 1_380_000.0)]
    assert [(f.lotto, f.importo) for f in k.fatturato_per_lotto] == [("1", 551_667.03), ("2", 244_200.22)]
    assert not any("Servizi" in a or "Requisiti" in a for a in k.da_verificare)


def test_requisiti_di_un_solo_lotto_su_piu_lotti_si_segnalano():
    s = scheda_dict()
    s["lotti"] = [{"numero": n, "descrizione": None, "cig": dato(), "voci_accessorie": [],
                   "importo_servizio": dato(100_000.0, fonte(1, "x"))} for n in ("1", "2")]
    s["requisiti"] = [lotto_req("1", 551_667.03)]
    assert any("solo per il lotto 1" in a for a in calcola(SchedaGara.model_validate(s)).da_verificare)


def test_voci_accessorie_sommate_a_parte():
    """Caso 795324: 255.665,01 di corrispettivi + 5.000 di supporto = 260.665,01 del portale."""
    s = scheda_dict()
    s["lotti"][0]["importo_servizio"] = dato(255_665.01, fonte(1, "x"))
    s["lotti"][0]["voci_accessorie"] = [{"descrizione": "attività di supporto (indagini e rilievi)",
                                         "importo": 5_000.0, "fonte": fonte(1, "x")}]
    k = calcola(SchedaGara.model_validate(s))
    assert k.totale_servizio == 255_665.01 and k.totale_voci_accessorie == 5_000.0
    assert k.totale_con_accessorie == pytest.approx(260_665.01)


def test_termine_relativo_dei_chiarimenti_convertito_dal_codice():
    """Caso 795324: 'almeno 10 giorni prima della scadenza' (21/12) = 11/12; il portale dice 14/12."""
    s = scheda_dict()
    s["scadenze"]["offerta"] = dato("2026-12-21 12:00", fonte(2, "x"))
    s["scadenze"]["chiarimenti_relativo"] = {"giorni_prima_offerta": 10, "fonte": fonte(1, "almeno 10 giorni prima")}
    k = calcola(SchedaGara.model_validate(s))
    assert k.chiarimenti_calcolata == "2026-12-11"
    # se c'è anche una data scritta diversa, si segnala
    s["scadenze"]["chiarimenti"] = dato("2026-12-14", fonte(1, "x"))
    assert any("verificare quale vale" in a for a in calcola(SchedaGara.model_validate(s)).da_verificare)


def test_unico_servizio_ammesso_e_termine_relativo_hanno_la_fonte(disciplinare):
    s = scheda_dict()
    s["requisiti"][0]["unico_servizio_ammesso"] = dato(True, fonte(2, "Offerta tecnica: punti 70"))
    s["scadenze"]["chiarimenti_relativo"] = {"giorni_prima_offerta": 10, "fonte": fonte(2, "Offerta economica: punti 30")}
    campi = {c for c, _, _ in tutte_le_fonti(SchedaGara.model_validate(s))}
    assert "requisiti[0].unico_servizio_ammesso" in campi and "scadenze.chiarimenti_relativo" in campi


def test_scheda_completa_chiude_i_tentativi_falliti_della_stessa_gara(disciplinare):
    archivio = ArchivioFinto()
    for bando in (1, 2, 3):                                     # versione vecchia, versione corrente, altra gara
        archivio.salva_scheda(bando, "k", "m", "scheda_v3", "da_fare", errore="HTTP 503")
    esito = esegui(archivio, GeminiFinto(json.dumps(scheda_dict())), [disciplinare])
    assert esito.stato == "completa"
    assert [s["stato"] for s in archivio.schede] == ["sostituita", "sostituita", "da_fare", "completa"]
    assert [s["errore"] for s in archivio.schede[:2]] == ["HTTP 503", "HTTP 503"]      # restano nello storico


def test_nome_del_file_di_collaudo_con_l_id_della_scheda(disciplinare):
    archivio = ArchivioFinto()
    esito = esegui(archivio, GeminiFinto(json.dumps(scheda_dict())), [disciplinare])
    assert esito.scheda_id == 1 and esito.nome_file == "scheda_800344-2026_1.md"
    di_nuovo = esegui(archivio, GeminiFinto(json.dumps(scheda_dict())), [disciplinare])          # già presente: stesso id
    assert di_nuovo.stato == "gia_presente" and di_nuovo.nome_file == "scheda_800344-2026_1.md"
    assert EsitoScheda("da_fare", 2, "800344-2026").nome_file.startswith("scheda_800344-2026_da_fare_")
