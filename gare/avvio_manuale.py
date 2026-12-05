"""Pulsante "Avvia ora" (compito 13): il giro completo lanciato a mano, oltre a quelli delle 06:00 e delle 22:00.

- Stesso lavoro del giro del mattino (automazione/giro.ps1 -Giro manuale): ricerca TED, filtro, triage, coda delle schede.
- Stesso lucchetto del pianificatore: logs/giro.lock con il PID. Il gestionale lo prende in modo atomico prima di
  lanciare il giro (così due clic ravvicinati non ne fanno partire due); giro.ps1 ci scrive poi il proprio PID e lo
  toglie alla fine. Se c'è un giro in corso, pianificato o manuale, il pulsante resta disattivato.
- Avanzamento: logs/giro_in_corso.json (passo in corso), scritto da giro.ps1; riepilogo in logs/ultimo_giro_manuale.json.
- Il giro parte in background (PowerShell solo per questo processo, nessuna impostazione di sistema).
- In demo non parte mai.
"""
import json
import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from gare.automazione import CARTELLA_LOGS
from gare.percorsi import CARTELLA_PROGETTO

FILE_BLOCCO = CARTELLA_LOGS / "giro.lock"
FILE_IN_CORSO = CARTELLA_LOGS / "giro_in_corso.json"
SCRIPT_GIRO = CARTELLA_PROGETTO / "automazione" / "giro.ps1"
ORE_BLOCCO = 6          # come giro.ps1: un lucchetto più vecchio è di un giro interrotto
_mutex = threading.Lock()


class AvvioNonPossibile(RuntimeError):
    pass


def pid_vivo(pid: int) -> bool:
    """Il processo esiste ancora? Su Windows con OpenProcess (os.kill non serve a sondare), altrove con il segnale 0."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            codice = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(codice))) and codice.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def giro_in_corso(file: Path = FILE_BLOCCO, ora: datetime | None = None, vivo=pid_vivo) -> bool:
    """Stessa regola di giro.ps1: c'è il lucchetto, il suo PID è vivo e non è più vecchio di 6 ore."""
    try:
        testo = file.read_text(encoding="ascii", errors="ignore").strip().splitlines()
        eta = (ora or datetime.now()) - datetime.fromtimestamp(file.stat().st_mtime)
    except OSError:
        return False
    pid = int(testo[0]) if testo and testo[0].strip().isdigit() else 0
    return vivo(pid) and eta <= timedelta(hours=ORE_BLOCCO)


def prendi_blocco(file: Path = FILE_BLOCCO, vivo=pid_vivo) -> bool:
    """Crea il lucchetto in modo atomico con il PID di questo processo. False se un giro è già in corso."""
    file.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if giro_in_corso(file, vivo=vivo):
                return False
            try:
                file.unlink()                # lucchetto rimasto da un giro interrotto
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(str(os.getpid()))
        return True
    return False


def _lancia_powershell() -> subprocess.Popen:
    comando = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT_GIRO),
               "-Giro", "manuale", "-BloccoPreso"]
    return subprocess.Popen(comando, cwd=CARTELLA_PROGETTO, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def avvia(lancia=_lancia_powershell, file: Path = FILE_BLOCCO, vivo=pid_vivo) -> int:
    """Lancia il giro manuale in background e restituisce il PID. AvvioNonPossibile in demo o se un giro è in corso."""
    from gare import demo
    if demo.attiva():
        raise AvvioNonPossibile("Nella demo i giri sono spenti")
    with _mutex:
        if not prendi_blocco(file, vivo=vivo):
            raise AvvioNonPossibile("Giro in corso: aspetta che finisca")
        try:
            processo = lancia()
        except Exception:
            file.unlink(missing_ok=True)
            raise
        file.write_text(str(processo.pid), encoding="ascii")     # giro.ps1 lo riscrive con lo stesso PID
    return processo.pid


@dataclass
class Avanzamento:
    giro: str
    modo: str
    inizio: datetime | None
    passo: str
    ora: datetime | None


NOMI_PASSO = {"avvio": "avvio", "ricerca": "ricerca su TED, filtro e valutazione rapida",
              "coda_schede": "coda delle schede", "raccoglitore": "documenti di gara"}


def leggi_avanzamento(file: Path = FILE_IN_CORSO, blocco: Path = FILE_BLOCCO, vivo=pid_vivo) -> Avanzamento | None:
    """Il passo del giro in corso (None se nessun giro è in corso)."""
    if not giro_in_corso(blocco, vivo=vivo):
        return None
    try:
        d = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return Avanzamento("?", "?", None, "avvio", None)
    data = lambda v: datetime.fromisoformat(v) if v else None   # noqa: E731
    return Avanzamento(d.get("giro", "?"), d.get("modo", "?"), data(d.get("inizio")), d.get("passo", "avvio"),
                       data(d.get("ora")))
