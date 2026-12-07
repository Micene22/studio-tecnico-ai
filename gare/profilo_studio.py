"""Profilo dello studio dal gioco (compito 16, blocco 5: G1 ricerca, G2 curriculum).

Scrive profilo_studio.toml (escluso da git), lo stesso file che leggono la ricerca (gare/cerca.py, cruscotto_dati) e i
requisiti (valuta_requisiti.profilo_predefinito). Prima di scrivere:
- controlla ogni campo e restituisce TUTTI gli errori, riga per riga;
- rilegge il file scritto con ProfiloStudio e Curriculum (gli stessi modelli che lo useranno);
- copia il file precedente in .cruscotto/profili/ (mai cancellato), poi sostituisce in un colpo solo (os.replace).
Le chiavi che il gestionale non conosce (aggiunte a mano) si conservano; i commenti no (lo dice l'intestazione).
Il profilo resta su questo computer: non va mai alle API esterne.
"""
import json
import os
import re
import shutil
import tomllib
from datetime import date, datetime
from pathlib import Path

from gare.curriculum import Curriculum, categoria_prestazione
from gare.modelli import NUTS_REGIONI, ProfiloStudio
from gare.percorsi import CARTELLA_PROGETTO

FILE_PROFILO = CARTELLA_PROGETTO / "profilo_studio.toml"
FILE_ESEMPIO = CARTELLA_PROGETTO / "profilo_studio.example.toml"
CARTELLA_COPIE = CARTELLA_PROGETTO / ".cruscotto" / "profili"
REGIONI = sorted(set(NUTS_REGIONI.values()))
CAMPI_RICERCA = ("nome", "cpv", "regioni", "importo_min", "importo_max", "giorni_minimi_scadenza")
CAMPI_CURRICULUM = ("fatturato", "organico", "servizi")
CAMPI_ANAGRAFICA = {"ragione_sociale": "Ragione sociale", "forma_giuridica": "Forma giuridica", "partita_iva": "Partita IVA",
                    "codice_fiscale": "Codice fiscale", "sede": "Sede legale", "pec": "PEC",
                    "legale_rappresentante": "Legale rappresentante"}   # compito 17: dalla visura confermata
NUMERI_ORGANICO = ("ingegneri", "architetti", "geologi", "geometri", "giovani_professionisti")
PROFESSIONI = NUMERI_ORGANICO[:4]          # compito 17: la professione dei giovani professionisti
MAX_SERVIZI = 300
ANNO_MINIMO = 1990
INTESTAZIONE = ("# Profilo dello studio, scritto dal gestionale (🏢 Studio). Si può modificare anche a mano, ma qui i\n"
                "# commenti non si conservano. Le copie precedenti sono in .cruscotto/profili/.\n"
                "# Resta su questo computer: non va mai alle API esterne.\n")


class ProfiloNonValido(ValueError):
    def __init__(self, errori: list[str]):
        super().__init__("; ".join(errori))
        self.errori = errori


def codici_opera() -> list[str]:
    from gare.requisiti import Equivalenze
    return sorted(Equivalenze.da_file().gradi)


# ---------------------------------------------------------------- lettura

def _carica(percorso: Path) -> dict:
    with open(percorso, "rb") as f:
        return tomllib.load(f)


def _ricerca(d: dict) -> dict:
    return {"nome": d.get("nome", ""), "cpv": list(d.get("cpv") or []), "regioni": list(d.get("regioni") or []),
            "importo_min": d.get("importo_min", 0), "importo_max": d.get("importo_max"),
            "giorni_minimi_scadenza": d.get("giorni_minimi_scadenza", 0)}


def _curriculum(d: dict) -> dict:
    org = d.get("organico") or {}
    return {"fatturato": [{"anno": int(a), "importo": v} for a, v in sorted((d.get("fatturato") or {}).items())],
            "organico": {**{k: org.get(k, 0) for k in NUMERI_ORGANICO},
                         "giovani_per_professione": {k: int(v) for k, v in (org.get("giovani_per_professione") or {}).items()
                                                     if isinstance(v, int)},
                         "abilitazioni": list(org.get("abilitazioni") or []), "albi": list(org.get("albi") or [])},
            "servizi": [{"id_opera": s.get("id_opera", ""), "descrizione": s.get("descrizione", ""),
                         "committente": s.get("committente", ""), "anno": s.get("anno"),
                         "data_fine": s["data_fine"].isoformat() if isinstance(s.get("data_fine"), date) else s.get("data_fine"),
                         "importo_lavori": s.get("importo_lavori"), "prestazioni": list(s.get("prestazioni") or []),
                         "quota": s.get("quota", 1.0), "fonte": s.get("fonte", "")} for s in d.get("servizi") or []]}


