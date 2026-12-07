"""Requisiti dello studio contro requisiti della gara, PER LOTTO. I numeri e i confronti li fa il codice.

Esito di ogni requisito: soddisfatto / non_soddisfatto / da_verificare, con la cifra mancante.
Principio di progetto: nel dubbio "da verificare", MAI "non soddisfatto" — zero gare buone perse.

Regole (risposte del PM del 30/11/2026, "da verificare" finché il titolare non le conferma):
- equivalenze: stessa categoria e grado G pari o superiore (equivalenze_opere.toml); IA e IB separati: un servizio IB
  per un IA (o viceversa) rende il requisito "da verificare"; se il disciplinare ha una sua regola, vale quella
  (qui: soddisfatto solo con lo stesso ID, altrimenti "da verificare");
- servizi: importo dei lavori × quota; qualsiasi prestazione SIA salvo prestazioni_ammesse nella scheda;
  periodo: anno di conclusione ≥ anno di pubblicazione − anni; al limite esatto "da verificare";
- servizi di punta: i migliori 2 (o numero_servizi); con "unico servizio ammesso" basta 1;
- fatturato: migliori N degli ultimi M esercizi chiusi prima dell'anno di pubblicazione, sommati (media se il testo
  dice media); testo non interpretabile → "da verificare".
"""
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from gare.calcoli import Calcoli, calcola
from gare.curriculum import Curriculum, ServizioSvolto, categoria_prestazione
from gare.scheda_gara import SchedaGara

FILE_EQUIVALENZE = Path(__file__).parent.parent / "equivalenze_opere.toml"
SODDISFATTO, NON_SODDISFATTO, DA_VERIFICARE = "soddisfatto", "non_soddisfatto", "da_verificare"
PERIODO_PREDEFINITO = 10
NUMERI = {"uno": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9,
          "dieci": 10}


def _euro(v: float | None) -> str:
    return "n.d." if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- equivalenze

@dataclass
class Equivalenze:
    gradi: dict[str, float]
    destinazioni: dict[str, str]
    separate: list[set[str]]  # categorie della stessa famiglia tenute separate (IA / IB)

    @classmethod
    def da_file(cls, percorso: Path = FILE_EQUIVALENZE) -> "Equivalenze":
        dati = tomllib.loads(percorso.read_text(encoding="utf-8"))
        return cls({k: v["G"] for k, v in dati["id"].items()}, {k: v.get("destinazione", "") for k, v in dati["id"].items()},
                   [set(c) for c in dati["regola"].get("categorie_da_verificare_tra_loro", [])])

    @staticmethod
    def categoria(codice: str) -> str:
        return codice.split(".")[0]

    def confronta(self, svolto: str, richiesto: str) -> str:
        """'stesso' | 'equivalente' | 'da_verificare' | 'no'."""
        if svolto == richiesto:
            return "stesso"
        if svolto not in self.gradi or richiesto not in self.gradi:
            return "da_verificare" if self.categoria(svolto) == self.categoria(richiesto) else "no"
        cs, cr = self.categoria(svolto), self.categoria(richiesto)
        if cs == cr:
            return "equivalente" if self.gradi[svolto] >= self.gradi[richiesto] else "no"
        if any({cs, cr} <= gruppo for gruppo in self.separate):
            return "da_verificare" if self.gradi[svolto] >= self.gradi[richiesto] else "no"
        return "no"


# ---------------------------------------------------------------- esiti

@dataclass
class EsitoRequisito:
    requisito: str
    lotto: str | None
    stato: str
    richiesto: float | None = None
    disponibile: float | None = None
    dettaglio: str = ""
    note: list[str] = field(default_factory=list)
    servizi_usati: list[str] = field(default_factory=list)
    serve_a_un_mandante: str = ""

    @property
    def mancante(self) -> float | None:
        if self.richiesto is None or self.disponibile is None:
            return None
        return max(self.richiesto - self.disponibile, 0.0)


