"""4a: domanda di partecipazione e dichiarazioni integrative. Il modello è nostro (traccia interna)."""
from gare.redazione.contesto import Contesto, data_it, euro, fonte, valore
from gare.redazione.documento import Bozza

TRACCIA = "Traccia interna: per l'invio usare il modulo della stazione appaltante."
PROFILO, ARCHIVIO = "profilo dello studio", "campi confermati dell'archivio"


def nuova(c: Contesto, titolo: str, traccia: str = TRACCIA) -> Bozza:
    """La bozza con le segnalazioni comuni a tutti i documenti."""
    b = Bozza(titolo, c.gara, traccia, c.quando, c.demo)
    for a in c.studio.avvisi:
        b.segnala(a)
    offerta = str(valore(c.s("scadenze", "offerta")) or c.gara.get("scadenza") or "")[:10]
    for nome, d in (("La polizza", c.studio.polizza), ("Il DURC", c.studio.durc)):
        if d and c.quando.date().isoformat() <= d["scadenza"] < offerta:
            b.segnala(f"{nome} scade il {data_it(d['scadenza'])}, prima dell'offerta ({data_it(offerta)}): rinnovare")
    if c.ridotta:
        b.segnala("La scheda della gara è di qualità ridotta: controllare ogni dato sul disciplinare")
    if c.non_verificate:
        b.segnala(f"Nella scheda ci sono citazioni non verificate ({c.non_verificate}): controllare pagine e valori sul disciplinare")
    return b


def dati_gara(b: Bozza, c: Contesto) -> None:
    cig = [(f"CIG lotto {l.get('numero')}" if len(c.scheda.get("lotti") or []) > 1 else "CIG",
            valore(l.get("cig")), fonte(l.get("cig"))) for l in c.scheda.get("lotti") or []]
    scadenza = c.riga("Scadenza dell'offerta", "scadenze", "offerta", forma=data_it)
    if not scadenza[1] and c.gara.get("scadenza"):
        scadenza = ("Scadenza dell'offerta", data_it(c.gara["scadenza"]), "avviso TED")
    b.campi("Gara", [("Avviso TED", c.gara["id_fonte"], "avviso TED"),
                     c.riga("Oggetto", "oggetto") if valore(c.s("oggetto")) else ("Oggetto", c.gara["titolo"], "avviso TED"),
                     c.riga("Stazione appaltante", "stazione_appaltante") if valore(c.s("stazione_appaltante"))
                     else ("Stazione appaltante", c.gara["stazione"], "avviso TED"),
                     *(cig or [("CIG", None, "")]), c.riga("CUP", "cup"), c.riga("Procedura", "procedura"), scadenza])
    if len(c.scheda.get("lotti") or []) > 1:
        b.segnala("Gara a più lotti: indicare per quali lotti si partecipa")


def dati_operatore(b: Bozza, c: Contesto) -> None:
    b.campi("Studio", [c.anagrafica(k) for k in ("ragione_sociale", "forma_giuridica", "codice_fiscale", "partita_iva",
                                                 "sede", "pec", "legale_rappresentante")])


def gruppo_di_lavoro(b: Bozza, c: Contesto) -> None:
    righe = []
    for p in c.studio.persone:
        iscrizione = " ".join(x for x in (p["albo"], f"n. {p['numero_iscrizione']}" if p["numero_iscrizione"] else "") if x)
        righe.append([p["nome"], p["titolo"], iscrizione, ""])
        if not (p["nome"] and p["titolo"] and iscrizione):
            b.segnala(f"Gruppo di lavoro: dati incompleti in «{p['documento']}»")
    if righe:
        b.nota(f"Persone dai CV confermati ({ARCHIVIO}). Il ruolo nella gara lo assegna la persona.")
        b.tabella(["Nome", "Titolo", "Albo e numero", "Ruolo nella gara"], righe)
        b.segnala("Gruppo di lavoro: confermare chi partecipa e assegnare i ruoli")
    else:
        b.campi("Gruppo di lavoro", [("Professionisti e ruoli", None, "")])


def documento_studio(b: Bozza, titolo: str, d: dict | None, campi: list[tuple]) -> None:
    dove = f"campi confermati di «{d['documento']}»" if d else ""
    b.campi(titolo, [(n, forma(d[k]) if d and d.get(k) not in (None, "") else None, dove) for n, k, forma in campi])


