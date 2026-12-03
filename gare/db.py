"""Salvataggio su Postgres (Supabase): bandi con le loro versioni, esiti del filtro, log delle esecuzioni.

- Chiave unica di un avviso: fonte + id_fonte. Rilanciare la stessa ricerca non crea doppioni.
- Una rettifica è un avviso nuovo della stessa procedura: si aggiunge come riga nuova, lo storico resta.
- Se lo stesso avviso torna con dati diversi (impronta cambiata) la riga si aggiorna.
- Le migrazioni sono i file SQL in migrazioni/, applicati in ordine una volta sola.

La logica di conteggio (salva_bandi) lavora su un "archivio" con poche operazioni, così si testa senza database.
"""
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dotenv import load_dotenv

from gare.filtro import EsitoFiltro
from gare.modelli import Bando, ordine_versione

CARTELLA_PROGETTO = Path(__file__).parent.parent
CARTELLA_MIGRAZIONI = CARTELLA_PROGETTO / "migrazioni"


class DatabaseNonDisponibile(Exception):
    """Configurazione mancante o database che non risponde. Il messaggio è pensato per la persona."""


# ---------------------------------------------------------------- connessione

def connetti(url: str | None = None, password: str | None = None, schema: str | None = None):
    """Apre la connessione leggendo DATABASE_URL e DB_PASSWORD da CodeMVP/.env (se non passati).

    schema: None = "demo" se la modalità demo è attiva (gare/demo.py), altrimenti quello predefinito (public)."""
    import psycopg  # importato qui: chi non salva non ha bisogno del driver

    load_dotenv(CARTELLA_PROGETTO / ".env")
    url = url if url is not None else os.getenv("DATABASE_URL", "")
    password = password if password is not None else os.getenv("DB_PASSWORD", "")
    if not url.strip():
        raise DatabaseNonDisponibile("DATABASE_URL mancante in CodeMVP/.env (vedi .env.example).")
    if not password.strip():
        raise DatabaseNonDisponibile(
            "DB_PASSWORD è vuota in CodeMVP/.env: scrivi la password del database subito dopo l'uguale."
        )
    try:
        # password passata a parte: niente codifica dei caratteri speciali nell'URL.
        # autocommit: le unità atomiche sono dichiarate con conn.transaction()
        conn = psycopg.connect(url, password=password, connect_timeout=15, autocommit=True)
    except psycopg.OperationalError as e:
        dettaglio = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
        raise DatabaseNonDisponibile(
            f"Il database non risponde o rifiuta l'accesso ({dettaglio}). "
            "Controlla la connessione, DATABASE_URL e DB_PASSWORD in CodeMVP/.env."
        ) from e
    if schema is None:
        from gare import demo
        schema = demo.SCHEMA_DEMO if demo.attiva() else None
    if schema:
        conn.execute(f'SET search_path TO "{schema}"')
    return conn


# ---------------------------------------------------------------- migrazioni

def file_migrazioni(cartella: Path = CARTELLA_MIGRAZIONI) -> list[Path]:
    """I file NNN_nome.sql in ordine di numero."""
    return sorted(cartella.glob("[0-9][0-9][0-9]_*.sql"))


def applica_migrazioni(conn, cartella: Path = CARTELLA_MIGRAZIONI) -> list[str]:
    """Applica le migrazioni non ancora registrate, ognuna nella sua transazione. Restituisce i nomi applicati."""
    with conn.transaction():
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrazioni ("
            " nome text PRIMARY KEY, applicata timestamptz NOT NULL DEFAULT now())"
        )
        conn.execute("ALTER TABLE schema_migrazioni ENABLE ROW LEVEL SECURITY")
    gia_fatte = {r[0] for r in conn.execute("SELECT nome FROM schema_migrazioni").fetchall()}
    applicate = []
    for percorso in file_migrazioni(cartella):
        if percorso.name in gia_fatte:
            continue
        with conn.transaction():
            conn.execute(percorso.read_text(encoding="utf-8"))
            conn.execute("INSERT INTO schema_migrazioni (nome) VALUES (%s)", (percorso.name,))
        applicate.append(percorso.name)
    return applicate


# ---------------------------------------------------------------- salvataggio

def impronta(bando: Bando) -> str:
    """Hash del contenuto: se cambia, l'avviso è stato modificato alla fonte."""
    return hashlib.sha256(bando.model_dump_json().encode("utf-8")).hexdigest()


