"""Dai documenti dello studio al profilo (compito 17, blocco 3, punto d2).

Si usano SOLO i campi confermati o modificati dalla persona (punto d1), mai le proposte del modello non decise.
Ogni scrittura è una richiesta esplicita, una parte alla volta, e passa da profilo_studio.salva (controlli, rilettura,
copia del file precedente in .cruscotto/profili/: è lo storico, niente si perde).
- anagrafica: dall'ultima visura con campi decisi -> [anagrafica];
- persone: dai CV (e dagli albi) confermati; restano nell'indice locale, nel profilo vanno solo i numeri dell'organico;
- organico: contato dal codice, confrontato con i numeri a mano; si sostituiscono solo se la persona lo chiede;
- servizi: dai certificati, una riga per ID opera. Più ID opera con un solo importo totale: il codice NON divide,
  le righe restano «da ripartire a mano» e si salva solo quando la somma torna al totale del certificato;
- fatturato: dai bilanci; un anno già presente con un altro importo si sostituisce solo con la conferma esplicita.
"""
import re
from datetime import date
from pathlib import Path

from gare import profilo_studio as ps
from gare.studio.estrazione import Estrattore, _piatto

ANNI_GIOVANE = 5
REGOLA_GIOVANE = (f"giovane professionista = abilitato da meno di {ANNI_GIOVANE} anni alla data di riferimento "
                  "(anno della data − anno dell'abilitazione); conta solo tra i giovani professionisti, mai due volte")
TOLLERANZA_EURO = 1.0
PROFESSIONI = [("ingegneri", r"ingegner"), ("architetti", r"architett|pianificator|paesaggist"),
               ("geologi", r"geolog"), ("geometri", r"geometr")]


class NonApplicabile(ValueError):
    pass


def _decisi(estrattore: Estrattore, doc_id: int) -> tuple[dict, list[str]]:
    """{campo: valore deciso} (confermati e modificati) e i campi ancora da decidere."""
    r = estrattore.campi(doc_id)
    decisi, da_decidere = {}, []
    for c in r["campi"]:
        if c["stato"] in ("confermata", "modificata") and c["deciso"] is not None:
            decisi[c["campo"]] = c["deciso"]
        elif c["stato"] == "proposta" and c["valore"] is not None:
            da_decidere.append(c["etichetta"])
    return decisi, da_decidere


def _documenti(estrattore: Estrattore, categoria: str) -> list:
    return [d for d in estrattore.indice.documenti() if d["categoria"] == categoria and d["stato"] == "indicizzato"]


# ---------------------------------------------------------------- anagrafica

def anagrafica(estrattore: Estrattore) -> dict | None:
    """Dall'ultima visura caricata che ha almeno un campo deciso."""
    for d in sorted(_documenti(estrattore, "visura"), key=lambda d: d["caricato"], reverse=True):
        decisi, da_decidere = _decisi(estrattore, d["id"])
        dati = {k: str(v) for k, v in decisi.items() if k in ps.CAMPI_ANAGRAFICA}
        if dati:
            return {"documento_id": d["id"], "documento": d["nome"], "dati": dati, "da_decidere": da_decidere}
    return None


# ---------------------------------------------------------------- persone e organico

def professione(titolo: str, albo: str = "") -> str | None:
    t = f"{titolo} {albo}".lower()
    for chiave, parola in PROFESSIONI:
        if re.search(parola, t):
            return chiave
    return None


