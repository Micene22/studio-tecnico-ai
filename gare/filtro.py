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
    avvisi: list[str] = []  # non scartano, ma la persona deve guardarli (es. sede fuori zona)


def lotti_in_fascia(bando: Bando, profilo: ProfiloStudio) -> list[float]:
    """Importi dei lotti che rientrano nella fascia del profilo (si può partecipare anche a un solo lotto)."""
    massimo = profilo.importo_max if profilo.importo_max is not None else float("inf")
    return [v for v in bando.importi_lotti if profilo.importo_min <= v <= massimo]


def valuta(bando: Bando, profilo: ProfiloStudio, oggi: date | None = None) -> EsitoFiltro:
    oggi = oggi or date.today()
    motivi = []

    if not any(c.startswith(p) for c in bando.cpv for p in profilo.cpv):
        motivi.append("CPV fuori dal profilo")

    # Luogo di esecuzione fuori zona: si scarta. Se l'avviso dice solo 'ITA' e la regione viene dalla sede della
    # stazione appaltante NON si scarta (i lavori possono essere altrove): solo un avviso. Criterio: zero gare perse.
    avvisi = []
    regioni, origine = bando.regioni_effettive
    if profilo.regioni and regioni and not set(regioni) & set(profilo.regioni):
        if origine == "esecuzione":
            motivi.append(f"Regione fuori zona ({', '.join(regioni)})")
        else:
            avvisi.append(f"Sede fuori zona ({', '.join(regioni)}): verificare il luogo dei lavori")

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

    return EsitoFiltro(bando=bando, passa=not motivi, motivi=motivi, avvisi=avvisi)


def filtra(bandi: list[Bando], profilo: ProfiloStudio, oggi: date | None = None) -> list[EsitoFiltro]:
    """Prima quelli che passano, poi in ordine di scadenza."""
    esiti = [valuta(b, profilo, oggi) for b in bandi]
    return sorted(esiti, key=lambda e: (not e.passa, e.bando.scadenza or date.max))
