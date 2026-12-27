"""4b: DGUE, parti II-VI (traccia in DOCX; l'XML ESPD è uno sviluppo futuro). I dati vengono dalle fonti confermate; le
dichiarazioni sui motivi di esclusione non sono mai presunte."""
from gare.redazione.contesto import Contesto, data_it, euro, fonte, valore
from gare.redazione.documento import Bozza
from gare.redazione.domanda import PROFILO, dati_gara, dati_operatore, documento_studio, nuova

TRACCIA = "Traccia interna: per l'invio compilare il DGUE della piattaforma o il modulo della stazione appaltante."

PENALI = ["Partecipazione a un'organizzazione criminale", "Corruzione", "Frode", "Reati terroristici o connessi",
          "Riciclaggio o finanziamento del terrorismo", "Lavoro minorile e altre forme di tratta di esseri umani"]
IMPOSTE = ["Violazioni degli obblighi di pagamento di imposte o tasse", "Violazioni degli obblighi di pagamento di contributi previdenziali"]
PROFESSIONALI = ["Violazioni in materia di ambiente, lavoro o diritto sociale", "Fallimento, insolvenza, liquidazione o concordato",
                 "Gravi illeciti professionali", "Accordi con altri operatori per falsare la concorrenza",
                 "Conflitto di interessi per la partecipazione alla gara", "Consulenza prestata nella preparazione della gara",
                 "Risoluzione anticipata, danni o sanzioni in appalti precedenti", "False dichiarazioni o informazioni non fornite"]
NAZIONALI = ["Decadenza, sospensione, divieto o tentativo di infiltrazione mafiosa",
             "Sanzione interdittiva o divieto di contrattare con la pubblica amministrazione",
             "Iscrizione nel casellario ANAC per false dichiarazioni", "Violazione del divieto di intestazione fiduciaria",
             "Mancato rispetto delle norme sul lavoro dei disabili (legge 68/1999)",
             "Omessa denuncia di concussione o estorsione", "Collegamento o controllo con altri partecipanti alla gara",
             "Rapporti con ex dipendenti della stazione appaltante (pantouflage)"]


def _requisiti(b: Bozza, c: Contesto) -> None:
    """Quello che chiede il disciplinare, da confrontare con i dati dello studio: l'esito non si dichiara da solo."""
    for r in c.scheda.get("requisiti") or []:
        lotto = f"lotto {r['lotto']}: " if r.get("lotto") else ""
        righe = [[f"{lotto}fatturato globale", euro(valore(r.get("fatturato_globale"))), fonte(r.get("fatturato_globale"))]
                 ] if valore(r.get("fatturato_globale")) else []
        if valore(r.get("personale")):
            righe.append([f"{lotto}personale", valore(r["personale"]), fonte(r["personale"])])
        for s in r.get("servizi") or []:
            anni = f", ultimi {s['periodo_anni']} anni" if s.get("periodo_anni") else ""
            righe.append([f"{lotto}servizi {str(s.get('tipo') or '').replace('_', ' ')} {s.get('id_opera') or ''}{anni}",
                          euro(s.get("importo_richiesto")) or "importo non indicato", fonte(s)])
        if righe:
            b.nota("Che cosa chiede il disciplinare:")
            b.tabella(["Requisito", "Richiesto", "Da dove viene"], righe)


