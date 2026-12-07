"""Indice locale dell'archivio dello studio: sqlite con FTS5 (ricerca per parole, sempre) e vettori di nomic-embed
(ricerca per significato, solo quando LM Studio è acceso). Niente si cancella: le tabelle crescono e basta.

Tabelle (versione in PRAGMA user_version, migrazioni in MIGRAZIONI):
  documenti   un file per hash: categoria, nome, percorso relativo, tipo, pagine, stato, nota
              stato: indicizzato (testo per pagina) | scansione (PDF senza testo: si compila a mano) |
                     solo_file (immagini, XLSX, originale .p7m: nessun testo da cercare)
  pezzi       il testo per pagina, a pezzi di circa 900 caratteri, con il vettore (float32) quando c'è
  pezzi_fts   indice FTS5 sul testo dei pezzi
"""
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

MIGRAZIONI = [
    """
    CREATE TABLE documenti (
        id        INTEGER PRIMARY KEY,
        categoria TEXT NOT NULL,
        nome      TEXT NOT NULL,
        percorso  TEXT NOT NULL,                 -- relativo alla radice dell'archivio
        hash      TEXT NOT NULL UNIQUE,
        byte      INTEGER NOT NULL,
        tipo      TEXT NOT NULL,                 -- pdf, docx, xlsx, p7m, png, jpg
        pagine    INTEGER NOT NULL DEFAULT 0,
        stato     TEXT NOT NULL CHECK (stato IN ('indicizzato', 'scansione', 'solo_file')),
        nota      TEXT NOT NULL DEFAULT '',
        origine   TEXT NOT NULL DEFAULT '',      -- es. «caricato a mano: archivio.zip → visura.pdf»
        caricato  TEXT NOT NULL
    );
    CREATE TABLE pezzi (
        id                INTEGER PRIMARY KEY,
        documento_id      INTEGER NOT NULL REFERENCES documenti (id),
        pagina            INTEGER NOT NULL,
        testo             TEXT NOT NULL,
        vettore           BLOB,
        modello_embedding TEXT
    );
    CREATE INDEX pezzi_documento ON pezzi (documento_id);
    CREATE VIRTUAL TABLE pezzi_fts USING fts5(testo, content='pezzi', content_rowid='id',
                                              tokenize='unicode61 remove_diacritics 2');
    CREATE TRIGGER pezzi_nuovi AFTER INSERT ON pezzi BEGIN
        INSERT INTO pezzi_fts (rowid, testo) VALUES (new.id, new.testo);
    END;
    """,
]

LUNGHEZZA_PEZZO = 900
RISULTATI = 20
SOGLIA_SIGNIFICATO = 0.55
MARGINE_SIGNIFICATO = 0.03


def apri(percorso: Path) -> sqlite3.Connection:
    percorso.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(percorso)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    versione = conn.execute("PRAGMA user_version").fetchone()[0]
    for n, sql in enumerate(MIGRAZIONI[versione:], start=versione + 1):
        with conn:
            conn.executescript(sql)
            conn.execute(f"PRAGMA user_version = {n}")
    return conn


