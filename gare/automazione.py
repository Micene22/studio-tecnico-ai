"""Stato dell'esecuzione automatica (compito 7) per il cruscotto: attività pianificate e ultimi giri.

- Attività: lette con PowerShell (Get-ScheduledTask/Get-ScheduledTaskInfo), come "schtasks /query" ma con campi non
  tradotti nella lingua di Windows.
- Ultimi giri: logs/ultimo_giro_<mattina|sera>.json scritti da automazione/giro.ps1.
- Avviso in rosso se l'ultimo giro del mattino manca da più di 26 ore.
"""
import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from gare.percorsi import CARTELLA_PROGETTO

CARTELLA_LOGS = CARTELLA_PROGETTO / "logs"
PREFISSO = "GestionaleING"
ORE_MASSIME_MATTINA = 26

_COMANDO = (
    "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    "Get-ScheduledTask -TaskName '{prefisso} – *' -ErrorAction SilentlyContinue | ForEach-Object {{ "
    "$i = Get-ScheduledTaskInfo -InputObject $_; [pscustomobject]@{{ nome = $_.TaskName; stato = \"$($_.State)\"; "
    "prossima = if ($i.NextRunTime) {{ $i.NextRunTime.ToString('s') }} else {{ '' }}; "
    "ultima = if ($i.LastRunTime -and $i.LastRunTime.Year -gt 2000) {{ $i.LastRunTime.ToString('s') }} else {{ '' }}; "
    "risultato = $i.LastTaskResult }} }} | ConvertTo-Json -Compress"
)


@dataclass
class Attivita:
    nome: str
    stato: str               # Ready | Running | Disabled ...
    prossima: datetime | None
    ultima: datetime | None
    risultato: int | None    # 0 = riuscita; 267011 = mai eseguita

    @property
    def giro(self) -> str:
        """'GestionaleING – mattina' -> 'mattina' (anche se il trattino lungo arriva come '-')."""
        return re.split(r"\s[–-]\s", self.nome)[-1].strip()


def _data(testo: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(testo) if testo else None
    except ValueError:
        return None


def leggi_attivita_json(testo: str) -> list[Attivita]:
    """Uscita JSON di PowerShell -> attività (un oggetto o un elenco)."""
    if not testo.strip():
        return []
    dati = json.loads(testo)
    if isinstance(dati, dict):
        dati = [dati]
    return [Attivita(d["nome"], d.get("stato", ""), _data(d.get("prossima")), _data(d.get("ultima")),
                     d.get("risultato")) for d in dati]


def leggi_attivita(prefisso: str = PREFISSO) -> tuple[list[Attivita], str | None]:
    """(attività, errore). Nessuna eccezione: il cruscotto non deve mai fermarsi per questo."""
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", _COMANDO.format(prefisso=prefisso)],
                           capture_output=True, text=True, encoding="utf-8", timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return leggi_attivita_json(r.stdout), None
    except Exception as e:
        return [], f"{type(e).__name__}: {e}"


@dataclass
class UltimoGiro:
    giro: str
    inizio: datetime | None
    fine: datetime | None
    esito: str
    passi: dict
    log: str


def leggi_ultimi_giri(cartella: Path = CARTELLA_LOGS) -> dict[str, UltimoGiro]:
    giri = {}
    for giro in ("mattina", "sera"):
        f = cartella / f"ultimo_giro_{giro}.json"
        if not f.exists():
            continue
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            continue
        giri[giro] = UltimoGiro(giro, _data(d.get("inizio")), _data(d.get("fine")), d.get("esito", "?"),
                                d.get("passi") or {}, d.get("log", ""))
    return giri


def avviso_mattina(giri: dict[str, UltimoGiro], ora: datetime | None = None) -> str | None:
    """Testo dell'avviso rosso se il giro del mattino manca da più di 26 ore (o non c'è mai stato)."""
    ora = ora or datetime.now()
    mattina = giri.get("mattina")
    if mattina is None or mattina.inizio is None:
        return "Il giro del mattino non risulta mai eseguito: installare le attività o controllare la pianificazione."
    if ora - mattina.inizio > timedelta(hours=ORE_MASSIME_MATTINA):
        ore = int((ora - mattina.inizio).total_seconds() // 3600)
        return (f"Il giro del mattino manca da {ore} ore (ultimo: {mattina.inizio:%d/%m %H:%M}): "
                "il PC era spento o l'attività non è partita.")
    return None
