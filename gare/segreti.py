"""Chiavi API: un solo punto di lettura e scrittura.

La chiave sta in un file DENTRO il progetto, CodeMVP/.cruscotto/segreti.json (escluso da git): si cancella con la
cartella, come chiede la regola "nessuna modifica al sistema" (decisione di Paolo, 01/12/2026).
Ordine di lettura: file .cruscotto/segreti.json -> variabile d'ambiente del processo (per i server futuri).
Mai nel codice, in .env, nel database o nei log. A schermo solo mascherata.

Migrazione una tantum: se il file non c'è e nel Gestore credenziali di Windows c'è ancora la voce "gestionale-gare"
(dove la teneva la versione precedente), la chiave si copia nel file e la voce si CANCELLA dal Gestore credenziali.
Struttura pronta per altri fornitori (Claude, OpenAI): per ora solo Gemini.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path

from gare.percorsi import CARTELLA_PROGETTO

FILE_SEGRETI = CARTELLA_PROGETTO / ".cruscotto" / "segreti.json"
SERVIZIO_KEYRING_VECCHIO = "gestionale-gare"   # solo per la migrazione

# fornitore -> (nome leggibile, variabile d'ambiente di riserva)
FORNITORI = {
    "gemini": ("Google Gemini", "GOOGLE_API_KEY"),
}


class ChiaveNonValida(Exception):
    pass


def _controlla_fornitore(fornitore: str) -> None:
    if fornitore not in FORNITORI:
        raise ValueError(f"fornitore sconosciuto: {fornitore} (validi: {', '.join(FORNITORI)})")


@dataclass
class Chiave:
    valore: str
    origine: str        # 'file' | 'ambiente'

    def __repr__(self) -> str:  # mai la chiave intera nei log o nei messaggi di errore
        return f"Chiave({maschera(self.valore)}, {self.origine})"

    __str__ = __repr__


def _file(file: Path | None) -> Path:
    return file or FILE_SEGRETI


def _leggi_file(file: Path | None = None) -> dict:
    f = _file(file)
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def _scrivi_file(dati: dict, file: Path | None = None) -> None:
    f = _file(file)
    f.parent.mkdir(exist_ok=True)
    temporaneo = f.with_suffix(".tmp")
    temporaneo.write_text(json.dumps(dati, indent=2), encoding="utf-8")
    temporaneo.replace(f)  # scrittura atomica: niente file a metà


def _keyring():
    """Il Gestore credenziali, solo per la migrazione. None se la libreria non c'è più."""
    try:
        import keyring
    except ImportError:
        return None
    return keyring


def migra_dal_gestore_credenziali(file: Path | None = None, keyring_modulo=None) -> list[str]:
    """Copia nel file le chiavi rimaste nel Gestore credenziali e le cancella da lì. Restituisce i fornitori migrati."""
    k = keyring_modulo if keyring_modulo is not None else _keyring()
    if k is None:
        return []
    dati, migrati = _leggi_file(file), []
    for fornitore in FORNITORI:
        try:
            valore = k.get_password(SERVIZIO_KEYRING_VECCHIO, fornitore)
        except Exception:
            continue
        if not valore:
            continue
        if not dati.get(fornitore):
            dati[fornitore] = valore
            _scrivi_file(dati, file)
        try:
            k.delete_password(SERVIZIO_KEYRING_VECCHIO, fornitore)  # fuori dalla cartella non deve restare nulla
        except Exception:
            pass
        migrati.append(fornitore)
    return migrati


def leggi_chiave(fornitore: str = "gemini", file: Path | None = None) -> Chiave | None:
    _controlla_fornitore(fornitore)
    if not _file(file).exists():
        migra_dal_gestore_credenziali(file)
    valore = (_leggi_file(file).get(fornitore) or "").strip()
    if valore:
        return Chiave(valore, "file")
    valore = os.getenv(FORNITORI[fornitore][1], "").strip()
    return Chiave(valore, "ambiente") if valore else None


def salva_chiave(chiave: str, fornitore: str = "gemini", file: Path | None = None) -> None:
    _controlla_fornitore(fornitore)
    chiave = (chiave or "").strip()
    if len(chiave) < 20 or any(c.isspace() for c in chiave):
        raise ChiaveNonValida("La chiave sembra incompleta: copiala di nuovo per intero, senza spazi.")
    dati = _leggi_file(file)
    dati[fornitore] = chiave
    _scrivi_file(dati, file)


def elimina_chiave(fornitore: str = "gemini", file: Path | None = None) -> bool:
    """True se c'era una chiave nel file. La variabile d'ambiente non si tocca."""
    _controlla_fornitore(fornitore)
    dati = _leggi_file(file)
    if not dati.get(fornitore):
        return False
    del dati[fornitore]
    _scrivi_file(dati, file)
    return True


def maschera(chiave: str | None) -> str:
    """'AIzaSy...x7Qf' -> 'AIza…x7Qf'. Mai la chiave intera a schermo."""
    if not chiave:
        return "—"
    if len(chiave) <= 10:
        return "…" + chiave[-2:]
    return f"{chiave[:4]}…{chiave[-4:]}"


def verifica_gemini(chiave: str) -> tuple[bool, str, list[str]]:
    """Chiamata di prova: elenca i modelli disponibili. (riuscita, messaggio, modelli)."""
    from google import genai
    from google.genai import errors

    try:
        client = genai.Client(api_key=chiave)
        modelli = sorted(m.name.removeprefix("models/") for m in client.models.list()
                         if "generateContent" in (m.supported_actions or []))
    except errors.APIError as e:
        if e.code in (400, 401, 403):
            return False, f"Chiave rifiutata da Google (HTTP {e.code}): controlla di averla copiata bene.", []
        return False, f"Google non risponde come previsto (HTTP {e.code}). Riprova tra poco.", []
    except Exception as e:  # rete assente, proxy, ecc.
        return False, f"Verifica non riuscita: {type(e).__name__}. Controlla la connessione.", []
    return True, f"Chiave valida: {len(modelli)} modelli disponibili.", modelli
