"""Archivio dello studio della DEMO (compito 17, blocco 3, f): documenti FITTIZI in demo/studio (fuori da git).

Nomi «Demo/Esempio/Prova», partite IVA a zeri, PEC .invalid, ogni pagina con la scritta DOCUMENTO FITTIZIO.
I CV esistono SOLO qui: le foto del pannello si fanno con la demo, mai con l'archivio vero.
Niente modello: le proposte sono risposte preparate (con citazioni prese dal testo, quindi verificate dal codice);
alcune sono già confermate, altre restano da decidere per mostrare il flusso. Le date seguono la data della demo.
Si prepara una volta sola: se l'archivio della demo c'è già non si tocca (niente si cancella).
"""
from datetime import date, timedelta
from pathlib import Path

from fpdf import FPDF

from gare.demo import CARTELLA_DEMO, data_demo

CARTELLA_STUDIO_DEMO = CARTELLA_DEMO / "studio" / "v2"      # v2: la visura è dello stesso «Studio Associato Demo» del profilo
MODELLO_DEMO = "risposte preparate della demo (nessun modello)"


def _pdf(titolo: str, righe: list[str]) -> bytes:
    d = FPDF()
    d.set_auto_page_break(True, 18)
    d.add_page()
    d.set_font("Helvetica", "B", 9)
    d.set_text_color(150)
    d.cell(0, 5, "DOCUMENTO FITTIZIO - dati inventati per la demo del gestionale", new_x="LMARGIN", new_y="NEXT")
    d.set_text_color(0)
    d.set_font("Helvetica", "B", 14)
    d.multi_cell(0, 8, titolo, new_x="LMARGIN", new_y="NEXT")
    d.ln(2)
    d.set_font("Helvetica", size=10.5)
    for r in righe:
        d.multi_cell(0, 6, r, new_x="LMARGIN", new_y="NEXT")
    return bytes(d.output())


def _v(valore, citazione):
    return {"valore": valore, "pagina": 1, "citazione": citazione}


def documenti(oggi: date) -> list[dict]:
    """Ogni voce: categoria, nome, testo (righe), risposta preparata, campi da lasciare da decidere."""
    it = lambda g: g.strftime("%d/%m/%Y")                                   # noqa: E731
    durc_fine, polizza_fine = oggi + timedelta(days=6), oggi + timedelta(days=25)
    durc_inizio = durc_fine - timedelta(days=120)
    anno_bilancio = oggi.year - 1
    voci = []

    righe = ["Denominazione: STUDIO ASSOCIATO DEMO INGEGNERIA E ARCHITETTURA", "Forma giuridica: associazione professionale",
             "Codice fiscale e numero di iscrizione: 00000000000", "Partita IVA: 00000000000",
             "Indirizzo sede legale: VIA DELLA DEMO 1 - 00100 CITTA DI PROVA",
             "Domicilio digitale/PEC: studiodemo@pec-prova.invalid",
             "Associato e legale rappresentante: ANNA DEMO"]
    voci.append({"categoria": "visura", "nome": "Visura_FITTIZIA_Studio_Demo.pdf",
                 "titolo": "VISURA ORDINARIA (FITTIZIA)", "righe": righe, "risposta": {
                     "ragione_sociale": _v("STUDIO ASSOCIATO DEMO INGEGNERIA E ARCHITETTURA", righe[0]),
                     "forma_giuridica": _v("associazione professionale", righe[1]),
                     "partita_iva": _v("00000000000", righe[3]), "codice_fiscale": _v("00000000000", righe[2]),
                     "sede": _v("VIA DELLA DEMO 1 - 00100 CITTA DI PROVA", righe[4]),
                     "pec": _v("studiodemo@pec-prova.invalid", righe[5]),
                     "legale_rappresentante": _v("ANNA DEMO", righe[6])}, "da_decidere": []})

    for nome, titolo, laurea, abilitazione, albo, numero, file in (
            ("Anna Demo", "Ingegnere civile", 2008, 2009, "Ordine degli Ingegneri della Provincia di Prova", "A-0001",
             "CV_FITTIZIO_Anna_Demo.pdf"),
            ("Luca Esempio", "Architetto", 2012, 2013, "Ordine degli Architetti PPC della Provincia di Prova", "B-0002",
             "CV_FITTIZIO_Luca_Esempio.pdf"),
            ("Sara Prova", "Geologa", oggi.year - 4, oggi.year - 3, "Ordine dei Geologi della Regione di Prova", "G-0003",
             "CV_FITTIZIO_Sara_Prova.pdf")):
        righe = [f"Nome: {nome}", f"Titolo professionale: {titolo}", f"{laurea} - Laurea magistrale (Universita di Prova)",
                 f"{abilitazione} - Abilitazione all'esercizio della professione",
                 f"Iscrizione: {albo}, n. {numero} dal 01/03/{abilitazione}",
                 "Esperienze: progettazione e direzione lavori di opere pubbliche (esempi fittizi)."]
        voci.append({"categoria": "cv", "nome": file, "titolo": "CURRICULUM VITAE (FITTIZIO)", "righe": righe,
                     "risposta": {"nome": _v(nome, righe[0]), "titolo": _v(titolo, righe[1]),
                                  "anno_laurea": _v(str(laurea), righe[2]),
                                  "anno_abilitazione": _v(str(abilitazione), righe[3]),
                                  "albo": _v(albo, righe[4]), "numero_iscrizione": _v(numero, righe[4]),
                                  "data_iscrizione": _v(f"01/03/{abilitazione}", righe[4])},
                     "da_decidere": ["titolo", "anno_abilitazione"] if nome == "Luca Esempio" else []})

    righe = ["Committente: Comune Fittizio di Esempio",
             "Oggetto: Progettazione esecutiva e direzione lavori della scuola di prova (FITTIZIA)",
             f"Data di ultimazione: 30/06/{oggi.year - 1}",
             "Prestazioni: progettazione esecutiva, direzione lavori",
             "Opere: E.08 e S.03", "Importo complessivo dei lavori: euro 1.250.000,00"]
    voci.append({"categoria": "certificati", "nome": "Certificato_FITTIZIO_scuola.pdf",
                 "titolo": "CERTIFICATO DI BUONA ESECUZIONE (FITTIZIO)", "righe": righe, "risposta": {
                     "committente": _v("Comune Fittizio di Esempio", righe[0]),
                     "descrizione": _v("Progettazione esecutiva e direzione lavori della scuola di prova (FITTIZIA)", righe[1]),
                     "data_fine": _v(f"30/06/{oggi.year - 1}", righe[2]),
                     "prestazioni": _v(["progettazione esecutiva", "direzione lavori"], righe[3]),
                     "quota": _v(None, None),
                     "lavori": _v([{"id_opera": "E.08", "importo": None}, {"id_opera": "S.03", "importo": None}], righe[4]),
                     "importo_lavori": _v("1.250.000,00", righe[5])}, "da_decidere": []})

    righe = ["Compagnia: Assicurazioni Fittizie di Prova S.p.A.", "Polizza n. DEMO-0001",
             "Massimale per sinistro: euro 1.500.000,00", f"Scadenza: {it(polizza_fine)}"]
    voci.append({"categoria": "polizze", "nome": "Polizza_RC_FITTIZIA.pdf", "titolo": "POLIZZA RC PROFESSIONALE (FITTIZIA)",
                 "righe": righe, "risposta": {
                     "compagnia": _v("Assicurazioni Fittizie di Prova S.p.A.", righe[0]),
                     "numero": _v("DEMO-0001", righe[1]), "massimale": _v("1.500.000,00", righe[2]),
                     "scadenza": _v(it(polizza_fine), righe[3])}, "da_decidere": []})

    righe = [f"Data richiesta: {it(durc_inizio)}", f"Scadenza validita: {it(durc_fine)}",
             "Esito: RISULTA REGOLARE (documento fittizio, non valido per alcun uso)"]
    voci.append({"categoria": "durc", "nome": "DURC_FITTIZIO.pdf", "titolo": "DURC ON LINE (FITTIZIO)", "righe": righe,
                 "risposta": {"data_emissione": _v(it(durc_inizio), righe[0]), "scadenza": _v(it(durc_fine), righe[1]),
                              "esito": _v("regolare", righe[2])}, "da_decidere": []})

    righe = [f"Esercizio: {anno_bilancio}", "Ricavi delle prestazioni di ingegneria: euro 480.000,00"]
    voci.append({"categoria": "bilanci", "nome": f"Bilancio_FITTIZIO_{anno_bilancio}.pdf",
                 "titolo": "BILANCIO D'ESERCIZIO (FITTIZIO)", "righe": righe, "risposta": {
                     "anno": _v(str(anno_bilancio), righe[0]), "fatturato": _v("480.000,00", righe[1])},
                 "da_decidere": ["fatturato"]})
    return voci