@dataclass
class Conteggi:
    nuovi: int = 0        # procedure mai viste
    rettifiche: int = 0   # nuove versioni di procedure già note
    aggiornati: int = 0   # stesso avviso, contenuto cambiato
    invariati: int = 0


class Archivio(Protocol):
    def procedura_nota(self, bando: Bando) -> bool: ...
    def scrivi_bando(self, bando: Bando, impronta: str) -> tuple[int, str]:
        """Inserisce o aggiorna. Restituisce (id, 'inserito' | 'aggiornato' | 'invariato')."""
        ...


def salva_bandi(archivio: Archivio, bandi: list[Bando]) -> tuple[Conteggi, dict[str, int]]:
    """Salva tutti gli avvisi (anche le versioni vecchie: sono lo storico).

    Restituisce i conteggi e la mappa id_fonte -> id nel database.
    In ordine cronologico, così se originale e rettifica arrivano insieme la rettifica conta come tale.
    """
    conteggi = Conteggi()
    ids: dict[str, int] = {}
    for bando in sorted(bandi, key=ordine_versione):
        nota = archivio.procedura_nota(bando)
        id_db, esito = archivio.scrivi_bando(bando, impronta(bando))
        ids[bando.id_fonte] = id_db
        if esito == "inserito":
            if nota:
                conteggi.rettifiche += 1
            else:
                conteggi.nuovi += 1
        elif esito == "aggiornato":
            conteggi.aggiornati += 1
        else:
            conteggi.invariati += 1
    return conteggi, ids


_COLONNE = [
    "fonte", "id_fonte", "id_procedura", "rettifica_di", "motivo_modifica", "data_pubblicazione",
    "titolo", "descrizione", "stazione_appaltante", "cpv", "regioni", "importi_lotti", "scadenza",
    "tipo_procedura", "url_avviso", "url_documenti", "regioni_stazione", "citta_stazione", "impronta",
]
_SQL_SCRIVI = f"""
INSERT INTO bandi ({', '.join(_COLONNE)})
VALUES ({', '.join(['%s'] * len(_COLONNE))})
ON CONFLICT (fonte, id_fonte) DO UPDATE SET
    {', '.join(f'{c} = EXCLUDED.{c}' for c in _COLONNE[2:])},
    aggiornato = now()
WHERE bandi.impronta IS DISTINCT FROM EXCLUDED.impronta
RETURNING id, (xmax = 0) AS inserito
"""


def registra_ricerca(archivio, scarica, filtra_correnti, fonte: str, parametri: dict):
    """Una ricerca completa con log: apre l'esecuzione, scarica, salva bandi ed esiti, chiude l'esecuzione.

    `scarica()` restituisce i Bando; `filtra_correnti(bandi)` restituisce gli EsitoFiltro delle ultime versioni.
    Se qualcosa va storto l'errore resta scritto nell'esecuzione e viene rilanciato.
    """
    id_esecuzione = archivio.apri_esecuzione(fonte, parametri)
    try:
        bandi = scarica()
        esiti = filtra_correnti(bandi)
        with archivio.transazione():  # bandi ed esiti insieme, o niente
            conteggi, ids = salva_bandi(archivio, bandi)
            archivio.salva_esiti(id_esecuzione, esiti, ids)
    except Exception as e:
        try:
            archivio.chiudi_esecuzione(id_esecuzione, errore=f"{type(e).__name__}: {e}"[:2000])
        except Exception:
            pass  # il database stesso è caduto: l'errore originale è più utile
        raise
    archivio.chiudi_esecuzione(id_esecuzione, len(bandi), conteggi)
    return Ricerca(id_esecuzione, esiti, conteggi, ids)


@dataclass
class Ricerca:
    id_esecuzione: int
    esiti: list[EsitoFiltro]
    conteggi: Conteggi
    ids: dict[str, int]  # id_fonte -> id nella tabella bandi


