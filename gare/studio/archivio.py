"""Caricamento dei documenti dello studio e indicizzazione (compito 17, blocco 3, punto c).

- Stessi controlli dei documenti di gara (gare/raccoglitore/file_sicuri): tipo riconosciuto dal contenuto, Word ed
  Excel con macro rifiutati, ZIP con i limiti, buste .p7m aperte (originale + estratto, «firma non verificata»).
- In «Firme e loghi» si accettano anche PNG e JPG, verificati con Pillow.
- PDF senza testo (scansioni, molte visure e DURC): stato «scansione», nessuna estrazione, si compila a mano.
- Testo per pagina nell'indice; i vettori di nomic-embed solo se LM Studio è acceso (altrimenti si aggiungono dopo).
- I file restano in <radice>/<categoria>/; niente si cancella. Nessun testo dei documenti finisce nei log.
"""
import hashlib
import io
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

import httpx

from gare import demo
from gare.documenti import DocumentoNonLeggibile, leggi_pdf
from gare.percorsi import CARTELLA_PROGETTO
from gare.raccoglitore.file_sicuri import FileRifiutato, LimitiZip, espandi, nome_sicuro, tipo_file
from gare.studio.indice import Indice, apri

CATEGORIE = {
    "visura": "Visura camerale",
    "cv": "Curriculum (CV)",
    "albi": "Albi e iscrizioni",
    "certificati": "Certificati di servizio",
    "bilanci": "Fatturati e bilanci",
    "polizze": "Polizze",
    "durc": "DURC",
    "firme_loghi": "Firme e loghi",
    "altro": "Altro",
}
LIMITE_FILE = 60 * 2**20
LIMITE_ARCHIVIO = 1024 * 2**20
PIXEL_MASSIMI = 40_000_000                      # immagini: oltre è sospetto (bomba di decompressione)
MODELLO_EMBEDDING = "text-embedding-nomic-embed-text-v1.5"


def radice_predefinita() -> Path:
    """dati/studio/ (escluso da git); in demo demo/studio/, con i documenti fittizi generati da carica_demo."""
    if demo.attiva():
        from gare.studio.demo_studio import CARTELLA_STUDIO_DEMO
        return CARTELLA_STUDIO_DEMO
    return CARTELLA_PROGETTO / "dati" / "studio"


# ---------------------------------------------------------------- embedding (solo LM Studio, in locale)

class EmbeddingNonDisponibile(Exception):
    pass


class Embedder:
    """nomic-embed via LM Studio (/v1/embeddings). nomic vuole i prefissi del compito: «search_document: » per i
    testi indicizzati, «search_query: » per le domande."""

    def __init__(self, url: str | None = None, modello: str | None = None, client: httpx.Client | None = None):
        self.url = (url or os.getenv("LLM_LOCALE_URL", "http://localhost:1234/v1")).rstrip("/")
        self.modello = modello or os.getenv("MODELLO_EMBEDDING", MODELLO_EMBEDDING)
        self.client = client or httpx.Client(timeout=60)

    def vettori(self, testi: list[str], domanda: bool = False) -> list[list[float]]:
        demo.vieta("modello locale per gli embedding")
        prefisso = "search_query: " if domanda else "search_document: "
        try:
            r = self.client.post(f"{self.url}/embeddings", json={"model": self.modello,
                                                                 "input": [prefisso + t for t in testi]})
            r.raise_for_status()
            dati = sorted(r.json()["data"], key=lambda d: d["index"])
            return [d["embedding"] for d in dati]
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            raise EmbeddingNonDisponibile(f"LM Studio non risponde per gli embedding ({type(e).__name__})") from e


# ---------------------------------------------------------------- testo dei file

def testo_docx(dati: bytes) -> list[str]:
    """Il testo di un DOCX (paragrafi e celle delle tabelle) come pagina unica: il DOCX non ha pagine fisse."""
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        xml = z.read("word/document.xml")
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    righe = ["".join(t.text or "" for t in p.iter(f"{w}t")) for p in ElementTree.fromstring(xml).iter(f"{w}p")]
    testo = "\n".join(r for r in righe if r.strip())
    return [testo] if testo.strip() else []


def immagine(dati: bytes) -> str | None:
    """'png' o 'jpg' se è davvero un'immagine valida e di dimensioni ragionevoli, altrimenti None."""
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(dati)) as im:
            formato, (larghezza, altezza) = im.format, im.size
            im.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None
    if formato not in ("PNG", "JPEG") or larghezza * altezza > PIXEL_MASSIMI:
        return None
    return "png" if formato == "PNG" else "jpg"


# ---------------------------------------------------------------- archivio

@dataclass
class EsitoCaricamento:
    salvati: list[dict] = field(default_factory=list)      # {id, nome, stato, nota}
    gia_presenti: list[str] = field(default_factory=list)
    scartati: list[str] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)


