"""Chiavi API: un solo punto di lettura e scrittura.

Ordine di lettura: Gestore credenziali di Windows (keyring) -> variabile d'ambiente (per i server futuri).
La chiave NON sta nel codice, NON in .env, NON nel database. Si mostra solo mascherata.
Struttura pronta per altri fornitori (Claude, OpenAI): per ora solo Gemini.
"""
import os
from dataclasses import dataclass

SERVIZIO_KEYRING = "gestionale-gare"

# fornitore -> (nome leggibile, variabile d'ambiente di riserva)
FORNITORI = {
    "gemini": ("Google Gemini", "GOOGLE_API_KEY"),
}


class ChiaveNonValida(Exception):
    pass


def _keyring():
    import keyring  # importato qui: nei test si sostituisce con un finto

    return keyring


def _controlla_fornitore(fornitore: str) -> None:
    if fornitore not in FORNITORI:
        raise ValueError(f"fornitore sconosciuto: {fornitore} (validi: {', '.join(FORNITORI)})")


@dataclass
class Chiave:
    valore: str
    origine: str        # 'keyring' | 'ambiente'


def leggi_chiave(fornitore: str = "gemini") -> Chiave | None:
    _controlla_fornitore(fornitore)
    try:
        valore = _keyring().get_password(SERVIZIO_KEYRING, fornitore)
    except Exception:  # keyring non disponibile (es. server senza Gestore credenziali): si passa all'ambiente
        valore = None
    if valore:
        return Chiave(valore, "keyring")
    valore = os.getenv(FORNITORI[fornitore][1], "").strip()
    return Chiave(valore, "ambiente") if valore else None


def salva_chiave(chiave: str, fornitore: str = "gemini") -> None:
    _controlla_fornitore(fornitore)
    chiave = (chiave or "").strip()
    if len(chiave) < 20 or any(c.isspace() for c in chiave):
        raise ChiaveNonValida("La chiave sembra incompleta: copiala di nuovo per intero, senza spazi.")
    _keyring().set_password(SERVIZIO_KEYRING, fornitore, chiave)


def elimina_chiave(fornitore: str = "gemini") -> bool:
    """True se c'era una chiave nel Gestore credenziali. La variabile d'ambiente non si tocca."""
    _controlla_fornitore(fornitore)
    k = _keyring()
    if not k.get_password(SERVIZIO_KEYRING, fornitore):
        return False
    k.delete_password(SERVIZIO_KEYRING, fornitore)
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
