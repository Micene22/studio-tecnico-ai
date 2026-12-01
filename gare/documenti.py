"""Documenti di gara caricati a mano (PDF): testo per pagina, hash, controllo delle citazioni.

Ogni pagina entra nel testo per l'LLM con il segnaposto "[Documento A – Pagina N]",
così ogni dato della scheda può citare documento e pagina.
Niente OCR: un PDF scansionato (senza testo) viene rifiutato con un messaggio chiaro.
"""
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

MIN_CARATTERI_PAGINA = 30       # sotto questa soglia la pagina è considerata senza testo
QUOTA_PAGINE_VUOTE = 0.5        # oltre metà delle pagine senza testo -> scansione


class DocumentoNonLeggibile(Exception):
    """PDF scansionato, protetto o rovinato. Il messaggio è per la persona."""


@dataclass
class Documento:
    lettera: str                # "A", "B", ... nell'ordine di caricamento
    nome: str
    hash: str                   # SHA-256 del file
    pagine: list[str]
    riservato: bool = False
    avvisi: list[str] = field(default_factory=list)

    @property
    def caratteri(self) -> int:
        return sum(len(p) for p in self.pagine)

    def testo_per_llm(self) -> str:
        return "\n\n".join(f"[Documento {self.lettera} – Pagina {n}]\n{testo}"
                           for n, testo in enumerate(self.pagine, start=1))


def hash_file(contenuto: bytes) -> str:
    return hashlib.sha256(contenuto).hexdigest()


def leggi_pdf(percorso: str | Path, lettera: str = "A", riservato: bool = False) -> Documento:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    percorso = Path(percorso)
    if not percorso.exists():
        raise DocumentoNonLeggibile(f"{percorso}: file non trovato")
    if percorso.suffix.lower() != ".pdf":
        raise DocumentoNonLeggibile(f"{percorso.name}: per ora si leggono solo PDF")
    contenuto = percorso.read_bytes()
    try:
        lettore = PdfReader(percorso)
        if lettore.is_encrypted:
            lettore.decrypt("")  # molti PDF di gara hanno solo la protezione "senza password"
        pagine = [(p.extract_text() or "").strip() for p in lettore.pages]
    except (PdfReadError, ValueError, KeyError) as e:
        raise DocumentoNonLeggibile(f"{percorso.name}: PDF non leggibile ({type(e).__name__}: {e})") from e

    if not pagine:
        raise DocumentoNonLeggibile(f"{percorso.name}: il PDF non ha pagine")
    vuote = [n for n, p in enumerate(pagine, start=1) if len(p) < MIN_CARATTERI_PAGINA]
    if len(vuote) / len(pagine) > QUOTA_PAGINE_VUOTE:
        raise DocumentoNonLeggibile(
            f"{percorso.name}: {len(vuote)} pagine su {len(pagine)} senza testo. Sembra una scansione: "
            "serve un PDF con il testo selezionabile (l'OCR per ora non c'è)."
        )
    doc = Documento(lettera=lettera, nome=percorso.name, hash=hash_file(contenuto), pagine=pagine,
                    riservato=riservato)
    if vuote:
        doc.avvisi.append(f"{percorso.name}: pagine senza testo (forse immagini o tabelle scansionate): "
                          f"{', '.join(map(str, vuote[:20]))}{'…' if len(vuote) > 20 else ''}")
    return doc


# ---------------------------------------------------------------- citazioni

def normalizza(testo: str) -> str:
    """Solo lettere e cifre minuscole, senza accenti.

    Toglie così i difetti tipici del testo estratto da pypdf: parole spezzate dal trattino a fine riga
    ("progetta-\\nzione"), a capo nel mezzo delle frasi, spazi doppi, virgolette e apostrofi tipografici,
    trattini lunghi. Su citazioni di qualche parola il rischio di falsi riscontri è trascurabile.
    """
    testo = unicodedata.normalize("NFKD", testo)
    return "".join(c for c in testo.lower() if c.isalnum() and not unicodedata.combining(c))