def pezzi_di(testo: str, lunghezza: int = LUNGHEZZA_PEZZO) -> list[str]:
    """Il testo di una pagina in pezzi di circa `lunghezza` caratteri, tagliati a fine riga quando si può."""
    testo = testo.strip()
    pezzi = []
    while len(testo) > lunghezza:
        taglio = testo.rfind("\n", lunghezza // 2, lunghezza)
        if taglio < 0:
            taglio = testo.rfind(" ", lunghezza // 2, lunghezza)
        if taglio < 0:
            taglio = lunghezza
        pezzi.append(testo[:taglio].strip())
        testo = testo[taglio:].strip()
    if testo:
        pezzi.append(testo)
    return pezzi


@dataclass
class Risultato:
    documento_id: int
    nome: str
    categoria: str
    pagina: int
    frase: str
    come: str                           # parole | significato | entrambi


class Indice:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ------------------------------------------------------------ scrittura

    def documento_per_hash(self, h: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM documenti WHERE hash = ?", (h,)).fetchone()

    def aggiungi(self, *, categoria: str, nome: str, percorso: str, h: str, byte: int, tipo: str, stato: str,
                 pagine: list[str] | None = None, nota: str = "", origine: str = "", adesso: datetime | None = None) -> int:
        pagine = pagine or []
        with self.conn:
            doc_id = self.conn.execute(
                "INSERT INTO documenti (categoria, nome, percorso, hash, byte, tipo, pagine, stato, nota, origine, caricato)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (categoria, nome, percorso, h, byte, tipo, len(pagine), stato, nota, origine,
                 (adesso or datetime.now()).isoformat(timespec="seconds"))).lastrowid
            for n, testo in enumerate(pagine, start=1):
                for pezzo in pezzi_di(testo):
                    self.conn.execute("INSERT INTO pezzi (documento_id, pagina, testo) VALUES (?, ?, ?)",
                                      (doc_id, n, pezzo))
        return doc_id

    def senza_vettore(self, limite: int = 64) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT id, testo FROM pezzi WHERE vettore IS NULL ORDER BY id LIMIT ?",
                                 (limite,)).fetchall()

    def salva_vettori(self, coppie: list[tuple[int, list[float]]], modello: str) -> None:
        with self.conn:
            self.conn.executemany("UPDATE pezzi SET vettore = ?, modello_embedding = ? WHERE id = ?",
                                  [(np.asarray(v, dtype=np.float32).tobytes(), modello, i) for i, v in coppie])

    # ------------------------------------------------------------ lettura

    def documenti(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM documenti ORDER BY categoria, nome").fetchall()

    def documento(self, doc_id: int) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM documenti WHERE id = ?", (doc_id,)).fetchone()

    def conteggi(self) -> dict:
        r = self.conn.execute("SELECT COUNT(*), COUNT(vettore) FROM pezzi").fetchone()
        return {"pezzi": r[0], "con_vettore": r[1]}

    def pagine(self, doc_id: int) -> list[str]:
        """Il testo per pagina, ricomposto dai pezzi (per l'estrazione e la verifica delle citazioni)."""
        righe = self.conn.execute("SELECT pagina, testo FROM pezzi WHERE documento_id = ? ORDER BY pagina, id",
                                  (doc_id,)).fetchall()
        n = max((r["pagina"] for r in righe), default=0)
        pagine = [""] * n
        for r in righe:
            pagine[r["pagina"] - 1] = (pagine[r["pagina"] - 1] + "\n" + r["testo"]).strip()
        return pagine

    # ------------------------------------------------------------ ricerca

    def _per_parole(self, domanda: str) -> list[tuple[int, str]]:
        parole = [p for p in re.findall(r"\w+", domanda.lower()) if len(p) > 1][:12]
        if not parole:
            return []
        for unione in (" ", " OR "):                       # prima tutte le parole, poi almeno una
            espressione = unione.join(f'"{p}"' for p in parole)
            righe = self.conn.execute(
                "SELECT rowid, snippet(pezzi_fts, 0, '«', '»', '…', 14) FROM pezzi_fts WHERE pezzi_fts MATCH ?"
                " ORDER BY bm25(pezzi_fts) LIMIT ?", (espressione, RISULTATI)).fetchall()
            if righe:
                return [(r[0], r[1]) for r in righe]
        return []

    def _per_significato(self, vettore: list[float]) -> list[int]:
        righe = self.conn.execute("SELECT id, vettore FROM pezzi WHERE vettore IS NOT NULL").fetchall()
        if not righe:
            return []
        matrice = np.stack([np.frombuffer(r["vettore"], dtype=np.float32) for r in righe])
        q = np.asarray(vettore, dtype=np.float32)
        simili = matrice @ q / (np.linalg.norm(matrice, axis=1) * np.linalg.norm(q) + 1e-9)
        ordine = np.argsort(-simili)[:8]
        # nomic sull'italiano dà punteggi vicini tra loro (0,55-0,75): conta la distanza dal migliore, non il valore
        soglia = max(SOGLIA_SIGNIFICATO, float(simili[ordine[0]]) - MARGINE_SIGNIFICATO)
        return [righe[i]["id"] for i in ordine if simili[i] >= soglia]

    def cerca(self, domanda: str, vettore: list[float] | None = None) -> list[Risultato]:
        """Parole (FTS5) sempre; significato solo col vettore della domanda. Fusione per rango (RRF)."""
        punteggi, frasi, come = {}, {}, {}
        for rango, (pid, frase) in enumerate(self._per_parole(domanda)):
            punteggi[pid] = punteggi.get(pid, 0) + 1 / (60 + rango)
            frasi[pid], come[pid] = frase, "parole"
        if vettore is not None:
            for rango, pid in enumerate(self._per_significato(vettore)):
                punteggi[pid] = punteggi.get(pid, 0) + 1 / (60 + rango)
                come[pid] = "entrambi" if pid in come else "significato"
        ordinati = sorted(punteggi, key=lambda p: -punteggi[p])[:RISULTATI]
        risultati = []
        for pid in ordinati:
            r = self.conn.execute("SELECT p.testo, p.pagina, d.id, d.nome, d.categoria FROM pezzi p"
                                  " JOIN documenti d ON d.id = p.documento_id WHERE p.id = ?", (pid,)).fetchone()
            frase = frasi.get(pid) or " ".join(r["testo"].split())[:220] + "…"
            risultati.append(Risultato(r["id"], r["nome"], r["categoria"], r["pagina"], frase, come[pid]))
        return risultati