def persone(estrattore: Estrattore) -> list[dict]:
    """Una persona per CV con campi decisi; un documento «albi» con lo stesso nome completa i dati mancanti."""
    dagli_albi = {}
    for d in _documenti(estrattore, "albi"):
        decisi, _ = _decisi(estrattore, d["id"])
        if decisi.get("nome"):
            dagli_albi.setdefault(_piatto(decisi["nome"]), decisi)
    elenco = []
    for d in _documenti(estrattore, "cv"):
        decisi, da_decidere = _decisi(estrattore, d["id"])
        if not decisi:
            continue
        albo = dagli_albi.get(_piatto(decisi.get("nome") or ""), {})
        p = {"documento_id": d["id"], "documento": d["nome"], "nome": decisi.get("nome") or "",
             "titolo": decisi.get("titolo") or "", "anno_abilitazione": decisi.get("anno_abilitazione"),
             "albo": decisi.get("albo") or albo.get("albo") or "",
             "numero_iscrizione": decisi.get("numero_iscrizione") or albo.get("numero_iscrizione") or "",
             "data_iscrizione": decisi.get("data_iscrizione") or albo.get("data_iscrizione"),
             "da_decidere": da_decidere}
        p["professione"] = professione(p["titolo"], p["albo"])
        elenco.append(p)
    return elenco


def conta_organico(elenco: list[dict], riferimento: date) -> dict:
    """I 5 numeri del profilo. Chi non ha professione riconosciuta o anno di abilitazione resta «da controllare»."""
    numeri = {k: 0 for k in ps.NUMERI_ORGANICO}
    giovani = {k: 0 for k in ps.PROFESSIONI}
    da_controllare = []
    for p in elenco:
        if p["professione"] is None:
            da_controllare.append({"nome": p["nome"], "motivo": "titolo o albo non riconosciuto"})
            continue
        if not p["anno_abilitazione"]:
            da_controllare.append({"nome": p["nome"], "motivo": "manca l'anno di abilitazione"})
            continue
        anni = riferimento.year - int(p["anno_abilitazione"])
        if anni < 0:
            da_controllare.append({"nome": p["nome"], "motivo": "abilitazione dopo la data di riferimento"})
            continue
        p["giovane"] = anni < ANNI_GIOVANE
        numeri["giovani_professionisti" if p["giovane"] else p["professione"]] += 1
        if p["giovane"]:
            giovani[p["professione"]] += 1
    return {"numeri": numeri, "giovani_per_professione": {k: n for k, n in giovani.items() if n},
            "tecnici": sum(numeri.values()), "riferimento": riferimento.isoformat(),
            "regola": REGOLA_GIOVANE, "da_controllare": da_controllare}


def confronto_organico(contati: dict, manuali: dict) -> list[dict]:
    return [{"voce": k, "contati": contati[k], "manuali": int(manuali.get(k) or 0),
             "uguale": contati[k] == int(manuali.get(k) or 0)} for k in ps.NUMERI_ORGANICO]


# ---------------------------------------------------------------- servizi dai certificati

def servizi_del_certificato(estrattore: Estrattore, doc_id: int) -> dict:
    """Le righe proposte per il profilo (una per ID opera) e cosa manca per salvarle."""
    d = estrattore.indice.documento(doc_id)
    if d is None or d["categoria"] != "certificati":
        raise NonApplicabile("non è un certificato dell'archivio")
    decisi, da_decidere = _decisi(estrattore, doc_id)
    lavori = decisi.get("lavori") or []
    totale = decisi.get("importo_lavori")
    fine = decisi.get("data_fine")
    mancano = []
    if not lavori:
        mancano.append("ID opera (tabella dei lavori)")
    if not fine:
        mancano.append("data di ultimazione")
    con_importo = [r for r in lavori if r.get("importo") is not None]
    da_ripartire = False
    if lavori and len(con_importo) == len(lavori):
        importi = [r["importo"] for r in lavori]
    elif len(lavori) == 1 and totale is not None:
        importi = [totale]                                 # un solo ID opera: il totale è suo
    elif lavori and totale is not None:
        importi, da_ripartire = [None] * len(lavori), True  # il codice non divide, nemmeno in parti uguali
    else:
        importi = [r.get("importo") for r in lavori]
        if lavori:
            mancano.append("importi dei lavori")
    comuni = {"descrizione": decisi.get("descrizione") or "", "committente": decisi.get("committente") or "",
              "anno": int(fine[:4]) if fine else None, "data_fine": fine,
              "prestazioni": list(decisi.get("prestazioni") or []), "quota": decisi.get("quota") or 1.0,
              "fonte": d["nome"]}
    righe = [{"id_opera": r["id_opera"], "importo_lavori": i, **comuni} for r, i in zip(lavori, importi)]
    return {"documento_id": doc_id, "documento": d["nome"], "righe": righe, "totale": totale,
            "da_ripartire": da_ripartire, "mancano": mancano, "da_decidere": da_decidere}


