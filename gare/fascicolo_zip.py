"""Compito 17, blocco 2: il fascicolo della gara in uno ZIP, costruito al momento (non si salva niente sul disco).

Cartelle numerate:
  00_Indice.pdf                 cosa c'è, con dimensione e impronta SHA-256 di ogni file
  01_Documenti_di_gara/         i file della cartella dati/documenti/<id_fonte>/ (PDF, DOCX, XLSX)
  02_Scheda.pdf                 la scheda del disciplinare, campo per campo con la fonte
  03_Requisiti.pdf              l'esito dei requisiti (contiene dati dello studio: resta sul PC)
  04_Decisioni.pdf              lo storico dei timbri
  05_Checklist.pdf              voci, spunte e note
  06_Prodotti/                  le bozze prodotte in DOCX, tutte le versioni (dati/prodotti/<id_fonte>/)
  LEGGIMI.txt                   solo nella demo: i dati sono di demo
I PDF li scrive fpdf2. Il carattere è DejaVu Sans o Arial se ci sono sul PC (si leggono soltanto); altrimenti
Helvetica, con i caratteri fuori dal latin-1 sostituiti.
"""
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from fpdf import FPDF

from gare.percorsi import CARTELLA_PROGETTO
from gare.raccoglitore.file_sicuri import ESTENSIONI, Cartella, nome_sicuro

CARTELLA_PRODOTTI = CARTELLA_PROGETTO / "dati" / "prodotti"
_FONT_TTF = [(Path("C:/Windows/Fonts/DejaVuSans.ttf"), Path("C:/Windows/Fonts/DejaVuSans-Bold.ttf")),
             (Path("C:/Windows/Fonts/arial.ttf"), Path("C:/Windows/Fonts/arialbd.ttf"))]
_SOSTITUZIONI = {"€": "EUR", "’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...", "•": "-",
                 "≥": ">=", "≤": "<=", "→": "->", "☑": "[x]", "☐": "[ ]", "\u00a0": " "}

LEGGIMI_DEMO = ("FASCICOLO DI DEMO\n\n"
                "Questo ZIP viene dalla modalità demo del gestionale gare.\n"
                "Gare, schede, decisioni e checklist sono dati di demo, non di uno studio reale:\n"
                "non usarli per partecipare a una gara.\n")


@dataclass
class VoceZip:
    percorso: str                  # nello ZIP
    dati: bytes
    descrizione: str


# ---------------------------------------------------------------- PDF semplici

