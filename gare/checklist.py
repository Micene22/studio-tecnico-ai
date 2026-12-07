"""Checklist della Domanda (compito 17, blocco 1).

Le voci si ricavano dalla scheda del disciplinare a ogni lettura (mai salvate):
- le scadenze: offerta, richieste di chiarimento, sopralluogo se obbligatorio. Le date sono le stesse dello Scadenziario
  (scadenziario.date_della_gara: dalla scheda, termini relativi calcolati dal codice, TED se manca o se c'è una rettifica);
- un «Preparare: …» per ogni documento richiesto, con la scadenza dell'offerta.
In più le voci aggiunte a mano. Nel database (tabella checklist, migrazione 012) solo spunte, note e voci a mano, una riga
per modifica: non si cancella mai nulla.

Rifare la scheda può cambiare i testi: le voci spuntate o con una nota che non si ritrovano nella scheda nuova NON
spariscono. Restano in fondo, nel gruppo «Dalla scheda precedente», con spunta e nota, finché la persona non le ricollega
a una voce nuova o le archivia (per questo ogni riga di una voce della scheda conserva anche il suo testo).

Avviso: una voce non spuntata a GIORNI_AVVISO giorni o meno dalla sua scadenza, solo per le gare in Partecipo (le altre
non si stanno preparando). Funzioni pure più poche funzioni SQL: si testa senza database.
"""
import hashlib
import re
import secrets
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from gare import scadenziario as scad

FONTE = "TED"
GIORNI_AVVISO = 7                    # come l'ambra dello Scadenziario; meno di 3 giorni = rossa
CHIAVE = re.compile(r"^(scadenza|doc|mano):[a-z0-9_]+$")
NOMI_SCADENZA = {"offerta": "Presentare l'offerta", "chiarimenti": "Inviare le eventuali richieste di chiarimento",
                 "sopralluogo": "Fare il sopralluogo obbligatorio"}
MASSIMO_TESTO = 300
MASSIMO_NOTA = 500


class VoceNonValida(ValueError):
    pass


@dataclass
class Voce:
    chiave: str
    testo: str
    tipo: str                         # 'scadenza' | 'documento' | 'mano' | 'precedente'
    scadenza: date | None = None
    ora: str | None = None
    origine: str = ""                 # 'scheda, doc. A p. 12', 'scheda (calcolata)', 'TED', 'a mano'
    citazione: str = ""
    avviso_data: str = ""             # es. sopralluogo obbligatorio senza data nella scheda
    fatto: bool = False
    nota: str = ""
    chi: str = ""
    quando: datetime | None = None

    def giorni(self, oggi: date) -> int | None:
        return None if self.scadenza is None else (self.scadenza - oggi).days

    def urgenza(self, oggi: date) -> str | None:
        """None (fatta o senza data) | 'passata' | 'rossa' (meno di 3 giorni) | 'ambra' (entro GIORNI_AVVISO) | 'normale'."""
        g = self.giorni(oggi)
        if self.fatto or g is None:
            return None
        if g < 0:
            return "passata"
        return "rossa" if g < 3 else "ambra" if g <= GIORNI_AVVISO else "normale"

    def come_dict(self, oggi: date) -> dict:
        d = asdict(self)
        d.update(scadenza=self.scadenza.isoformat() if self.scadenza else None,
                 quando=self.quando.isoformat() if self.quando else None,
                 giorni=self.giorni(oggi), urgenza=self.urgenza(oggi))
        return d


def chiave_documento(testo: str) -> str:
    """Stabile finché il testo della voce nella scheda non cambia (rifare la scheda può cambiarlo)."""
    normale = " ".join((testo or "").lower().split())
    return "doc:" + hashlib.sha1(normale.encode("utf-8")).hexdigest()[:12]


def _origine(fonte: dict | None, base: str = "scheda") -> tuple[str, str]:
    if not fonte:
        return base, ""
    dove = f"{base}, doc. {fonte.get('documento')} p. {fonte.get('pagina')}" if fonte.get("pagina") else base
    return dove, str(fonte.get("citazione") or "")


