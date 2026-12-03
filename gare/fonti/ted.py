"""Fonte TED (gare europee sopra soglia) tramite la Search API v3.

La ricerca non richiede chiave. L'API limita le richieste (HTTP 429): si ritenta con attesa crescente.
Documentazione: https://docs.ted.europa.eu/api/latest/search.html
"""
import html
import time
from datetime import date, datetime, timedelta

import httpx

from gare.modelli import Bando, regione_da_nuts

URL_RICERCA = "https://api.ted.europa.eu/v3/notices/search"
CAMPI = [
    "publication-number", "notice-title", "title-proc", "description-lot", "buyer-name",
    "classification-cpv", "place-of-performance", "estimated-value-lot",
    "deadline-receipt-tender-date-lot", "procedure-type", "document-url-lot",
    # versioni: in eForms una rettifica è un nuovo avviso 'cn-standard' con lo stesso procedure-identifier
    # e change-notice-version-identifier = avviso modificato (vedi tests/dati/ted_rettifica.json)
    "procedure-identifier", "publication-date", "change-notice-version-identifier", "change-description",
    # sede della stazione appaltante (NUTS3 e città): serve quando il luogo di esecuzione è solo 'ITA'
    "organisation-country-sub-buyer", "organisation-city-buyer",
]
PER_PAGINA = 100


def costruisci_query(prefissi_cpv: list[str], dal: date) -> str:
    """Bandi di gara (non esiti) con esecuzione in Italia, pubblicati da `dal`.

    TED confronta i CPV per gerarchia: '712' -> 71200000 include anche i sottocodici.
    """
    codici = sorted({p.ljust(8, "0")[:8] for p in prefissi_cpv})
    return (
        f"classification-cpv IN ({' '.join(codici)}) AND place-of-performance IN (ITA) "
        f"AND notice-type IN (cn-standard) AND publication-date>={dal:%Y%m%d}"
    )


def _testo(valore, lingua="ita") -> str:
    """I campi testuali TED sono {lingua: testo} o {lingua: [testi]}: preferisco l'italiano."""
    if not valore:
        return ""
    if isinstance(valore, dict):
        valore = valore.get(lingua) or valore.get("eng") or next(iter(valore.values()))
    if isinstance(valore, list):
        valore = " ".join(valore)
    return html.unescape(str(valore)).strip()


def _data(testo: str) -> date | None:
    """'2026-12-17+01:00' -> date(2026, 12, 17)."""
    try:
        return datetime.strptime(testo[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _unici(valori) -> list:
    """Toglie i duplicati mantenendo l'ordine (TED ripete i valori per ogni lingua/lotto)."""
    return list(dict.fromkeys(valori or []))


def converti(avviso: dict) -> Bando:
    """Un avviso grezzo della Search API -> Bando. Funzione pura: si testa senza rete."""
    numero = avviso["publication-number"]
    scadenze = [d for d in (_data(s) for s in avviso.get("deadline-receipt-tender-date-lot", [])) if d]
    luoghi = avviso.get("place-of-performance", [])
    return Bando(
        fonte="TED",
        id_fonte=numero,
        titolo=_testo(avviso.get("title-proc")) or _testo(avviso.get("notice-title")),
        descrizione=_testo(avviso.get("description-lot")),
        stazione_appaltante=_testo(avviso.get("buyer-name")),
        cpv=_unici(avviso.get("classification-cpv")),
        regioni=_unici(r for r in (regione_da_nuts(c) for c in luoghi) if r),
        # un valore per lotto: NON tolgo i duplicati, due lotti possono avere lo stesso importo
        importi_lotti=[float(v) for v in avviso.get("estimated-value-lot", [])],
        scadenza=min(scadenze) if scadenze else None,
        tipo_procedura=avviso.get("procedure-type", "") or "",
        url_avviso=f"https://ted.europa.eu/it/notice/-/detail/{numero}",
        url_documenti=_unici(avviso.get("document-url-lot")),
        id_procedura=avviso.get("procedure-identifier", "") or "",
        data_pubblicazione=_data(avviso.get("publication-date", "")),
        rettifica_di=avviso.get("change-notice-version-identifier", "") or "",
        motivo_modifica=_testo(avviso.get("change-description")),
        regioni_stazione=_unici(r for r in (regione_da_nuts(c) for c in avviso.get("organisation-country-sub-buyer", [])) if r),
        citta_stazione=", ".join(_unici(c.strip().title() for c in avviso.get("organisation-city-buyer", []) if c.strip())),
    )


def _richiesta(client: httpx.Client, corpo: dict, tentativi: int = 5) -> dict:
    from gare.demo import vieta
    vieta("la ricerca su TED")
    attesa = 2.0
    for _ in range(tentativi):
        risposta = client.post(URL_RICERCA, json=corpo)
        if risposta.status_code != 429:
            risposta.raise_for_status()
            return risposta.json()
        time.sleep(attesa)
        attesa *= 2
    raise RuntimeError("TED: troppe richieste (429) anche dopo i tentativi")


def per_numeri(numeri: list[str]) -> list[Bando]:
    """Avvisi precisi per numero di pubblicazione (es. '805671-2026'), per il collaudo. Nell'ordine dato."""
    if not numeri:
        return []
    corpo = {"query": f"publication-number IN ({' '.join(numeri)})", "fields": CAMPI,
             "limit": PER_PAGINA, "page": 1, "scope": "ALL", "paginationMode": "PAGE_NUMBER"}
    with httpx.Client(timeout=60) as client:
        trovati = {b.id_fonte: b for b in (converti(a) for a in _richiesta(client, corpo).get("notices", []))}
    return [trovati[n] for n in numeri if n in trovati]


def cerca(prefissi_cpv: list[str], giorni: int = 7, massimo: int = 500) -> list[Bando]:
    """Scarica i bandi degli ultimi `giorni` giorni, pagina per pagina."""
    corpo = {
        "query": costruisci_query(prefissi_cpv, date.today() - timedelta(days=giorni)),
        "fields": CAMPI,
        "limit": PER_PAGINA,
        "page": 1,
        "scope": "ALL",
        "paginationMode": "PAGE_NUMBER",
    }
    bandi: list[Bando] = []
    with httpx.Client(timeout=60) as client:
        while len(bandi) < massimo:
            dati = _richiesta(client, corpo)
            avvisi = dati.get("notices", [])
            bandi += [converti(a) for a in avvisi]
            if len(avvisi) < PER_PAGINA or len(bandi) >= dati.get("totalNoticeCount", 0):
                break
            corpo["page"] += 1
    return bandi[:massimo]