@dataclass
class EsitoLotto:
    lotto: str | None
    esiti: list[EsitoRequisito]
    esito: str = ""                 # 'posso' | 'raggruppamento' | 'non_posso' | 'da_verificare'
    testo: str = ""
    condizioni: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- fatturato

def _numero(parola: str) -> int | None:
    parola = parola.lower()
    return int(parola) if parola.isdigit() else NUMERI.get(parola)


def leggi_periodo_fatturato(testo: str | None) -> tuple[str, int, int] | None:
    """('somma'|'media', migliori N, ultimi M) oppure None se il testo non si interpreta con sicurezza."""
    if not testo:
        return None
    t = testo.lower()
    m = re.search(r"migliori\s+(\w+)\s+(?:esercizi|anni)[^.]*?ultimi\s+(\w+)", t)
    if m and _numero(m.group(1)) and _numero(m.group(2)):
        return ("media" if "media" in t else "somma"), _numero(m.group(1)), _numero(m.group(2))
    m = re.search(r"ultimi\s+(\w+)\s+(?:esercizi|anni)", t)
    if m and _numero(m.group(1)):
        n = _numero(m.group(1))
        return ("media" if "media" in t else "somma"), n, n
    return None


def confronta_fatturato(richiesto: float | None, periodo_testo: str | None, cv: Curriculum, anno_pub: int,
                        lotto: str | None) -> EsitoRequisito | None:
    if richiesto is None:
        return None
    nome = "Fatturato globale"
    periodo = leggi_periodo_fatturato(periodo_testo)
    if periodo is None:
        return EsitoRequisito(nome, lotto, DA_VERIFICARE, richiesto, None,
                              f"periodo non interpretato in modo sicuro: «{periodo_testo or 'non indicato'}»")
    modo, migliori, ultimi = periodo
    anni = list(range(anno_pub - ultimi, anno_pub))
    mancanti = [a for a in anni if a not in cv.fatturato]
    usati = sorted(((cv.fatturato[a], a) for a in anni if a in cv.fatturato), reverse=True)[:migliori]
    valori = [v for v, _ in usati]
    disponibile = (sum(valori) / len(valori) if valori else 0.0) if modo == "media" else sum(valori)
    righe_cv = [f"fatturato {a}: {_euro(v)}" for v, a in sorted(usati, key=lambda x: x[1])]
    dettaglio = (f"{'media' if modo == 'media' else 'somma'} dei migliori {migliori} esercizi su {anni[0]}-{anni[-1]}: "
                 f"{_euro(disponibile)}")
    if disponibile >= richiesto:
        return EsitoRequisito(nome, lotto, SODDISFATTO, richiesto, disponibile, dettaglio, servizi_usati=righe_cv)
    if mancanti:
        return EsitoRequisito(nome, lotto, DA_VERIFICARE, richiesto, disponibile,
                              dettaglio + f"; mancano nel profilo gli anni {', '.join(map(str, mancanti))}",
                              servizi_usati=righe_cv)
    esito = EsitoRequisito(nome, lotto, NON_SODDISFATTO, richiesto, disponibile, dettaglio, servizi_usati=righe_cv)
    esito.serve_a_un_mandante = f"servono {_euro(esito.mancante)} di fatturato"
    return esito


# ---------------------------------------------------------------- servizi analoghi e di punta

def _prestazioni_ok(servizio: ServizioSvolto, ammesse: list[str] | None) -> str:
    """'si' | 'no' | 'incerto'."""
    if not ammesse:
        return "si"
    richieste = {categoria_prestazione(p) for p in ammesse}
    if None in richieste:
        return "incerto"
    return "si" if servizio.categorie_prestazione & richieste else "no"


# regola del disciplinare sulle equivalenze: "grado di complessità almeno pari" senza restrizioni = regola generale
REGOLA_GRADO = r"almeno pari|pari o superiore|uguale o superiore|non inferiore"
REGOLA_RESTRITTIVA = (r"\bsolo\b|\bsoltanto\b|esclusivamente|unicamente|medesima destinazione|stessa destinazione|"
                      r"\bstess[oa] id\b|\bmedesim[oa] id\b")
