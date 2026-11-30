"""I numeri della scheda li calcola il codice, non l'LLM: totali, somme per ID opere, importi richiesti, controlli.

Le incongruenze non vengono corrette: diventano "da verificare", con il motivo, e le controlla la persona.
"""
from collections import defaultdict
from datetime import datetime

from pydantic import BaseModel

from gare.scheda_gara import SchedaGara

TOLLERANZA = 0.01  # 1%: arrotondamenti nei documenti


class ImportoServizio(BaseModel):
    tipo: str
    id_opera: str | None
    coefficiente: float | None
    importo_lavori_id: float | None      # lavori dell'ID usati nel calcolo (del lotto, se indicato o riconosciuto)
    lotto: str | None = None             # lotto a cui si riferisce il requisito (None = tutti / lotto unico)
    importo_calcolato: float | None      # coefficiente × importo dei lavori dell'ID
    importo_nel_testo: float | None


class Calcoli(BaseModel):
    totale_servizio: float | None                       # somma degli importi a base di gara dei lotti
    totale_lavori: float | None                         # somma dei lavori di tutti gli ID opere
    lavori_per_id: dict[str, float]                     # 'E.20' -> euro (tutti i lotti)
    lavori_per_categoria: dict[str, float]
    lavori_per_lotto: dict[str, float]
    servizi_richiesti: list[ImportoServizio]
    totale_punti: float | None                          # tecnica + economica
    totale_subcriteri: float | None
    giorni_alla_scadenza: int | None
    da_verificare: list[str]


def _vicini(a: float, b: float) -> bool:
    return abs(a - b) <= TOLLERANZA * max(abs(a), abs(b), 1)


def _data(testo: str | None) -> datetime | None:
    if not testo:
        return None
    for formato in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(testo.strip(), formato)
        except ValueError:
            pass
    return None


def calcola(scheda: SchedaGara, oggi: datetime | None = None) -> Calcoli:
    oggi = oggi or datetime.now()
    avvisi: list[str] = []

    importi_lotti = [l.importo_servizio.valore for l in scheda.lotti if l.importo_servizio.valore is not None]
    totale_servizio = sum(importi_lotti) if importi_lotti else None
    if len(importi_lotti) < len(scheda.lotti):
        avvisi.append(f"Importo del servizio non indicato per {len(scheda.lotti) - len(importi_lotti)} lotti")

    per_id: dict[str, float] = defaultdict(float)
    per_categoria: dict[str, float] = defaultdict(float)
    per_lotto: dict[str, float] = defaultdict(float)
    per_id_lotto: dict[tuple[str, str], float] = defaultdict(float)
    for riga in scheda.id_opere:
        if riga.importo_lavori is None:
            avvisi.append(f"ID opere {riga.codice}: importo dei lavori non indicato")
            continue
        codice = riga.codice.strip().upper()
        per_id[codice] += riga.importo_lavori
        per_categoria[riga.categoria or "non indicata"] += riga.importo_lavori
        per_lotto[riga.lotto or "unico"] += riga.importo_lavori
        per_id_lotto[(codice, riga.lotto or "unico")] += riga.importo_lavori
    totale_lavori = sum(per_id.values()) if per_id else None

    if totale_servizio and totale_lavori and totale_servizio > totale_lavori:
        avvisi.append("L'importo del servizio supera quello dei lavori: forse i due importi sono stati scambiati")

    servizi = []
    for s in scheda.requisiti.servizi:
        codice = (s.id_opera or "").strip().upper()
        lavori, lotto = per_id.get(codice), None
        # Con più lotti il requisito si calcola di solito sui lavori dell'ID nel SINGOLO lotto: se l'importo scritto
        # corrisponde a un lotto, si usa quello (il requisito non dice il lotto, lo si riconosce dal numero).
        lotti_id = {l: v for (c, l), v in per_id_lotto.items() if c == codice}
        if len(lotti_id) > 1 and s.coefficiente is not None and s.importo_richiesto is not None:
            for l, v in sorted(lotti_id.items()):
                if _vicini(s.coefficiente * v, s.importo_richiesto):
                    lavori, lotto = v, l
                    break
        calcolato = round(s.coefficiente * lavori, 2) if s.coefficiente is not None and lavori is not None else None
        if s.id_opera and lavori is None:
            avvisi.append(f"Servizi {s.tipo} per {s.id_opera}: ID non presente nella tabella delle opere")
        if calcolato is not None and s.importo_richiesto is not None and not _vicini(calcolato, s.importo_richiesto):
            avvisi.append(f"Servizi {s.tipo} {s.id_opera}: nel testo {s.importo_richiesto:,.2f} €, "
                          f"calcolato {calcolato:,.2f} € ({s.coefficiente} × {lavori:,.2f} €)")
        servizi.append(ImportoServizio(tipo=s.tipo, id_opera=s.id_opera, coefficiente=s.coefficiente,
                                       importo_lavori_id=lavori, importo_calcolato=calcolato,
                                       importo_nel_testo=s.importo_richiesto, lotto=lotto))

    v = scheda.valutazione
    tecnica, economica = v.punti_tecnica.valore, v.punti_economica.valore
    totale_punti = tecnica + economica if tecnica is not None and economica is not None else None
    if totale_punti is not None and not _vicini(totale_punti, 100):
        avvisi.append(f"Punti tecnica + economica = {totale_punti:g}, non 100")
    punti_sub = [c.punti for c in v.subcriteri if c.punti is not None]
    totale_sub = sum(punti_sub) if punti_sub else None
    if totale_sub is not None and tecnica is not None and not _vicini(totale_sub, tecnica):
        avvisi.append(f"Somma dei sub-criteri = {totale_sub:g}, punti tecnica = {tecnica:g} "
                      "(se ci sono criteri e sub-criteri insieme, controllare che non siano contati due volte)")

    sc = scheda.scadenze
    offerta, chiarimenti = _data(sc.offerta.valore), _data(sc.chiarimenti.valore)
    for nome, dato, letta in (("offerta", sc.offerta, offerta), ("chiarimenti", sc.chiarimenti, chiarimenti)):
        if dato.valore and letta is None:
            avvisi.append(f"Scadenza {nome} non in formato data: '{dato.valore}'")
    if offerta and chiarimenti and chiarimenti > offerta:
        avvisi.append("La scadenza dei chiarimenti è dopo quella dell'offerta")
    if sc.sopralluogo_obbligatorio.valore and not sc.sopralluogo_entro.valore:
        avvisi.append("Sopralluogo obbligatorio senza data indicata")

    return Calcoli(
        totale_servizio=totale_servizio, totale_lavori=totale_lavori,
        lavori_per_id=dict(per_id), lavori_per_categoria=dict(per_categoria), lavori_per_lotto=dict(per_lotto),
        servizi_richiesti=servizi, totale_punti=totale_punti, totale_subcriteri=totale_sub,
        giorni_alla_scadenza=(offerta.date() - oggi.date()).days if offerta else None,
        da_verificare=avvisi,
    )
