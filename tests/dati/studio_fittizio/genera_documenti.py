"""Prova di qualità del blocco 3: cinque documenti aziendali FITTIZI con impaginazione realistica (intestazioni,
tabelle, timbri come testo, numeri e date che fanno da distrattori). I valori attesi sono in ATTESI, scritti a mano.
Tutti i dati sono inventati: nomi «Prova/Esempio/Demo», partite IVA a zeri, PEC su dominio .invalid.
Usato dal test di regressione del 4B (tests/test_compito17_estrazione.py), che genera i PDF in una cartella
temporanea. A mano: python tests/dati/studio_fittizio/genera_documenti.py <cartella di uscita>"""
import json
import sys
from pathlib import Path

from fpdf import FPDF

# Carattere con le lettere accentate: DejaVu Sans o Arial, se ci sono sul PC (si leggono soltanto).
CARATTERI = [(Path("C:/Windows/Fonts/DejaVuSans.ttf"), Path("C:/Windows/Fonts/DejaVuSans-Bold.ttf")),
             (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf")),
             (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
              Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))]
CARATTERE = next(((n, b) for n, b in CARATTERI if n.exists() and b.exists()), None)


class Doc(FPDF):
    def __init__(self, testata: str):
        super().__init__(format="A4")
        self.testata = testata
        self.add_font("t", "", str(CARATTERE[0]))
        self.add_font("t", "B", str(CARATTERE[1]))
        self.set_auto_page_break(True, 20)
        self.set_margins(18, 18, 18)

    def header(self):
        self.set_font("t", "", 7.5)
        self.set_text_color(120)
        self.cell(0, 4, self.testata, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        with self.rotation(35, 105, 160):
            self.set_font("t", "B", 44)
            self.set_text_color(225)
            self.text(28, 175, "DOCUMENTO FITTIZIO")
            self.set_text_color(0)
        self.ln(3)

    def footer(self):
        self.set_y(-14)
        self.set_font("t", "", 7.5)
        self.set_text_color(120)
        self.cell(0, 4, f"DOCUMENTO FITTIZIO per prove del software - pagina {self.page_no()} di {{nb}}", align="C")
        self.set_text_color(0)

    def titolo(self, t, dim=13):
        self.set_font("t", "B", dim)
        self.multi_cell(0, 7, t, new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def par(self, t, dim=9.5):
        self.set_font("t", "", dim)
        self.multi_cell(0, 5, t, new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def tabella(self, righe, larghezze, intestazione=True, dim=8.5):
        self.set_font("t", "", dim)
        with self.table(col_widths=larghezze, text_align="LEFT", first_row_as_headings=intestazione,
                        line_height=4.6) as t:
            for r in righe:
                riga = t.row()
                for c in r:
                    riga.cell(c)
        self.ln(3)

    def timbro(self, righe):
        self.set_font("t", "B", 8)
        x, y = self.get_x() + 110, self.get_y()
        self.rect(x, y, 60, 6 + 4.2 * len(righe))
        self.set_xy(x + 2, y + 2)
        for r in righe:
            self.cell(56, 4.2, r, align="C", new_x="LEFT", new_y="NEXT")
        self.set_xy(self.l_margin, y + 10 + 4.2 * len(righe))


def visura(p: Path):
    d = Doc("Registro Imprese - Archivio ufficiale della CCIAA di PROVA - Visura ordinaria società di capitale")
    d.alias_nb_pages()
    d.add_page()
    d.titolo("VISURA ORDINARIA SOCIETÀ DI CAPITALE", 14)
    d.par("DEMO INGEGNERIA S.R.L. - SOCIETÀ DI INGEGNERIA\nDATI ANAGRAFICI\nIndirizzo Sede legale: ROMA (RM) VIA DI PROVA 12 CAP 00100\n"
          "Domicilio digitale/PEC: demoingegneria@pec-prova.invalid\nNumero REA: RM - 0000001\n"
          "Codice fiscale e n.iscr. al Registro Imprese: 00000000001\nPartita IVA: 00000000001\n"
          "Forma giuridica: società a responsabilità limitata\nData atto di costituzione: 02/03/2011\n"
          "Data iscrizione: 15/03/2011\nData ultimo protocollo: 18/09/2026\nCapitale sociale: euro 20.000,00 interamente versato")
    d.titolo("Indice", 11)
    d.tabella([["Sezione", "Pagina"], ["1 Sede", "2"], ["2 Informazioni da statuto/atto costitutivo", "2"],
               ["3 Capitale e strumenti finanziari", "2"], ["4 Soci e titolari di diritti su azioni e quote", "3"],
               ["5 Amministratori", "3"], ["6 Attività, albi ruoli e licenze", "3"]], (130, 40))
    d.add_page()
    d.titolo("1 Sede", 11)
    d.tabella([["Indirizzo Sede legale", "ROMA (RM) VIA DI PROVA 12 CAP 00100"],
               ["Domicilio digitale/PEC", "demoingegneria@pec-prova.invalid"],
               ["Partita IVA", "00000000001"], ["Numero repertorio economico amministrativo (REA)", "RM - 0000001"],
               ["Codice ATECO", "71.12.10 - Attività degli studi di ingegneria"]], (70, 100), intestazione=False)
    d.titolo("2 Informazioni da statuto/atto costitutivo", 11)
    d.par("Estremi di costituzione: data iscrizione 15/03/2011, notaio FITTIZIO Carlo, repertorio n. 0000/000.\n"
          "Durata della società: data termine 31/12/2060.\nOggetto sociale: la società ha per oggetto l'esercizio di "
          "attività di progettazione, direzione dei lavori, collaudi, studi di fattibilità e prestazioni connesse ai sensi "
          "della normativa sui servizi di architettura e ingegneria.")
    d.titolo("3 Capitale e strumenti finanziari", 11)
    d.tabella([["Capitale sociale in Euro", "Deliberato: 20.000,00 Sottoscritto: 20.000,00 Versato: 20.000,00"],
               ["Conferimenti in denaro", ""]], (70, 100), intestazione=False)
    d.add_page()
    d.titolo("4 Soci e titolari di diritti su azioni e quote", 11)
    d.tabella([["Socio", "Codice fiscale", "Quota"], ["PROVA MARIO", "PRVMRA00A01H501X", "10.000,00 (50%)"],
               ["ESEMPIO GIULIA", "SMPGLI00A41H501Y", "10.000,00 (50%)"]], (60, 60, 50))
    d.titolo("5 Amministratori", 11)
    d.tabella([["Carica", "Nominativo", "Data nomina"], ["Amministratore unico - Legale rappresentante", "PROVA MARIO", "15/03/2011"],
               ["Direttore tecnico", "ESEMPIO GIULIA", "01/04/2014"]], (75, 55, 40))
    d.titolo("6 Attività, albi ruoli e licenze", 11)
    d.par("Data d'inizio dell'attività dell'impresa: 01/04/2011\nAttività prevalente: studi di ingegneria.")
    d.timbro(["CCIAA DI PROVA", "Documento n. T 000000000", "estratto dal Registro Imprese", "il 18/09/2026"])
    d.output(p)
    return {"ragione_sociale": "DEMO INGEGNERIA S.R.L.", "forma_giuridica": "società a responsabilità limitata",
            "partita_iva": "00000000001", "codice_fiscale": "00000000001",
            "sede": "Via di Prova 12, 00100 Roma (RM)", "pec": "demoingegneria@pec-prova.invalid",
            "legale_rappresentante": "Mario Prova"}


def cv(p: Path):
    d = Doc("Curriculum vitae in formato europeo - documento FITTIZIO")
    d.alias_nb_pages()
    d.add_page()
    d.titolo("CURRICULUM VITAE", 15)
    d.tabella([["Nome", "GIULIA ESEMPIO"], ["Indirizzo", "Via dell'Esempio 3, 00100 Roma"],
               ["E-mail", "giulia.esempio@esempio.invalid"], ["Nazionalità", "Italiana"], ["Data di nascita", "01/01/1987"]],
              (45, 125), intestazione=False)
    d.titolo("ESPERIENZA LAVORATIVA", 11)
    d.tabella([["Date", "Datore di lavoro", "Ruolo"],
               ["04/2014 - oggi", "DEMO INGEGNERIA S.R.L.", "Direttore tecnico, progettista strutturale"],
               ["09/2012 - 03/2014", "Studio Tecnico Fittizio", "Collaboratrice alla progettazione"],
               ["2011", "Comune di Esempio - tirocinio", "Ufficio lavori pubblici"]], (35, 60, 75))
    d.par("Progettazione strutturale di edifici scolastici e sanitari (ID opere E.08, E.10, S.03). Direzione dei lavori "
          "di interventi di adeguamento sismico per importi di lavori fino a 3.000.000 di euro. Coordinamento della "
          "sicurezza in fase di progettazione ed esecuzione.")
    d.titolo("ISTRUZIONE E FORMAZIONE", 11)
    d.tabella([["Date", "Titolo", "Istituto"],
               ["2006 - 2012", "Laurea magistrale in Ingegneria civile (LM-23), 110/110", "Università degli Studi di Prova"],
               ["2013", "Abilitazione all'esercizio della professione di ingegnere (sezione A), II sessione",
                "Università degli Studi di Prova"],
               ["2015", "Corso di coordinatore per la sicurezza (120 ore, D.Lgs. 81/2008)", "Ente di formazione Esempio"]],
              (25, 95, 50))
    d.add_page()
    d.titolo("ISCRIZIONI AD ALBI PROFESSIONALI", 11)
    d.par("Iscritta all'Ordine degli Ingegneri della Provincia di Prova, sezione A, settore civile e ambientale, "
          "con il n. A-0000 dal 10/02/2014.")
    d.titolo("CAPACITÀ E COMPETENZE PERSONALI", 11)
    d.tabella([["Lingua", "Comprensione", "Parlato", "Scritto"], ["Inglese", "B2", "B2", "B1"], ["Francese", "A2", "A2", "A1"]],
              (40, 45, 45, 40))
    d.par("Software: programmi di calcolo strutturale, BIM, computo metrico. Patente B.")
    d.par("Autorizzo il trattamento dei dati personali contenuti nel presente curriculum ai sensi del Regolamento UE 2016/679.\n"
          "Roma, 12/05/2026                                                        Firma: Giulia Esempio")
    d.output(p)
    return {"nome": "Giulia Esempio", "titolo": "Ingegnere civile", "anno_laurea": "2012", "anno_abilitazione": "2013",
            "albo": "Ordine degli Ingegneri della Provincia di Prova", "numero_iscrizione": "A-0000",
            "data_iscrizione": "10/02/2014"}


def certificato(p: Path):
    d = Doc("COMUNE DI ESEMPIO - Area Lavori Pubblici - Protocollo n. 0000/2025 del 20/06/2025")
    d.alias_nb_pages()
    d.add_page()
    d.titolo("CERTIFICATO DI BUONA ESECUZIONE DEI SERVIZI DI INGEGNERIA E ARCHITETTURA", 12.5)
    d.par("(rilasciato ai fini della partecipazione a procedure di affidamento di servizi attinenti all'architettura e "
          "all'ingegneria)")
    d.par("IL RESPONSABILE UNICO DEL PROGETTO\nVisti gli atti d'ufficio, CERTIFICA che il raggruppamento temporaneo di "
          "professionisti costituito da DEMO INGEGNERIA S.R.L. (mandataria, quota di esecuzione 60%) e STUDIO TECNICO "
          "FITTIZIO (mandante, quota 40%) ha eseguito per conto di questa Amministrazione i seguenti servizi:")
    d.tabella([["Oggetto", "Progettazione definitiva ed esecutiva e direzione dei lavori per l'adeguamento sismico e "
                "l'efficientamento energetico della scuola primaria «Esempio» - CUP X00X00000000000"],
               ["Committente", "Comune di Esempio"], ["Contratto", "Rep. n. 000 del 14/01/2021"],
               ["Prestazioni", "progettazione definitiva, progettazione esecutiva, direzione dei lavori"],
               ["Data di inizio", "01/02/2021"], ["Data di ultimazione", "30/04/2024"],
               ["Collaudo / CRE", "certificato di regolare esecuzione approvato il 15/10/2024"]], (40, 130), intestazione=False)
    d.titolo("Importo dei lavori per classi e categorie (DM 17/06/2016)", 10.5)
    d.tabella([["ID opera", "Descrizione", "Importo lavori (euro)"],
               ["E.08", "Sanità, istruzione, ricerca - edifici scolastici", "1.234.567,89"],
               ["S.03", "Strutture o parti di strutture in cemento armato", "480.000,00"],
               ["IA.02", "Impianti di riscaldamento, condizionamento", "210.000,00"],
               ["", "TOTALE", "1.924.567,89"]], (25, 105, 40))
    d.par("Corrispettivo complessivo delle prestazioni professionali: euro 198.450,00 oltre oneri e IVA.\n"
          "I servizi sono stati eseguiti regolarmente e con buon esito. Non sono state applicate penali.")
    d.par("Esempio, 20/06/2025")
    d.timbro(["COMUNE DI ESEMPIO", "IL RUP", "Ing. Fittizio Rossi", "(firmato digitalmente)"])
    d.output(p)
    return {"committente": "Comune di Esempio",
            "descrizione": "Progettazione definitiva ed esecutiva e direzione dei lavori per l'adeguamento sismico e "
                           "l'efficientamento energetico della scuola primaria «Esempio»",
            "data_fine": "30/04/2024", "importo_lavori": "1.924.567,89",
            "prestazioni": ["progettazione definitiva", "progettazione esecutiva", "direzione dei lavori"],
            "quota": "60%", "id_opere": ["E.08", "S.03", "IA.02"]}


def polizza(p: Path):
    d = Doc("ASSICURAZIONI DI PROVA S.p.A. - Polizza di Responsabilità Civile Professionale - Scheda di polizza")
    d.alias_nb_pages()
    d.add_page()
    d.titolo("SCHEDA DI POLIZZA - RESPONSABILITÀ CIVILE PROFESSIONALE", 13)
    d.tabella([["Polizza n.", "RCP/000/0001"], ["Sostituisce la polizza n.", "RCP/000/0000"],
               ["Contraente / Assicurato", "DEMO INGEGNERIA S.R.L. - P.IVA 00000000001"],
               ["Attività assicurata", "Società di ingegneria - servizi di architettura e ingegneria"],
               ["Effetto", "dalle ore 24 del 31/12/2025"], ["Scadenza", "alle ore 24 del 31/12/2026"],
               ["Frazionamento", "annuale - tacito rinnovo: NO"]], (60, 110), intestazione=False)
    d.titolo("Massimali e franchigie", 11)
    d.tabella([["Garanzia", "Massimale (euro)", "Franchigia"],
               ["Responsabilità civile professionale - per sinistro", "2.500.000,00", "5.000,00"],
               ["Responsabilità civile professionale - aggregato annuo", "5.000.000,00", "-"],
               ["Perdite patrimoniali", "1.000.000,00", "10% min. 2.500,00"]], (85, 45, 40))
    d.titolo("Premio", 11)
    d.tabella([["", "Imponibile", "Imposte", "Totale"], ["Premio annuo", "3.200,00", "713,60", "3.913,60"]], (50, 40, 40, 40))
    d.par("Retroattività: 5 anni. Postuma: 2 anni. Le condizioni di assicurazione sono quelle del fascicolo informativo "
          "mod. FITTIZIO 01/2025, che il Contraente dichiara di aver ricevuto.")
    d.timbro(["ASSICURAZIONI DI PROVA S.p.A.", "Agenzia di Esempio cod. 000", "emessa il 22/12/2025"])
    d.output(p)
    return {"compagnia": "Assicurazioni di Prova S.p.A.", "numero": "RCP/000/0001", "massimale": "2.500.000,00",
            "scadenza": "31/12/2026"}


def durc(p: Path):
    d = Doc("Durc On Line - documento unico di regolarità contributiva (FITTIZIO)")
    d.alias_nb_pages()
    d.add_page()
    d.titolo("Durc On Line", 15)
    d.tabella([["Numero Protocollo", "INAIL_00000000"], ["Data richiesta", "01/10/2026"],
               ["Scadenza validità", "29/01/2027"]], (60, 110), intestazione=False)
    d.tabella([["Denominazione/ragione sociale", "DEMO INGEGNERIA S.R.L."], ["Codice fiscale", "00000000001"],
               ["Sede legale", "VIA DI PROVA 12 00100 ROMA (RM)"]], (60, 110), intestazione=False)
    d.par("Con il presente Documento si dichiara che il soggetto sopra identificato RISULTA REGOLARE nei confronti di\n"
          "I.N.P.S.\nI.N.A.I.L.\nCASSA NAZIONALE FITTIZIA PREVIDENZA INGEGNERI E ARCHITETTI")
    d.par("Il Documento ha validità di 120 giorni dalla data della richiesta e si riferisce alla risultanza, alla stessa "
          "data, dell'interrogazione degli archivi dell'INPS, dell'INAIL e della Cassa.\nRiferimenti normativi: art. 4 "
          "del DL 34/2014 (esempio). Codici delle sedi: INPS 0000 - INAIL 00000.")
    d.timbro(["DOCUMENTO FITTIZIO", "non valido per alcun uso"])
    d.output(p)
    return {"data_emissione": "01/10/2026", "scadenza": "29/01/2027", "esito": "regolare"}


DOCUMENTI = [("visura", visura), ("cv", cv), ("certificato", certificato), ("polizza", polizza), ("durc", durc)]


def genera(out: Path) -> dict:
    """Scrive i 5 PDF in «out» e restituisce i valori attesi (gli stessi di attesi.json)."""
    out.mkdir(parents=True, exist_ok=True)
    return {nome: f(out / f"FITTIZIO_{nome}.pdf") for nome, f in DOCUMENTI}


if __name__ == "__main__":
    out = Path(sys.argv[1])
    attesi = genera(out)
    (out / "attesi.json").write_text(json.dumps(attesi, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ok", sorted(p.name for p in out.iterdir()))