# importo dei servizi di punta riferito a ogni singolo servizio ("ciascun servizio dovrà avere un importo...")
PER_CIASCUN_SERVIZIO = r"ciascun|ognun|ogni servizio|singolo servizio|cadauno"


def regola_generale(testo: str | None) -> bool:
    """True se la regola del disciplinare coincide con l'equivalenza generale (grado almeno pari, nessuna restrizione)."""
    t = (testo or "").lower()
    return bool(re.search(REGOLA_GRADO, t)) and not re.search(REGOLA_RESTRITTIVA, t)


def confronta_servizio(req, soglia: float | None, cv: Curriculum, eq: Equivalenze, anno_pub: int, lotto: str | None,
                       regola_disciplinare: str | None, unico_ammesso: bool | None) -> EsitoRequisito:
    """Regola: "da verificare" solo se un'interpretazione favorevole può riuscire; se non basta nemmeno il caso
    più favorevole, "non soddisfatto" con il mancante (collaudo del PM su 766723)."""
    codice = (req.id_opera or "").strip().upper()
    nome = f"Servizi {'di punta' if req.tipo == 'di_punta' else 'analoghi'} {codice or '(senza ID)'}"
    if soglia is None:
        return EsitoRequisito(nome, lotto, DA_VERIFICARE, soglia, None, "importo richiesto non determinato dalla scheda")
    anni = req.periodo_anni or PERIODO_PREDEFINITO
    limite = anno_pub - anni
    note = [] if req.periodo_anni else [f"periodo non indicato: considerati {PERIODO_PREDEFINITO} anni"]
    generale = regola_generale(regola_disciplinare)
    restrittiva = bool(regola_disciplinare) and not generale
    citazione = (req.fonte.citazione if req.fonte else "") or ""
    per_ciascuno = req.tipo == "di_punta" and bool(re.search(PER_CIASCUN_SERVIZIO, citazione.lower()))
    if not codice:
        note.append("ID opere non indicato: considerati tutti i servizi ammessi (caso più favorevole)")

    validi, incerti = [], []   # (importo utile, etichetta, equivalenza)
    for s in cv.servizi:
        rapporto = eq.confronta(s.codice, codice) if codice else "da_verificare"
        if rapporto == "no" or s.anno < limite:
            continue
        prest = _prestazioni_ok(s, req.prestazioni_ammesse)
        if prest == "no":
            continue
        etichetta = (f"{s.codice} · {s.descrizione or 'servizio'} ({s.committente or 'committente n.d.'}) · "
                     f"anno {s.anno} · lavori {_euro(s.importo_lavori)} × quota {s.quota:g} = {_euro(s.importo_utile)}"
                     f" · prestazioni: {', '.join(s.prestazioni) or 'n.d.'}")
        incerto = (rapporto == "da_verificare" or prest == "incerto" or s.anno == limite
                   or (restrittiva and rapporto != "stesso"))
        (incerti if incerto else validi).append((s.importo_utile, etichetta, rapporto, s))

    def valuta(candidati):
        candidati = sorted(candidati, key=lambda c: c[0], reverse=True)
        if per_ciascuno:   # conta il servizio migliore: ognuno deve raggiungere la soglia da solo
            scelti = [c for c in candidati if c[0] >= soglia] or candidati[:1]
            return (scelti[0][0] if scelti else 0.0), scelti
        if req.tipo == "di_punta":
            quanti = req.numero_servizi or 2
            scelti = candidati[:1] if unico_ammesso and candidati and candidati[0][0] >= soglia else candidati[:quanti]
        else:
            scelti = candidati
        return sum(c[0] for c in scelti), scelti

    totale, scelti = valuta(validi)
    totale_con_incerti, scelti_incerti = valuta(validi + incerti)
    quanti = req.numero_servizi or 2
    pochi = req.tipo == "di_punta" and not unico_ammesso and 0 < len(scelti) < quanti
    if per_ciascuno:
        pochi = not unico_ammesso and totale >= soglia and len(scelti) < quanti

    def descrivi(lista):
        return [c[1] for c in lista]

    for c in scelti:
        if c[2] == "equivalente" and generale:
            note.append(f"qualificato per equivalenza ({c[3].codice} → {codice}): regola del disciplinare: "
                        "grado almeno pari")
        elif c[2] == "equivalente":
            note.append(f"qualificato per equivalenza ({c[3].codice} → {codice}): verificare che il disciplinare "
                        "non richieda la stessa destinazione")
    if req.prestazioni_ammesse:
        note.append(f"prestazioni ammesse dal disciplinare: {', '.join(req.prestazioni_ammesse)}")
    if per_ciascuno:
        come = f"servizio singolo migliore (ciascuno dei {quanti} servizi deve raggiungere la soglia)"
    elif req.tipo == "di_punta" and unico_ammesso and len(scelti) == 1 and totale >= soglia:
        come = "servizio unico ammesso"
    elif req.tipo == "di_punta":
        come = f"migliori {quanti} servizi"
    else:
        come = "somma dei servizi"
    dettaglio = f"{come} dal {limite}: {_euro(totale)} su {_euro(soglia)} richiesti"

    if totale >= soglia and not pochi:
        return EsitoRequisito(nome, lotto, SODDISFATTO, soglia, totale, dettaglio, note, descrivi(scelti))
    if totale_con_incerti >= soglia:
        if pochi:
            motivo = f"servono {quanti} servizi e il profilo ne ha {len(scelti)} validi: verificare se è ammesso un unico servizio"
        elif not codice:
            motivo = "ID opere non indicato dalla scheda: verificare sul disciplinare quali servizi valgono"
        else:
            motivo = ("servizi validi solo con un'interpretazione da verificare (ID equivalente incerto, regola del "
                      "disciplinare, prestazione o anno al limite)")
        return EsitoRequisito(nome, lotto, DA_VERIFICARE, soglia, totale_con_incerti, dettaglio + f"; {motivo}", note,
                              descrivi(scelti_incerti))
    if totale_con_incerti > totale:   # nemmeno il caso più favorevole basta: si mostra quello
        totale, scelti = totale_con_incerti, scelti_incerti
        dettaglio = f"{come} dal {limite}, anche nel caso più favorevole: {_euro(totale)} su {_euro(soglia)} richiesti"
    esito = EsitoRequisito(nome, lotto, NON_SODDISFATTO, soglia, totale, dettaglio, note, descrivi(scelti))
    if per_ciascuno:
        esito.serve_a_un_mandante = (f"serve un servizio da almeno {_euro(soglia)}"
                                     + (f" in {codice}" if codice else "") + " (nessuno nel profilo)")
    else:
        esito.serve_a_un_mandante = f"servono {_euro(esito.mancante)} di servizi" + (f" in {codice}" if codice else "")
    return esito


