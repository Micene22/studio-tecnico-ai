"""Dati del cruscotto: stato dei servizi, riepilogo, tabella delle gare. La pagina Streamlit li chiama soltanto.

Lettura dal database con la connessione del backend (RLS attivo: mai l'API REST di Supabase).
Le query stanno qui; le trasformazioni e i filtri sono funzioni pure, testate senza database.
"""
import os
from dataclasses import dataclass, field
from datetime import date, datetime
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

    load_dotenv(CARTELLA_PROGETTO / ".env")
    profilo = os.getenv("PROFILO_HARDWARE", "standard")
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
        if criteri.entro_giorni is not None and (giorni is None or giorni > criteri.entro_giorni):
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


def leggi_spesa(conn, imp, ora: datetime | None = None) -> Spesa:
    from gare.costi import inizi_periodi

    inizi = inizi_periodi(ora)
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
        for scheda_id, stato, testo, impronta, profilo in conn.execute(
                "SELECT DISTINCT ON (scheda_id) scheda_id, stato, testo, impronta_profilo, profilo"
                " FROM sintesi_requisiti ORDER BY scheda_id, creato DESC").fetchall():
            for d in schede.values():
                if d["scheda_id"] == scheda_id:
                    d["sintesi"] = {"stato": stato, "testo": testo, "impronta": impronta, "profilo": profilo}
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
    chiave: str                 # 'gare' | 'schede' | 'scadenziario' | 'email' | 'contabilita'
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
                  avviso_mattina: str | None = None, proroghe: list | None = None) -> list[Reparto]:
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

    # ---- reparti in arrivo: grigi, non cliccabili
    for chiave, nome in (("email", "Email"), ("contabilita", "Contabilità")):
        reparti.append(Reparto(chiave, nome, "in_arrivo", ["in arrivo"], [], None, "Reparto non ancora attivo"))
    return reparti


def leggi_coda_schede(conn) -> int:
    """Schede in attesa nella coda del piano gratuito (0 se la migrazione 008 non c'è)."""
    if conn.execute("SELECT to_regclass('coda_schede')").fetchone()[0] is None:
        return 0
    return conn.execute("SELECT count(*) FROM coda_schede WHERE stato = 'in_attesa'").fetchone()[0]