def controlla_somma(righe: list[dict], totale: float | None) -> str | None:
    """None se va bene; altrimenti il motivo per cui non si salva."""
    if any(r.get("importo_lavori") in (None, "") for r in righe):
        return "importi da ripartire a mano: scrivi l'importo di ogni ID opera"
    if totale is None:
        return None
    somma = round(sum(float(r["importo_lavori"]) for r in righe), 2)
    if abs(somma - totale) > TOLLERANZA_EURO:
        return (f"la somma degli importi ({somma:,.2f} €) non torna al totale del certificato ({totale:,.2f} €)"
                .replace(",", "X").replace(".", ",").replace("X", "."))
    return None


# ---------------------------------------------------------------- fatturato dai bilanci

def fatturati(estrattore: Estrattore) -> list[dict]:
    uscita = []
    for d in _documenti(estrattore, "bilanci"):
        decisi, da_decidere = _decisi(estrattore, d["id"])
        if decisi.get("anno") and decisi.get("fatturato") is not None:
            uscita.append({"documento_id": d["id"], "documento": d["nome"], "anno": int(decisi["anno"]),
                           "importo": float(decisi["fatturato"]), "da_decidere": da_decidere})
    return uscita


# ---------------------------------------------------------------- quadro e scrittura

def quadro(estrattore: Estrattore, riferimento: date | None = None, file: Path | None = None) -> dict:
    """Tutto quello che si può portare nel profilo, con i confronti con quello che c'è già."""
    attuale = ps.leggi(file or ps.FILE_PROFILO)
    cur = attuale["curriculum"]
    elenco = persone(estrattore)
    organico = conta_organico(elenco, riferimento or date.today())
    organico["confronto"] = confronto_organico(organico["numeri"], cur["organico"])
    organico["giovani_nel_profilo"] = cur["organico"].get("giovani_per_professione") or {}
    organico["uguale"] = (all(r["uguale"] for r in organico["confronto"])
                          and organico["giovani_nel_profilo"] == organico["giovani_per_professione"])
    gia = {(s.get("fonte") or "") for s in cur["servizi"]}
    certificati = []
    for d in _documenti(estrattore, "certificati"):
        if estrattore.campi(d["id"])["campi"]:                 # solo i certificati già passati dall'estrazione
            s = servizi_del_certificato(estrattore, d["id"])
            s["nel_profilo"] = d["nome"] in gia
            certificati.append(s)
    nel_profilo = {r["anno"]: r["importo"] for r in cur["fatturato"]}
    bilanci = [b | {"nel_profilo": nel_profilo.get(b["anno"]),
                    "uguale": nel_profilo.get(b["anno"]) is not None
                    and abs(nel_profilo[b["anno"]] - b["importo"]) <= TOLLERANZA_EURO} for b in fatturati(estrattore)]
    ana = anagrafica(estrattore)
    if ana:
        ana["nel_profilo"] = attuale["anagrafica"]
    return {"origine": attuale["origine"], "anagrafica": ana,
            "persone": [{k: p.get(k) for k in ("documento_id", "nome", "titolo", "professione", "anno_abilitazione",
                                               "albo", "giovane", "da_decidere")} for p in elenco],
            "organico": organico, "certificati": certificati, "bilanci": bilanci}