class ArchivioStudio:
    def __init__(self, radice: Path | None = None, embedder: Embedder | None = None):
        self.radice = radice or radice_predefinita()
        self.embedder = embedder
        self.indice = Indice(apri(self.radice / "indice.db"))

    def _occupati(self) -> int:
        return sum(r["byte"] for r in self.indice.documenti())

    def _scrivi(self, categoria: str, nome: str, dati: bytes, est: str) -> Path:
        cartella = self.radice / categoria
        cartella.mkdir(parents=True, exist_ok=True)
        nome = nome_sicuro(nome)
        if not nome.lower().endswith("." + est):
            nome = re.sub(r"\.(jpeg|jpg|png|pdf|docx|xlsx)$", "", nome, flags=re.I) + "." + est
        base = nome[: -len(est) - 1]
        dest, n = cartella / nome, 2
        while dest.exists():
            dest, n = cartella / f"{base}_{n}.{est}", n + 1
        if dest.resolve().parent != cartella.resolve():
            raise FileRifiutato(f"{nome}: percorso non valido")
        dest.write_bytes(dati)
        return dest

    def carica(self, categoria: str, dati: bytes, nome: str, limiti: LimitiZip = LimitiZip()) -> EsitoCaricamento:
        if categoria not in CATEGORIE:
            raise FileRifiutato(f"categoria sconosciuta: {categoria}")
        nome = nome_sicuro(nome)
        if not dati:
            raise FileRifiutato(f"{nome}: file vuoto")
        if len(dati) > LIMITE_FILE:
            raise FileRifiutato(f"{nome}: {len(dati) // 2**20} MB, oltre il limite di {LIMITE_FILE // 2**20} MB a file")
        if self._occupati() + len(dati) > LIMITE_ARCHIVIO:
            raise FileRifiutato(f"{nome}: l'archivio dello studio supererebbe {LIMITE_ARCHIVIO // 2**20} MB")
        esito = EsitoCaricamento()
        if categoria == "firme_loghi" and (formato := immagine(dati)):
            voci = [(nome, dati, "", formato)]
        else:
            try:
                voci = [(n, c, nota, None) for n, c, nota in espandi(dati, nome, limiti, esito.scartati)]
            except FileRifiutato as e:
                raise FileRifiutato(f"{nome}: {e}") from e
            if not voci:
                altri = " o un'immagine PNG/JPG" if categoria == "firme_loghi" else ""
                raise FileRifiutato(f"{nome}: non è un PDF, un DOCX, un XLSX, un P7M, uno ZIP{altri} "
                                    "(si riconosce dal contenuto, non dal nome)")
        for n, c, nota, formato in voci:
            self._una_voce(esito, categoria, nome, n, c, nota, formato)
        self.indicizza_vettori(esito)
        return esito

    def _una_voce(self, esito, categoria, nome_caricato, n, c, nota, formato) -> None:
        h = hashlib.sha256(c).hexdigest()
        if (presente := self.indice.documento_per_hash(h)) is not None:
            esito.gia_presenti.append(f"{n} (già in archivio come {presente['nome']})")
            return
        tipo = formato or tipo_file(c) or "file"
        origine = "caricato a mano" + (f": {nome_caricato} → {n}" if n != nome_caricato else "")
        percorso = self._scrivi(categoria, n.rsplit("/", 1)[-1], c, tipo)
        pagine, stato, note = [], "solo_file", [nota] if nota else []
        if tipo == "pdf":
            try:
                doc = leggi_pdf(percorso)
                pagine, stato = doc.pagine, "indicizzato"
                note += [a.split(": ", 1)[-1] for a in doc.avvisi]
            except DocumentoNonLeggibile as e:
                if "scansione" in str(e):
                    stato = "scansione"
                    note.append("scansione senza testo: nessuna estrazione, i dati si inseriscono a mano")
                else:
                    note.append(f"PDF non leggibile: {str(e).split(': ', 1)[-1]}")
        elif tipo == "docx":
            pagine = testo_docx(c)
            stato = "indicizzato" if pagine else "solo_file"
        doc_id = self.indice.aggiungi(categoria=categoria, nome=percorso.name,
                                      percorso=percorso.relative_to(self.radice).as_posix(), h=h, byte=len(c),
                                      tipo=tipo, stato=stato, pagine=pagine, nota="; ".join(note), origine=origine)
        esito.salvati.append({"id": doc_id, "nome": percorso.name, "stato": stato, "nota": "; ".join(note)})

    def indicizza_vettori(self, esito: EsitoCaricamento | None = None, lotto: int = 32) -> int:
        """I vettori dei pezzi che non li hanno ancora. Se LM Studio è spento si ferma senza errore (ricerca solo
        per parole, i vettori arrivano alla prossima occasione)."""
        if self.embedder is None or demo.attiva():
            return 0
        fatti = 0
        while righe := self.indice.senza_vettore(lotto):
            try:
                vettori = self.embedder.vettori([r["testo"] for r in righe])
            except EmbeddingNonDisponibile as e:
                if esito is not None:
                    esito.avvisi.append(f"{e}: per ora si cerca solo per parole")
                return fatti
            self.indice.salva_vettori([(r["id"], v) for r, v in zip(righe, vettori)], self.embedder.modello)
            fatti += len(righe)
        return fatti

    def cerca(self, domanda: str) -> tuple[list, str]:
        """(risultati, come): per parole sempre, anche per significato se LM Studio risponde."""
        domanda = " ".join(str(domanda).split())[:200]
        vettore, come = None, "parole"
        if self.embedder is not None and not demo.attiva() and self.indice.conteggi()["con_vettore"]:
            try:
                vettore = self.embedder.vettori([domanda], domanda=True)[0]
                come = "parole e significato"
            except EmbeddingNonDisponibile:
                pass
        return self.indice.cerca(domanda, vettore), come

    def percorso(self, doc_id: int) -> Path:
        r = self.indice.documento(doc_id)
        if r is None:
            raise FileRifiutato("documento non trovato")
        p = (self.radice / r["percorso"]).resolve()
        if self.radice.resolve() not in p.parents:
            raise FileRifiutato("percorso non valido")
        return p