def _anagrafica(d: dict) -> dict:
    a = d.get("anagrafica") if isinstance(d.get("anagrafica"), dict) else {}
    return {k: str(a.get(k) or "") for k in CAMPI_ANAGRAFICA}


def leggi(file: Path = FILE_PROFILO, esempio: Path = FILE_ESEMPIO) -> dict:
    """Quello che il pannello mostra. Senza il file vero: la ricerca parte dai valori generici dell'esempio (CPV,
    regioni, importi: da controllare) ma senza nome, e il curriculum parte VUOTO (mai i dati inventati dell'esempio)."""
    if file.exists():
        try:
            d = _carica(file)
        except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError) as e:
            return {"origine": "rovinato", "errore": f"profilo_studio.toml non si legge ({str(e)[:160]}): salvando si "
                    "riscrive, con una copia del file rovinato in .cruscotto/profili/", "ricerca": _ricerca({}),
                    "curriculum": _curriculum({}), "anagrafica": _anagrafica({})}
        return {"origine": "file", "errore": None, "ricerca": _ricerca(d), "curriculum": _curriculum(d),
                "anagrafica": _anagrafica(d)}
    ricerca = _ricerca(_carica(esempio)) | {"nome": ""}
    return {"origine": "nessuno", "errore": None, "ricerca": ricerca, "curriculum": _curriculum({}),
            "anagrafica": _anagrafica({})}


# ---------------------------------------------------------------- controlli

def _numero(v, nome: str, errori: list, minimo: float = 0, massimo: float = 1e10, intero: bool = False,
            vuoto: bool = False):
    if v in (None, "") and vuoto:
        return None
    if isinstance(v, str):
        if not re.fullmatch(r"-?\d+([.,]\d+)?", v.strip()):        # «1.850.000» è ambiguo: niente separatori
            errori.append(f"{nome}: non è un numero (scrivilo senza punti delle migliaia)")
            return None
        v = float(v.strip().replace(",", "."))
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        errori.append(f"{nome}: non è un numero")
        return None
    if intero and v != int(v):
        errori.append(f"{nome}: deve essere un numero intero")
        return None
    if not minimo <= v <= massimo:
        errori.append(f"{nome}: fuori dall'intervallo {minimo:g}–{massimo:g}")
        return None
    return int(v) if intero or v == int(v) else float(v)


def _testo(v, nome: str, errori: list, massimo: int, obbligatorio: bool = False) -> str:
    if v is None:
        v = ""
    if not isinstance(v, str):
        errori.append(f"{nome}: deve essere un testo")
        return ""
    v = " ".join(v.split())
    if obbligatorio and not v:
        errori.append(f"{nome}: obbligatorio")
    if len(v) > massimo:
        errori.append(f"{nome}: al massimo {massimo} caratteri")
    return v[:massimo]


def _elenco(v, nome: str, errori: list, massimo: int, lunghezza: int) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [x for x in re.split(r"[\n;]", v)]
    if not isinstance(v, list):
        errori.append(f"{nome}: deve essere un elenco")
        return []
    pulito = []
    for x in v:
        t = _testo(x, nome, errori, lunghezza)
        if t and t not in pulito:
            pulito.append(t)
    if len(pulito) > massimo:
        errori.append(f"{nome}: al massimo {massimo} voci")
    return pulito[:massimo]


