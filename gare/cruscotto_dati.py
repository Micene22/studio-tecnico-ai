"""Dati del cruscotto: stato dei servizi, riepilogo, tabella delle gare. La pagina Streamlit li chiama soltanto.

Lettura dal database con la connessione del backend (RLS attivo: mai l'API REST di Supabase).
Le query stanno qui; le trasformazioni e i filtri sono funzioni pure, testate senza database.
"""
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from dotenv import load_dotenv

from gare.filtro import lotti_in_fascia
from gare.modelli import Bando, ProfiloStudio

CARTELLA_PROGETTO = Path(__file__).parent.parent


def carica_profilo() -> tuple[ProfiloStudio, str]:
    from gare import demo
    if demo.attiva():
        return ProfiloStudio.da_file(demo.PROFILO_DEMO), demo.PROFILO_DEMO.name
    percorso = CARTELLA_PROGETTO / "profilo_studio.toml"
    if not percorso.exists():
        percorso = CARTELLA_PROGETTO / "profilo_studio.example.toml"
    return ProfiloStudio.da_file(percorso), percorso.name


# ---------------------------------------------------------------- stato dei servizi

@dataclass
class Semaforo:
    nome: str
    colore: str         # 'verde' | 'giallo' | 'rosso'
    frase: str


def stato_database(connetti) -> Semaforo:
    from gare.db import DatabaseNonDisponibile

    try:
        with connetti() as conn:
            conn.execute("SELECT 1")
        return Semaforo("Database", "verde", "Supabase raggiungibile")
    except DatabaseNonDisponibile as e:
        return Semaforo("Database", "rosso", str(e))
    except Exception as e:
        return Semaforo("Database", "rosso", f"Errore del database: {type(e).__name__}")


def stato_lm_studio(url: str, modello: str, client: httpx.Client | None = None) -> Semaforo:
    client = client or httpx.Client(timeout=3)
    try:
        risposta = client.get(f"{url.rstrip('/')}/models")
        risposta.raise_for_status()
        caricati = [m["id"] for m in risposta.json().get("data", [])]
    except (httpx.HTTPError, ValueError, KeyError):
        return Semaforo("LM Studio", "rosso", f"Spento o irraggiungibile su {url}: la valutazione rapida aspetta")
    if modello in caricati:
        return Semaforo("LM Studio", "verde", f"Acceso, modello {modello}")
    return Semaforo("LM Studio", "giallo",
                    f"Acceso, ma il modello {modello or '(non impostato)'} non è caricato "
                    f"(disponibili: {', '.join(caricati) or 'nessuno'})")


def stato_chiave(chiave, verificata: bool | None) -> Semaforo:
    """verificata: True/False dopo il pulsante Verifica, None se non ancora provata in questa sessione."""
    from gare.segreti import maschera

    if chiave is None:
        return Semaforo("Chiave Gemini", "rosso", "Assente: inseriscila nel pannello a destra")
    dove = "file del progetto (.cruscotto)" if chiave.origine == "file" else "variabile d'ambiente"
    if verificata is False:
        return Semaforo("Chiave Gemini", "rosso", f"{maschera(chiave.valore)} ({dove}): rifiutata alla verifica")
    if verificata:
        return Semaforo("Chiave Gemini", "verde", f"{maschera(chiave.valore)} ({dove}): verificata")
    return Semaforo("Chiave Gemini", "giallo", f"{maschera(chiave.valore)} ({dove}): presente, non ancora verificata")


def stato_profilo() -> Semaforo:
    from gare.router_llm import PROFILI

    from gare import impostazioni

    profilo = impostazioni.carica().profilo_hardware
    if profilo not in PROFILI:
        return Semaforo("Profilo hardware", "rosso", f"'{profilo}' non valido (validi: {', '.join(PROFILI)})")
    return Semaforo("Profilo hardware", "verde", f"{profilo}: valutazione rapida in locale, schede via API"
                    if profilo == "standard" else profilo)


# ---------------------------------------------------------------- riepilogo

@dataclass
class UltimaRicerca:
    iniziata: datetime | None = None
    finita: datetime | None = None
    trovati: int | None = None
    nuovi: int | None = None
    rettifiche: int | None = None
    aggiornati: int | None = None
    errore: str | None = None


@dataclass
class Riepilogo:
    ultima: UltimaRicerca | None
    totale: int = 0
    passano: int = 0
    pertinenti: int = 0
    non_pertinenti: int = 0
    da_valutare: int = 0
    scadono_7_giorni: int = 0


@dataclass
class Gara:
    """Una riga della tabella: ultima versione di una procedura con esito del filtro e giudizio del modello."""
    id: int
    id_fonte: str
    titolo: str
    stazione_appaltante: str
    regioni: list[str]
    importi_lotti: list[float]
    scadenza: date | None
    url_avviso: str
    url_documenti: list[str]
    rettifica_di: str
    id_procedura: str
    regioni_stazione: list[str]
    citta_stazione: str
    passa: bool | None                  # None = mai filtrata
    motivi_scarto: list[str] = field(default_factory=list)
    avvisi_filtro: list[str] = field(default_factory=list)
    triage_stato: str | None = None     # 'valutato' | 'da_valutare' | None
    pertinente: bool | None = None
    motivo_modello: str | None = None
    confidenza: str | None = None
    errore_triage: str | None = None

    @property
    def regioni_effettive(self) -> tuple[list[str], str]:
        return Bando(fonte="TED", id_fonte=self.id_fonte, titolo="", regioni=self.regioni,
                     regioni_stazione=self.regioni_stazione).regioni_effettive

    @property
    def sede_fuori_zona(self) -> bool:
        return any(a.startswith("Sede fuori zona") for a in self.avvisi_filtro)

    @property
    def regione_in_tabella(self) -> str:
        """'Lazio' (esecuzione), 'Lombardia (sede SA)', '⚠ Lombardia (sede SA)' se fuori zona, 'n.d.'."""
        regioni, origine = self.regioni_effettive
        if not regioni:
            return "n.d."
        testo = ", ".join(regioni) + (" (sede SA)" if origine == "sede" else "")
        return f"⚠ {testo}" if self.sede_fuori_zona else testo

    def giorni_mancanti(self, oggi: date) -> int | None:
        return (self.scadenza - oggi).days if self.scadenza else None

    @property
    def giudizio(self) -> str:
        """Il giudizio del modello in una parola, per la tabella e i filtri."""
        if self.triage_stato == "valutato":
            return "pertinente" if self.pertinente else "non pertinente"
        if self.triage_stato == "da_valutare" or self.passa:
            return "da valutare"
        return "—"  # scartata dal filtro: il modello non la guarda

    def lotti_in_fascia(self, profilo: ProfiloStudio) -> list[float]:
        b = Bando(fonte="TED", id_fonte=self.id_fonte, titolo=self.titolo, importi_lotti=self.importi_lotti)
        return lotti_in_fascia(b, profilo)


def riepiloga(gare: list[Gara], ultima: UltimaRicerca | None, oggi: date) -> Riepilogo:
    passano = [g for g in gare if g.passa]
    return Riepilogo(
        ultima=ultima, totale=len(gare), passano=len(passano),
        pertinenti=sum(g.giudizio == "pertinente" for g in passano),
        non_pertinenti=sum(g.giudizio == "non pertinente" for g in passano),
        da_valutare=sum(g.giudizio == "da valutare" for g in passano),
        scadono_7_giorni=sum(1 for g in passano if (d := g.giorni_mancanti(oggi)) is not None and 0 <= d <= 7),
    )


