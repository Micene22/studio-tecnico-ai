"""Decisione della persona su una gara: Partecipo / Scarto (con motivo) / Da approfondire. È l'approvazione umana.

La decisione riguarda la procedura (non la singola versione dell'avviso). Cambiare idea aggiunge una riga:
lo storico non si cancella mai. Gli scarti hanno un motivo strutturato, utile per addestrare un classificatore.
"""
import os
from dataclasses import dataclass
from datetime import date, datetime

from dotenv import load_dotenv

from gare.percorsi import CARTELLA_PROGETTO

DECISIONI = {"partecipo": "Partecipo", "scarto": "Scarto", "da_approfondire": "Da approfondire"}
MOTIVI_SCARTO = {
    "fuori_zona": "Fuori zona",
    "importo": "Importo",
    "requisiti": "Requisiti",
    "non_pertinente": "Non pertinente",
    "tempi": "Tempi",
    "altro": "Altro",
}


class DecisioneNonValida(ValueError):
    pass


NOME_PREDEFINITO = "Titolare"


def nome_utente() -> str:
    """Chi registra le decisioni: NOME_UTENTE nel .env, altrimenti "Titolare"."""
    load_dotenv(CARTELLA_PROGETTO / ".env")
    return os.getenv("NOME_UTENTE", "").strip() or NOME_PREDEFINITO


@dataclass
class Decisione:
    fonte: str
    id_procedura: str
    bando_id: int
    decisione: str
    motivo_scarto: str | None = None
    nota: str = ""
    chi: str = ""          # vuoto = nome_utente()
    scadenza_alla_decisione: date | None = None
    creato: datetime | None = None
    id: int | None = None

    @property
    def etichetta(self) -> str:
        testo = DECISIONI[self.decisione]
        if self.motivo_scarto:
            testo += f" ({MOTIVI_SCARTO[self.motivo_scarto].lower()})"
        return testo


def valida(d: Decisione) -> Decisione:
    if d.decisione not in DECISIONI:
        raise DecisioneNonValida(f"decisione sconosciuta: {d.decisione}")
    if d.decisione == "scarto":
        if d.motivo_scarto not in MOTIVI_SCARTO:
            raise DecisioneNonValida("Per lo scarto serve un motivo dall'elenco.")
        if d.motivo_scarto == "altro" and not d.nota.strip():
            raise DecisioneNonValida("Con il motivo «Altro» scrivi una nota.")
    elif d.motivo_scarto is not None:
        raise DecisioneNonValida("Il motivo si indica solo per lo scarto.")
    d.nota = d.nota.strip()
    d.chi = (d.chi or "").strip() or nome_utente()
    return d


_COLONNE = "id, fonte, id_procedura, bando_id, decisione, motivo_scarto, nota, chi, scadenza_alla_decisione, creato"


def _riga(r) -> Decisione:
    return Decisione(id=r[0], fonte=r[1], id_procedura=r[2], bando_id=r[3], decisione=r[4], motivo_scarto=r[5],
                     nota=r[6], chi=r[7], scadenza_alla_decisione=r[8], creato=r[9])


def registra(conn, d: Decisione) -> int:
    d = valida(d)
    return conn.execute(
        "INSERT INTO decisioni (fonte, id_procedura, bando_id, decisione, motivo_scarto, nota, chi,"
        " scadenza_alla_decisione) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (d.fonte, d.id_procedura, d.bando_id, d.decisione, d.motivo_scarto, d.nota, d.chi, d.scadenza_alla_decisione),
    ).fetchone()[0]


def storico(conn, fonte: str, id_procedura: str) -> list[Decisione]:
    """Dalla più recente alla più vecchia."""
    righe = conn.execute(f"SELECT {_COLONNE} FROM decisioni WHERE fonte = %s AND id_procedura = %s"
                         " ORDER BY creato DESC, id DESC", (fonte, id_procedura)).fetchall()
    return [_riga(r) for r in righe]


def correnti(conn) -> dict[str, Decisione]:
    """id_procedura -> ultima decisione (la decisione valida oggi)."""
    if conn.execute("SELECT to_regclass('decisioni')").fetchone()[0] is None:
        return {}
    righe = conn.execute(f"SELECT DISTINCT ON (fonte, id_procedura) {_COLONNE} FROM decisioni"
                         " ORDER BY fonte, id_procedura, creato DESC, id DESC").fetchall()
    return {r[2]: _riga(r) for r in righe}
