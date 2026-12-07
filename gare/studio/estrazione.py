"""Estrazione dei dati dai documenti dello studio con il modello LOCALE (compito 17, blocco 3, punto d1).

- Solo LM Studio (Qwen3-4B): mai le API esterne, nemmeno come ripiego. Con il profilo «solo_api» si compila a mano.
- Il modello PROPONE: ogni campo ha pagina e citazione letterale. Il codice verifica la citazione sul testo del
  documento, controlla che il valore compaia nella citazione e normalizza importi, date, anni e percentuali.
- Niente si scrive nel profilo da qui: la persona conferma, modifica o scarta campo per campo (una riga nuova ogni
  volta, niente si cancella). La scrittura nel profilo è il punto d2.
- Documenti in stato «scansione» o «solo_file»: nessuna estrazione.
- Il testo dei documenti (i CV hanno dati personali) non va mai nei log: si registrano solo esito, tempi e token.
"""
import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

import httpx

from gare import demo
from gare.documenti import Documento, cerca_citazione
from gare.percorsi import CARTELLA_PROGETTO

VERSIONE_PROMPT = "studio_estrazione_v1"
MODELLO_PREDEFINITO = "qwen/qwen3-4b-2507"
VERIFICATE = ("verificata", "verificata_abbreviata")

