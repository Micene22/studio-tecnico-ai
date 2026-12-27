"""I dati per le bozze: la gara (scheda del disciplinare, con documento e pagina) e lo studio (solo dati confermati).

Lo studio viene dal profilo salvato (profilo_studio.toml) e dai campi CONFERMATI dell'archivio locale. Mai dal
curriculum d'esempio: senza profilo vero i campi restano vuoti. Nella demo: profilo e archivio fittizi.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from gare import demo
from gare import profilo_studio as ps


def euro(v) -> str:
    if v in (None, ""):
        return ""
    return f"{float(v):,.2f} €".replace(",", "§").replace(".", ",").replace("§", ".")


def data_it(v) -> str:
    """'2026-12-21 12:00' -> '21/12/2026 ore 12:00'."""
    try:
        d = datetime.fromisoformat(str(v))
    except ValueError:
        return str(v or "")
    return f"{d:%d/%m/%Y}" + (f" ore {d:%H:%M}" if len(str(v)) > 10 else "")


def fonte(nodo) -> str:
    """La provenienza di un campo della scheda: «scheda, doc. A p. 18»."""
    f = (nodo or {}).get("fonte") if isinstance(nodo, dict) else None
    return f"scheda, doc. {f.get('documento', '?')} p. {f.get('pagina', '?')}" if f else "scheda"


def valore(nodo):
    return nodo.get("valore") if isinstance(nodo, dict) else None


@dataclass
class Studio:
    nome: str = ""
    anagrafica: dict = field(default_factory=dict)
    fonte_anagrafica: str = ""
    organico: dict = field(default_factory=dict)
    fatturato: list = field(default_factory=list)
    servizi: list = field(default_factory=list)
    persone: list = field(default_factory=list)
    polizza: dict | None = None
    durc: dict | None = None
    avvisi: list = field(default_factory=list)


@dataclass
class Contesto:
    gara: dict                      # id_fonte, id_procedura, titolo, stazione, scadenza
    scheda: dict
    calcoli: dict
    non_verificate: int
    ridotta: bool
    studio: Studio
    quando: datetime
    demo: bool = False

    def s(self, *percorso):
        """Un nodo della scheda ({valore, fonte}), {} se manca."""
        nodo = self.scheda
        for p in percorso:
            nodo = (nodo or {}).get(p) if isinstance(nodo, dict) else None
        return nodo or {}

    def riga(self, etichetta: str, *percorso, forma=None) -> tuple:
        n = self.s(*percorso)
        v = valore(n)
        return etichetta, (forma(v) if forma and v not in (None, "") else v), fonte(n)

    def anagrafica(self, chiave: str) -> tuple:
        return ps.CAMPI_ANAGRAFICA[chiave], self.studio.anagrafica.get(chiave), self.studio.fonte_anagrafica


def _archivio(studio: Studio, radice: Path, oggi: date) -> None:
    """Persone, polizza e DURC dai campi confermati. Se l'archivio non c'è non lo crea."""
    if not (radice / "indice.db").exists():
        return
    from gare.studio import al_profilo
    from gare.studio.archivio import ArchivioStudio
    from gare.studio.estrazione import Estrattore

    e = Estrattore(ArchivioStudio(radice, embedder=None).indice)
    studio.persone = al_profilo.persone(e)
    if not studio.anagrafica and demo.attiva():        # il profilo della demo non ha l'anagrafica: vale la visura fittizia
        ana = al_profilo.anagrafica(e)
        if ana:
            studio.anagrafica, studio.fonte_anagrafica = ana["dati"], f"campi confermati di «{ana['documento']}»"
    for categoria, attributo, nome in (("polizze", "polizza", "Polizza professionale"), ("durc", "durc", "DURC")):
        trovati = []
        for d in al_profilo._documenti(e, categoria):
            decisi, _ = al_profilo._decisi(e, d["id"])
            if decisi.get("scadenza"):
                trovati.append(decisi | {"documento": d["nome"]})
        if trovati:
            ultimo = max(trovati, key=lambda x: x["scadenza"])
            setattr(studio, attributo, ultimo)
            if ultimo["scadenza"] < oggi.isoformat():
                studio.avvisi.append(f"{nome} scaduta o scaduto il {data_it(ultimo['scadenza'])}: rinnovare prima dell'offerta")


def leggi_studio(oggi: date, file: Path | None = None, radice: Path | None = None) -> Studio:
    from gare.studio.archivio import radice_predefinita

    p = ps.leggi(file or (demo.PROFILO_DEMO if demo.attiva() else ps.FILE_PROFILO))
    s = Studio()
    if p["origine"] == "file":
        cur = p["curriculum"]
        s = Studio(nome=p["ricerca"]["nome"], anagrafica={k: v for k, v in p["anagrafica"].items() if v},
                   fonte_anagrafica="profilo dello studio", organico=cur["organico"], fatturato=cur["fatturato"],
                   servizi=cur["servizi"])
    else:
        s.avvisi.append("Il profilo dello studio non c'è o non si legge: compilarlo da 🏢 Studio e rigenerare la bozza")
    try:
        _archivio(s, radice or radice_predefinita(), oggi)
    except Exception as e:                             # indice rovinato: mai il contenuto, e la bozza si fa lo stesso
        s.avvisi.append(f"Archivio dello studio non leggibile ({type(e).__name__}): persone, polizza e DURC non inseriti")
    return s


def costruisci(gara: dict, dati_scheda: dict, quando: datetime, studio: Studio | None = None) -> Contesto:
    return Contesto(gara=gara, scheda=dati_scheda.get("scheda") or {}, calcoli=dati_scheda.get("calcoli") or {},
                    non_verificate=dati_scheda.get("non_verificate") or 0,
                    ridotta=dati_scheda.get("qualita") == "ridotta",
                    studio=studio or leggi_studio(quando.date()), quando=quando, demo=demo.attiva())