class _RispostePreparate:
    modello = MODELLO_DEMO

    def __init__(self, risposta: dict):
        self.risposta = risposta

    def estrai(self, categoria, testo):
        return self.risposta, {}


def prepara(radice: Path = CARTELLA_STUDIO_DEMO, oggi: date | None = None) -> str:
    from gare.studio.archivio import ArchivioStudio
    from gare.studio.estrazione import Estrattore
    from gare.studio.scadenze import Scadenziario

    if (radice / "indice.db").exists():
        return f"Archivio dello studio della demo già pronto in {radice}"
    oggi = oggi or data_demo()
    archivio = ArchivioStudio(radice, embedder=None)            # demo: niente LM Studio, ricerca per parole
    for voce in documenti(oggi):
        esito = archivio.carica(voce["categoria"], _pdf(voce["titolo"], voce["righe"]), voce["nome"])
        doc = esito.salvati[0]["id"]
        e = Estrattore(archivio.indice, _RispostePreparate(voce["risposta"]))
        e.estrai(doc)
        for c in e.campi(doc)["campi"]:
            if c["valore"] is not None and c["campo"] not in voce["da_decidere"]:
                e.decidi(c["proposta_id"], "confermata", "Demo")
    sc = Scadenziario(Estrattore(archivio.indice))
    sc.aggiungi("iscrizione", "Iscrizione all'elenco dei professionisti del Comune Fittizio",
                (oggi + timedelta(days=45)).isoformat(), "Demo")
    sc.aggiungi("visura", "Visura camerale da rifare (data della visura + 6 mesi)", (oggi + timedelta(days=150)).isoformat(),
                "Demo")
    # Gli orari reali di preparazione non devono comparire: tutto alle 09:00 del giorno della demo.
    ora = f"{oggi.isoformat()}T09:00:00"
    conn = archivio.indice.conn
    with conn:
        conn.execute("UPDATE documenti SET caricato = ?", (ora,))
        conn.execute("UPDATE estrazioni SET creato = ?", (ora,))
        conn.execute("UPDATE decisioni_campi SET quando = ?", (ora,))
        conn.execute("UPDATE scadenze_manuali SET creata = ?", (ora,))
    n = len(archivio.indice.documenti())
    return f"Archivio dello studio della demo: {n} documenti fittizi in {radice}"
