"""Ricerca avviata dal cruscotto in un processo separato: la pagina resta usabile e mostra l'avanzamento.

Esegue `python -m gare.cerca --giorni N --salva --valuta` (la stessa ricerca del terminale) e scrive l'uscita
in .cruscotto/ricerca.log. Una sola ricerca alla volta.
"""
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

CARTELLA_PROGETTO = Path(__file__).parent.parent
CARTELLA_LAVORO = CARTELLA_PROGETTO / ".cruscotto"


@dataclass
class StatoRicerca:
    in_corso: bool
    codice_uscita: int | None
    ultime_righe: list[str]

    @property
    def riuscita(self) -> bool:
        return not self.in_corso and self.codice_uscita == 0


class Ricerca:
    def __init__(self, comando: list[str] | None = None, cartella: Path = CARTELLA_LAVORO, nome_log: str = "ricerca.log"):
        self.comando = comando
        self.log = cartella / nome_log
        self.processo: subprocess.Popen | None = None

    @property
    def in_corso(self) -> bool:
        return self.processo is not None and self.processo.poll() is None

    def avvia(self, giorni: int = 7, comando: list[str] | None = None) -> bool:
        """False se una ricerca è già in corso. comando: un altro modulo (es. il Raccoglitore su una gara)."""
        from gare.demo import vieta
        vieta("la ricerca delle gare")
        if self.in_corso:
            return False
        self.log.parent.mkdir(exist_ok=True)
        comando = comando or self.comando or [sys.executable, "-m", "gare.cerca", "--giorni", str(giorni), "--salva",
                                              "--valuta"]
        ambiente = os.environ | {"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        with open(self.log, "w", encoding="utf-8") as uscita:
            self.processo = subprocess.Popen(comando, cwd=CARTELLA_PROGETTO, stdout=uscita, stderr=subprocess.STDOUT,
                                             env=ambiente, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True

    def stato(self, righe: int = 12) -> StatoRicerca | None:
        if self.processo is None:
            return None
        codice = self.processo.poll()
        testo = self.log.read_text(encoding="utf-8", errors="replace") if self.log.exists() else ""
        return StatoRicerca(codice is None, codice, [r for r in testo.splitlines() if r.strip()][-righe:])


# una per tutto il server (vista classica e gioco nello stesso processo): una sola ricerca e una sola raccolta alla volta
RICERCA = Ricerca()
RACCOLTA = Ricerca(nome_log="raccolta.log")