def valida_ricerca(d: dict) -> dict:
    if not isinstance(d, dict):
        raise ProfiloNonValido(["dati della ricerca non validi"])
    e: list[str] = []
    r = {"nome": _testo(d.get("nome"), "Nome dello studio", e, 120, obbligatorio=True)}
    cpv = _elenco(d.get("cpv"), "CPV", e, 30, 8) if not isinstance(d.get("cpv"), str) else \
        _elenco(re.split(r"[\s,;]+", d["cpv"]), "CPV", e, 30, 8)
    for c in cpv:
        if not re.fullmatch(r"\d{3,8}", c):
            e.append(f"CPV «{c}»: servono da 3 a 8 cifre (il prefisso del codice, es. 7124)")
    if not cpv:
        e.append("CPV: almeno un prefisso di 3-8 cifre (es. 712 o 7124, servizi di architettura e ingegneria)")
    r["cpv"] = cpv
    regioni = _elenco(d.get("regioni"), "Regioni", e, 20, 40)
    for x in regioni:
        if x not in REGIONI:
            e.append(f"Regione «{x}» non riconosciuta (scegline una dall'elenco)")
    r["regioni"] = regioni
    r["importo_min"] = _numero(d.get("importo_min", 0) or 0, "Importo minimo", e, 0, 1e9)
    r["importo_max"] = _numero(d.get("importo_max"), "Importo massimo", e, 0, 1e10, vuoto=True)
    if r["importo_min"] is not None and r["importo_max"] is not None and r["importo_max"] < r["importo_min"]:
        e.append("Importo massimo: deve essere almeno pari al minimo")
    r["giorni_minimi_scadenza"] = _numero(d.get("giorni_minimi_scadenza", 0) or 0, "Giorni minimi alla scadenza", e,
                                          0, 90, intero=True)
    if e:
        raise ProfiloNonValido(e)
    return r