@dataclass
class Criteri:
    solo_passano: bool = True
    giudizi: list[str] = field(default_factory=list)    # vuoto = tutti
    regioni: list[str] = field(default_factory=list)    # vuoto = tutte
    entro_giorni: int | None = None                     # None = qualsiasi scadenza
    nascondi_scadute: bool = True
    nascondi_sede_fuori_zona: bool = False


def filtra_gare(gare: list[Gara], criteri: Criteri, oggi: date) -> list[Gara]:
    risultato = []
    for g in gare:
        giorni = g.giorni_mancanti(oggi)
        if criteri.solo_passano and not g.passa:
            continue
        if criteri.giudizi and g.giudizio not in criteri.giudizi:
            continue
        # una gara senza regione nota resta visibile con qualsiasi filtro di regione
        regioni = g.regioni_effettive[0]
        if criteri.regioni and regioni and not set(regioni) & set(criteri.regioni):
            continue
        if criteri.nascondi_sede_fuori_zona and g.sede_fuori_zona:
            continue
        if criteri.nascondi_scadute and giorni is not None and giorni < 0:
            continue
        # «entro N giorni» = da oggi a N giorni: le scadute no, anche con «Anche scadute» (decisione PM 05/12/2026)
        if criteri.entro_giorni is not None and (giorni is None or giorni < 0 or giorni > criteri.entro_giorni):
            continue
        risultato.append(g)
    return sorted(risultato, key=lambda g: (g.scadenza or date.max, g.id_fonte))


# ---------------------------------------------------------------- query

_SQL_GARE = """
SELECT c.id, c.id_fonte, c.titolo, c.stazione_appaltante, c.regioni, c.importi_lotti, c.scadenza, c.url_avviso,
       c.url_documenti, c.rettifica_di, c.id_procedura, c.regioni_stazione, c.citta_stazione,
       ef.passa, ef.motivi, ef.avvisi, vt.stato, vt.pertinente, vt.motivo, vt.confidenza, vt.errore
FROM bandi_correnti c
LEFT JOIN LATERAL (
    SELECT passa, motivi, avvisi FROM esiti_filtro WHERE bando_id = c.id ORDER BY esecuzione_id DESC LIMIT 1
) ef ON true
LEFT JOIN LATERAL (
    SELECT stato, pertinente, motivo, confidenza, errore FROM valutazioni_triage WHERE bando_id = c.id
    ORDER BY (stato = 'valutato') DESC, creato DESC LIMIT 1
) vt ON true
"""


def riga_in_gara(r) -> Gara:
    return Gara(id=r[0], id_fonte=r[1], titolo=r[2], stazione_appaltante=r[3], regioni=list(r[4] or []),
                importi_lotti=[float(v) for v in (r[5] or [])], scadenza=r[6], url_avviso=r[7],
                url_documenti=list(r[8] or []), rettifica_di=r[9], id_procedura=r[10],
                regioni_stazione=list(r[11] or []), citta_stazione=r[12] or "", passa=r[13],
                motivi_scarto=list(r[14] or []), avvisi_filtro=list(r[15] or []), triage_stato=r[16],
                pertinente=r[17], motivo_modello=r[18], confidenza=r[19], errore_triage=r[20])


def leggi_gare(conn) -> list[Gara]:
    return [riga_in_gara(r) for r in conn.execute(_SQL_GARE).fetchall()]


def leggi_ultima_ricerca(conn) -> UltimaRicerca | None:
    r = conn.execute("SELECT iniziata, finita, trovati, nuovi, rettifiche, aggiornati, errore FROM esecuzioni"
                     " ORDER BY iniziata DESC LIMIT 1").fetchone()
    if not r:
        return None
    locale = [v.astimezone() if isinstance(v, datetime) and v.tzinfo else v for v in r]  # Supabase è in UTC
    return UltimaRicerca(*locale)


@dataclass
class Spesa:
    """Costo equivalente per periodo, uso del giorno e tetti (dalle impostazioni del cruscotto)."""
    spese_eur: dict[str, float]
    uso_giorno: dict
    tetti: dict[str, float | None]
    piano: str
    cambio_usd_eur: float
    cambio_da_aggiornare: bool

    def quota(self, periodo: str) -> float | None:
        """Frazione del tetto già usata (None = nessun tetto)."""
        tetto = self.tetti.get(periodo)
        return None if not tetto else self.spese_eur.get(periodo, 0.0) / tetto

    def stato(self, periodo: str) -> str:
        q = self.quota(periodo)
        if q is None:
            return "nessun tetto"
        return "superato" if q >= 1 else "oltre l'80%" if q >= 0.8 else "ok"


def ora_della_spesa() -> datetime | None:
    """Nella demo i periodi (oggi, settimana, mese) partono dalla data della demo, non da quella reale."""
    from datetime import time

    from gare import demo
    from gare.costi import FUSO
    if not demo.attiva():
        return None
    return datetime.combine(demo.data_demo(), time(23, 59, 59), FUSO)


def leggi_spesa(conn, imp, ora: datetime | None = None) -> Spesa:
    from gare.costi import inizi_periodi

    inizi = inizi_periodi(ora or ora_della_spesa())
    tetti = {"giorno": imp.tetto_giorno_eur, "settimana": imp.tetto_settimana_eur, "mese": imp.tetto_mese_eur}
    vuoto = Spesa({p: 0.0 for p in inizi}, {"chiamate": 0, "token_ingresso": 0, "token_uscita": 0,
                                           "costo_reale_eur": 0.0},
                  tetti, imp.piano, imp.cambio_usd_eur, imp.cambio_da_aggiornare)
    if conn.execute("SELECT to_regclass('chiamate_api')").fetchone()[0] is None:
        return vuoto  # migrazione 003 non ancora applicata
    from gare.db_schede import ArchivioSchede

    archivio = ArchivioSchede(conn)
    vuoto.spese_eur = archivio.spese_periodi(inizi)
    vuoto.uso_giorno = archivio.uso_dal(inizi["giorno"])
    return vuoto


@dataclass
class Versione:
    id_fonte: str
    data_pubblicazione: date | None
    scadenza: date | None
    rettifica_di: str
    motivo_modifica: str


def etichetta_versione(v: Versione, scaricati: set[str]) -> str:
    """'originale' | 'rettifica di X: motivo' | 'rettifica di X (originale non scaricato)'."""
    if not v.rettifica_di:
        return "originale"
    testo = f"rettifica di {v.rettifica_di}"
    if v.rettifica_di not in scaricati:
        testo += " (originale non scaricato)"
    if v.motivo_modifica:
        testo += f": {v.motivo_modifica[:90]}"
    return testo


def leggi_versioni(conn, id_procedura: str) -> list[Versione]:
    righe = conn.execute(
        "SELECT id_fonte, data_pubblicazione, scadenza, rettifica_di, motivo_modifica FROM bandi"
        " WHERE fonte = 'TED' AND id_procedura = %s ORDER BY data_pubblicazione NULLS FIRST, id_fonte",
        (id_procedura,),
    ).fetchall()
    return [Versione(*r) for r in righe]


ESCLUSI = ("image", "tts", "audio", "live", "transcribe", "omni", "embedding")


def modelli_per_scheda(nomi: list[str]) -> list[str]:
    """Dai modelli della chiave, quelli di testo di classe Flash/Flash-Lite/Pro, i più recenti per primi."""
    adatti = [n for n in nomi if ("flash" in n or "-pro" in n) and not any(x in n for x in ESCLUSI)]

    def versione(nome: str):
        numero = nome.removeprefix("gemini-").split("-")[0]
        try:
            return tuple(int(p) for p in numero.split("."))
        except ValueError:
            return (0,)
    return sorted(adatti, key=lambda n: (versione(n), "lite" not in n, "preview" not in n), reverse=True)


