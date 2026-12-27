"""4c: garanzia provvisoria e offerta economica. La garanzia la calcola il codice con la percentuale e la base della
scheda; se manca un dato, o il conto non torna con l'importo scritto nel disciplinare, il campo resta vuoto e segnalato.
Il ribasso lo scrive solo la persona. Riduzioni e casi particolari: sviluppi futuri."""
import re
from decimal import ROUND_HALF_UP, Decimal

from gare.redazione.contesto import Contesto, euro, fonte, valore
from gare.redazione.documento import Bozza
from gare.redazione.domanda import TRACCIA, dati_gara, dati_operatore, nuova

_PERCENTO = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*(?:%|per\s*cento)", re.I)
_NUMERO = r"\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?"
_IMPORTO = re.compile(rf"(?:€|euro)\s*({_NUMERO})|({_NUMERO})\s*(?:€|euro)", re.I)
_NON_RICHIESTA = re.compile(r"non\s+(?:è\s+|e'\s+)?(?:richiest|previst|dovut)", re.I)


def _decimale(m) -> Decimal:
    return Decimal((m[1] or m[2]).replace(".", "").replace(",", "."))


def percentuale(testo: str) -> Decimal | None:
    """La percentuale scritta nella scheda, solo se è una sola: con due o più non si sceglie."""
    trovate = {Decimal(x.replace(",", ".")) for x in _PERCENTO.findall(testo)}
    return trovate.pop() if len(trovate) == 1 and 0 < min(trovate) <= 100 else None


def importo_indicato(testo: str, lotto: str, lotti: int) -> Decimal | None:
    """L'importo della garanzia scritto nel disciplinare per quel lotto («Lotto 1: € 18.100,00»)."""
    if lotti > 1:
        m = re.search(rf"lotto\s*(?:n\.?\s*)?{re.escape(str(lotto))}\b(.*?)(?=lotto\s*(?:n\.?\s*)?\d|$)", testo, re.I | re.S)
        testo = m[1] if m else ""
    trovati = [_decimale(m) for m in _IMPORTO.finditer(testo)]
    return trovati[0] if len(trovati) == 1 else None


def garanzia(scheda: dict) -> dict:
    """{stato: 'manca'|'non_richiesta'|'richiesta', testo, fonte, percentuale, lotti: [{numero, base, calcolato, indicato,
    importo, perche}]}. importo è valorizzato solo quando non c'è niente da decidere."""
    nodo = (scheda.get("garanzie") or {}).get("provvisoria")
    testo = str(valore(nodo) or "").strip()
    r = {"stato": "manca", "testo": testo, "fonte": fonte(nodo), "percentuale": None, "lotti": []}
    if not testo:
        return r
    perc, lotti = percentuale(testo), scheda.get("lotti") or []
    if _NON_RICHIESTA.search(testo) and perc is None:
        return r | {"stato": "non_richiesta"}
    r |= {"stato": "richiesta", "percentuale": perc}
    for lotto in lotti:
        base = valore(lotto.get("importo_servizio"))
        base = Decimal(str(base)) if base else None
        calcolato = (base * perc / 100).quantize(Decimal("0.01"), ROUND_HALF_UP) if base and perc else None
        indicato = importo_indicato(testo, lotto.get("numero"), len(lotti))
        importo, perche = calcolato, ""
        if indicato is not None and calcolato is not None and indicato != calcolato:
            importo, perche = None, (f"il disciplinare indica {euro(indicato)}, il conto dà {euro(calcolato)}: "
                                     "controllare la base di calcolo")
        elif calcolato is None:
            manca = [n for n, x in (("percentuale", perc), ("base", base)) if not x]
            perche = f"{' e '.join(manca)} non {'leggibili' if len(manca) > 1 else 'leggibile'} nella scheda"
            if indicato is not None:
                perche += f"; il disciplinare indica {euro(indicato)}"
        r["lotti"].append({"numero": lotto.get("numero"), "base": base, "fonte_base": fonte(lotto.get("importo_servizio")),
                           "calcolato": calcolato, "indicato": indicato, "importo": importo, "perche": perche,
                           "accessorie": bool(lotto.get("voci_accessorie"))})
    return r


