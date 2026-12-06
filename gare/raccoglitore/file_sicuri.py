"""File scaricati dal Raccoglitore: solo PDF e ZIP, riconosciuti dal contenuto (non dall'estensione), ZIP estratti
in modo sicuro, salvati in dati/documenti/<id_gara>/ con hash e deduplica. Non si apre né si esegue niente:
i PDF si leggono solo come testo (pypdf) in un secondo momento.
"""
import hashlib
import re
import stat
import unicodedata
import zipfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path, PurePosixPath

from gare.percorsi import CARTELLA_PROGETTO

CARTELLA_DOCUMENTI = CARTELLA_PROGETTO / "dati" / "documenti"


@dataclass
class LimitiZip:
    file_max: int = 200                  # voci nell'archivio
    estratto_max: int = 300 * 2**20      # byte decompressi in tutto
    voce_max: int = 80 * 2**20           # byte decompressi di una voce
    rapporto_max: int = 100              # compressione oltre 100:1 = bomba
    profondita: int = 1                  # ZIP dentro ZIP: un solo livello


class FileRifiutato(Exception):
    pass


def tipo_dal_contenuto(dati: bytes) -> str | None:
    """'pdf', 'zip' o None. Si guarda la firma, non il nome. Prima lo ZIP: uno ZIP non compresso con un PDF dentro
    contiene «%PDF-» nei primi byte."""
    if dati[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return "zip"
    if dati[:1024].lstrip(b"\x00\t\r\n \xef\xbb\xbf").startswith(b"%PDF-") or dati[:1024].find(b"%PDF-") >= 0:
        return "pdf"
    return None


def nome_sicuro(nome: str, ripiego: str = "documento") -> str:
    """Solo l'ultimo pezzo del percorso, senza caratteri strani, non vuoto, lungo al massimo 120 caratteri."""
    nome = unicodedata.normalize("NFKC", nome or "").replace("\\", "/").rsplit("/", 1)[-1]
    nome = re.sub(r"[^\w.\- ()]+", "_", nome).strip(" ._") or ripiego
    if nome.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(10)} | {f"LPT{i}" for i in range(10)}:
        nome = "_" + nome
    base, punto, est = nome.rpartition(".")
    return (base[:110] + "." + est[:9]) if punto and len(nome) > 120 else nome[:120]


@dataclass
class FileSalvato:
    nome: str
    percorso: Path
    hash: str
    byte: int
    origine: str                         # url o "nome.zip/voce"
    nuovo: bool = True                   # False se c'era già (stesso hash)


@dataclass
class Cartella:
    """dati/documenti/<id_gara>/: un file per hash (deduplica)."""
    id_gara: str
    radice: Path = CARTELLA_DOCUMENTI
    salvati: list[FileSalvato] = field(default_factory=list)

    @property
    def percorso(self) -> Path:
        sicuro = re.sub(r"[^\w\-]", "_", self.id_gara)
        return self.radice / sicuro

    def hash_presenti(self) -> dict[str, Path]:
        if not self.percorso.exists():
            return {}
        return {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in self.percorso.iterdir()
                if p.is_file() and p.suffix.lower() == ".pdf"}

    def salva_pdf(self, dati: bytes, nome: str, origine: str) -> FileSalvato:
        if tipo_dal_contenuto(dati) != "pdf":
            raise FileRifiutato(f"{nome}: non è un PDF")
        h = hashlib.sha256(dati).hexdigest()
        for s in self.salvati:
            if s.hash == h:
                return FileSalvato(s.nome, s.percorso, h, len(dati), origine, nuovo=False)
        presenti = self.hash_presenti()
        if h in presenti:
            f = FileSalvato(presenti[h].name, presenti[h], h, len(dati), origine, nuovo=False)
            self.salvati.append(f)
            return f
        nome = nome_sicuro(nome)
        if not nome.lower().endswith(".pdf"):
            nome += ".pdf"
        self.percorso.mkdir(parents=True, exist_ok=True)
        dest = self.percorso / nome
        n = 2
        while dest.exists():
            dest = self.percorso / f"{nome[:-4]}_{n}.pdf"
            n += 1
        if dest.resolve().parent != self.percorso.resolve():
            raise FileRifiutato(f"{nome}: percorso non valido")
        dest.write_bytes(dati)
        f = FileSalvato(dest.name, dest, h, len(dati), origine)
        self.salvati.append(f)
        return f


def voci_zip(dati: bytes, limiti: LimitiZip = LimitiZip(), _livello: int = 0, _prefisso: str = ""):
    """Le voci PDF di uno ZIP come (nome, byte), con i controlli. Rifiuta l'intero archivio se è sospetto.

    Niente scrittura su disco qui: si legge in memoria voce per voce, contando i byte reali (non quelli dichiarati).
    """
    try:
        archivio = zipfile.ZipFile(BytesIO(dati))
    except (zipfile.BadZipFile, ValueError) as e:
        raise FileRifiutato(f"{_prefisso or 'archivio'}: ZIP non valido") from e
    with archivio:
        voci = archivio.infolist()
        if len(voci) > limiti.file_max:
            raise FileRifiutato(f"archivio con {len(voci)} file (massimo {limiti.file_max})")
        totale = 0
        for v in voci:
            nome = v.filename
            parti = PurePosixPath(nome.replace("\\", "/")).parts
            if nome.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", nome) or ".." in parti:
                raise FileRifiutato(f"archivio con un percorso fuori cartella: {nome[:80]}")
            modo = v.external_attr >> 16
            if stat.S_ISLNK(modo):
                raise FileRifiutato(f"archivio con un collegamento simbolico: {nome[:80]}")
            if v.is_dir():
                continue
            if v.flag_bits & 0x1:
                raise FileRifiutato(f"archivio protetto da password: {nome[:80]}")
            if v.file_size > limiti.voce_max:
                raise FileRifiutato(f"{nome[:80]}: {v.file_size // 2**20} MB decompressi, oltre il limite")
            if v.compress_size and v.file_size / v.compress_size > limiti.rapporto_max:
                raise FileRifiutato(f"{nome[:80]}: compressione sospetta (bomba ZIP)")
            pezzi, letti = [], 0
            with archivio.open(v) as f:
                while pezzo := f.read(2**20):
                    letti += len(pezzo)
                    totale += len(pezzo)
                    if letti > limiti.voce_max or totale > limiti.estratto_max:
                        raise FileRifiutato("archivio troppo grande una volta decompresso (bomba ZIP)")
                    pezzi.append(pezzo)
            contenuto = b"".join(pezzi)
            tipo = tipo_dal_contenuto(contenuto)
            if tipo == "pdf":
                yield _prefisso + nome, contenuto
            elif tipo == "zip":
                if _livello + 1 > limiti.profondita:
                    raise FileRifiutato(f"archivio dentro archivio troppo profondo: {nome[:80]}")
                yield from voci_zip(contenuto, limiti, _livello + 1, f"{_prefisso}{nome}/")
            # tutto il resto (doc, xls, p7m, exe, ...) si ignora: non si salva e non si apre
