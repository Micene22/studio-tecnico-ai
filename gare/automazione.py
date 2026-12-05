"""Stato dell'esecuzione automatica per il cruscotto (compito 7, senza modifiche al sistema).

- Pianificatore interno: logs/pianificatore.json, scritto da gare/pianificatore.py (attivo se il battito è recente).
- Ultimi giri: logs/ultimo_giro_<mattina|sera|manuale>.json, scritti da automazione/giro.ps1 (manuale: compito 13).
- Avviso in rosso se l'ultimo giro del mattino manca da più di 26 ore.
Tutto dentro CodeMVP/logs: nessuna Utilità di pianificazione, servizio o registro di Windows.
"""
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from gare.percorsi import CARTELLA_PROGETTO

CARTELLA_LOGS = CARTELLA_PROGETTO / "logs"
ORE_MASSIME_MATTINA = 26
BATTITO_MASSIMO = timedelta(minutes=3)


def _data(testo: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(testo) if testo else None
    except ValueError:
        return None


@dataclass
class StatoPianificatore:
    attivo: bool
    battito: datetime | None = None
    in_corso: str | None = None
    prossimo: str | None = None
    prossimo_alle: datetime | None = None


def leggi_stato_pianificatore(file: Path | None = None, ora: datetime | None = None) -> StatoPianificatore:
    """Attivo se il pianificatore ha battuto negli ultimi 3 minuti (chiusa la finestra, il battito si ferma)."""
    file = file or CARTELLA_LOGS / "pianificatore.json"
    ora = ora or datetime.now()
    try:
        d = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return StatoPianificatore(False)
    battito = _data(d.get("battito"))
    attivo = battito is not None and ora - battito <= BATTITO_MASSIMO
    return StatoPianificatore(attivo, battito, d.get("in_corso"), d.get("prossimo"), _data(d.get("prossimo_alle")))


@dataclass
class UltimoGiro:
    giro: str
    inizio: datetime | None
    fine: datetime | None
    esito: str
    passi: dict
    log: str
    modo: str = "automatico"        # "manuale" per il pulsante Avvia ora


def leggi_ultimi_giri(cartella: Path | None = None) -> dict[str, UltimoGiro]:
    cartella = cartella or CARTELLA_LOGS
    giri = {}
    for giro in ("mattina", "sera", "manuale"):
        f = cartella / f"ultimo_giro_{giro}.json"
        if not f.exists():
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            continue
        giri[giro] = UltimoGiro(giro, _data(d.get("inizio")), _data(d.get("fine")), d.get("esito", "?"),
                                d.get("passi") or {}, d.get("log", ""),
                                d.get("modo") or ("manuale" if giro == "manuale" else "automatico"))
    return giri


def avviso_mattina(giri: dict[str, UltimoGiro], ora: datetime | None = None) -> str | None:
    """Testo dell'avviso rosso se il giro del mattino manca da più di 26 ore (o non c'è mai stato)."""
    ora = ora or datetime.now()
    mattina = giri.get("mattina")
    if mattina is None or mattina.inizio is None:
        return "Il giro del mattino non risulta mai eseguito: aprire il gestionale con Avvia_gestionale.bat."
    if ora - mattina.inizio > timedelta(hours=ORE_MASSIME_MATTINA):
        ore = int((ora - mattina.inizio).total_seconds() // 3600)
        return (f"Il giro del mattino manca da {ore} ore (ultimo: {mattina.inizio:%d/%m %H:%M}): il gestionale "
                "non era aperto. Aprendolo con Avvia_gestionale.bat il giro parte subito.")
    return None