def adempimenti_della_scheda(scheda: dict) -> list[tuple[str, str, dict | None, str]]:
    """Scheda v4: (chiave, testo, fonte, parole dei documenti che lo ripetono) per PassOE, contributo ANAC e firma
    digitale richiesti. Nelle schede v2 e v3 (senza «adempimenti») nessuna voce. Uno per tipo (il primo)."""
    voci, visti = [], set()
    for a in scheda.get("adempimenti") or []:
        tipo, testo = (a or {}).get("tipo"), " ".join(str((a or {}).get("testo") or "").split())
        if tipo in visti or tipo not in ("passoe", "contributo_anac", "firma_digitale"):
            continue
        citazione = str(((a or {}).get("fonte") or {}).get("citazione") or "")
        if tipo == "passoe" and not re.search(r"pass\s*oe|avc\s*pass", f"{testo} {citazione}", re.I):
            continue                  # decisione PM 07/12: il FVOE da solo (verifica della stazione appaltante) non basta
        visti.add(tipo)
        if tipo == "passoe":
            voci.append(("doc:passoe", "Generare il PassOE (FVOE)", a.get("fonte"), r"pass\s*oe|avcpass|fvoe"))
        elif tipo == "contributo_anac":
            if re.match(r"contribut\w*\W.{0,25}anac", testo, re.I):         # «Contributo ANAC di 165 euro» → «Pagare il contributo …»
                frase = "Pagare il " + testo[0].lower() + testo[1:]
            else:
                frase = "Pagare il contributo ANAC" + (f": {testo}" if testo else "")
            voci.append(("doc:contributo_anac", frase, a.get("fonte"), r"contribut\w*\W.{0,25}anac"))
        else:
            voci.append(("doc:firma_digitale", f"Firmare i documenti: {testo or 'firma digitale'}", a.get("fonte"),
                         r"firma(t[aoei])?\s+digital"))
    return voci


def voci_della_gara(g, dati_scheda: dict | None) -> list[Voce]:
    """Le voci che vengono dalla scheda (o solo l'offerta dalla scadenza TED, se la scheda non c'è)."""
    date_gara = scad.date_della_gara(g, dati_scheda)
    scheda = (dati_scheda or {}).get("scheda") or {}
    sc = scheda.get("scadenze") or {}
    voci = []
    for tipo in ("chiarimenti", "sopralluogo", "offerta"):
        trovata = date_gara.get(tipo)
        if tipo == "sopralluogo" and not ((sc.get("sopralluogo_obbligatorio") or {}).get("valore") is True):
            continue
        if tipo == "chiarimenti" and trovata is None:
            continue                  # nessun termine per i chiarimenti: niente da spuntare
        campi = {"offerta": ("offerta",), "chiarimenti": ("chiarimenti", "chiarimenti_relativo"),
                 "sopralluogo": ("sopralluogo_entro", "sopralluogo_relativo", "sopralluogo_obbligatorio")}[tipo]
        fonte = next((f for c in campi if (f := (sc.get(c) or {}).get("fonte"))), None)
        origine, citazione = _origine(fonte)
        v = Voce(f"scadenza:{tipo}", NOMI_SCADENZA[tipo], "scadenza", citazione=citazione,
                 origine=trovata[2] if trovata and not trovata[2].startswith("scheda") else origine)
        if trovata:
            v.scadenza, v.ora = trovata[0], trovata[1]
            if trovata[2] == "scheda (calcolata)":
                v.origine += " (data calcolata dal codice)"
        else:
            v.avviso_data = "data non trovata nella scheda: verificala sul disciplinare"
        voci.append(v)
    offerta = date_gara.get("offerta")
    visti = set()
    documenti = list(scheda.get("documenti_richiesti") or [])
    garanzia = ((scheda.get("garanzie") or {}).get("provvisoria") or {})
    valore = " ".join(str(garanzia.get("valore") or "").split())
    if (valore and not re.search(r"non\s+(è\s+)?richiest|non\s+dovut|esent", valore, re.I)
            and not any(re.search(r"garanzia|cauzione", str((d or {}).get("testo") or ""), re.I) for d in documenti)):
        documenti.append({"testo": f"Garanzia provvisoria ({valore})", "fonte": garanzia.get("fonte")})
    adempimenti = adempimenti_della_scheda(scheda)
    for chiave, testo, fonte, parole in adempimenti:     # scheda v4: chiavi fisse, prima dei documenti
        origine, citazione = _origine(fonte)
        voci.append(Voce(chiave, testo, "documento", offerta[0] if offerta else None,
                         offerta[1] if offerta else None, origine, citazione))
    gia = [parole for *_, parole in adempimenti]
    for doc in documenti:
        testo = " ".join(str((doc or {}).get("testo") or "").split())
        if any(re.search(parole, testo, re.I) for parole in gia):
            continue                  # lo stesso adempimento è già una voce a sé (scheda v4)
        k = chiave_documento(testo)
        if not testo or k in visti:
            continue
        visti.add(k)
        origine, citazione = _origine((doc or {}).get("fonte"))
        voci.append(Voce(k, f"Preparare: {testo}", "documento", offerta[0] if offerta else None,
                         offerta[1] if offerta else None, origine, citazione))
    return voci