def descrivi_prezzo(modello: str) -> str:
    """'0,75 $ / 3,75 $ per milione di token (listino del 2026-11-30)' oppure 'prezzo da verificare'."""
    from gare.costi import ConfigurazioneCosti, prezzo_modello

    if limiti_gratuiti(modello).non_disponibile:
        return "non disponibile col piano gratuito (limiti 0)"
    try:
        p = prezzo_modello(modello)
    except ConfigurazioneCosti:
        return "prezzo da verificare (non in prezzi_modelli.toml)"
    if not p.verificato:
        return "prezzo da verificare"
    testo = f"{p.usd_ingresso:.2f} $ / {p.usd_uscita:.2f} $ per milione di token".replace(".", ",")
    return f"{testo} (listino del {p.verificato})"


def limiti_gratuiti(modello: str):
    """Limiti del piano gratuito da prezzi_modelli.toml (vuoti se non verificati)."""
    from gare.costi import limiti_gratuiti as leggi

    return leggi(modello)


@dataclass
class ContatoreLimite:
    nome: str               # 'Richieste oggi', ...
    usato: int
    limite: int | None      # None = limite non verificato

    @property
    def quota(self) -> float | None:
        return None if not self.limite else self.usato / self.limite

    @property
    def stato(self) -> str:
        if self.limite is None:
            return "limite non verificato"
        if self.limite == 0:
            return "non disponibile"
        q = self.quota
        return "raggiunto" if q >= 1 else "oltre l'80%" if q >= 0.8 else "ok"


def contatori_limiti(uso: dict, limiti) -> list[ContatoreLimite]:
    """Uso registrato in chiamate_api confrontato con i limiti del piano gratuito del modello."""
    return [
        ContatoreLimite("Richieste oggi", uso["richieste_oggi"], limiti.richieste_al_giorno),
        ContatoreLimite("Richieste nell'ultimo minuto", uso["richieste_minuto"], limiti.richieste_al_minuto),
        ContatoreLimite("Token nell'ultimo minuto", uso["token_minuto"], limiti.token_al_minuto),
    ]


def limite_google_recente(uso: dict, ora: datetime, minuti: int = 60) -> bool:
    """Un 429 ricevuto nell'ultima ora: il cruscotto lo mostra come 'limite di Google raggiunto'."""
    ultimo = uso.get("ultimo_429")
    return ultimo is not None and (ora - ultimo).total_seconds() <= minuti * 60


def leggi_uso_modello(conn, modello: str, ora: datetime | None = None) -> dict:
    from gare.costi import FUSO, inizi_periodi

    ora = ora or datetime.now(FUSO)
    vuoto = {"richieste_oggi": 0, "richieste_minuto": 0, "token_minuto": 0, "ultimo_429": None}
    if conn.execute("SELECT to_regclass('chiamate_api')").fetchone()[0] is None:
        return vuoto
    from gare.db_schede import ArchivioSchede

    return ArchivioSchede(conn).uso_modello(modello, inizi_periodi(ora)["giorno"], ora)


# ---------------------------------------------------------------- schede del disciplinare (compito 3) per il cruscotto

def leggi_schede_ultime(conn) -> dict[str, dict]:
    """id_procedura -> ultima scheda completa (anche se fatta su una versione precedente dell'avviso).

    Le schede restano dizionari: così si leggono anche quelle delle versioni precedenti del prompt.
    """
    if conn.execute("SELECT to_regclass('schede_gara')").fetchone()[0] is None:
        return {}
    righe = conn.execute(
        "SELECT DISTINCT ON (b.fonte, b.id_procedura) b.id_procedura, s.bando_id, s.modello, s.versione_prompt,"
        " s.scheda, s.calcoli, s.citazioni_non_verificate, s.creato, s.id, b.data_pubblicazione, s.qualita"
        " FROM schede_gara s JOIN bandi b ON b.id = s.bando_id WHERE s.stato = 'completa'"
        " ORDER BY b.fonte, b.id_procedura, s.id DESC").fetchall()
    schede = {r[0]: {"bando_id": r[1], "modello": r[2], "versione_prompt": r[3], "scheda": r[4], "calcoli": r[5],
                     "non_verificate": r[6], "creato": r[7], "scheda_id": r[8], "data_pubblicazione": r[9],
                     "sintesi": None, "qualita": r[10]} for r in righe}
    if schede and conn.execute("SELECT to_regclass('sintesi_requisiti')").fetchone()[0] is not None:
        # la più recente non in errore (un errore di rete non cancella le frasi buone); frasi e problemi via to_jsonb:
        # così si legge anche un database senza la migrazione 011 (sintesi ibrida)
        for scheda_id, stato, testo, impronta, profilo, versione, frasi, problemi in conn.execute(
                "SELECT DISTINCT ON (scheda_id) scheda_id, stato, testo, impronta_profilo, profilo, versione_prompt,"
                " to_jsonb(r) -> 'frasi', to_jsonb(r) -> 'problemi'"
                " FROM sintesi_requisiti r ORDER BY scheda_id, (stato = 'errore'), creato DESC").fetchall():
            for d in schede.values():
                if d["scheda_id"] == scheda_id:
                    d["sintesi"] = {"stato": stato, "testo": testo, "impronta": impronta, "profilo": profilo,
                                    "versione_prompt": versione, "frasi": frasi, "problemi": problemi or []}
    return schede


def avvisi_scheda(dati_scheda: dict | None) -> tuple[list[str], list[str]]:
    """(avvisi in evidenza, altri da verificare). In evidenza: requisiti presenti solo per una parte dei lotti."""
    if not dati_scheda:
        return [], []
    tutti = list((dati_scheda.get("calcoli") or {}).get("da_verificare") or [])
    evidenza = [a for a in tutti if a.startswith("Requisiti indicati solo per")]
    return evidenza, [a for a in tutti if a not in evidenza]


def leggi_totale_chiamate(conn) -> dict:
    """Totale di tutte le chiamate registrate (per la demo, dove i periodi «oggi/settimana» non hanno senso)."""
    r = conn.execute("SELECT count(*), coalesce(sum(token_ingresso), 0), coalesce(sum(token_uscita), 0),"
                     " coalesce(sum(costo_eur), 0), count(DISTINCT bando_id) FROM chiamate_api").fetchone()
    return {"chiamate": r[0], "token_ingresso": r[1], "token_uscita": r[2], "costo_eur": float(r[3]), "gare": r[4]}


# ---------------------------------------------------------------- Home 3D (compito 9): stato dei reparti

STATI_REPARTO = ("lavoro", "attesa", "errore", "fermo", "in_arrivo")
NOMI_STATI = {"lavoro": "al lavoro", "attesa": "in attesa", "errore": "errore", "fermo": "fermo",
              "in_arrivo": "in arrivo"}


@dataclass
class Reparto:
    """Un edificio del campus: stato vero dal database e dai log, 1-2 numeri sull'etichetta, dettaglio al passaggio."""
    chiave: str                 # 'gare' | 'schede' | 'scadenziario' | 'archivio_studio' | 'redazione' | 'email' | 'contabilita'
    nome: str
    stato: str                  # uno di STATI_REPARTO
    etichette: list[str] = field(default_factory=list)
    dettaglio: list[str] = field(default_factory=list)
    scheda: str | None = None   # scheda del cruscotto che si apre col clic (None = non cliccabile)
    motivo: str = ""            # perché questo stato, in una frase

    def come_dict(self) -> dict:
        return {"chiave": self.chiave, "nome": self.nome, "stato": self.stato, "etichette": self.etichette,
                "dettaglio": self.dettaglio, "scheda": self.scheda, "motivo": self.motivo}