class Pdf(FPDF):
    def __init__(self, titolo: str, sotto: str):
        super().__init__(format="A4")
        self.titolo_doc, self.sotto = titolo, sotto
        self.set_margins(18, 18, 18)
        self.set_auto_page_break(True, 18)
        self.unicode = False
        for normale, grassetto in _FONT_TTF:
            if normale.exists() and grassetto.exists():
                self.add_font("testo", "", str(normale))
                self.add_font("testo", "B", str(grassetto))
                self.unicode = True
                break
        self.famiglia = "testo" if self.unicode else "helvetica"
        self.add_page()

    def t(self, testo) -> str:
        testo = str(testo if testo is not None else "")
        if self.unicode:
            return testo
        for a, b in _SOSTITUZIONI.items():
            testo = testo.replace(a, b)
        return testo.encode("latin-1", "replace").decode("latin-1")

    def header(self):
        self.set_font(self.famiglia, "", 8)
        self.set_text_color(110)
        self.cell(0, 5, self.t(self.sotto), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        self.ln(2)

    def footer(self):
        self.set_y(-12)
        self.set_font(self.famiglia, "", 8)
        self.set_text_color(110)
        self.cell(0, 5, self.t(f"{self.titolo_doc} · pagina {self.page_no()} di {{nb}}"), align="C")
        self.set_text_color(0)

    def titolo(self, testo: str, grandezza: int = 15):
        self.set_font(self.famiglia, "B", grandezza)
        self.multi_cell(0, grandezza * 0.5, self.t(testo), align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def paragrafo(self, testo: str, grandezza: int = 10, grassetto: bool = False, rientro: float = 0, grigio=False):
        self.set_font(self.famiglia, "B" if grassetto else "", grandezza)
        if grigio:
            self.set_text_color(100)
        self.set_x(self.l_margin + rientro)
        self.multi_cell(0, grandezza * 0.48, self.t(testo), align="L", new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        self.ln(1)

    def pdf(self) -> bytes:
        return bytes(self.output())


def _nuovo(titolo: str, f: dict, quando: datetime) -> Pdf:
    p = Pdf(titolo, f"{f['id_fonte']} · {f['titolo'][:90]} · creato il {quando:%d/%m/%Y %H:%M}")
    p.titolo(titolo)
    return p


# ---------------------------------------------------------------- sezioni

def _fonte(fonte) -> str:
    if not isinstance(fonte, dict):
        return ""
    pezzi = [f"doc. {fonte['documento']}" if fonte.get("documento") else "", f"p. {fonte['pagina']}" if fonte.get("pagina") else ""]
    testo = " ".join(x for x in pezzi if x)
    if fonte.get("citazione"):
        testo += f" «{str(fonte['citazione'])[:300]}»"
    return testo.strip()


def _etichetta(chiave: str) -> str:
    return chiave.replace("_", " ").capitalize()


def _valore(v) -> str:
    if v is True:
        return "sì"
    if v is False:
        return "no"
    if isinstance(v, float):
        return f"{v:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return str(v)


def righe_scheda(nodo, livello: int = 0, nome: str = ""):
    """(livello, testo, fonte) per ogni campo della scheda, in ordine. Un campo {valore, fonte} è una riga; un elemento
    di elenco con altri campi scalari diventa «k: v · k: v»; i campi vuoti si saltano."""
    if isinstance(nodo, dict) and "valore" in nodo and set(nodo) <= {"valore", "fonte"}:
        if nodo["valore"] not in (None, "", []):
            yield livello, f"{nome}: {_valore(nodo['valore'])}" if nome else _valore(nodo["valore"]), _fonte(nodo.get("fonte"))
        return
    if isinstance(nodo, dict):
        semplici = {k: v for k, v in nodo.items() if k != "fonte" and not isinstance(v, (dict, list)) and v not in (None, "")}
        annidati = {k: v for k, v in nodo.items() if isinstance(v, (dict, list))}
        if "fonte" in nodo or (semplici and nome.startswith("n. ")):
            if not semplici and not _fonte(nodo.get("fonte")) and not any(annidati.get(k) for k in annidati if k != "fonte"):
                return                                       # tutto vuoto (es. sopralluogo senza dati)
            testo = " · ".join(f"{_etichetta(k)}: {_valore(v)}" for k, v in semplici.items())
            yield livello, (f"{nome} — {testo}" if nome else testo), _fonte(nodo.get("fonte"))
            for k, v in annidati.items():
                if k != "fonte":
                    yield from righe_scheda(v, livello + 1, _etichetta(k))
            return
        if nome:
            yield livello, nome, ""
            livello += 1
        for k, v in semplici.items():
            yield livello, f"{_etichetta(k)}: {_valore(v)}", ""
        for k, v in annidati.items():
            yield from righe_scheda(v, livello, _etichetta(k))
        return
    if isinstance(nodo, list):
        if not nodo:
            return
        if nome:
            yield livello, nome, ""
        for i, x in enumerate(nodo, 1):
            yield from righe_scheda(x, livello + 1, f"n. {i}" if isinstance(x, dict) else "")
        return
    if nodo not in (None, ""):
        yield livello, f"{nome}: {_valore(nodo)}" if nome else _valore(nodo), ""


def pdf_scheda(f: dict, dati_scheda: dict | None, quando: datetime) -> bytes | None:
    if not f.get("scheda") or not dati_scheda:
        return None
    p = _nuovo("Scheda del disciplinare", f, quando)
    s = f["scheda"]
    p.paragrafo(s["info"], 8, grigio=True)
    if s.get("ridotta"):
        p.paragrafo("Scheda in qualità ridotta: verificare sul disciplinare.", grassetto=True)
    for r in s["righe"]:
        p.paragrafo(r, grassetto=True)
    for a in s.get("evidenza") or []:
        p.paragrafo(f"Attenzione: {a}")
    if s.get("altri"):
        p.paragrafo("Da verificare", 11, grassetto=True)
        for a in s["altri"]:
            p.paragrafo(f"- {a}", rientro=4)
    p.ln(2)
    p.paragrafo("Campi letti dal disciplinare (tra virgolette la frase del documento)", 11, grassetto=True)
    for livello, testo, fonte in righe_scheda(dati_scheda.get("scheda") or {}):
        p.paragrafo(testo, 9, grassetto=livello == 0, rientro=4 * min(livello, 4))
        if fonte:
            p.paragrafo(fonte, 7, rientro=4 * min(livello, 4) + 3, grigio=True)
    return p.pdf()


def pdf_requisiti(f: dict, quando: datetime) -> bytes | None:
    r = f.get("requisiti")
    if not r:
        return None
    p = _nuovo("Requisiti", f, quando)
    p.paragrafo("Contiene dati dello studio (curriculum): il file resta su questo PC, non va caricato su servizi esterni.",
                8, grigio=True)
    if r.get("errore"):
        p.paragrafo(r["errore"], grassetto=True)
        return p.pdf()
    for lotto in r["lotti"]:
        p.paragrafo(f"{'Lotto ' + str(lotto['lotto']) if lotto['lotto'] else 'Gara'}: {lotto['testo']}", 12, grassetto=True)
        for c in lotto["condizioni"]:
            p.paragrafo(f"Condizione: {c}", rientro=4)
        for q in lotto["requisiti"]:
            p.paragrafo(f"[{q['stato']}] {q['requisito']} — {q['dettaglio']}", 9, rientro=4)
            if q.get("mandante"):
                p.paragrafo(f"Serve a un mandante: {q['mandante']}", 8, rientro=8, grigio=True)
            note = q.get("note") or []
            for n in [note] if isinstance(note, str) else note:
                p.paragrafo(n, 8, rientro=8, grigio=True)
    return p.pdf()


def pdf_decisioni(f: dict, quando: datetime) -> bytes | None:
    if not f.get("storico"):
        return None
    p = _nuovo("Decisioni", f, quando)
    for d in f["storico"]:
        q = datetime.fromisoformat(d["quando"]).astimezone().strftime("%d/%m/%Y %H:%M") if d.get("quando") else ""
        p.paragrafo(f"{d['etichetta']} — {d['chi']} {q}".strip(), grassetto=True)
        if d.get("nota"):
            p.paragrafo(d["nota"], 9, rientro=4)
    return p.pdf()


def _data(v) -> str:
    return f"{v[8:10]}/{v[5:7]}/{v[:4]}" if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else str(v or "")


def pdf_checklist(f: dict, checklist: dict | None, quando: datetime) -> bytes | None:
    if not checklist or not checklist.get("voci"):
        return None
    p = _nuovo("Checklist", f, quando)
    r = checklist["riassunto"]
    p.paragrafo(f"{r['fatte']} fatte su {r['totale']}" + (f" · {r['precedenti']} dalla scheda precedente" if r.get("precedenti") else ""),
                grassetto=True)

    def voce(v):
        segno = "[x]" if v["fatto"] else "[ ]"
        entro = f" — entro il {_data(v['scadenza'])}{' ore ' + v['ora'] if v.get('ora') else ''}" if v.get("scadenza") else ""
        p.paragrafo(f"{segno} {v['testo']}{entro}", 10)
        dettagli = [v.get("origine") or "", v.get("avviso_data") or "",
                    f"nota: {v['nota']}" if v.get("nota") else "",
                    f"spuntata da {v['chi']}" if v["fatto"] and v.get("chi") else ""]
        if any(dettagli):
            p.paragrafo(" · ".join(x for x in dettagli if x), 8, rientro=6, grigio=True)

    for v in checklist["voci"]:
        if v["tipo"] != "precedente":
            voce(v)
    precedenti = [v for v in checklist["voci"] if v["tipo"] == "precedente"]
    if precedenti:
        p.ln(2)
        p.paragrafo("Dalla scheda precedente", 11, grassetto=True)
        for v in precedenti:
            voce(v)
    return p.pdf()


def pdf_indice(f: dict, voci: list[VoceZip], mancanti: list[str], quando: datetime, demo: bool) -> bytes:
    p = _nuovo("Indice del fascicolo", f, quando)
    p.paragrafo(f["titolo"], 10, grassetto=True)
    p.paragrafo(f"{f['stazione']} · scadenza {f['scadenza']}", 9)
    if demo:
        p.paragrafo("DATI DI DEMO: non sono di uno studio reale (vedi LEGGIMI.txt).", 11, grassetto=True)
    p.paragrafo("Le impronte SHA-256 servono a controllare che un file non sia cambiato dopo lo scaricamento.", 8, grigio=True)
    p.ln(1)
    for v in voci:
        p.paragrafo(f"{v.percorso}", 9, grassetto=True)
        p.paragrafo(f"{v.descrizione} · {_dimensione(len(v.dati))} · SHA-256 {hashlib.sha256(v.dati).hexdigest()}",
                    7, rientro=4, grigio=True)
    if mancanti:
        p.ln(1)
        p.paragrafo("Non incluso", 11, grassetto=True)
        for m in mancanti:
            p.paragrafo(f"- {m}", 9, rientro=4)
    return p.pdf()


def _dimensione(n: int) -> str:
    return f"{n / 2**20:.1f} MB".replace(".", ",") if n >= 2**20 else f"{max(1, round(n / 1024))} KB"


# ---------------------------------------------------------------- lo ZIP

def file_della_gara(id_fonte: str, radice_documenti: Path | None = None, radice_prodotti: Path | None = None):
    """(documenti, prodotti): i file nelle due cartelle della gara (solo file normali, niente sottocartelle)."""
    cartella = Cartella(id_fonte, radice_documenti) if radice_documenti else Cartella(id_fonte)
    documenti = [p for p in sorted(cartella.percorso.iterdir(), key=lambda x: x.name.lower())
                 if p.is_file() and p.suffix.lower() in ESTENSIONI.values()] if cartella.percorso.exists() else []
    prodotti_dir = Cartella(id_fonte, radice_prodotti or CARTELLA_PRODOTTI).percorso
    prodotti = [p for p in sorted(prodotti_dir.iterdir(), key=lambda x: x.name.lower())
                if p.is_file()] if prodotti_dir.exists() else []
    return documenti, prodotti


def voci_fascicolo(f: dict, dati_scheda: dict | None, checklist: dict | None, documenti: list[Path],
                   prodotti: list[Path], quando: datetime, demo: bool) -> list[VoceZip]:
    voci, mancanti = [], []
    for p in documenti:
        from gare.raccoglitore.caricamento import nota_firma

        voci.append(VoceZip(f"01_Documenti_di_gara/{nome_sicuro(p.name)}", p.read_bytes(),
                            "documento di gara" + (f" ({nota})" if (nota := nota_firma(p)) else "")))
    if not documenti:
        mancanti.append("Documenti di gara: nessuna copia per questa gara della demo" if demo else
                        "Documenti di gara: la cartella della gara è vuota (caricali dalla scheda Gara del fascicolo)")
    for percorso, dati, descrizione, perche in (
            ("02_Scheda.pdf", pdf_scheda(f, dati_scheda, quando), "scheda del disciplinare", "Scheda: non ancora fatta"),
            ("03_Requisiti.pdf", pdf_requisiti(f, quando), "esito dei requisiti", "Requisiti: servono la scheda"),
            ("04_Decisioni.pdf", pdf_decisioni(f, quando), "storico delle decisioni", "Decisioni: nessun timbro"),
            ("05_Checklist.pdf", pdf_checklist(f, checklist, quando), "checklist con spunte e note", "Checklist: nessuna voce")):
        if dati:
            voci.append(VoceZip(percorso, dati, descrizione))
        else:
            mancanti.append(perche)
    for p in prodotti:
        voci.append(VoceZip(f"06_Prodotti/{nome_sicuro(p.name)}", p.read_bytes(), "bozza prodotta (da controllare)"))
    if not prodotti:
        mancanti.append("Prodotti: nessuna bozza ancora (si preparano dalla scheda Fascicolo, con «Partecipo»)")
    if demo:
        voci.append(VoceZip("LEGGIMI.txt", LEGGIMI_DEMO.encode("utf-8"), "avviso: dati di demo"))
    visti = set()
    for v in voci:                                         # due file con lo stesso nome sicuro: _2, _3, …
        percorso, n = v.percorso, 2
        while percorso.lower() in visti:
            base, punto, est = v.percorso.rpartition(".")
            percorso = f"{base}_{n}.{est}" if punto else f"{v.percorso}_{n}"
            n += 1
        visti.add(percorso.lower())
        v.percorso = percorso
    return [VoceZip("00_Indice.pdf", pdf_indice(f, voci, mancanti, quando, demo), "questo indice")] + voci


def zip_fascicolo(voci: list[VoceZip], quando: datetime) -> bytes:
    buf = io.BytesIO()
    data = quando.timetuple()[:6]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for v in voci:
            info = zipfile.ZipInfo(v.percorso, data)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, v.dati)
    return buf.getvalue()


def nome_zip(id_fonte: str) -> str:
    return nome_sicuro(f"Fascicolo_{id_fonte}.zip")
