"""Primo filtro, solo codice: niente AI per scartare quello che non c'entra.

Ogni bando esce con l'esito e i motivi, così nel cruscotto si vede perché è stato scartato.
"""
from datetime import date

from pydantic import BaseModel

from gare.modelli import Bando, ProfiloStudio


class EsitoFiltro(BaseModel):
    bando: Bando
    passa: bool
    motivi: list[str]


def lotti_in_fascia(bando: Bando, profilo: ProfiloStudio) -> list[float]:
    """Importi dei lotti che rientrano nella fascia del profilo (si può partecipare anche a un solo lotto)."""
    massimo = profilo.importo_max if profilo.importo_max is not None else float("inf")
    return [v for v in bando.importi_lotti if profilo.importo_min <= v <= massimo]


def valuta(bando: Bando, profilo: ProfiloStudio, oggi: date | None = None) -> EsitoFiltro:
    oggi = oggi or date.today()
    motivi = []

    if not any(c.startswith(p) for c in bando.cpv for p in profilo.cpv):
        motivi.append("CPV fuori dal profilo")

    # luogo di esecuzione; se è solo 'ITA', la sede della stazione appaltante; se ignota non scarto: decide la persona
    regioni, origine = bando.regioni_effettive
    if profilo.regioni and regioni and not set(regioni) & set(profilo.regioni):
        da_dove = "" if origine == "esecuzione" else ", dalla sede della stazione appaltante"
        motivi.append(f"Regione fuori zona ({', '.join(regioni)}{da_dove})")

    # si può partecipare anche a un solo lotto: basta che UN lotto sia nella fascia del profilo
    if bando.importi_lotti and not lotti_in_fascia(bando, profilo):
        if max(bando.importi_lotti) < profilo.importo_min:
            motivi.append(f"Importo sotto il minimo (lotto più grande {max(bando.importi_lotti):,.0f} €)")
        else:
            motivi.append(f"Importo fuori fascia (lotto più piccolo {min(bando.importi_lotti):,.0f} €)")

    if bando.scadenza is None:
        pass  # scadenza mancante: la verifica la persona sul disciplinare
    elif bando.scadenza < oggi:
        motivi.append("Scaduto")
    elif (bando.scadenza - oggi).days < profilo.giorni_minimi_scadenza:
        motivi.append(f"Scade tra {(bando.scadenza - oggi).days} giorni: poco tempo")

    return EsitoFiltro(bando=bando, passa=not motivi, motivi=motivi)


def filtra(bandi: list[Bando], profilo: ProfiloStudio, oggi: date | None = None) -> list[EsitoFiltro]:
    """Prima quelli che passano, poi in ordine di scadenza."""
    esiti = [valuta(b, profilo, oggi) for b in bandi]
    return sorted(esiti, key=lambda e: (not e.passa, e.bando.scadenza or date.max))