class ArchivioPostgres:
    """Archivio su Postgres (connessione in autocommit, unità atomiche con transazione())."""

    def __init__(self, conn):
        self.conn = conn

    def transazione(self):
        return self.conn.transaction()

    def procedura_nota(self, bando: Bando) -> bool:
        riga = self.conn.execute(
            "SELECT 1 FROM bandi WHERE fonte = %s AND id_procedura = %s AND id_fonte <> %s LIMIT 1",
            (bando.fonte, bando.chiave_procedura[1], bando.id_fonte),
        ).fetchone()
        return riga is not None

    def scrivi_bando(self, bando: Bando, impronta: str) -> tuple[int, str]:
        valori = (
            bando.fonte, bando.id_fonte, bando.chiave_procedura[1], bando.rettifica_di, bando.motivo_modifica,
            bando.data_pubblicazione, bando.titolo, bando.descrizione, bando.stazione_appaltante, bando.cpv,
            bando.regioni, bando.importi_lotti, bando.scadenza, bando.tipo_procedura, bando.url_avviso,
            bando.url_documenti, bando.regioni_stazione, bando.citta_stazione, impronta,
        )
        riga = self.conn.execute(_SQL_SCRIVI, valori).fetchone()
        if riga is None:  # esisteva già con la stessa impronta: nessuna scrittura
            esistente = self.conn.execute(
                "SELECT id FROM bandi WHERE fonte = %s AND id_fonte = %s", (bando.fonte, bando.id_fonte)
            ).fetchone()
            return esistente[0], "invariato"
        return riga[0], "inserito" if riga[1] else "aggiornato"

    def apri_esecuzione(self, fonte: str, parametri: dict) -> int:
        with self.conn.transaction():
            return self.conn.execute(
                "INSERT INTO esecuzioni (fonte, parametri) VALUES (%s, %s::jsonb) RETURNING id",
                (fonte, json.dumps(parametri, ensure_ascii=False)),
            ).fetchone()[0]

    def chiudi_esecuzione(self, id_esecuzione: int, trovati: int | None = None,
                          conteggi: Conteggi | None = None, errore: str | None = None) -> None:
        c = conteggi or Conteggi()
        with self.conn.transaction():
            self.conn.execute(
                "UPDATE esecuzioni SET finita = now(), trovati = %s, nuovi = %s, rettifiche = %s,"
                " aggiornati = %s, errore = %s WHERE id = %s",
                (trovati, c.nuovi if conteggi else None, c.rettifiche if conteggi else None,
                 c.aggiornati if conteggi else None, errore, id_esecuzione),
            )

    # ------------------------------------------------------------ valutazioni (migrazione 002)

    def valutazione_esistente(self, bando_id: int, modello: str, versione_prompt: str):
        """La valutazione riuscita con questo modello e questa versione del prompt, se c'è."""
        from gare.triage import EsitoTriage, Valutazione

        riga = self.conn.execute(
            "SELECT pertinente, motivo, confidenza, secondi, tentativi, token_uscita FROM valutazioni_triage"
            " WHERE bando_id = %s AND modello = %s AND versione_prompt = %s AND stato = 'valutato'",
            (bando_id, modello, versione_prompt),
        ).fetchone()
        if riga is None:
            return None
        return EsitoTriage(stato="valutato", modello=modello, versione_prompt=versione_prompt,
                           valutazione=Valutazione(pertinente=riga[0], motivo=riga[1], confidenza=riga[2]),
                           secondi=float(riga[3]), tentativi=riga[4], token_uscita=riga[5])

    def salva_valutazione(self, id_esecuzione: int | None, bando_id: int, esito) -> None:
        v = esito.valutazione
        self.conn.execute(
            "INSERT INTO valutazioni_triage (bando_id, esecuzione_id, stato, pertinente, motivo, confidenza,"
            " modello, versione_prompt, secondi, tentativi, token_uscita, errore)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (bando_id, modello, versione_prompt) WHERE stato = 'valutato' DO NOTHING",
            (bando_id, id_esecuzione, esito.stato, v.pertinente if v else None, v.motivo if v else None,
             v.confidenza if v else None, esito.modello, esito.versione_prompt, esito.secondi,
             esito.tentativi, esito.token_uscita, esito.errore),
        )

    def salva_esiti(self, id_esecuzione: int, esiti: list[EsitoFiltro], ids: dict[str, int]) -> None:
        with self.conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO esiti_filtro (esecuzione_id, bando_id, passa, motivi, avvisi) VALUES (%s, %s, %s, %s, %s)"
                " ON CONFLICT (esecuzione_id, bando_id) DO NOTHING",
                [(id_esecuzione, ids[e.bando.id_fonte], e.passa, e.motivi, e.avvisi) for e in esiti],
            )