# ---------------------------------------------------------------- personale e abilitazioni

PAROLE_ABILITAZIONI = [
    (r"81/2008|81/08|coordinat\w* (della )?sicurezza|\bcs[ep]\b", r"81/2008|cs[ep]"),
    (r"antincendio|prevenzione incendi|139/2006|818/84", r"incendi|antincendio"),
    (r"\bbim\b|11337", r"\bbim\b|11337"),
    (r"collaud\w* static", r"collaudatore statico|collaud"),
]


# iscrizioni che riguardano la forma societaria, non l'albo del professionista: mai verdi in automatico
NON_ALBO = r"registro (delle |)imprese|camera di commercio|c\.?c\.?i\.?a\.?a|\bsoa\b|white ?list|elenco (dei |)fornitori"
# professione richiesta nel testo -> parola che deve esserci negli albi del profilo
ALBI = [(r"ingegner", "ingegner"), (r"architett", "architett"), (r"geometr", "geometr"), (r"perit", "perit"),
        (r"agronom", "agronom")]


def confronta_abilitazione(testo: str, cv: Curriculum) -> EsitoRequisito:
    """Corrispondenza per parole chiave SPECIFICHE. Una corrispondenza generica ("iscrizione", "abilitazione")
    non basta mai per un verde (collaudo del PM, 01/12/2026)."""
    t = testo.lower()
    abilitazioni = " | ".join(cv.organico.abilitazioni + cv.organico.albi).lower()
    albi = " | ".join(cv.organico.albi).lower()
    if re.search(NON_ALBO, t):
        return EsitoRequisito(f"Iscrizione: {testo}", None, DA_VERIFICARE,
                              dettaglio="riguarda la forma societaria (registro imprese, CCIAA, SOA, white list), "
                                        "non un albo professionale: verificare")
    for richiesta, nel_profilo in PAROLE_ABILITAZIONI:
        if re.search(richiesta, t):
            if re.search(nel_profilo, abilitazioni):
                return EsitoRequisito(f"Abilitazione: {testo}", None, SODDISFATTO, dettaglio="presente nel profilo")
            return EsitoRequisito(f"Abilitazione: {testo}", None, DA_VERIFICARE,
                                  dettaglio="non trovata nel profilo: verificare o coprire con un mandante")
    if re.search(r"geolog", t):
        # un geologo abilitato da meno di 5 anni sta tra i giovani professionisti: conta se il profilo dice di che
        # professione sono i giovani (giovani_per_professione). Un albo nell'elenco non basta (può essere un consulente).
        org = cv.organico
        giovani = org.giovani_noti()
        geologi = org.geologi + (giovani or {}).get("geologi", 0)
        nota = ""
        if giovani is None and org.giovani_professionisti and not org.geologi:
            nota = "; non so la professione dei giovani professionisti"
        elif giovani and giovani.get("geologi"):
            nota = f" (di cui {giovani['geologi']} tra i giovani professionisti)"
        return EsitoRequisito(f"Abilitazione: {testo}", None, SODDISFATTO if geologi > 0 else DA_VERIFICARE,
                              dettaglio=f"geologi nell'organico: {geologi}{nota}")
    if re.search(r"\balb[oi]\b|\bordin[ei]\b", t):
        professioni = [(r, p) for r, p in ALBI if re.search(r, t)]
        if professioni:  # es. "iscrizione all'albo degli ingegneri": serve proprio quell'albo
            ok = all(p in albi for _, p in professioni)
        else:            # "albi professionali previsti per l'attività": basta un albo professionale nel profilo
            ok = bool(re.search(r"professional", t)) and bool(cv.organico.albi)
        return EsitoRequisito(f"Iscrizione: {testo}", None, SODDISFATTO if ok else DA_VERIFICARE,
                              dettaglio=f"albi del profilo: {', '.join(cv.organico.albi) or 'nessuno'}")
    return EsitoRequisito(f"Abilitazione: {testo}", None, DA_VERIFICARE,
                          dettaglio="nessuna corrispondenza certa con il profilo")