def _plurale(n: int, uno: str, molti: str) -> str:
    return f"{n} {uno if n == 1 else molti}"


def gare_da_decidere(gare: list[Gara], decisioni: dict, oggi: date) -> list[Gara]:
    """Passano il filtro, il modello non le ha escluse, non sono scadute e nessuno ha ancora deciso."""
    return [g for g in gare if g.passa and g.giudizio != "non pertinente" and g.id_procedura not in decisioni
            and not ((d := g.giorni_mancanti(oggi)) is not None and d < 0)]


def _passo_fallito(giri: dict, passo: str) -> str | None:
    """Nome del giro più recente se in quel giro il passo è fallito (codice diverso da 0), altrimenti None."""
    recenti = sorted((g for g in giri.values() if g.inizio), key=lambda g: g.inizio, reverse=True)
    for g in recenti:
        if passo in g.passi:
            return g.giro if g.passi[passo] not in (0, "0") else None
    return None


def stati_reparti(gare: list[Gara], ultima: UltimaRicerca | None, decisioni: dict, schede: dict, scadenze: list,
                  oggi: date, *, coda_schede: int = 0, ricerca_in_corso: bool = False,
                  giro_in_corso: str | None = None, giri: dict | None = None,
                  avviso_mattina: str | None = None, proroghe: list | None = None,
                  studio: dict | None = None, redazione: dict | None = None) -> list[Reparto]:
    """Stato di ogni reparto, con la stessa logica del Riepilogo. Nessun movimento finto: 'lavoro' solo con un
    giro o una ricerca davvero in corso.

    Priorità: errore > lavoro > attesa > fermo.
    """
    from gare import scadenziario as scad

    giri = giri or {}
    r = riepiloga(gare, ultima, oggi)
    reparti = []

    # ---- Gare: ricerca su TED, filtro e valutazione rapida
    da_decidere = gare_da_decidere(gare, decisioni, oggi)
    nuovi = ultima.nuovi if ultima and ultima.nuovi is not None else None
    etichette = ([_plurale(nuovi, "bando nuovo", "bandi nuovi")] if nuovi is not None else []) + \
                [_plurale(len(da_decidere), "da decidere", "da decidere")]
    dettaglio = [f"Ultima ricerca: {ultima.iniziata:%d/%m %H:%M}" if ultima and ultima.iniziata
                 else "Nessuna ricerca registrata",
                 f"Passano il filtro: {r.passano} su {r.totale}", f"Pertinenti per il modello: {r.pertinenti}",
                 f"Da valutare: {r.da_valutare}", f"Scadono entro 7 giorni: {r.scadono_7_giorni}"]
    if ultima and ultima.errore:
        stato, motivo = "errore", f"Ultima ricerca fermata da un errore: {ultima.errore}"
    elif (giro := _passo_fallito(giri, "ricerca")):
        stato, motivo = "errore", f"Ricerca non riuscita nel giro {giro}"
    elif avviso_mattina:
        stato, motivo = "errore", avviso_mattina
    elif ricerca_in_corso or giro_in_corso == "mattina":
        stato, motivo = "lavoro", "Ricerca su TED in corso"
    elif da_decidere or r.da_valutare:
        stato = "attesa"
        motivo = ("Gare da decidere" if da_decidere else "Gare da valutare col modello locale")
    else:
        stato, motivo = "fermo", "Nessuna gara in attesa"
    reparti.append(Reparto("gare", "Gare", stato, etichette, dettaglio, "Riepilogo", motivo))

    # ---- Schede: lettura dei disciplinari (coda del piano gratuito)
    pronte = len(schede)
    ridotte = sum(1 for s in schede.values() if s.get("qualita") == "ridotta")
    etichette = [_plurale(pronte, "scheda pronta", "schede pronte")] + \
                ([_plurale(coda_schede, "in coda", "in coda")] if coda_schede else [])
    dettaglio = [f"Schede del disciplinare: {pronte}", f"In coda: {coda_schede}",
                 f"Di qualità ridotta (da rifare): {ridotte}"]
    if (giro := _passo_fallito(giri, "coda_schede")):
        stato, motivo = "errore", f"Coda delle schede non riuscita nel giro {giro}"
    elif giro_in_corso:
        stato, motivo = "lavoro", f"Giro {giro_in_corso} in corso: coda delle schede"
    elif coda_schede or ridotte:
        stato, motivo = "attesa", "Schede in coda" if coda_schede else "Schede di qualità ridotta da rifare"
    else:
        stato, motivo = "fermo", "Nessuna scheda in coda"
    reparti.append(Reparto("schede", "Schede", stato, etichette, dettaglio, "Risultati", motivo))

    # ---- Scadenziario: chiarimenti, sopralluoghi e offerte delle gare decise
    future = scad.visibili(scadenze, oggi)
    vicine = [s for s in future if s.urgenza(oggi) in ("rossa", "ambra")]  # come i colori dello scadenziario
    prossima = scad.prossima(scadenze, oggi)
    etichette = ([f"prossima {prossima.data:%d/%m}"] if prossima else ["nessuna scadenza"]) + \
                ([_plurale(len(vicine), "urgente", "urgenti")] if vicine else [])
    dettaglio = [f"Scadenze in arrivo: {len(future)}", f"Urgenti (meno di 7 giorni): {len(vicine)}"]
    if prossima:
        dettaglio.append(f"Prossima: {scad.TIPI[prossima.tipo]} di {prossima.id_fonte} il {prossima.data:%d/%m/%Y}")
    if proroghe:
        dettaglio.append(_plurale(len(proroghe), "proroga da vedere", "proroghe da vedere"))
    if vicine or proroghe:
        stato, motivo = "attesa", "Scadenze a meno di 7 giorni" if vicine else "Proroghe da vedere"
    else:
        stato, motivo = "fermo", "Nessuna scadenza vicina"
    reparti.append(Reparto("scadenziario", "Scadenziario", stato, etichette, dettaglio, "Scadenziario", motivo))

    reparti.append(reparto_archivio_studio(studio))
    reparti.append(reparto_redazione(redazione))

    # ---- reparti in arrivo: grigi, non cliccabili
    for chiave, nome in (("email", "Email"), ("contabilita", "Contabilità")):
        reparti.append(Reparto(chiave, nome, "in_arrivo", ["in arrivo"], [], None, "Reparto non ancora attivo"))
    return reparti


def reparto_archivio_studio(studio: dict | None) -> Reparto:
    """Compito 17, blocco 3: l'archivio dello studio (documenti, campi da decidere, scadenze). Solo numeri."""
    from gare.studio.riassunto import vuoto

    s = studio or vuoto()
    nome = "Archivio dello studio"
    if s["errore"]:
        return Reparto("archivio_studio", nome, "errore", ["non leggibile"], [s["errore"]], None,
                       "L'indice dei documenti dello studio non si legge")
    etichette = [_plurale(s["documenti"], "documento", "documenti")]
    if s["avvisi"]:
        etichette.append(_plurale(s["avvisi"], "scadenza", "scadenze"))
    elif s["da_decidere"]:
        etichette.append(f"{s['da_decidere']} da decidere")
    dettaglio = [f"Documenti: {s['documenti']} ({s['indicizzati']} con testo, {s['scansioni']} scansioni)",
                 f"Campi da decidere: {s['da_decidere']} · documenti da estrarre: {s['da_estrarre']}",
                 f"Scadenze entro la soglia: {s['avvisi']}" + (f" · da inserire a mano: {s['da_inserire']}"
                                                                if s["da_inserire"] else "")]
    if not s["documenti"]:
        stato, motivo = "fermo", "Archivio vuoto: carica visura, CV, certificati, polizze, DURC"
    elif s["rosse"]:
        stato, motivo = "attesa", _plurale(s["rosse"], "documento scaduto o in scadenza", "documenti scaduti o in scadenza") \
            + " entro 7 giorni"
    elif s["avvisi"] or s["da_inserire"]:
        stato, motivo = "attesa", "Scadenze dello studio da controllare"
    elif s["da_decidere"] or s["da_estrarre"]:
        stato, motivo = "attesa", "Campi proposti dal modello locale da confermare"
    else:
        stato, motivo = "fermo", "Archivio in ordine"
    return Reparto("archivio_studio", nome, stato, etichette, dettaglio, None, motivo)   # solo nel gioco