def _garanzia(b: Bozza, c: Contesto) -> None:
    g = garanzia(c.scheda)
    if g["stato"] == "manca":
        b.campi("Garanzia provvisoria", [("Garanzia provvisoria", None, "")])
        return
    b.nota(f"Il disciplinare dice: «{g['testo']}» ({g['fonte']}).")
    if g["stato"] == "non_richiesta":
        b.testo("La garanzia provvisoria non è richiesta: nessun importo da calcolare.")
        b.segnala("Garanzia provvisoria non richiesta secondo la scheda: controllare sul disciplinare")
        return
    perc = f"{g['percentuale'].normalize():f}%".replace(".", ",") if g["percentuale"] else None
    if not g["lotti"]:
        b.campi("Garanzia provvisoria", [("Percentuale", perc, g["fonte"]), ("Base di calcolo", None, ""), ("Importo", None, "")])
    for x in g["lotti"]:
        nome = f"Garanzia provvisoria, lotto {x['numero']}" if len(g["lotti"]) > 1 else "Garanzia provvisoria"
        if len(g["lotti"]) > 1:
            b.titolo(f"Lotto {x['numero']}", 2)
        righe = [("Percentuale", perc, g["fonte"]), ("Base di calcolo", euro(x["base"]), x["fonte_base"])]
        if x["indicato"] is not None:
            righe.append(("Importo scritto nel disciplinare", euro(x["indicato"]), g["fonte"]))
        if x["calcolato"] is not None:
            righe.append(("Importo calcolato", euro(x["calcolato"]), "percentuale per base, calcolo del programma"))
        b.campi(nome, righe + [("Importo della garanzia", euro(x["importo"]), "calcolo del programma")])
        if x["perche"]:
            b.nota(f"{x['perche'][0].upper()}{x['perche'][1:]}.")
            b.segnala(f"{nome}: {x['perche']}")
        if x["accessorie"]:
            b.segnala(f"{nome}: la base non comprende le voci accessorie, controllare se vanno sommate")
    b.segnala("Garanzia provvisoria: eventuali riduzioni non sono applicate")
    b.campi("Garanzia provvisoria", [("Garante", None, ""), ("Numero e data", None, ""), ("Validità", None, "")])


def garanzia_e_offerta(c: Contesto) -> bytes:
    b = nuova(c, "Garanzia e offerta economica", TRACCIA)
    b.titolo("1. La gara")
    dati_gara(b, c)
    b.titolo("2. Chi offre")
    dati_operatore(b, c)
    b.titolo("3. Garanzia provvisoria")
    _garanzia(b, c)
    definitiva = c.s("garanzie", "definitiva")
    if valore(definitiva):
        b.nota(f"Garanzia definitiva, solo per l'aggiudicatario: {valore(definitiva)} ({fonte(definitiva)}). Qui non si calcola.")
    b.titolo("4. Offerta economica")
    b.nota("Ribasso e costi li scrive solo la persona: il programma non li propone e non li calcola.")
    lotti = c.scheda.get("lotti") or [{}]
    for x in lotti:
        nome = f"Offerta economica, lotto {x.get('numero')}" if len(lotti) > 1 else "Offerta economica"
        if len(lotti) > 1:
            b.titolo(f"Lotto {x.get('numero')}", 2)
        voci = [(f"Voce accessoria: {v.get('descrizione')}", euro(v.get("importo")), fonte(v)) for v in x.get("voci_accessorie") or []]
        b.campi(nome, [("Importo del servizio a base di gara", euro(valore(x.get("importo_servizio"))), fonte(x.get("importo_servizio"))),
                       *voci, ("Ribasso in cifre (%)", None, ""), ("Ribasso in lettere", None, ""),
                       ("Costi della manodopera", None, ""), ("Oneri aziendali per la sicurezza", None, "")])
    b.campi("Offerta economica", [c.riga("Punti dell'offerta economica", "valutazione", "punti_economica", forma=lambda v: f"{v:g}")])
    b.segnala("Il ribasso non deve comparire nella domanda, nel DGUE o nell'offerta tecnica")
    b.firma()
    return b.byte()