def confronta_personale(testo: str | None, cv: Curriculum, lotto: str | None) -> EsitoRequisito | None:
    if not testo:
        return None
    t = testo.lower().strip()
    m = (re.search(r"(\d+)\s*(?:\(\s*[a-z]+\s*\)\s*)?(?:unità|tecnici|professionisti|persone|addetti|figure)", t)
         or re.fullmatch(r"\D{0,25}?(?:n\.\s*)?(\d+)(?:\s*\(\s*[a-z]+\s*\))?\D{0,25}", t))  # "5", "almeno n. 5"
    if not m:
        return EsitoRequisito("Personale", lotto, DA_VERIFICARE, dettaglio=f"requisito non interpretato: «{testo[:90]}»")
    richiesto, disponibile = float(m.group(1)), float(cv.organico.tecnici)
    stato = SODDISFATTO if disponibile >= richiesto else NON_SODDISFATTO
    esito = EsitoRequisito("Personale", lotto, stato, richiesto, disponibile,
                           f"tecnici nell'organico: {int(disponibile)} su {int(richiesto)} richiesti")
    if stato == NON_SODDISFATTO:
        esito.serve_a_un_mandante = f"servono {int(richiesto - disponibile)} tecnici in più"
    return esito


# ---------------------------------------------------------------- confronto completo

