"""Pianificatore interno dei giri automatici (compito 7, versione senza modifiche al sistema).

Gira SOLO finché il gestionale è aperto: lo avvia Avvia_gestionale.bat insieme al cruscotto; chiusa la finestra,
si ferma tutto. Nessuna Utilità di pianificazione, servizio o avvio automatico di Windows.

- Giro del mattino (06:00) e della sera (22:00): lancia automazione/giro.ps1, che fa il lavoro e scrive log e
  riepilogo in CodeMVP/logs.
- Recupero: se il giro del mattino di oggi non c'è (PC spento alle 6, gestionale aperto dopo), parte subito.
  Lo stesso per la sera dopo le 22. Un giro fallito si riprova al massimo una volta l'ora.
- Una sola istanza (logs/pianificatore.lock). Stato per il cruscotto in logs/pianificatore.json (battito ogni 30 s).

Uso: python -m gare.pianificatore   (di solito lo lancia Avvia_gestionale.bat)
"""
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, time as orario, timedelta
from pathlib import Path

from gare.automazione import CARTELLA_LOGS, UltimoGiro, leggi_ultimi_giri
from gare.percorsi import CARTELLA_PROGETTO

ORARI = {"mattina": orario(6, 0), "sera": orario(22, 0)}
RIPROVA_DOPO = timedelta(hours=1)
FILE_STATO = CARTELLA_LOGS / "pianificatore.json"
FILE_BLOCCO = CARTELLA_LOGS / "pianificatore.lock"
SCRIPT_GIRO = CARTELLA_PROGETTO / "automazione" / "giro.ps1"


def giro_da_fare(ora: datetime, ultimi: dict[str, UltimoGiro], tentativi: dict[str, datetime]) -> str | None:
    """Il giro da lanciare adesso, o None. Il mattino ha la precedenza (recupero dei giri saltati)."""
    for giro in ("mattina", "sera"):
        if ora.time() < ORARI[giro]:
            continue
        fatto = ultimi.get(giro)
        if fatto and fatto.inizio and fatto.inizio.date() == ora.date():
            continue  # già fatto oggi (con qualsiasi esito: il giro registra da sé gli errori)
        ultimo_tentativo = tentativi.get(giro)
        if ultimo_tentativo and ultimo_tentativo.date() == ora.date() and ora - ultimo_tentativo < RIPROVA_DOPO:
            continue  # tentato da poco senza riepilogo: si riprova tra un'ora
        return giro
    return None


def prossimo_giro(ora: datetime, ultimi: dict[str, UltimoGiro]) -> tuple[str, datetime]:
    """Il prossimo giro in calendario, per il cruscotto."""
    candidati = []
    for giro, ore in ORARI.items():
        quando = datetime.combine(ora.date(), ore)
        fatto = ultimi.get(giro)
        if quando <= ora and fatto and fatto.inizio and fatto.inizio.date() == ora.date():
            quando += timedelta(days=1)
        elif quando <= ora:
            quando = ora  # in ritardo: parte subito
        candidati.append((quando, giro))
    quando, giro = min(candidati)
    return giro, quando


@dataclass
class Stato:
    pid: int
    avviato: datetime
    battito: datetime
    in_corso: str | None
    prossimo: str
    prossimo_alle: datetime

    def salva(self, file: Path = FILE_STATO) -> None:
        file.parent.mkdir(exist_ok=True)
        dati = {"pid": self.pid, "avviato": self.avviato.isoformat(timespec="seconds"),
                "battito": self.battito.isoformat(timespec="seconds"), "in_corso": self.in_corso,
                "prossimo": self.prossimo, "prossimo_alle": self.prossimo_alle.isoformat(timespec="minutes")}
        temporaneo = file.with_suffix(".tmp")
        temporaneo.write_text(json.dumps(dati), encoding="utf-8")
        temporaneo.replace(file)


def _blocco_libero(file: Path = FILE_BLOCCO, file_stato: Path = FILE_STATO) -> bool:
    """Un'altra istanza è viva se il suo battito è recente. Su Windows non si 'sonda' un PID con os.kill."""
    if not file.exists():
        return True
    try:
        stato = json.loads(file_stato.read_text(encoding="utf-8"))
        battito = datetime.fromisoformat(stato["battito"])
        return datetime.now() - battito > timedelta(minutes=3)
    except (OSError, ValueError, KeyError):
        return True


def lancia_giro(giro: str, aggiorna_battito) -> int:
    """Esegue giro.ps1 (PowerShell solo per questo processo, nessuna impostazione di sistema) e aspetta la fine."""
    comando = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT_GIRO), "-Giro", giro]
    processo = subprocess.Popen(comando, cwd=CARTELLA_PROGETTO,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    while processo.poll() is None:
        aggiorna_battito()
        time.sleep(30)
    return processo.returncode


def main():
    from gare.demo import attiva
    if attiva():
        print("Modalità demo attiva (MODALITA_DEMO): nessun giro automatico.")
        return
    CARTELLA_LOGS.mkdir(exist_ok=True)
    if not _blocco_libero():
        print("Pianificatore già attivo in un'altra finestra: esco.")
        return
    FILE_BLOCCO.write_text(str(os.getpid()), encoding="ascii")
    avviato = datetime.now()
    tentativi: dict[str, datetime] = {}
    in_corso: list[str | None] = [None]

    def battito():
        ora = datetime.now()
        prossimo, alle = prossimo_giro(ora, leggi_ultimi_giri())
        Stato(os.getpid(), avviato, ora, in_corso[0], prossimo, alle).salva()

    print(f"Pianificatore attivo: giri alle 06:00 e alle 22:00 finché questa finestra resta aperta.", flush=True)
    try:
        while True:
            battito()
            ora = datetime.now()
            giro = giro_da_fare(ora, leggi_ultimi_giri(), tentativi)
            if giro:
                tentativi[giro] = ora
                in_corso[0] = giro
                print(f"{ora:%d/%m %H:%M} giro {giro}: avvio", flush=True)
                codice = lancia_giro(giro, battito)
                print(f"{datetime.now():%d/%m %H:%M} giro {giro}: finito (codice {codice})", flush=True)
                in_corso[0] = None
                continue
            time.sleep(60)
    except KeyboardInterrupt:
        pass
    finally:
        FILE_BLOCCO.unlink(missing_ok=True)
        FILE_STATO.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