def domanda(c: Contesto, _opzioni: dict) -> bytes:
    b = nuova(c, "Domanda di partecipazione")
    b.titolo("1. La gara")
    dati_gara(b, c)
    b.titolo("2. Chi partecipa")
    dati_operatore(b, c)
    b.titolo("3. Forma di partecipazione")
    b.dichiarazioni("Forma di partecipazione", ["Partecipa come operatore singolo", "Partecipa in raggruppamento temporaneo",
                                                "Ricorre all'avvalimento", "Partecipa come consorzio o altra forma"])
    r = c.s("requisiti_generali", "raggruppamenti_ammessi")
    if valore(r) is not None:
        b.nota(f"Raggruppamenti: {'ammessi' if valore(r) else 'NON ammessi'} ({fonte(r)}).")
    b.titolo("4. Gruppo di lavoro")
    gruppo_di_lavoro(b, c)
    g = c.s("requisiti_generali", "giovane_professionista")
    if valore(g):
        b.nota(f"Il disciplinare chiede un giovane professionista nel raggruppamento ({fonte(g)}).")
        b.segnala("Giovane professionista richiesto: indicare chi è")
    b.titolo("5. Documenti da allegare")
    documenti = c.scheda.get("documenti_richiesti") or []
    if documenti:
        b.tabella(["Documento richiesto", "Da dove viene", "Pronto"], [[d.get("testo"), fonte(d), "☐"] for d in documenti])
        b.segnala(f"Documenti da allegare: controllare le {len(documenti)} voci")
    else:
        b.campi("Allegati", [("Documenti richiesti", None, "")])
    b.firma()
    return b.byte()


def dichiarazioni(c: Contesto, _opzioni: dict) -> bytes:
    b = nuova(c, "Dichiarazioni integrative")
    b.nota("Nessuna dichiarazione è già compilata: ogni risposta la dà il dichiarante, che ne è responsabile.")
    b.titolo("1. La gara")
    dati_gara(b, c)
    b.titolo("2. Il dichiarante")
    dati_operatore(b, c)
    b.titolo("3. Iscrizioni e abilitazioni")
    albi = c.studio.organico.get("albi") or []
    b.campi("Iscrizioni", [("Albi dello studio", ", ".join(albi), PROFILO)])
    richieste = c.scheda.get("requisiti_generali", {}).get("iscrizioni_abilitazioni") or []
    if richieste:
        b.dichiarazioni("Iscrizioni e abilitazioni", [f"{x.get('testo')} ({fonte(x)})" for x in richieste])
    b.titolo("4. Polizza professionale e DURC")
    documento_studio(b, "Polizza", c.studio.polizza, [("Compagnia", "compagnia", str), ("Numero", "numero", str),
                                                       ("Massimale per sinistro", "massimale", euro), ("Scadenza", "scadenza", data_it)])
    richiesta = c.s("garanzie", "polizza_professionale")
    if valore(richiesta):
        b.nota(f"Richiesta del disciplinare: {valore(richiesta)} ({fonte(richiesta)}).")
    documento_studio(b, "DURC", c.studio.durc, [("Esito", "esito", str), ("Valido fino al", "scadenza", data_it)])
    b.titolo("5. Dichiarazioni")
    righe = ["Accetta le condizioni contenute nella documentazione di gara",
             "Ha tenuto conto degli obblighi in materia di sicurezza e di condizioni di lavoro",
             "Indica il contratto collettivo applicato al personale (quale: ________________)",
             "Intende ricorrere al subappalto (per quali prestazioni: ________________)",
             "Autorizza l'accesso agli atti dell'offerta (parti riservate: ________________)",
             "Ha letto l'informativa sul trattamento dei dati personali"]
    if valore(c.s("scadenze", "sopralluogo_obbligatorio")):
        righe.insert(1, f"Ha effettuato il sopralluogo obbligatorio ({fonte(c.s('scadenze', 'sopralluogo_obbligatorio'))})")
    b.dichiarazioni("Dichiarazioni", righe)
    attenzioni = c.scheda.get("punti_attenzione") or []
    if attenzioni:
        b.titolo("6. Clausole del disciplinare da rileggere")
        b.punti([f"{x.get('testo')} ({fonte(x)})" for x in attenzioni])
    b.firma()
    return b.byte()
