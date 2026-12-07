"""Curriculum dello studio (fatturato, organico, servizi svolti) letto dallo stesso TOML del profilo.

Struttura: quella del profilo fittizio demo/profilo_demo_studio.toml. Due campi facoltativi in più nei servizi:
data_fine ("AAAA-MM-GG") accanto ad anno, e categoria_prestazione che però il codice ricava da solo da "prestazioni".
"""
import re
import tomllib
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

# prestazione scritta nel profilo -> categoria normalizzata (parole chiave, minuscolo)
CATEGORIE_PRESTAZIONE = {
    "progettazione": ["pfte", "fattibilit", "definitiv", "esecutiv", "progettazione", "progetto", "progettist"],
    "direzione_lavori": ["dl", "direzione lavori", "direzione dei lavori", "direzione operativa", "direttore"],
    "csp": ["csp", "sicurezza in fase di progettazione", "coordinamento sicurezza in progettazione"],
    "cse": ["cse", "sicurezza in fase di esecuzione", "coordinamento sicurezza in esecuzione"],
    "collaudo": ["collaudo"],
    "verifica": ["verifica"],
}


def categoria_prestazione(testo: str) -> str | None:
    t = testo.strip().lower()
    for categoria, chiavi in CATEGORIE_PRESTAZIONE.items():
        for k in chiavi:
            if re.search(rf"(?<![a-z]){re.escape(k)}", t):
                return categoria
    return None


class ServizioSvolto(BaseModel):
    id_opera: str
    descrizione: str = ""
    committente: str = ""
    anno: int = Field(description="anno di conclusione")
    data_fine: date | None = None
    importo_lavori: float
    prestazioni: list[str] = []
    quota: float = Field(default=1.0, description="quota dello studio se svolto in raggruppamento (0-1)")

    @property
    def codice(self) -> str:
        return self.id_opera.strip().upper()

    @property
    def importo_utile(self) -> float:
        """Importo dei lavori × quota (regola B1 del PM; se il disciplinare dice altro vale il disciplinare)."""
        return self.importo_lavori * self.quota

    @property
    def categorie_prestazione(self) -> set[str]:
        return {c for c in (categoria_prestazione(p) for p in self.prestazioni) if c}


class Organico(BaseModel):
    ingegneri: int = 0
    architetti: int = 0
    geologi: int = 0
    geometri: int = 0
    giovani_professionisti: int = 0
    # compito 17: di che professione sono i giovani (es. {ingegneri = 1, geologi = 1}); la somma = giovani_professionisti
    giovani_per_professione: dict[str, int] = {}
    abilitazioni: list[str] = []
    albi: list[str] = []

    def giovani_noti(self) -> dict[str, int] | None:
        """La ripartizione dei giovani per professione se è completa e coerente, altrimenti None (non si sa)."""
        if not self.giovani_professionisti:
            return {}
        if sum(self.giovani_per_professione.values()) != self.giovani_professionisti:
            return None
        return dict(self.giovani_per_professione)

    @property
    def tecnici(self) -> int:
        """Ingegneri, architetti, geologi, geometri e giovani professionisti (nel profilo del PM sono righe distinte:
        il giovane si somma, come nel collaudo del 01/12/2026)."""
        return self.ingegneri + self.architetti + self.geologi + self.geometri + self.giovani_professionisti


class Curriculum(BaseModel):
    nome: str
    fatturato: dict[int, float] = {}
    organico: Organico = Organico()
    servizi: list[ServizioSvolto] = []

    @classmethod
    def da_file(cls, percorso: str | Path) -> "Curriculum":
        with open(percorso, "rb") as f:
            dati = tomllib.load(f)
        fatturato = {int(anno): float(v) for anno, v in (dati.get("fatturato") or {}).items()}
        return cls(nome=dati.get("nome", ""), fatturato=fatturato, organico=Organico(**(dati.get("organico") or {})),
                   servizi=[ServizioSvolto(**s) for s in dati.get("servizi", [])])