def applica(voci: list[Voce], righe: list[dict]) -> list[Voce]:
    """righe del database (in ordine di creazione): l'ultima riga di ogni chiave dà lo stato. Le voci a mano non tolte
    si aggiungono dopo quelle della scheda, nell'ordine in cui sono state create."""
    ultima: dict[str, dict] = {}
    prima: dict[str, dict] = {}
    for r in righe:
        ultima[r["chiave"]] = r
        prima.setdefault(r["chiave"], r)
    risultato = []
    for v in voci:
        if (r := ultima.get(v.chiave)) is not None:
            v.fatto, v.nota, v.chi, v.quando = bool(r["fatto"]), r.get("nota") or "", r.get("chi") or "", r.get("creato")
        risultato.append(v)
    attuali = {v.chiave for v in voci}
    precedenti = []
    for k, r in ultima.items():               # dalla scheda precedente: mai spunte che spariscono in silenzio
        if k.startswith("mano:") or k in attuali or r.get("tolta") or not (r["fatto"] or r.get("nota")):
            continue
        testo = next((x.get("testo") for x in reversed([y for y in righe if y["chiave"] == k]) if x.get("testo")), None)
        testo = testo or NOMI_SCADENZA.get(k.removeprefix("scadenza:")) or "Voce della scheda precedente (testo non salvato)"
        precedenti.append(Voce(k, testo, "precedente", origine="scheda precedente", fatto=bool(r["fatto"]),
                               nota=r.get("nota") or "", chi=r.get("chi") or "", quando=r.get("creato")))
    for k, r0 in prima.items():
        if not k.startswith("mano:") or ultima[k].get("tolta"):
            continue
        r = ultima[k]
        risultato.append(Voce(k, r0.get("testo") or "", "mano", r0.get("scadenza"), None, "a mano",
                              fatto=bool(r["fatto"]), nota=r.get("nota") or "", chi=r.get("chi") or "",
                              quando=r.get("creato")))
    return risultato + precedenti


def riassunto(voci: list[Voce], oggi: date) -> dict:
    precedenti = sum(v.tipo == "precedente" for v in voci)
    voci = [v for v in voci if v.tipo != "precedente"]
    da_fare = [v for v in voci if not v.fatto]
    return {"totale": len(voci), "fatte": len(voci) - len(da_fare), "precedenti": precedenti,
            "urgenti": sum(v.urgenza(oggi) in ("rossa", "ambra") for v in da_fare),
            "rosse": sum(v.urgenza(oggi) == "rossa" for v in da_fare)}


def avvisi(voci: list[Voce], oggi: date) -> list[Voce]:
    """Voci non spuntate che scadono entro GIORNI_AVVISO giorni (non quelle già passate: non sono più rimediabili)."""
    return sorted((v for v in voci if v.urgenza(oggi) in ("rossa", "ambra")), key=lambda v: (v.scadenza, v.chiave))


# ---------------------------------------------------------------- controlli delle modifiche

def _testo(v, nome: str, massimo: int, obbligatorio: bool = False) -> str:
    if v is None:
        v = ""
    if not isinstance(v, str):
        raise VoceNonValida(f"{nome}: deve essere un testo")
    v = " ".join(v.split())
    if obbligatorio and not v:
        raise VoceNonValida(f"{nome}: obbligatorio")
    if len(v) > massimo:
        raise VoceNonValida(f"{nome}: al massimo {massimo} caratteri")
    return v