def reparto_redazione(redazione: dict | None) -> Reparto:
    """Compito 17, blocco 4: le bozze della Domanda per le gare con «Partecipo» (solo nel gioco)."""
    r = redazione or {"gare": 0, "senza_scheda": 0, "bozze": 0, "agenti": {}}
    mancano = max((a["mancano"] for a in r["agenti"].values()), default=0)
    etichette = [_plurale(r["bozze"], "bozza", "bozze")] + ([f"{mancano} da preparare"] if mancano else [])
    dettaglio = [f"Gare con «Partecipo»: {r['gare']}", f"Bozze in DOCX: {r['bozze']}"]
    if r["senza_scheda"]:
        dettaglio.append(f"Senza scheda del disciplinare: {r['senza_scheda']}")
    if mancano:
        stato, motivo = "attesa", _plurale(mancano, "gara", "gare") + " con bozze da preparare"
    else:
        stato = "fermo"
        motivo = "Bozze pronte da controllare" if r["bozze"] else "Nessuna gara con «Partecipo» e la scheda pronta"
    return Reparto("redazione", "Ufficio Redazione", stato, etichette, dettaglio, None, motivo)


def leggi_coda_schede(conn) -> int:
    """Schede in attesa nella coda del piano gratuito (0 se la migrazione 008 non c'è)."""
    if conn.execute("SELECT to_regclass('coda_schede')").fetchone()[0] is None:
        return 0
    return conn.execute("SELECT count(*) FROM coda_schede WHERE stato = 'in_attesa'").fetchone()[0]


# ---------------------------------------------------------------- uffici (compito 10): stato per agente

@dataclass
class DatiAgenti:
    """Quello che serve ai pannelli degli agenti, letto dal database (leggi_dati_agenti) o simulato nei test."""
    esaminati: int = 0                      # esiti del filtro dell'ultima ricerca
    passati: int = 0
    errori_ricerca: list[tuple[datetime, str]] = field(default_factory=list)
    triage_ultimo: datetime | None = None
    triage_modello: str | None = None
    triage_valutati: int = 0                # nell'ultima ricerca
    triage_pertinenti: int = 0
    errori_triage: list[tuple[datetime, str]] = field(default_factory=list)
    scheda_ultima: dict | None = None       # creato, modello, qualita, id_fonte
    errori_schede: list[tuple[datetime, str]] = field(default_factory=list)
    spesa: dict[str, dict] = field(default_factory=dict)   # compito -> chiamate, costo_eur, mese_eur, ultima
    sintesi_ultima: dict | None = None      # creato, stato, modello, id_fonte
    sintesi_conteggi: dict[str, int] = field(default_factory=dict)
    errori_sintesi: list[tuple[datetime, str]] = field(default_factory=list)
    raccolte: list[dict] = field(default_factory=list)     # Raccoglitore (migrazione 010), le più recenti prima


@dataclass
class StatoAgente:
    chiave: str
    stato: str                              # uno di STATI_REPARTO
    motivo: str
    ultimo_lavoro: str = ""
    quando: datetime | None = None
    esito: str = ""
    errori: list[str] = field(default_factory=list)
    spesa: dict | None = None               # None = la funzione non usa API
    modello: str = ""
    ridotta: bool = False                   # qualità ridotta (modello di ripiego): in evidenza

    def come_dict(self) -> dict:
        return {"chiave": self.chiave, "stato": self.stato, "motivo": self.motivo}


def _quando(v: datetime | None) -> str:
    return f"{v.astimezone():%d/%m %H:%M}" if v else "—"


def _errori(voci: list[tuple[datetime, str]], quanti: int = 3) -> list[str]:
    return [f"{_quando(q)} · {testo[:160]}" for q, testo in sorted(voci, key=lambda x: x[0], reverse=True)[:quanti]]


def conta_esiti_requisiti(schede: dict, oggi: date, profilo: Path | None = None) -> tuple[dict[str, int], list[str]]:
    """Lo stesso confronto del riquadro «Requisiti dello studio», su tutte le schede: esiti per lotto ed errori."""
    from gare.curriculum import Curriculum
    from gare.requisiti import Equivalenze, confronta
    from gare.scheda import VERSIONI_CON_LOTTI
    from gare.scheda_gara import SchedaGara
    from gare.valuta_requisiti import profilo_predefinito

    conteggi = {"posso": 0, "raggruppamento": 0, "non_posso": 0, "da_verificare": 0}
    errori = []
    try:
        cv, eq = Curriculum.da_file(profilo or profilo_predefinito()), Equivalenze.da_file()
    except Exception as e:
        return conteggi, [f"Profilo non leggibile: {type(e).__name__}: {e}"]
    for id_procedura, d in schede.items():
        if d.get("versione_prompt") not in VERSIONI_CON_LOTTI:
            continue
        try:
            anno = (d.get("data_pubblicazione") or oggi).year
            for lotto in confronta(SchedaGara.model_validate(d["scheda"]), cv, anno, eq, qualita=d.get("qualita") or "piena"):
                conteggi[lotto.esito] = conteggi.get(lotto.esito, 0) + 1
        except Exception as e:
            errori.append(f"{id_procedura}: {type(e).__name__}: {e}")
    return conteggi, errori