def valida_curriculum(d: dict, oggi: date | None = None) -> tuple[dict, list[str]]:
    """(curriculum pulito, avvisi). Gli avvisi non bloccano (es. prestazione che il codice non sa classificare)."""
    if not isinstance(d, dict):
        raise ProfiloNonValido(["dati del curriculum non validi"])
    anno_oggi = (oggi or date.today()).year
    e: list[str] = []
    avvisi: list[str] = []
    codici = set(codici_opera())

    fatturato = {}
    righe = d.get("fatturato") or []
    if isinstance(righe, dict):
        righe = [{"anno": a, "importo": v} for a, v in righe.items()]
    if not isinstance(righe, list) or len(righe) > 30:
        e.append("Fatturato: al massimo 30 anni")
        righe = []
    for i, x in enumerate(righe, 1):
        x = x if isinstance(x, dict) else {}
        anno = _numero(x.get("anno"), f"Fatturato, riga {i}: anno", e, ANNO_MINIMO, anno_oggi, intero=True)
        importo = _numero(x.get("importo"), f"Fatturato, riga {i}: importo", e, 0, 1e9)
        if anno is not None and anno in fatturato:
            e.append(f"Fatturato, riga {i}: l'anno {anno} c'è già")
        elif anno is not None and importo is not None:
            fatturato[anno] = importo

    o = d.get("organico") if isinstance(d.get("organico"), dict) else {}
    organico = {k: _numero(o.get(k, 0) or 0, f"Organico: {k.replace('_', ' ')}", e, 0, 999, intero=True)
                for k in NUMERI_ORGANICO}
    gpp = o.get("giovani_per_professione") or {}
    if not isinstance(gpp, dict):
        e.append("Giovani per professione: deve essere una tabella (es. ingegneri = 1, geologi = 1)")
        gpp = {}
    ripartiti = {}
    for k, x in gpp.items():
        if k not in PROFESSIONI:
            e.append(f"Giovani per professione: «{k}» non è una professione ({', '.join(PROFESSIONI)})")
            continue
        n = _numero(x or 0, f"Giovani per professione: {k}", e, 0, 999, intero=True)
        if n:
            ripartiti[k] = n
    if (ripartiti and organico["giovani_professionisti"] is not None
            and sum(ripartiti.values()) != organico["giovani_professionisti"]):
        e.append(f"Giovani per professione: la somma ({sum(ripartiti.values())}) deve essere uguale ai giovani "
                 f"professionisti ({organico['giovani_professionisti']})")
    if ripartiti:
        organico["giovani_per_professione"] = ripartiti
    organico["abilitazioni"] = _elenco(o.get("abilitazioni"), "Abilitazioni", e, 50, 200)
    organico["albi"] = _elenco(o.get("albi"), "Albi", e, 20, 120)

    servizi = []
    lista = d.get("servizi") or []
    if not isinstance(lista, list):
        e.append("Servizi: devono essere un elenco")
        lista = []
    if len(lista) > MAX_SERVIZI:
        e.append(f"Servizi: al massimo {MAX_SERVIZI}")
        lista = lista[:MAX_SERVIZI]
    for i, s in enumerate(lista, 1):
        s = s if isinstance(s, dict) else {}
        n = f"Servizio {i}"
        codice = _testo(s.get("id_opera"), f"{n}: ID opera", e, 10, obbligatorio=True).upper().replace(" ", "")
        if codice and codice not in codici:
            e.append(f"{n}: ID opera «{codice}» non è nella tavola Z-1 del DM 17/06/2016 (es. E.08, S.03, IA.02)")
        v = {"id_opera": codice,
             "descrizione": _testo(s.get("descrizione"), f"{n}: descrizione", e, 300),
             "committente": _testo(s.get("committente"), f"{n}: committente", e, 200),
             "anno": _numero(s.get("anno"), f"{n}: anno di conclusione", e, ANNO_MINIMO, anno_oggi, intero=True)}
        fine = s.get("data_fine")
        if fine not in (None, ""):
            try:
                fine = date.fromisoformat(str(fine).strip())
                if fine > (oggi or date.today()):
                    e.append(f"{n}: la data di fine è nel futuro")
                elif v["anno"] is not None and fine.year != v["anno"]:
                    e.append(f"{n}: la data di fine ({fine.isoformat()}) non è nell'anno {v['anno']}")
                v["data_fine"] = fine
            except ValueError:
                e.append(f"{n}: data di fine non valida (AAAA-MM-GG)")
        v["importo_lavori"] = _numero(s.get("importo_lavori"), f"{n}: importo dei lavori", e, 1, 1e10)
        prest = s.get("prestazioni")
        prest = re.split(r"[,;\n]", prest) if isinstance(prest, str) else prest
        v["prestazioni"] = _elenco(prest, f"{n}: prestazioni", e, 20, 60)
        for p in v["prestazioni"]:
            if categoria_prestazione(p) is None:
                avvisi.append(f"{n}: prestazione «{p}» non riconosciuta (si conserva, ma non conta per i requisiti "
                              "sulle prestazioni: usa PFTE, esecutivo, DL, CSP, CSE, collaudo, verifica)")
        quota = _numero(s.get("quota", 1) if s.get("quota") not in (None, "") else 1, f"{n}: quota", e, 0, 1)
        if quota == 0:
            e.append(f"{n}: quota: deve essere maggiore di zero")
        v["quota"] = quota
        fonte = _testo(s.get("fonte"), f"{n}: fonte", e, 200)      # compito 17: il certificato da cui viene
        if fonte:
            v["fonte"] = fonte
        servizi.append(v)
    if e:
        raise ProfiloNonValido(e)
    return {"fatturato": fatturato, "organico": organico, "servizi": servizi}, avvisi


def valida_anagrafica(d: dict) -> dict:
    """Compito 17: i dati della visura (confermati campo per campo). Campi vuoti ammessi, formati controllati."""
    if not isinstance(d, dict):
        raise ProfiloNonValido(["dati dell'anagrafica non validi"])
    e: list[str] = []
    a = {k: _testo(d.get(k), nome, e, 300) for k, nome in CAMPI_ANAGRAFICA.items()}
    a["partita_iva"] = re.sub(r"^IT|\s", "", a["partita_iva"].upper())
    if a["partita_iva"] and not re.fullmatch(r"\d{11}", a["partita_iva"]):
        e.append("Partita IVA: servono 11 cifre")
    a["codice_fiscale"] = a["codice_fiscale"].replace(" ", "").upper()
    if a["codice_fiscale"] and not re.fullmatch(r"\d{11}|[A-Z0-9]{16}", a["codice_fiscale"]):
        e.append("Codice fiscale: 11 cifre (società) o 16 caratteri (persona)")
    if a["pec"] and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", a["pec"]):
        e.append("PEC: indirizzo non valido")
    if not any(a.values()):
        e.append("Anagrafica: nessun dato da salvare")
    if e:
        raise ProfiloNonValido(e)
    return {k: v for k, v in a.items() if v}