def dgue(c: Contesto) -> bytes:
    b = nuova(c, "DGUE - parti II-VI", TRACCIA)
    b.nota("Le risposte sui motivi di esclusione non sono compilate: le dà il dichiarante, che ne è responsabile.")
    b.titolo("La gara")
    dati_gara(b, c)

    b.titolo("Parte II - Informazioni sull'operatore economico")
    b.titolo("A. Operatore economico", 2)
    dati_operatore(b, c)
    b.dichiarazioni("Parte II A", ["Micro, piccola o media impresa", "Partecipa insieme ad altri operatori (raggruppamento, consorzio)",
                                   "Iscritto in elenchi ufficiali o in possesso di certificazione equivalente"])
    b.titolo("B. Rappresentanti", 2)
    b.campi("Rappresentante", [c.anagrafica("legale_rappresentante"), ("Data e luogo di nascita", None, ""),
                               ("Posizione e poteri", None, "")])
    b.titolo("C. Affidamento sulle capacità di altri soggetti (avvalimento)", 2)
    b.dichiarazioni("Parte II C", ["Fa affidamento sulle capacità di altri soggetti (quali: ________________)"])
    b.titolo("D. Subappaltatori", 2)
    b.dichiarazioni("Parte II D", ["Intende subappaltare parte del contratto (quali prestazioni e quota: ________________)"])

    b.titolo("Parte III - Motivi di esclusione")
    b.nota("Per ogni «Sì» servono i dettagli e le eventuali misure di self-cleaning.")
    for titolo, righe in (("A. Condanne penali", PENALI), ("B. Imposte e contributi", IMPOSTE),
                          ("C. Insolvenza, conflitto di interessi, illeciti professionali", PROFESSIONALI),
                          ("D. Motivi previsti solo dalla legislazione nazionale", NAZIONALI)):
        b.titolo(titolo, 2)
        b.dichiarazioni(f"Parte III {titolo[0]}", righe)
        if titolo[0] == "B" and c.studio.durc:
            d = c.studio.durc
            b.nota(f"Promemoria: in archivio c'è «{d['documento']}», esito {d.get('esito') or 'non confermato'}, valido fino al "
                   f"{data_it(d['scadenza'])}. Non sostituisce la dichiarazione.")

    b.titolo("Parte IV - Criteri di selezione")
    _requisiti(b, c)
    b.titolo("A. Idoneità", 2)
    organico = c.studio.organico
    b.campi("Idoneità", [("Iscrizione ad albi professionali", ", ".join(organico.get("albi") or []), PROFILO),
                         ("Iscrizione alla Camera di commercio (numero e data)", None, ""),
                         ("Abilitazioni", ", ".join(organico.get("abilitazioni") or []), PROFILO)])
    b.titolo("B. Capacità economica e finanziaria", 2)
    fatturato = sorted(c.studio.fatturato, key=lambda x: -x["anno"])
    b.campi("Capacità economica", [(f"Fatturato {x['anno']}", euro(x["importo"]), PROFILO) for x in fatturato]
            or [("Fatturato degli ultimi esercizi", None, "")])
    documento_studio(b, "Polizza professionale", c.studio.polizza,
                     [("Copertura assicurativa: massimale", "massimale", euro), ("Scadenza della polizza", "scadenza", data_it)])
    b.titolo("C. Capacità tecniche e professionali", 2)
    if c.studio.servizi:
        b.tabella(["ID opera", "Servizio e committente", "Anno", "Importo lavori", "Quota"],
                  [[s["id_opera"], f"{s['descrizione']} - {s['committente']}", s["anno"], euro(s["importo_lavori"]),
                    f"{s['quota'] * 100:g}%"] for s in c.studio.servizi])
        b.nota(f"Servizi dal {PROFILO}: l'importo è quello dei lavori, la quota è quella dello studio.")
        b.segnala("Parte IV C: scegliere i servizi da dichiarare e verificare importi, periodo e quote sui certificati")
    else:
        b.campi("Capacità tecniche", [("Servizi svolti", None, "")])
    persone = [(n.capitalize(), organico.get(n)) for n in ("ingegneri", "architetti", "geologi", "geometri", "giovani_professionisti")]
    b.campi("Organico", [(n.replace("_", " "), v, PROFILO) for n, v in persone])
    b.titolo("D. Certificazioni di qualità e ambientali", 2)
    b.dichiarazioni("Parte IV D", ["Certificazione di qualità (quale: ________________)", "Certificazione ambientale (quale: ________________)"])

    b.titolo("Parte V - Riduzione del numero di candidati")
    procedura = str(valore(c.s("procedura")) or "").lower()
    if "aperta" in procedura:
        b.testo("Non si compila: la scheda indica una procedura aperta. Controllare sul disciplinare.")
    else:
        b.dichiarazioni("Parte V", ["Soddisfa i criteri per limitare il numero di candidati"])

    b.titolo("Parte VI - Dichiarazioni finali")
    b.dichiarazioni("Parte VI", ["Le informazioni delle parti da II a V sono veritiere e corrette",
                                 "È in grado di produrre i certificati e le altre prove documentali richieste",
                                 "Autorizza la stazione appaltante ad accedere ai documenti complementari"])
    b.firma()
    return b.byte()
