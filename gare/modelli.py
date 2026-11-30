"""Dati del dominio: il bando (da qualsiasi fonte) e il profilo dello studio."""
import tomllib
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

# Codici NUTS2 italiani -> regione (il luogo di esecuzione su TED è in NUTS)
NUTS_REGIONI = {
    "ITC1": "Piemonte", "ITC2": "Valle d'Aosta", "ITC3": "Liguria", "ITC4": "Lombardia",
    "ITH1": "Trentino-Alto Adige", "ITH2": "Trentino-Alto Adige", "ITH3": "Veneto",
    "ITH4": "Friuli-Venezia Giulia", "ITH5": "Emilia-Romagna",
    "ITI1": "Toscana", "ITI2": "Umbria", "ITI3": "Marche", "ITI4": "Lazio",
    "ITF1": "Abruzzo", "ITF2": "Molise", "ITF3": "Campania", "ITF4": "Puglia",
    "ITF5": "Basilicata", "ITF6": "Calabria", "ITG1": "Sicilia", "ITG2": "Sardegna",
}


def regione_da_nuts(codice: str) -> str | None:
    """'ITF47' -> 'Puglia'. Restituisce None per 'ITA' (tutta Italia) o codici non italiani."""
    return NUTS_REGIONI.get(codice[:4].upper())


class Bando(BaseModel):
    """Una gara, normalizzata. Gli importi sono in euro, le date senza fuso orario."""
    fonte: str = Field(description="es. 'TED'")
    id_fonte: str = Field(description="identificativo nella fonte, es. '801138-2026'")
    titolo: str
    descrizione: str = ""
    stazione_appaltante: str = ""
    cpv: list[str] = []
    regioni: list[str] = []
    importi_lotti: list[float] = []
    scadenza: date | None = Field(default=None, description="la prima scadenza tra i lotti")
    tipo_procedura: str = ""
    url_avviso: str = ""
    url_documenti: list[str] = []
    # Versioni: una rettifica è un avviso nuovo (altro id_fonte) della stessa procedura
    id_procedura: str = Field(default="", description="identificativo della procedura, comune a tutte le versioni")
    data_pubblicazione: date | None = None
    rettifica_di: str = Field(default="", description="avviso che questa versione modifica ('' = originale)")
    motivo_modifica: str = ""
    # Sede della stazione appaltante: usata per la regione quando il luogo di esecuzione è solo 'ITA'
    regioni_stazione: list[str] = []
    citta_stazione: str = ""

    @property
    def importo_totale(self) -> float | None:
        return sum(self.importi_lotti) if self.importi_lotti else None

    @property
    def regioni_effettive(self) -> tuple[list[str], str]:
        """Regioni per filtro e cruscotto, con l'origine: 'esecuzione', 'sede' (stazione appaltante) o '' (ignota)."""
        if self.regioni:
            return self.regioni, "esecuzione"
        if self.regioni_stazione:
            return self.regioni_stazione, "sede"
        return [], ""

    @property
    def chiave_procedura(self) -> tuple[str, str]:
        """Raggruppa le versioni dello stesso bando. Senza id della procedura, l'avviso fa storia a sé."""
        return (self.fonte, self.id_procedura or self.id_fonte)


def ordine_versione(b: Bando) -> tuple:
    """Ordine cronologico delle versioni: data di pubblicazione, poi numero di avviso ('800344-2026')."""
    numero, _, anno = b.id_fonte.partition("-")
    return (b.data_pubblicazione or date.min, anno, numero.zfill(12))


def ultime_versioni(bandi: list[Bando]) -> list[Bando]:
    """Per ogni procedura tiene solo la versione più recente."""
    ultime: dict[tuple[str, str], Bando] = {}
    for b in bandi:
        attuale = ultime.get(b.chiave_procedura)
        if attuale is None or ordine_versione(b) > ordine_versione(attuale):
            ultime[b.chiave_procedura] = b
    return list(ultime.values())


class ProfiloStudio(BaseModel):
    nome: str
    cpv: list[str] = Field(description="prefissi CPV di interesse")
    regioni: list[str] = Field(default=[], description="vuoto = tutta Italia")
    importo_min: float = 0
    importo_max: float | None = None
    giorni_minimi_scadenza: int = 0

    @classmethod
    def da_file(cls, percorso: str | Path) -> "ProfiloStudio":
        with open(percorso, "rb") as f:
            return cls(**tomllib.load(f))