def confronta(scheda: SchedaGara, cv: Curriculum, anno_pubblicazione: int, eq: Equivalenze | None = None,
              calcoli: Calcoli | None = None, qualita: str = "piena") -> list[EsitoLotto]:
    """qualita='ridotta' (scheda di un modello di ripiego): l'esito non può essere un "Posso partecipare" pulito."""
    eq = eq or Equivalenze.da_file()
    calcoli = calcoli or calcola(scheda)
    gen = scheda.requisiti_generali
    regola = gen.regola_equivalenza.valore
    soglie = iter(calcoli.servizi_richiesti)  # stesso ordine dei requisiti (calcoli.py)

    abilitazioni = [confronta_abilitazione(v.testo, cv) for v in gen.iscrizioni_abilitazioni]
    risultato = []
    for req in scheda.requisiti:
        lotto = req.lotto
        esiti = []
        if (f := confronta_fatturato(req.fatturato_globale.valore, req.fatturato_periodo.valore, cv,
                                     anno_pubblicazione, lotto)):
            esiti.append(f)
        for s in req.servizi:
            calcolato = next(soglie)
            soglia = s.importo_richiesto if s.importo_richiesto is not None else calcolato.importo_calcolato
            esiti.append(confronta_servizio(s, soglia, cv, eq, anno_pubblicazione, lotto, regola,
                                            req.unico_servizio_ammesso.valore))
        if (p := confronta_personale(req.personale.valore, cv, lotto)):
            esiti.append(p)
        esiti += abilitazioni
        risultato.append(esito_lotto(lotto, esiti, scheda, qualita))
    return risultato


QUALITA_RIDOTTA = "scheda di qualità ridotta: requisiti forse incompleti, rifare con il modello principale"


def esito_lotto(lotto: str | None, esiti: list[EsitoRequisito], scheda: SchedaGara,
                qualita: str = "piena") -> EsitoLotto:
    gen = scheda.requisiti_generali
    mancanti = [e for e in esiti if e.stato == NON_SODDISFATTO]
    dubbi = [e for e in esiti if e.stato == DA_VERIFICARE]
    e = EsitoLotto(lotto, esiti)
    if gen.giovane_professionista.valore:
        e.condizioni.append("in raggruppamento serve un giovane professionista (requisito della gara)")
    if gen.regola_servizi_in_raggruppamento.valore:
        e.condizioni.append(f"servizi in raggruppamento: {gen.regola_servizi_in_raggruppamento.valore}")
    if qualita == "ridotta":
        e.condizioni.insert(0, QUALITA_RIDOTTA)
    if not mancanti:
        e.esito = "posso" if not dubbi else "da_verificare"
        e.testo = ("Posso partecipare" if not dubbi
                   else f"Posso partecipare, con {len(dubbi)} {'requisito' if len(dubbi) == 1 else 'requisiti'} da verificare")
        if qualita == "ridotta":  # mai un verde pieno su dati forse incompleti (collaudo del PM, 01/12/2026)
            e.esito = "da_verificare"
            e.testo += f" ({QUALITA_RIDOTTA})"
        return e
    if gen.raggruppamenti_ammessi.valore is False:
        e.esito, e.testo = "non_posso", "Non posso: mancano requisiti e il disciplinare vieta i raggruppamenti"
        return e
    e.esito = "raggruppamento"
    e.testo = "Solo in raggruppamento (manca: " + "; ".join(m.serve_a_un_mandante or m.requisito for m in mancanti) + ")"
    e.condizioni.append("da verificare la ripartizione dei requisiti tra mandataria e mandanti")
    return e