VERIFICATE = ("verificata", "verificata_abbreviata")
PUNTINI = re.compile(r"\[\s*(?:\.{3}|…)\s*\]|\.{3,}|…")
PEZZO_CORTO = 4          # un pezzo più corto (es. il "7" di "B.1 ... 7") deve stare vicino al pezzo precedente
VICINANZA_PEZZO_CORTO = 400  # caratteri normalizzati: es. il punteggio a fine riga dopo la descrizione


@dataclass
class EsitoCitazione:
    stato: str                  # 'verificata' | 'verificata_abbreviata' | 'altra_pagina' | 'non_trovata' | 'senza_fonte'
    pagina_trovata: int | None = None


def pezzi_in_ordine(pezzi: list[str], testo: str) -> bool:
    """Tutti i pezzi (già normalizzati) nell'ordine, nel testo; i pezzi corti solo vicino al precedente."""
    posizione = 0
    for i, pezzo in enumerate(pezzi):
        trovato = testo.find(pezzo, posizione)
        if trovato < 0:
            return False
        if i > 0 and len(pezzo) < PEZZO_CORTO and trovato - posizione > VICINANZA_PEZZO_CORTO:
            return False
        posizione = trovato + len(pezzo)
    return True


def _cerca_abbreviata(citazione: str, pagine: list[str], pagina: int) -> EsitoCitazione | None:
    """Citazione accorciata con "..." (tipico di Flash Lite): si verifica pezzo per pezzo, nell'ordine,
    sulla pagina indicata più la successiva. None se la citazione non è abbreviata."""
    if not PUNTINI.search(citazione):
        return None
    pezzi = [p for p in (normalizza(x) for x in PUNTINI.split(citazione)) if p]
    if not pezzi or sum(len(p) for p in pezzi) < PEZZO_CORTO * 2:
        return EsitoCitazione("non_trovata")
    if 1 <= pagina <= len(pagine):
        seguente = re.sub(r"^\d{1,4}", "", "".join(pagine[pagina:pagina + 1]))
        if pezzi_in_ordine(pezzi, pagine[pagina - 1] + seguente) and pagine[pagina - 1].find(pezzi[0]) >= 0:
            return EsitoCitazione("verificata_abbreviata", pagina)
    for n, p in enumerate(pagine, start=1):
        seguente = re.sub(r"^\d{1,4}", "", "".join(pagine[n:n + 1]))
        if p.find(pezzi[0]) >= 0 and pezzi_in_ordine(pezzi, p + seguente):
            return EsitoCitazione("altra_pagina", n)
    return EsitoCitazione("non_trovata")


def cerca_citazione(citazione: str, documento: Documento | None, pagina: int | None) -> EsitoCitazione:
    """La citazione c'è davvero sulla pagina indicata? Se no, la cerco nel resto del documento."""
    ago = normalizza(citazione or "")
    if documento is None or pagina is None or len(ago) < 4:
        return EsitoCitazione("senza_fonte")
    pagine = [normalizza(p) for p in documento.pagine]
    abbreviata = _cerca_abbreviata(citazione, pagine, pagina)
    if abbreviata is not None and abbreviata.stato != "non_trovata":
        return abbreviata
    if 1 <= pagina <= len(pagine):
        # anche a cavallo con la pagina successiva (frase spezzata dal cambio pagina), purché INIZI qui.
        # La pagina successiva spesso comincia col suo numero ("46 netto della…"): lo si toglie.
        questa = pagine[pagina - 1]
        seguente = "".join(pagine[pagina:pagina + 1])
        for unita in (seguente, re.sub(r"^\d{1,4}", "", seguente)):
            inizio = (questa + unita).find(ago)
            if 0 <= inizio < len(questa):
                return EsitoCitazione("verificata", pagina)
    for n, p in enumerate(pagine, start=1):
        if ago in p:
            return EsitoCitazione("altra_pagina", n)
    return EsitoCitazione("non_trovata")