MIGRAZIONE = """
CREATE TABLE estrazioni (
    id             INTEGER PRIMARY KEY,
    documento_id   INTEGER NOT NULL REFERENCES documenti (id),
    modello        TEXT NOT NULL,
    versione_prompt TEXT NOT NULL,
    esito          TEXT NOT NULL CHECK (esito IN ('ok', 'errore')),
    errore         TEXT,
    secondi        REAL,
    token_ingresso INTEGER,
    token_uscita   INTEGER,
    creato         TEXT NOT NULL
);
CREATE TABLE proposte (
    id            INTEGER PRIMARY KEY,
    estrazione_id INTEGER NOT NULL REFERENCES estrazioni (id),
    documento_id  INTEGER NOT NULL REFERENCES documenti (id),
    campo         TEXT NOT NULL,
    grezzo        TEXT,                       -- JSON: come l'ha scritto il modello
    valore        TEXT,                       -- JSON: normalizzato dal codice (null se mancante o non valido)
    problema      TEXT NOT NULL DEFAULT '',   -- es. «data non valida», «il valore non compare nella citazione»
    pagina        INTEGER,
    citazione     TEXT,
    verifica      TEXT NOT NULL               -- esito di cerca_citazione
);
CREATE TABLE decisioni_campi (
    id          INTEGER PRIMARY KEY,
    proposta_id INTEGER NOT NULL REFERENCES proposte (id),
    azione      TEXT NOT NULL CHECK (azione IN ('confermata', 'modificata', 'scartata')),
    valore      TEXT,                         -- JSON: il valore deciso (null se scartata)
    chi         TEXT NOT NULL,
    quando      TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Campo:
    nome: str
    descrizione: str
    tipo: str            # testo | data | anno | importo | percentuale | elenco | lavori
    etichetta: str


def _c(nome, etichetta, tipo, descrizione):
    return Campo(nome, descrizione, tipo, etichetta)


CAMPI: dict[str, list[Campo]] = {
    "visura": [
        _c("ragione_sociale", "Ragione sociale", "testo", "denominazione dell'impresa o dello studio"),
        _c("forma_giuridica", "Forma giuridica", "testo", "forma giuridica"),
        _c("partita_iva", "Partita IVA", "testo", "partita IVA (11 cifre)"),
        _c("codice_fiscale", "Codice fiscale", "testo", "codice fiscale dell'impresa"),
        _c("sede", "Sede legale", "testo", "indirizzo completo della sede legale"),
        _c("pec", "PEC", "testo", "indirizzo PEC o domicilio digitale"),
        _c("legale_rappresentante", "Legale rappresentante", "testo", "nome e cognome del legale rappresentante"),
    ],
    "cv": [
        _c("nome", "Nome e cognome", "testo", "nome e cognome della persona"),
        _c("titolo", "Titolo professionale", "testo", "titolo professionale, es. ingegnere civile, architetto, geologo, geometra"),
        _c("anno_laurea", "Anno della laurea", "anno", "anno di conseguimento della laurea o del diploma"),
        _c("anno_abilitazione", "Anno dell'abilitazione", "anno", "anno dell'abilitazione all'esercizio della professione"),
        _c("albo", "Albo", "testo", "ordine, albo o collegio professionale di iscrizione"),
        _c("numero_iscrizione", "Numero di iscrizione", "testo", "numero di iscrizione all'albo"),
        _c("data_iscrizione", "Data di iscrizione", "data", "data di iscrizione all'albo"),
    ],
    "albi": [
        _c("nome", "Professionista", "testo", "nome e cognome del professionista iscritto"),
        _c("albo", "Albo", "testo", "ordine, albo o collegio professionale"),
        _c("numero_iscrizione", "Numero di iscrizione", "testo", "numero di iscrizione"),
        _c("data_iscrizione", "Data di iscrizione", "data", "data di iscrizione"),
    ],
    "certificati": [
        _c("committente", "Committente", "testo", "ente committente"),
        _c("descrizione", "Oggetto", "testo", "oggetto del servizio"),
        _c("data_fine", "Data di ultimazione", "data", "data di ultimazione del servizio"),
        _c("prestazioni", "Prestazioni", "elenco", "elenco delle prestazioni svolte (una per elemento)"),
        _c("quota", "Quota dello studio", "percentuale", "quota di esecuzione dello studio nel raggruppamento (se c'è)"),
        _c("lavori", "Lavori per ID opera", "lavori", "righe della tabella dei lavori: ID opera e importo di ciascuna"),
        _c("importo_lavori", "Importo totale dei lavori", "importo", "importo TOTALE dei lavori in euro"),
    ],
    "bilanci": [
        _c("anno", "Anno", "anno", "anno (esercizio) a cui si riferisce il fatturato"),
        _c("fatturato", "Fatturato dei servizi", "importo", "fatturato per servizi di ingegneria e architettura, o ricavi delle prestazioni, in euro"),
    ],
    "polizze": [
        _c("compagnia", "Compagnia", "testo", "compagnia assicuratrice"),
        _c("numero", "Numero di polizza", "testo", "numero della polizza"),
        _c("massimale", "Massimale per sinistro", "importo", "massimale per sinistro in euro"),
        _c("scadenza", "Scadenza", "data", "data di scadenza della polizza"),
    ],
    "durc": [
        _c("data_emissione", "Data della richiesta", "data", "data della richiesta o di emissione"),
        _c("scadenza", "Scadenza della validità", "data", "data di scadenza della validità"),
        _c("esito", "Esito", "testo", "esito: regolare o non regolare"),
    ],
}


class EstrazioneNonPossibile(Exception):
    pass


# ---------------------------------------------------------------- normalizzazione (il codice, mai il modello)

def _importo(s: str) -> float | None:
    """«1.924.567,89», «euro 2.500.000», «€ 480.000,00» → float. Formato italiano: il punto separa le migliaia."""
    t = re.sub(r"[^\d,.\-]", "", str(s))
    if not re.search(r"\d", t):
        return None
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return round(float(t), 2)
    except ValueError:
        return None


def _data(s: str) -> str | None:
    s = str(s).strip()
    if m := re.search(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\b", s):
        g, m_, a = map(int, m.groups())
    elif m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", s):
        a, m_, g = map(int, m.groups())
    else:
        return None
    try:
        return date(a, m_, g).isoformat()
    except ValueError:
        return None


def _anno(s: str) -> int | None:
    anni = re.findall(r"\b(19\d{2}|20\d{2})\b", str(s))
    return int(anni[-1]) if anni else None              # «2006 - 2012»: l'anno di conseguimento è l'ultimo


def _percentuale(s: str) -> float | None:
    v = _importo(str(s).replace("%", ""))
    if v is None:
        return None
    v = v / 100 if v > 1 else v
    return round(v, 4) if 0 < v <= 1 else None


ETICHETTE = re.compile(r"^(oggetto|committente|prestazioni|denominazione|ragione sociale)\s*[:\-–]?\s+", re.I)


def normalizza(campo: Campo, grezzo) -> tuple[object, str]:
    """(valore, problema). Un problema non blocca: il campo resta da controllare dalla persona."""
    if grezzo in (None, "", []):
        return None, ""
    if campo.tipo == "lavori":
        righe, problemi = [], []
        for r in grezzo if isinstance(grezzo, list) else []:
            codice = re.sub(r"\s+", "", str((r or {}).get("id_opera") or "")).upper()
            importo = _importo((r or {}).get("importo") or "")
            if not re.fullmatch(r"[A-Z]{1,3}\.\d{2}", codice):
                problemi.append(f"ID opera non valido: «{codice}»")
                continue
            righe.append({"id_opera": codice, "importo": importo})
        return (righe or None), "; ".join(problemi)
    if campo.tipo == "elenco":
        voci = grezzo if isinstance(grezzo, list) else [grezzo]
        pezzi = [p.strip(" .;") for v in voci for p in re.split(r"[,;]|\s+e\s+(?=[a-z])", str(v)) if p.strip(" .;")]
        pezzi = [ETICHETTE.sub("", p) for p in pezzi]
        return (pezzi or None), ""
    testo = " ".join(str(grezzo if not isinstance(grezzo, list) else " ".join(map(str, grezzo))).split())
    if campo.tipo == "testo":
        return ETICHETTE.sub("", testo) or None, ""
    conversione = {"data": _data, "anno": _anno, "importo": _importo, "percentuale": _percentuale}[campo.tipo]
    valore = conversione(testo)
    if valore is None:
        return None, f"{campo.tipo} non valid{'a' if campo.tipo in ('data', 'percentuale') else 'o'}: «{testo[:60]}»"
    return valore, ""


def _piatto(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", s)


def valore_nella_citazione(campo: Campo, grezzo, citazione: str | None) -> bool:
    """Il valore scritto dal modello compare davvero nella citazione? (contro i valori «ricordati» o inventati)"""
    if grezzo in (None, "", []) or not citazione:
        return True
    cit = _piatto(citazione)
    if campo.tipo == "lavori":
        return all(_piatto((r or {}).get("id_opera") or "") in cit for r in grezzo if isinstance(r, dict))
    voci = grezzo if isinstance(grezzo, list) else [grezzo]
    if campo.tipo in ("importo", "data", "anno", "percentuale"):
        return all(re.sub(r"\D", "", str(v)) in re.sub(r"\D", "", citazione) for v in voci)
    return all(_piatto(ETICHETTE.sub("", str(v)))[:40] in cit for v in voci)


# ---------------------------------------------------------------- chiamata al modello locale

def schema(categoria: str) -> dict:
    props = {}
    for c in CAMPI[categoria]:
        if c.tipo == "lavori":
            valore = {"type": ["array", "null"], "items": {
                "type": "object", "additionalProperties": False, "required": ["id_opera", "importo"],
                "properties": {"id_opera": {"type": "string"}, "importo": {"type": ["string", "null"]}}}}
        elif c.tipo == "elenco":
            valore = {"type": ["array", "null"], "items": {"type": "string"}}
        else:
            valore = {"type": ["string", "null"]}
        props[c.nome] = {"type": "object", "additionalProperties": False, "required": ["valore", "pagina", "citazione"],
                         "properties": {"valore": valore, "pagina": {"type": ["integer", "null"]},
                                        "citazione": {"type": ["string", "null"]}}}
    return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}


def istruzioni(categoria: str) -> str:
    testo = (CARTELLA_PROGETTO / "gare" / "prompt" / f"{VERSIONE_PROMPT}.txt").read_text(encoding="utf-8")
    return testo + "\n".join(f"- {c.nome}: {c.descrizione}" for c in CAMPI[categoria])


class ClientLocale:
    """LM Studio (API compatibile OpenAI), json_schema strict, temperatura 0."""

    def __init__(self, modello: str | None = None, url: str | None = None, client: httpx.Client | None = None):
        self.url = (url or os.getenv("LLM_LOCALE_URL", "http://localhost:1234/v1")).rstrip("/")
        self.modello = modello or MODELLO_PREDEFINITO
        self.client = client or httpx.Client(timeout=300)

    def estrai(self, categoria: str, testo: str) -> tuple[dict, dict]:
        demo.vieta("modello locale per l'estrazione")
        corpo = {"model": self.modello, "temperature": 0, "max_tokens": 2000,
                 "messages": [{"role": "system", "content": istruzioni(categoria)}, {"role": "user", "content": testo}],
                 "response_format": {"type": "json_schema", "json_schema": {"name": categoria, "strict": True,
                                                                             "schema": schema(categoria)}}}
        try:
            r = self.client.post(f"{self.url}/chat/completions", json=corpo)
            r.raise_for_status()
            dati = r.json()
            return json.loads(dati["choices"][0]["message"]["content"]), dati.get("usage") or {}
        except httpx.HTTPError as e:
            raise EstrazioneNonPossibile(f"LM Studio non risponde ({type(e).__name__}): accendilo e carica il modello "
                                         f"{self.modello}, oppure inserisci i dati a mano") from e
        except (KeyError, IndexError, ValueError, TypeError) as e:
            raise EstrazioneNonPossibile(f"risposta del modello locale non valida ({type(e).__name__})") from e


def client_predefinito() -> ClientLocale:
    from gare import impostazioni

    imp = impostazioni.carica()
    if imp.profilo_hardware == "solo_api":
        raise EstrazioneNonPossibile("Profilo hardware «solo_api»: niente modello locale, e i documenti dello studio "
                                     "non vanno alle API. I dati si inseriscono a mano.")
    return ClientLocale(imp.modello_locale or os.getenv("MODELLO_LOCALE", "").strip() or None)


# ---------------------------------------------------------------- estrazione, proposte, decisioni

def prepara(conn) -> None:
    """Le tabelle dell'estrazione (migrazione 2 dell'indice), una volta sola."""
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'proposte'").fetchone() is None:
        with conn:
            conn.executescript(MIGRAZIONE)


class Estrattore:
    def __init__(self, indice, client: ClientLocale | None = None):
        self.indice, self.conn = indice, indice.conn
        self.client = client
        prepara(self.conn)

    def estrai(self, doc_id: int, adesso: datetime | None = None) -> int:
        """Una estrazione del documento: salva le proposte e restituisce l'id dell'estrazione."""
        d = self.indice.documento(doc_id)
        if d is None:
            raise EstrazioneNonPossibile("documento non trovato")
        if d["categoria"] not in CAMPI:
            raise EstrazioneNonPossibile(f"per «{d['categoria']}» non ci sono campi da estrarre")
        if d["stato"] == "scansione":
            raise EstrazioneNonPossibile("documento scansionato senza testo: i dati si inseriscono a mano")
        if d["stato"] != "indicizzato":
            raise EstrazioneNonPossibile("documento senza testo: niente da estrarre")
        client = self.client or client_predefinito()
        documento = Documento("A", d["nome"], d["hash"], self.indice.pagine(doc_id))
        quando = (adesso or datetime.now()).isoformat(timespec="seconds")
        inizio = time.perf_counter()
        try:
            uscita, uso = client.estrai(d["categoria"], documento.testo_per_llm())
        except EstrazioneNonPossibile as e:
            with self.conn:
                self.conn.execute("INSERT INTO estrazioni (documento_id, modello, versione_prompt, esito, errore, secondi,"
                                  " creato) VALUES (?, ?, ?, 'errore', ?, ?, ?)",
                                  (doc_id, client.modello, VERSIONE_PROMPT, str(e)[:300],
                                   round(time.perf_counter() - inizio, 1), quando))
            raise
        with self.conn:
            est_id = self.conn.execute(
                "INSERT INTO estrazioni (documento_id, modello, versione_prompt, esito, secondi, token_ingresso,"
                " token_uscita, creato) VALUES (?, ?, ?, 'ok', ?, ?, ?, ?)",
                (doc_id, client.modello, VERSIONE_PROMPT, round(time.perf_counter() - inizio, 1),
                 uso.get("prompt_tokens"), uso.get("completion_tokens"), quando)).lastrowid
            for campo in CAMPI[d["categoria"]]:
                voce = uscita.get(campo.nome) if isinstance(uscita, dict) else None
                voce = voce if isinstance(voce, dict) else {}
                grezzo, pagina, citazione = voce.get("valore"), voce.get("pagina"), voce.get("citazione")
                valore, problema = normalizza(campo, grezzo)
                verifica = cerca_citazione(citazione, documento, pagina).stato if grezzo not in (None, "", []) else "vuoto"
                if grezzo not in (None, "", []) and not valore_nella_citazione(campo, grezzo, citazione):
                    problema = "; ".join(p for p in (problema, "il valore non compare nella citazione") if p)
                self.conn.execute(
                    "INSERT INTO proposte (estrazione_id, documento_id, campo, grezzo, valore, problema, pagina,"
                    " citazione, verifica) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (est_id, doc_id, campo.nome, json.dumps(grezzo, ensure_ascii=False),
                     json.dumps(valore, ensure_ascii=False), problema, pagina, citazione, verifica))
        return est_id

    def campi(self, doc_id: int) -> dict:
        """I campi dell'ultima estrazione riuscita, con l'ultima decisione della persona."""
        d = self.indice.documento(doc_id)
        if d is None:
            raise EstrazioneNonPossibile("documento non trovato")
        ultima = self.conn.execute("SELECT * FROM estrazioni WHERE documento_id = ? ORDER BY id DESC LIMIT 1",
                                   (doc_id,)).fetchone()
        riuscita = self.conn.execute("SELECT * FROM estrazioni WHERE documento_id = ? AND esito = 'ok'"
                                     " ORDER BY id DESC LIMIT 1", (doc_id,)).fetchone()
        campi = []
        if riuscita is not None:
            per_nome = {c.nome: c for c in CAMPI.get(d["categoria"], [])}
            for p in self.conn.execute("SELECT * FROM proposte WHERE estrazione_id = ? ORDER BY id", (riuscita["id"],)):
                dec = self.conn.execute("SELECT * FROM decisioni_campi WHERE proposta_id = ? ORDER BY id DESC LIMIT 1",
                                        (p["id"],)).fetchone()
                campo = per_nome.get(p["campo"])
                campi.append({
                    "proposta_id": p["id"], "campo": p["campo"], "etichetta": campo.etichetta if campo else p["campo"],
                    "tipo": campo.tipo if campo else "testo", "valore": json.loads(p["valore"]),
                    "grezzo": json.loads(p["grezzo"]) if p["grezzo"] else None, "problema": p["problema"],
                    "pagina": p["pagina"], "citazione": p["citazione"], "verifica": p["verifica"],
                    "verificata": p["verifica"] in VERIFICATE,
                    "stato": dec["azione"] if dec else "proposta",
                    "deciso": json.loads(dec["valore"]) if dec and dec["valore"] else None,
                    "chi": dec["chi"] if dec else None, "quando": dec["quando"] if dec else None})
        return {"documento_id": doc_id, "categoria": d["categoria"], "stato_documento": d["stato"],
                "estrazione": dict(ultima) if ultima else None,
                "modello": riuscita["modello"] if riuscita else None, "campi": campi,
                "da_decidere": sum(c["stato"] == "proposta" for c in campi)}

    def decidi(self, proposta_id: int, azione: str, chi: str, valore=None, adesso: datetime | None = None) -> dict:
        """confermata (il valore proposto), modificata (il valore della persona, controllato come quelli del modello),
        scartata. Sempre una riga nuova: lo storico resta."""
        p = self.conn.execute("SELECT * FROM proposte WHERE id = ?", (proposta_id,)).fetchone()
        if p is None:
            raise EstrazioneNonPossibile("campo non trovato")
        categoria = self.indice.documento(p["documento_id"])["categoria"]
        campo = next(c for c in CAMPI[categoria] if c.nome == p["campo"])
        if azione == "confermata":
            deciso = json.loads(p["valore"])
            if deciso is None:
                raise EstrazioneNonPossibile(f"{campo.etichetta}: nessun valore valido da confermare: modificalo o scartalo")
        elif azione == "modificata":
            deciso, problema = normalizza(campo, valore)
            if deciso is None:
                raise EstrazioneNonPossibile(f"{campo.etichetta}: {problema or 'valore mancante'}")
        elif azione == "scartata":
            deciso = None
        else:
            raise EstrazioneNonPossibile(f"azione sconosciuta: {azione}")
        with self.conn:
            self.conn.execute("INSERT INTO decisioni_campi (proposta_id, azione, valore, chi, quando) VALUES (?, ?, ?, ?, ?)",
                              (proposta_id, azione, json.dumps(deciso, ensure_ascii=False) if deciso is not None else None,
                               str(chi)[:80], (adesso or datetime.now()).isoformat(timespec="seconds")))
        return self.campi(p["documento_id"])