# ---------------------------------------------------------------- scrittura

def _chiave(k) -> str:
    k = str(k)
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k, ensure_ascii=False)


def _valore(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(_valore(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{_chiave(k)} = {_valore(x)}" for k, x in v.items()) + "}"
    raise ValueError(f"valore non scrivibile: {type(v).__name__}")


def _tabella_di_tabelle(v) -> bool:
    return isinstance(v, list) and bool(v) and all(isinstance(x, dict) for x in v)


def in_toml(d: dict, prefisso: str = "") -> str:
    """TOML semplice: prima i valori, poi le tabelle [a], poi gli elenchi di tabelle [[a]]."""
    righe = [f"{_chiave(k)} = {_valore(v)}" for k, v in d.items()
             if v is not None and not isinstance(v, dict) and not _tabella_di_tabelle(v)]
    testo = "\n".join(righe) + ("\n" if righe else "")
    for k, v in d.items():
        if isinstance(v, dict):
            nome = f"{prefisso}{_chiave(k)}"
            testo += f"\n[{nome}]\n" + in_toml(v, nome + ".")
    for k, v in d.items():
        if _tabella_di_tabelle(v):
            nome = f"{prefisso}{_chiave(k)}"
            for x in v:
                testo += f"\n[[{nome}]]\n" + in_toml(x, nome + ".")
    return testo


def salva(parte: str, dati: dict, file: Path = FILE_PROFILO, copie: Path = CARTELLA_COPIE,
          oggi: date | None = None) -> dict:
    """parte: 'ricerca', 'curriculum' o 'anagrafica'. Restituisce {copia, avvisi}. Solleva ProfiloNonValido."""
    avvisi: list[str] = []
    try:
        attuale = _carica(file) if file.exists() else {}
    except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError):
        attuale = {}                         # file rovinato: si riscrive (la copia resta)
    if parte == "ricerca":
        nuovi = valida_ricerca(dati)
        attuale = {k: v for k, v in attuale.items() if k not in CAMPI_RICERCA}
        attuale = {k: v for k, v in nuovi.items() if v is not None} | attuale
    elif parte in ("curriculum", "anagrafica"):
        if "cpv" not in attuale or not attuale.get("nome"):
            raise ProfiloNonValido(["Prima salva il profilo di ricerca (nome dello studio e CPV): il file serve anche "
                                    "alla ricerca delle gare"])
        if parte == "anagrafica":
            attuale["anagrafica"] = valida_anagrafica(dati)
        else:
            nuovi, avvisi = valida_curriculum(dati, oggi)
            nuovi["fatturato"] = {str(a): v for a, v in sorted(nuovi["fatturato"].items())}
            attuale = {k: v for k, v in attuale.items() if k not in CAMPI_CURRICULUM} | nuovi
            if not nuovi["servizi"]:
                attuale.pop("servizi")
    else:
        raise ProfiloNonValido([f"parte sconosciuta: {parte}"])

    testo = INTESTAZIONE + "\n" + in_toml(attuale)
    provvisorio = file.with_name(file.name + ".nuovo")
    provvisorio.write_text(testo, encoding="utf-8")
    try:
        ProfiloStudio.da_file(provvisorio)               # chi lo userà deve poterlo leggere
        Curriculum.da_file(provvisorio)
    except Exception as e:
        provvisorio.unlink(missing_ok=True)
        raise ProfiloNonValido([f"il file risultante non si rilegge: {str(e)[:200]}"]) from e
    copia = None
    if file.exists():
        copie.mkdir(parents=True, exist_ok=True)
        copia = copie / f"profilo_studio_{datetime.now():%Y%m%d_%H%M%S_%f}.toml"
        shutil.copy2(file, copia)
    os.replace(provvisorio, file)
    return {"copia": copia.relative_to(CARTELLA_PROGETTO).as_posix() if copia and copia.is_relative_to(CARTELLA_PROGETTO)
            else (copia.name if copia else None), "avvisi": avvisi}
