"""Modalità demo (compito 8): il cruscotto gira su dati di esempio stabili, senza Gemini, senza TED, senza LM Studio.

- Si attiva con MODALITA_DEMO=1 (variabile del solo processo, es. in Avvia_demo.bat, oppure nel .env).
- Il database è lo stesso, ma la connessione usa lo schema dedicato "demo" (search_path): i dati veri in
  "public" non si toccano. Lo schema si crea e si riempie con `python -m gare.carica_demo`.
- La data della demo è fissa (quella dei dati): scadenze e giorni mancanti restano gli stessi a ogni colloquio.
- Ogni punto che chiamerebbe un servizio esterno controlla `vieta()` e si ferma.
"""
import json
import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from gare.percorsi import CARTELLA_PROGETTO

SCHEMA_DEMO = "demo"
CARTELLA_DEMO = CARTELLA_PROGETTO / "demo"
FILE_DATI = CARTELLA_DEMO / "dati_demo.json"
PROFILO_DEMO = CARTELLA_DEMO / "profilo_demo_studio.toml"
DOCUMENTI_DEMO = CARTELLA_DEMO / "documenti"         # copie dei documenti pubblici delle gare della demo (fuori da git)
PRODOTTI_DEMO = CARTELLA_DEMO / "prodotti"           # bozze della demo: mai quelle vere di dati/prodotti
BANNER = "Demo con dati di esempio"


class VietatoInDemo(RuntimeError):
    """Chiamata a un servizio esterno (API, TED, modello locale) con la modalità demo attiva."""


def attiva() -> bool:
    load_dotenv(CARTELLA_PROGETTO / ".env")
    return os.getenv("MODALITA_DEMO", "").strip().lower() in ("1", "si", "sì", "true", "on")


def vieta(cosa: str) -> None:
    if attiva():
        raise VietatoInDemo(f"Modalità demo: {cosa} disattivato (nessuna chiamata esterna).")


def data_demo(file: Path = FILE_DATI) -> date:
    """La data «di oggi» della demo, salvata con i dati; se il file manca, la data vera."""
    try:
        return date.fromisoformat(json.loads(file.read_text(encoding="utf-8"))["data_demo"])
    except (OSError, ValueError, KeyError):
        return date.today()