def stati_agenti(agenti, dati: DatiAgenti, gare: list[Gara], ultima: UltimaRicerca | None, decisioni: dict,
                 schede: dict, scadenze: list, oggi: date, *, coda_schede: int = 0, ricerca_in_corso: bool = False,
                 giro_in_corso: str | None = None, giri: dict | None = None, avviso_mattina: str | None = None,
                 proroghe: list | None = None, esiti_requisiti: tuple[dict, list] | None = None,
                 studio: dict | None = None, redazione: dict | None = None) -> dict[str, StatoAgente]:
    """Stato di ogni agente dai dati veri, con la stessa logica dei reparti (stati_reparti). Nessun movimento finto:
    "lavoro" solo con una ricerca o un giro davvero in corso. Priorità: errore > lavoro > attesa > fermo."""
    from gare import decisioni as dec
    from gare import scadenziario as scad

    giri = giri or {}
    r = riepiloga(gare, ultima, oggi)
    da_decidere = gare_da_decidere(gare, decisioni, oggi)
    giro_ricerca = ricerca_in_corso or giro_in_corso == "mattina"

    def spesa(agente):
        if not agente.spesa:
            return None
        voci = [dati.spesa.get(c, {}) for c in agente.spesa]
        return {"chiamate": sum(v.get("chiamate", 0) for v in voci), "costo_eur": sum(v.get("costo_eur", 0.0) for v in voci),
                "mese_eur": sum(v.get("mese_eur", 0.0) for v in voci)}

    def r_ricerca(a):
        errori = _errori(dati.errori_ricerca)
        if ultima and ultima.errore:
            s, m = "errore", f"Ultima ricerca fermata da un errore: {ultima.errore}"
        elif (giro := _passo_fallito(giri, "ricerca")):
            s, m = "errore", f"Ricerca non riuscita nel giro {giro}"
        elif avviso_mattina:
            s, m = "errore", avviso_mattina
        elif giro_ricerca:
            s, m = "lavoro", "Ricerca su TED in corso"
        else:
            s, m = "fermo", "Nessuna ricerca in corso"
        lavoro = (f"{dati.esaminati} bandi letti, {dati.passati} passati il filtro · {ultima.trovati or 0} avvisi da TED, "
                  f"{ultima.nuovi or 0} nuovi, {ultima.rettifiche or 0} rettifiche") if ultima else "Nessuna ricerca registrata"
        esito = "" if not ultima else "errore" if ultima.errore else "conclusa" if ultima.finita else "non conclusa"
        return StatoAgente(a.chiave, s, m, lavoro, ultima.iniziata if ultima else None, esito, errori,
                           modello="nessun modello: filtro in codice (CPV, regioni, importo per lotto, scadenza)")

    def r_triage(a):
        if giro_ricerca:
            s, m = "lavoro", "Valutazione rapida in corso con la ricerca"
        elif r.da_valutare:
            s, m = "attesa", f"{_plurale(r.da_valutare, 'bando', 'bandi')} da valutare: LM Studio era spento o ha risposto male"
        else:
            s, m = "fermo", "Nessun bando da valutare"
        lavoro = (f"{dati.triage_valutati} valutati nell'ultima ricerca, {dati.triage_pertinenti} pertinenti · "
                  f"in archivio {r.pertinenti} pertinenti su {r.passano} che passano il filtro")
        return StatoAgente(a.chiave, s, m, lavoro, dati.triage_ultimo, "ok" if dati.triage_ultimo else "", _errori(dati.errori_triage),
                           modello=f"{dati.triage_modello} (locale, LM Studio)" if dati.triage_modello else "modello locale (LM Studio)")

    def r_scheda(a):
        ridotte = sum(1 for d in schede.values() if d.get("qualita") == "ridotta")
        if (giro := _passo_fallito(giri, "coda_schede")):
            s, m = "errore", f"Coda delle schede non riuscita nel giro {giro}"
        elif giro_in_corso:
            s, m = "lavoro", f"Giro {giro_in_corso} in corso: coda delle schede"
        elif coda_schede or ridotte:
            s, m = "attesa", (f"{_plurale(coda_schede, 'scheda', 'schede')} in coda" if coda_schede
                              else f"{_plurale(ridotte, 'scheda', 'schede')} di qualità ridotta da rifare")
        else:
            s, m = "fermo", "Nessuna scheda in coda"
        u = dati.scheda_ultima
        lavoro = (f"Scheda di {u['id_fonte']}" + (" (qualità ridotta)" if u.get("qualita") == "ridotta" else "")
                  + f" · {_plurale(len(schede), 'scheda pronta', 'schede pronte')}, {coda_schede} in coda") if u else "Nessuna scheda"
        return StatoAgente(a.chiave, s, m, lavoro, u["creato"] if u else None, "completa" if u else "", _errori(dati.errori_schede),
                           spesa(a), (u or {}).get("modello", "Gemini (API)"), bool(u and u.get("qualita") == "ridotta"))

    def r_requisiti(a):
        conteggi, errori = esiti_requisiti or conta_esiti_requisiti(schede, oggi)
        da_guardare = [g for g in da_decidere if g.id_procedura in schede]
        if errori:
            s, m = "errore", f"Confronto non riuscito per {_plurale(len(errori), 'scheda', 'schede')}"
        elif da_guardare:
            s, m = "attesa", f"{_plurale(len(da_guardare), 'gara', 'gare')} con i requisiti pronti e nessuna decisione"
        else:
            s, m = "fermo", "Nessun requisito da guardare"
        lotti = sum(conteggi.values())
        lavoro = (f"{_plurale(len(schede), 'scheda verificata', 'schede verificate')}, {_plurale(lotti, 'lotto', 'lotti')}: "
                  f"{conteggi['posso']} posso, {conteggi['raggruppamento']} in raggruppamento, "
                  f"{conteggi['non_posso']} non posso, {conteggi['da_verificare']} da verificare")
        ultima_scheda = max((d["creato"] for d in schede.values() if d.get("creato")), default=None)
        return StatoAgente(a.chiave, s, m, lavoro, ultima_scheda, "calcolato ora", errori[:3],
                           modello="nessun modello: confronto in codice col profilo dello studio")

    def r_sintesi(a):
        u = dati.sintesi_ultima
        senza = sum(1 for d in schede.values() if not d.get("sintesi") or d["sintesi"]["stato"] != "ok")
        if u and u["stato"] == "errore":
            s, m = "errore", "L'ultima sintesi non è riuscita"
        elif giro_in_corso:
            s, m = "lavoro", f"Giro {giro_in_corso} in corso"
        elif senza:
            s, m = "attesa", f"{_plurale(senza, 'scheda', 'schede')} senza sintesi valida"
        else:
            s, m = "fermo", "Tutte le schede hanno la sintesi"
        c = dati.sintesi_conteggi
        lavoro = (f"Sintesi di {u['id_fonte']}: {u['stato']} · {c.get('ok', 0)} valide, {c.get('scartata', 0)} scartate, "
                  f"{c.get('errore', 0)} non riuscite") if u else "Nessuna sintesi"
        return StatoAgente(a.chiave, s, m, lavoro, u["creato"] if u else None, u["stato"] if u else "",
                           _errori(dati.errori_sintesi), spesa(a), (u or {}).get("modello", "Gemini (API)"))

    def r_decisioni(a):
        if da_decidere:
            s, m = "attesa", f"{_plurale(len(da_decidere), 'gara', 'gare')} da decidere"
        else:
            s, m = "fermo", "Nessuna gara da decidere"
        conta = {k: sum(d.decisione == k for d in decisioni.values()) for k in dec.DECISIONI}
        ultima_d = max(decisioni.values(), key=lambda d: (d.creato is not None, d.creato or 0), default=None)
        per_id = {g.id_procedura: g.id_fonte for g in gare}
        lavoro = (f"{ultima_d.etichetta} su {per_id.get(ultima_d.id_procedura, ultima_d.id_procedura)} ({ultima_d.chi}) · "
                  f"{conta['partecipo']} partecipo, {conta['da_approfondire']} da approfondire, {conta['scarto']} scartate"
                  ) if ultima_d else "Nessuna decisione registrata"
        return StatoAgente(a.chiave, s, m, lavoro, ultima_d.creato if ultima_d else None, "registrata" if ultima_d else "",
                           modello="nessun modello: decide la persona")

    def r_scadenze(a):
        future = scad.visibili(scadenze, oggi)
        vicine = [x for x in future if x.urgenza(oggi) in ("rossa", "ambra")]
        prossima = scad.prossima(scadenze, oggi)
        if vicine or proroghe:
            s, m = "attesa", (f"{_plurale(len(vicine), 'scadenza', 'scadenze')} a meno di 7 giorni" if vicine
                              else f"{_plurale(len(proroghe), 'proroga', 'proroghe')} da vedere")
        else:
            s, m = "fermo", "Nessuna scadenza vicina"
        lavoro = (f"{_plurale(len(future), 'scadenza in arrivo', 'scadenze in arrivo')}"
                  + (f", prossima: {scad.TIPI[prossima.tipo]} di {prossima.id_fonte} il {prossima.data:%d/%m/%Y}" if prossima else ""))
        return StatoAgente(a.chiave, s, m, lavoro, None, "", modello="nessun modello: date dalla scheda o da TED")

    def r_raccolta(a):
        rac = dati.raccolte
        from gare.raccoglitore.archivio import ancora_a_mano
        con_scheda = {g.id for g in gare if g.id_procedura in schede}
        a_mano = [x for x in rac if ancora_a_mano(x, x["bando_id"] in con_scheda)
                  and not any(g.id == x["bando_id"] and decisioni.get(g.id_procedura) for g in gare)]
        errori = [f"{x['id_fonte']}: {x['motivo']}" for x in rac if x["stato"] == "errore"][:3]
        if (giro := _passo_fallito(giri, "raccoglitore")):
            s, m = "errore", f"Raccoglitore non riuscito nel giro {giro}"
        elif giro_ricerca or giro_in_corso == "manuale":
            s, m = "lavoro", "Raccolta dei documenti con il giro"
        elif a_mano:
            s, m = "attesa", f"{_plurale(len(a_mano), 'gara', 'gare')} con i documenti da caricare a mano o da controllare"
        else:
            s, m = "fermo", "Nessuna gara da raccogliere"
        con_doc = sum(x["stato"] in ("scaricati", "da_controllare") for x in rac)
        u = rac[0] if rac else None
        lavoro = (f"{u['id_fonte']}: {NOMI_RACCOLTA.get(u['stato'], u['stato'])} · {len(rac)} gare viste, "
                  f"{con_doc} con i documenti, {sum(x['stato'] == 'da_caricare_a_mano' for x in rac)} a mano"
                  ) if u else "Nessuna raccolta"
        return StatoAgente(a.chiave, s, m, lavoro, u["aggiornato"] if u else None,
                           NOMI_RACCOLTA.get(u["stato"], "") if u else "", errori,
                           modello="nessun modello: solo pagine pubbliche (robots.txt rispettato, niente login)")

    # ---- compito 17, blocco 3: i tre agenti dell'Archivio dello studio (solo numeri, mai il testo dei documenti)
    from gare import demo as _demo
    from gare.studio.riassunto import vuoto
    st = studio or vuoto()
    in_demo = _demo.attiva()      # nella demo niente LM Studio: stati e modelli dai dati fittizi

    def _non_leggibile(a):
        return StatoAgente(a.chiave, "errore", st["errore"], "Indice dei documenti non leggibile")

    def r_studio_indice(a):
        if st["errore"]:
            return _non_leggibile(a)
        senza = st["pezzi"] - st["con_vettore"]
        if st["scansioni"]:
            s, m = "attesa", f"{_plurale(st['scansioni'], 'documento scansionato', 'documenti scansionati')}: dati da inserire a mano"
        elif in_demo and st["documenti"]:
            s, m = "fermo", f"Pronto: {_plurale(st['documenti'], 'documento fittizio', 'documenti fittizi')}, ricerca per parole"
        elif senza and st["documenti"]:
            s, m = "attesa", f"{senza} pezzi senza vettore: la ricerca per significato li aggiunge quando LM Studio risponde"
        elif st["documenti"]:
            s, m = "fermo", "Tutti i documenti indicizzati"
        else:
            s, m = "fermo", "Nessun documento caricato"
        lavoro = (f"Ultimo caricato: {st['ultimo_documento']} · {_plurale(st['documenti'], 'documento', 'documenti')}, "
                  f"{st['pezzi']} pezzi, {st['con_vettore']} con vettore") if st["documenti"] else "Nessun documento"
        quando = datetime.fromisoformat(st["ultimo_caricamento"]) if st["ultimo_caricamento"] else None
        return StatoAgente(a.chiave, s, m, lavoro, quando, "indicizzato" if st["documenti"] else "",
                           modello="demo: ricerca per parole (FTS5), nessun modello" if in_demo
                           else "nomic-embed-text (locale, LM Studio) per il significato · parole sempre (FTS5)")

    def r_studio_estrazione(a):
        if st["errore"]:
            return _non_leggibile(a)
        u = st["ultima_estrazione"]
        if u and u["esito"] == "errore":
            s, m = "attesa", "Ultima estrazione non riuscita: LM Studio spento o modello non caricato"
        elif st["da_decidere"]:
            s, m = "attesa", f"{st['da_decidere']} campi proposti da confermare, modificare o scartare"
        elif st["da_estrarre"]:
            s, m = "attesa", f"{_plurale(st['da_estrarre'], 'documento', 'documenti')} ancora da leggere"
        else:
            s, m = "fermo", "Nessun campo da decidere"
        lavoro = (f"{u['documento']}: {u['esito']}" + (f" in {u['secondi']} s" if u.get("secondi") else "")
                  + f" · {st['estratti']} documenti letti") if u else "Nessuna estrazione"
        quando = datetime.fromisoformat(u["quando"]) if u else None
        return StatoAgente(a.chiave, s, m, lavoro, quando, u["esito"] if u else "", list(st["errori_estrazione"]),
                           modello="demo: risposte preparate, nessun modello" if in_demo
                           else f"{st['modello_estrazione'] or 'qwen/qwen3-4b-2507'} (locale, LM Studio): mai le API")

    def r_studio_scadenze(a):
        if st["errore"]:
            return _non_leggibile(a)
        if st["rosse"]:
            s, m = "attesa", _plurale(st["rosse"], "scadenza", "scadenze") + " passate o entro 7 giorni"
        elif st["avvisi"]:
            s, m = "attesa", _plurale(st["avvisi"], "scadenza", "scadenze") + f" entro {st['soglia']} giorni"
        elif st["da_inserire"]:
            s, m = "attesa", f"{_plurale(st['da_inserire'], 'scansione', 'scansioni')} senza la data di scadenza"
        else:
            s, m = "fermo", "Nessuna scadenza vicina"
        p = st["prossima"]
        lavoro = (f"{_plurale(st['scadenze'], 'scadenza seguita', 'scadenze seguite')}"
                  + (f", prossima: {p['tipo_nome']} il {date.fromisoformat(p['data']):%d/%m/%Y}" if p else ""))
        return StatoAgente(a.chiave, s, m, lavoro, None, "",
                           modello="nessun modello: date dai campi confermati e da quelle inserite a mano")

    def r_redazione(a):                                          # compito 17, blocco 4
        n = ((redazione or {}).get("agenti") or {}).get(a.chiave) or {"mancano": 0, "bozze": 0, "ultima": None}
        if n["mancano"]:
            s, m = "attesa", _plurale(n["mancano"], "gara", "gare") + " con bozze da preparare"
        else:
            s, m = "fermo", "Bozze pronte da controllare" if n["bozze"] else "Nessuna bozza da preparare"
        u = n["ultima"]
        return StatoAgente(a.chiave, s, m, f"{u['file']} · {_plurale(n['bozze'], 'bozza', 'bozze')} in tutto" if u else "Nessuna bozza",
                           datetime.fromisoformat(u["creato"]) if u else None, "da controllare" if u else "",
                           modello="nessun modello: solo dati confermati, in locale")

    regole = {"redazione": r_redazione, "ricerca": r_ricerca, "studio_indice": r_studio_indice, "studio_estrazione": r_studio_estrazione,
              "studio_scadenze": r_studio_scadenze, "triage": r_triage, "scheda": r_scheda, "requisiti": r_requisiti,
              "raccolta": r_raccolta,
              "sintesi": r_sintesi, "decisioni": r_decisioni, "scadenze": r_scadenze,
              "in_arrivo": lambda a: StatoAgente(a.chiave, "in_arrivo", "Funzione non ancora attiva")}
    return {a.chiave: regole[a.regola](a) for a in agenti}


