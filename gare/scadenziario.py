"""Scadenziario delle gare in Partecipo e Da approfondire, con l'urgenza e gli avvisi di proroga.

Le date vengono dalla scheda del disciplinare se c'è (offerta, chiarimenti, sopralluogo; i termini relativi già
convertiti dal codice), altrimenti dalla scadenza TED. Funzioni pure: si testano senza database.
"""
from dataclasses import dataclass
from datetime import date, datetime

TIPI = {"offerta": "Offerta", "chiarimenti": "Chiarimenti", "sopralluogo": "Sopralluogo"}
DA_SEGUIRE = ("partecipo", "da_approfondire")


@dataclass
class Scadenza:
    id_fonte: str
    id_procedura: str
    titolo: str
    tipo: str               # offerta | chiarimenti | sopralluogo
    data: date
    ora: str | None         # 'HH:MM' se indicata
    origine: str            # 'scheda' | 'scheda (calcolata)' | 'TED'
    decisione: str

    def giorni(self, oggi: date) -> int:
        return (self.data - oggi).days

    def urgenza(self, oggi: date) -> str:
        """'passata' | 'rossa' (meno di 3 giorni) | 'ambra' (meno di 7) | 'normale'."""
        g = self.giorni(oggi)
        if g < 0:
            return "passata"
        return "rossa" if g < 3 else "ambra" if g < 7 else "normale"


def _data_ora(testo: str | None) -> tuple[date, str | None] | None:
    if not testo:
        return None
    testo = testo.strip()
    for formato, con_ora in (("%Y-%m-%d %H:%M", True), ("%Y-%m-%d", False)):
        try:
            d = datetime.strptime(testo, formato)
            return d.date(), (d.strftime("%H:%M") if con_ora else None)
        except ValueError:
            pass
    return None


def scadenze_dalla_scheda(scheda: dict | None, calcoli: dict | None) -> dict[str, tuple[date, str | None, str]]:
    """tipo -> (data, ora, origine). Funziona con le schede v1 e v2 (legge i campi comuni come dizionari)."""
    trovate = {}
    if not scheda:
        return trovate
    sc = scheda.get("scadenze") or {}
    calcoli = calcoli or {}
    for tipo, campo, calcolata in (("offerta", "offerta", None),
                                   ("chiarimenti", "chiarimenti", "chiarimenti_calcolata"),
                                   ("sopralluogo", "sopralluogo_entro", "sopralluogo_calcolata")):
        letta = _data_ora((sc.get(campo) or {}).get("valore"))
        if letta:
            trovate[tipo] = (*letta, "scheda")
        elif calcolata and (da_codice := _data_ora(calcoli.get(calcolata))):
            trovate[tipo] = (*da_codice, "scheda (calcolata)")
    return trovate


def date_della_gara(g, dati: dict | None) -> dict[str, tuple[date, str | None, str]]:
    """Le date di una gara (offerta, chiarimenti, sopralluogo): dalla scheda, con la scadenza TED se manca o se una
    rettifica è arrivata dopo la scheda. Le usano lo Scadenziario e la checklist (compito 17)."""
    dati = dati or {}
    dalla_scheda = scadenze_dalla_scheda(dati.get("scheda"), dati.get("calcoli"))
    rettifica_dopo = dati.get("bando_id") not in (None, g.id)  # la scheda è su una versione precedente
    offerta_scheda = dalla_scheda.get("offerta")
    if g.scadenza and (offerta_scheda is None or (rettifica_dopo and offerta_scheda[0] != g.scadenza)):
        dalla_scheda["offerta"] = (g.scadenza, None, "TED (rettifica dopo la scheda)" if offerta_scheda else "TED")
    return dalla_scheda


def costruisci(gare, decisioni: dict, schede: dict) -> list[Scadenza]:
    """gare: Gara (ultima versione); decisioni: id_procedura -> Decisione; schede: id_procedura -> {scheda, calcoli}."""
    elenco = []
    for g in gare:
        d = decisioni.get(g.id_procedura)
        if d is None or d.decisione not in DA_SEGUIRE:
            continue
        for tipo, (giorno, ora, origine) in date_della_gara(g, schede.get(g.id_procedura)).items():
            elenco.append(Scadenza(g.id_fonte, g.id_procedura, g.titolo, tipo, giorno, ora, origine, d.decisione))
    return sorted(elenco, key=lambda s: (s.data, s.ora or "99:99", s.id_fonte, s.tipo))


def visibili(scadenze: list[Scadenza], oggi: date, anche_passate: bool = False) -> list[Scadenza]:
    return [s for s in scadenze if anche_passate or s.giorni(oggi) >= 0]


def prossima(scadenze: list[Scadenza], oggi: date) -> Scadenza | None:
    future = [s for s in scadenze if s.giorni(oggi) >= 0]
    return future[0] if future else None


@dataclass
class Proroga:
    id_fonte: str
    titolo: str
    dal: date
    al: date

    @property
    def testo(self) -> str:
        verso = "prorogata" if self.al > self.dal else "ANTICIPATA"
        return f"Scadenza {verso} dal {self.dal:%d/%m/%Y} al {self.al:%d/%m/%Y}"


def proroghe(gare, decisioni: dict, solo: tuple[str, ...] = ("partecipo",)) -> list[Proroga]:
    """Gare in Partecipo la cui scadenza TED è cambiata (per una rettifica) rispetto al momento della decisione."""
    risultato = []
    for g in gare:
        d = decisioni.get(g.id_procedura)
        if d is None or d.decisione not in solo or not d.scadenza_alla_decisione or not g.scadenza:
            continue
        if g.scadenza != d.scadenza_alla_decisione:
            risultato.append(Proroga(g.id_fonte, g.titolo, d.scadenza_alla_decisione, g.scadenza))
    return risultato
