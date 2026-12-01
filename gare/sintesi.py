"""Sintesi motivata per il titolare (compito SINTESI del router -> API), scritta SOLO a partire dagli esiti calcolati.

Niente numeri nuovi: ogni numero citato nella sintesi deve comparire negli esiti o nella scheda. Se no, la sintesi
è scartata e si mostrano solo gli esiti (che restano la fonte di verità).
"""
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from gare.requisiti import EsitoLotto, _euro

VERSIONE_PROMPT = "sintesi_v1"
SCHEMA = {"type": "object", "properties": {"sintesi": {"type": "string"}}, "required": ["sintesi"]}
NUMERO = re.compile(r"\d[\d.,]*")


def carica_prompt(versione: str = VERSIONE_PROMPT) -> str:
    return (Path(__file__).parent / "prompt" / f"{versione}.txt").read_text(encoding="utf-8")


def numero(grezzo: str) -> float | None:
    """Una sola lettura, all'italiana: 1.234.567,89 · 620.000 · 0,40. Con il solo punto e meno di 3 cifre dopo
    (1.15, 2000000.0 del JSON) è un decimale. Così un '620' inventato non passa grazie a '620.000'."""
    grezzo = grezzo.rstrip(".,")
    if not grezzo:
        return None
    if "," in grezzo:
        testo = grezzo.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", grezzo):
        testo = grezzo.replace(".", "")
    else:
        testo = grezzo
    try:
        return round(float(testo), 2)
    except ValueError:
        return None


def valori(testo: str) -> set[float]:
    return {v for v in (numero(g) for g in NUMERO.findall(testo)) if v is not None}


def dati_per_sintesi(titolo: str, esiti: list[EsitoLotto]) -> str:
    """Il solo materiale che il modello può usare (JSON)."""
    def importo(r, v):
        if v is None:
            return None
        return f"{v:g}" if r.requisito == "Personale" else _euro(v)   # all'italiana: "13.831.646,50 €"

    lotti = []
    for e in esiti:
        requisiti = []
        for r in e.esiti:
            d = {k: v for k, v in asdict(r).items() if v not in (None, "", [])}
            for k in ("richiesto", "disponibile"):
                if k in d:
                    d[k] = importo(r, d[k])
            if r.mancante is not None:
                d["mancante"] = importo(r, r.mancante)
            requisiti.append(d)
        lotti.append({"lotto": e.lotto, "esito": e.testo, "condizioni": e.condizioni, "requisiti": requisiti})
    return json.dumps({"gara": titolo, "lotti": lotti}, ensure_ascii=False, indent=1)


@dataclass
class ControlloNumeri:
    ok: bool
    numeri_non_trovati: list[str] = field(default_factory=list)


def controlla_numeri(sintesi: str, materiale: str) -> ControlloNumeri:
    ammessi = valori(materiale)
    # conteggi semplici ammessi: quanti lotti/requisiti (sono nel materiale come elenchi, non come cifre)
    ammessi |= {float(n) for n in range(0, 11)}
    fuori = []
    for grezzo in NUMERO.findall(sintesi):
        v = numero(grezzo)
        if v is not None and v not in ammessi:
            fuori.append(grezzo.rstrip(".,"))
    return ControlloNumeri(not fuori, fuori)


@dataclass
class EsitoSintesi:
    stato: str                      # 'ok' | 'scartata' | 'errore'
    testo: str = ""
    numeri_non_trovati: list[str] = field(default_factory=list)
    errore: str = ""
    token_ingresso: int = 0
    token_uscita: int = 0
    token_ragionamento: int = 0
    modello: str = ""


def scrivi_sintesi(client, titolo: str, esiti: list[EsitoLotto]) -> EsitoSintesi:
    from gare.llm_api import ErroreAPI

    materiale = dati_per_sintesi(titolo, esiti)
    try:
        r = client.genera(carica_prompt(), materiale, SCHEMA)
    except ErroreAPI as e:
        return EsitoSintesi("errore", errore=str(e), modello=client.modello)
    base = dict(token_ingresso=r.token_ingresso, token_uscita=r.token_uscita, token_ragionamento=r.token_ragionamento,
                modello=r.modello or client.modello)
    try:
        testo = json.loads(r.testo)["sintesi"].strip()
    except (ValueError, KeyError, TypeError):
        return EsitoSintesi("errore", errore="risposta non valida", **base)
    controllo = controlla_numeri(testo, materiale)
    if not controllo.ok:
        return EsitoSintesi("scartata", testo, controllo.numeri_non_trovati, **base)
    return EsitoSintesi("ok", testo, **base)