REGOLE_AGENTI = ("ricerca", "triage", "raccolta", "scheda", "requisiti", "sintesi", "decisioni", "scadenze", "in_arrivo",
                 "studio_indice", "studio_estrazione", "studio_scadenze", "redazione")
NOMI_RACCOLTA = {"scaricati": "documenti scaricati", "da_controllare": "documenti da controllare",
                 "da_caricare_a_mano": "documenti da caricare a mano", "errore": "errore, si riprova"}


def leggi_dati_agenti(conn, ora: datetime | None = None) -> DatiAgenti:
    from gare.costi import inizi_periodi

    d = DatiAgenti()
    q = lambda sql, *p: conn.execute(sql, p).fetchall()  # noqa: E731
    ultima = q("SELECT id FROM esecuzioni ORDER BY iniziata DESC LIMIT 1")
    if ultima:
        eid = ultima[0][0]
        d.esaminati, d.passati = q("SELECT count(*), count(*) FILTER (WHERE passa) FROM esiti_filtro"
                                   " WHERE esecuzione_id = %s", eid)[0]
        d.triage_valutati, d.triage_pertinenti = q(
            "SELECT count(*) FILTER (WHERE stato = 'valutato'), count(*) FILTER (WHERE pertinente)"
            " FROM valutazioni_triage WHERE esecuzione_id = %s", eid)[0]
    d.errori_ricerca = q("SELECT iniziata, errore FROM esecuzioni WHERE errore IS NOT NULL ORDER BY iniziata DESC LIMIT 3")
    if (t := q("SELECT creato, modello FROM valutazioni_triage ORDER BY creato DESC LIMIT 1")):
        d.triage_ultimo, d.triage_modello = t[0]
    d.errori_triage = q("SELECT creato, errore FROM valutazioni_triage WHERE errore IS NOT NULL ORDER BY creato DESC LIMIT 3")
    if (s := q("SELECT s.creato, s.modello, s.qualita, b.id_fonte FROM schede_gara s JOIN bandi b ON b.id = s.bando_id"
               " WHERE s.stato = 'completa' ORDER BY s.creato DESC LIMIT 1")):
        d.scheda_ultima = dict(zip(("creato", "modello", "qualita", "id_fonte"), s[0]))
    d.errori_schede = q("SELECT creato, modello || ': ' || coalesce(errore, 'errore') FROM chiamate_api"
                        " WHERE compito = 'scheda_disciplinare' AND esito = 'errore' ORDER BY creato DESC LIMIT 3")
    if conn.execute("SELECT to_regclass('coda_schede')").fetchone()[0] is not None:
        d.errori_schede += q("SELECT aggiornato, 'coda: ' || ultimo_errore FROM coda_schede"
                             " WHERE ultimo_errore IS NOT NULL ORDER BY aggiornato DESC LIMIT 3")
    mese = inizi_periodi(ora)["mese"]
    for compito, chiamate, costo, nel_mese in q(
            "SELECT compito, count(*), coalesce(sum(costo_eur), 0), coalesce(sum(costo_eur) FILTER (WHERE creato >= %s), 0)"
            " FROM chiamate_api GROUP BY compito", mese):
        d.spesa[compito] = {"chiamate": chiamate, "costo_eur": float(costo), "mese_eur": float(nel_mese)}
    if (s := q("SELECT r.creato, r.stato, r.modello, b.id_fonte FROM sintesi_requisiti r JOIN schede_gara s ON"
               " s.id = r.scheda_id JOIN bandi b ON b.id = s.bando_id ORDER BY r.creato DESC LIMIT 1")):
        d.sintesi_ultima = dict(zip(("creato", "stato", "modello", "id_fonte"), s[0]))
    d.sintesi_conteggi = dict(q("SELECT stato, count(*) FROM sintesi_requisiti GROUP BY stato"))
    d.errori_sintesi = q("SELECT creato, stato || ': ' || coalesce(errore, array_to_string(numeri_non_trovati, ', '))"
                         " FROM sintesi_requisiti WHERE stato <> 'ok' ORDER BY creato DESC LIMIT 3")
    if conn.execute("SELECT to_regclass('raccolte')").fetchone()[0] is not None:
        from gare.raccoglitore.archivio import leggi_raccolte
        d.raccolte = leggi_raccolte(conn)
    return d