def modifica(corpo: dict, voci: list[Voce], oggi: date) -> list[dict]:
    """Dal corpo della richiesta alle righe da scrivere (una, o due per «ricollega»). Azioni:
    - spunta {chiave, fatto (bool), nota?}: solo una voce della checklist di oggi (non una precedente);
    - aggiungi {testo, scadenza? 'AAAA-MM-GG'}: nuova voce a mano;
    - togli {chiave}: solo voci a mano (quelle della scheda si spuntano, non si tolgono);
    - ricollega {chiave, verso}: una voce «dalla scheda precedente» passa (spunta e nota) a una voce di oggi;
    - archivia {chiave}: una voce «dalla scheda precedente» esce dall'elenco (la riga resta)."""
    per_chiave = {v.chiave: v for v in voci}
    azione = corpo.get("azione") or "spunta"
    if azione in ("ricollega", "archivia"):
        vecchia = per_chiave.get(str(corpo.get("chiave") or ""))
        if vecchia is None or vecchia.tipo != "precedente":
            raise VoceNonValida("Voce non trovata tra quelle della scheda precedente")
        archivio = {"chiave": vecchia.chiave, "fatto": vecchia.fatto, "nota": vecchia.nota, "testo": vecchia.testo,
                    "scadenza": None, "tolta": True}
        if azione == "archivia":
            return [archivio]
        nuova = per_chiave.get(str(corpo.get("verso") or ""))
        if nuova is None or nuova.tipo == "precedente":
            raise VoceNonValida("Scegli una voce della checklist di oggi a cui ricollegarla")
        nota = " · ".join(x for x in (nuova.nota, vecchia.nota) if x)[:MASSIMO_NOTA]
        return [{"chiave": nuova.chiave, "fatto": nuova.fatto or vecchia.fatto, "nota": nota,
                 "testo": nuova.testo if nuova.tipo != "mano" else None, "scadenza": None, "tolta": False},
                archivio | {"nota": f"{vecchia.nota} [ricollegata a: {nuova.testo}]".strip()[:MASSIMO_NOTA]}]
    chiavi_valide = {k for k, v in per_chiave.items() if v.tipo != "precedente"}
    if azione == "aggiungi":
        testo = _testo(corpo.get("testo"), "Testo della voce", MASSIMO_TESTO, obbligatorio=True)
        scadenza = corpo.get("scadenza") or None
        if scadenza is not None:
            try:
                scadenza = date.fromisoformat(str(scadenza))
            except ValueError as e:
                raise VoceNonValida("Scadenza: data non valida (AAAA-MM-GG)") from e
            if not (oggi.replace(year=oggi.year - 1) <= scadenza <= oggi.replace(year=oggi.year + 3)):
                raise VoceNonValida("Scadenza: fuori dall'intervallo ammesso")
        return [{"chiave": f"mano:{secrets.token_hex(6)}", "fatto": False, "nota": "", "testo": testo,
                 "scadenza": scadenza, "tolta": False}]
    chiave = str(corpo.get("chiave") or "")
    if not CHIAVE.fullmatch(chiave) or chiave not in chiavi_valide:
        raise VoceNonValida("Voce non trovata nella checklist di questa gara")
    if azione == "togli":
        if not chiave.startswith("mano:"):
            raise VoceNonValida("Le voci che vengono dal disciplinare non si tolgono: si spuntano")
        return [{"chiave": chiave, "fatto": False, "nota": "", "testo": None, "scadenza": None, "tolta": True}]
    if azione != "spunta":
        raise VoceNonValida("azione: 'spunta', 'aggiungi', 'togli', 'ricollega' o 'archivia'")
    if not isinstance(corpo.get("fatto"), bool):
        raise VoceNonValida("fatto: vero o falso")
    v = per_chiave[chiave]
    return [{"chiave": chiave, "fatto": corpo["fatto"], "nota": _testo(corpo.get("nota"), "Nota", MASSIMO_NOTA),
             "testo": v.testo if v.tipo != "mano" else None,      # per ritrovarla se la scheda cambia
             "scadenza": None, "tolta": False}]


# ---------------------------------------------------------------- database

_COLONNE = "id_procedura, chiave, fatto, nota, testo, scadenza, tolta, chi, creato"


def _riga(r) -> dict:
    return dict(zip(("id_procedura", "chiave", "fatto", "nota", "testo", "scadenza", "tolta", "chi", "creato"), r))


def esiste(conn) -> bool:
    return conn.execute("SELECT to_regclass('checklist')").fetchone()[0] is not None


def leggi(conn, id_procedura: str | None = None) -> dict[str, list[dict]]:
    """id_procedura -> righe in ordine di creazione. Senza la tabella (migrazione 012 non ancora applicata): vuoto."""
    if not esiste(conn):
        return {}
    sql = f"SELECT {_COLONNE} FROM checklist WHERE fonte = %s"
    parametri: tuple = (FONTE,)
    if id_procedura is not None:
        sql += " AND id_procedura = %s"
        parametri += (id_procedura,)
    risultato: dict[str, list[dict]] = {}
    for r in conn.execute(sql + " ORDER BY creato, id", parametri).fetchall():
        riga = _riga(r)
        risultato.setdefault(riga["id_procedura"], []).append(riga)
    return risultato


def registra(conn, id_procedura: str, riga: dict, chi: str) -> None:
    conn.execute("INSERT INTO checklist (fonte, id_procedura, chiave, fatto, nota, testo, scadenza, tolta, chi)"
                 " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                 (FONTE, id_procedura, riga["chiave"], riga["fatto"], riga["nota"], riga["testo"], riga["scadenza"],
                  riga["tolta"], chi))
    conn.commit()


# ---------------------------------------------------------------- per il gioco

@dataclass
class ChecklistGara:
    id_procedura: str
    id_fonte: str
    titolo: str
    voci: list[Voce] = field(default_factory=list)


def tutte(gare, decisioni: dict, schede: dict, righe: dict[str, list[dict]],
          solo: tuple[str, ...] = ("partecipo",)) -> list[ChecklistGara]:
    """Le checklist delle gare in Partecipo (per gli avvisi in Bacheca e nel Calendario)."""
    risultato = []
    for g in gare:
        d = decisioni.get(g.id_procedura)
        if d is None or d.decisione not in solo:
            continue
        voci = applica(voci_della_gara(g, schede.get(g.id_procedura)), righe.get(g.id_procedura, []))
        risultato.append(ChecklistGara(g.id_procedura, g.id_fonte, g.titolo, voci))
    return risultato
