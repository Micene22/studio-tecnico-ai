"""Router dei modelli: per ogni compito decide se usare il modello locale o le API.

Regole, in ordine:
  1. documento riservato        -> sempre locale (se il profilo non ha un locale: errore, il lavoro aspetta)
  2. profilo 'solo_api'         -> API
  3. compito nella tabella      -> quello che dice la tabella del profilo
Qui si decide soltanto; i client dei modelli arrivano nei passi successivi.
"""
from enum import Enum


class Dove(str, Enum):
    LOCALE = "locale"
    API = "api"


class Compito(str, Enum):
    TRIAGE = "triage"                    # pertinente o no, su testi brevi
    EMBEDDING = "embedding"
    SCHEDA_DISCIPLINARE = "scheda_disciplinare"  # lettura di documenti lunghi
    SINTESI = "sintesi"
    OFFERTA_TECNICA = "offerta_tecnica"


PROFILI: dict[str, dict[Compito, Dove]] = {
    "solo_api": {c: Dove.API for c in Compito},
    "base": {  # 16 GB di RAM senza GPU: locale solo per i lavori leggeri e notturni
        Compito.TRIAGE: Dove.LOCALE,
        Compito.EMBEDDING: Dove.LOCALE,
        Compito.SCHEDA_DISCIPLINARE: Dove.API,
        Compito.SINTESI: Dove.API,
        Compito.OFFERTA_TECNICA: Dove.API,
    },
    "standard": {  # GPU da 12-16 GB: come 'base', ma più veloce e con modelli più grandi
        Compito.TRIAGE: Dove.LOCALE,
        Compito.EMBEDDING: Dove.LOCALE,
        Compito.SCHEDA_DISCIPLINARE: Dove.API,
        Compito.SINTESI: Dove.API,
        Compito.OFFERTA_TECNICA: Dove.API,
    },
    "dati_in_casa": {c: Dove.LOCALE for c in Compito},
}


class RiservatoSenzaLocale(Exception):
    """Un documento riservato non può andare alle API e questo profilo non ha un modello locale."""


def scegli(compito: Compito, profilo: str, riservato: bool = False) -> Dove:
    if profilo not in PROFILI:
        raise ValueError(f"profilo sconosciuto: {profilo} (validi: {', '.join(PROFILI)})")
    if riservato:
        if profilo == "solo_api":
            raise RiservatoSenzaLocale(f"{compito.value}: documento riservato, serve un modello locale")
        return Dove.LOCALE
    return PROFILI[profilo][compito]