# ---------------------------------------------------------------- compito 15: i numeri di un giro finito

MARGINE_OROLOGI = timedelta(minutes=2)       # i giri distano ore: il margine non prende righe di altri giri


def numeri_giro(conn, inizio: datetime, fine: datetime) -> dict:
    """Quello che il giro ha fatto tra inizio e fine (ora locale): bandi nuovi della ricerca, raccolte per esito,
    schede fatte o rimaste da fare, spesa delle chiamate API. Le tabelle mancanti contano zero."""
    # inizio e fine li scrive giro.ps1 con l'orologio del PC, «creato» e «aggiornato» vengono da quello del database:
    # un margine copre lo scarto (5/12: scheda registrata 1 s dopo la fine del giro e rimasta fuori dal conteggio)
    da, a = inizio.astimezone() - MARGINE_OROLOGI, fine.astimezone() + MARGINE_OROLOGI
    esiste = lambda t: conn.execute("SELECT to_regclass(%s)", (t,)).fetchone()[0] is not None
    n = {"bandi_nuovi": 0, "trovati": 0, "raccolte": {}, "schede_fatte": 0, "schede_da_fare": 0, "spesa_eur": 0.0}
    r = conn.execute("SELECT COALESCE(SUM(nuovi), 0), COALESCE(SUM(trovati), 0) FROM esecuzioni"
                     " WHERE iniziata BETWEEN %s AND %s", (da, a)).fetchone()
    n["bandi_nuovi"], n["trovati"] = int(r[0]), int(r[1])
    if esiste("raccolte"):
        n["raccolte"] = dict(conn.execute("SELECT stato, COUNT(*) FROM raccolte WHERE aggiornato BETWEEN %s AND %s"
                                          " GROUP BY stato", (da, a)).fetchall())
    if esiste("schede_gara"):
        r = conn.execute("SELECT COUNT(*) FILTER (WHERE stato = 'completa'), COUNT(*) FILTER (WHERE stato = 'da_fare')"
                         " FROM schede_gara WHERE creato BETWEEN %s AND %s", (da, a)).fetchone()
        n["schede_fatte"], n["schede_da_fare"] = int(r[0]), int(r[1])
    if esiste("chiamate_api"):
        n["spesa_eur"] = float(conn.execute("SELECT COALESCE(SUM(costo_eur), 0) FROM chiamate_api"
                                            " WHERE creato BETWEEN %s AND %s", (da, a)).fetchone()[0])
    return n


def righe_numeri_giro(n: dict) -> list[str]:
    """Le righe dell'avviso di fine giro (stesse nel 3D e nella vista classica)."""
    r = n.get("raccolte") or {}
    raccolte = r.get("scaricati", 0) + r.get("da_controllare", 0)
    return [
        f"Bandi nuovi: {n['bandi_nuovi']} (su {n['trovati']} trovati su TED)",
        f"Documenti raccolti: {raccolte} {'gara' if raccolte == 1 else 'gare'} · da caricare a mano: "
        f"{r.get('da_caricare_a_mano', 0)}" + (f" · errori: {r['errore']}" if r.get("errore") else ""),
        f"Schede fatte: {n['schede_fatte']}" + (f" · rimaste da fare: {n['schede_da_fare']}" if n["schede_da_fare"] else ""),
        f"Spesa del giro: {n['spesa_eur']:.2f} €".replace(".", ","),
    ]