def applica(estrattore: Estrattore, parte: str, *, documento_id: int | None = None, importi: dict | None = None,
            sostituisci: bool = False, riferimento: date | None = None, file: Path | None = None,
            copie: Path | None = None, oggi: date | None = None) -> dict:
    """Scrive UNA parte nel profilo. Solleva NonApplicabile o ps.ProfiloNonValido (con tutti gli errori)."""
    file, copie = file or ps.FILE_PROFILO, copie or ps.CARTELLA_COPIE
    attuale = ps.leggi(file)
    if attuale["origine"] != "file":
        raise NonApplicabile("Prima salva il profilo di ricerca (🏢 Studio): il file del profilo non c'è ancora")
    cur = attuale["curriculum"]
    if parte == "anagrafica":
        ana = anagrafica(estrattore)
        if ana is None:
            raise NonApplicabile("nessuna visura con campi confermati")
        esito = ps.salva("anagrafica", ana["dati"], file, copie, oggi)
        return esito | {"messaggio": f"Anagrafica salvata dalla visura «{ana['documento']}»"}
    if parte == "organico":
        contati = conta_organico(persone(estrattore), riferimento or date.today())
        if not any(contati["numeri"].values()):
            raise NonApplicabile("nessuna persona contata: conferma prima i CV (titolo e anno di abilitazione)")
        cur["organico"] |= contati["numeri"]                   # abilitazioni e albi restano quelli del profilo
        cur["organico"]["giovani_per_professione"] = contati["giovani_per_professione"]
        esito = ps.salva("curriculum", cur, file, copie, oggi)
        return esito | {"messaggio": f"Organico sostituito con i numeri contati ({contati['tecnici']} tecnici); "
                                     "i numeri precedenti restano nella copia del profilo"}
    if parte == "servizi":
        if documento_id is None:
            raise NonApplicabile("certificato non indicato")
        s = servizi_del_certificato(estrattore, documento_id)
        if s["mancano"]:
            raise NonApplicabile("mancano: " + ", ".join(s["mancano"]))
        righe = [dict(r) for r in s["righe"]]
        for r in righe:
            scritto = (importi or {}).get(r["id_opera"])
            if scritto not in (None, ""):
                if not s["da_ripartire"]:
                    raise NonApplicabile("gli importi di questo certificato vengono dalla tabella: si correggono "
                                         "confermando o modificando il campo «Lavori per ID opera»")
                try:
                    r["importo_lavori"] = round(float(str(scritto).replace(",", ".")), 2)
                except ValueError as e:
                    raise NonApplicabile(f"{r['id_opera']}: importo non valido") from e
        problema = controlla_somma(righe, s["totale"])
        if problema:
            raise NonApplicabile(problema)
        altri = [x for x in cur["servizi"] if (x.get("fonte") or "") != s["documento"]]
        sostituite = len(cur["servizi"]) - len(altri)
        cur["servizi"] = altri + righe
        esito = ps.salva("curriculum", cur, file, copie, oggi)
        n = f"{len(righe)} {'servizio salvato' if len(righe) == 1 else 'servizi salvati'}"
        return esito | {"messaggio": f"{n} da «{s['documento']}»" + (f" al posto delle {sostituite} righe precedenti "
                                                                       "dello stesso certificato" if sostituite else "")}
    if parte == "fatturato":
        b = next((x for x in fatturati(estrattore) if x["documento_id"] == documento_id), None)
        if b is None:
            raise NonApplicabile("bilancio senza anno e fatturato confermati")
        righe = {r["anno"]: r["importo"] for r in cur["fatturato"]}
        prima = righe.get(b["anno"])
        if prima is not None and abs(prima - b["importo"]) > TOLLERANZA_EURO and not sostituisci:
            raise NonApplicabile(f"per il {b['anno']} il profilo ha già {prima:,.0f} €: sostituiscilo solo se sei "
                                 "sicuro (conferma la sostituzione)".replace(",", "."))
        righe[b["anno"]] = b["importo"]
        cur["fatturato"] = [{"anno": a, "importo": v} for a, v in sorted(righe.items())]
        esito = ps.salva("curriculum", cur, file, copie, oggi)
        return esito | {"messaggio": f"Fatturato {b['anno']} salvato dal bilancio «{b['documento']}»"}
    raise NonApplicabile(f"parte sconosciuta: {parte}")

