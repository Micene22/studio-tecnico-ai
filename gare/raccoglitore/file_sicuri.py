"""File scaricati dal Raccoglitore: PDF, ZIP e (compito 17, blocco 2) DOCX e XLSX, riconosciuti dal contenuto (non
dall'estensione), ZIP estratti in modo sicuro, salvati in dati/documenti/<id_gara>/ con hash e deduplica. Non si apre
né si esegue niente: i PDF si leggono solo come testo (pypdf) in un secondo momento; DOCX e XLSX si conservano soltanto
(modelli da compilare), mai in scheda. Quelli con macro (VBA, macro di Excel 4, ActiveX) si rifiutano.
I .p7m (busta CMS firmata) si salvano come sono e se ne estrae il documento, che va in scheda come gli altri; la firma
non si verifica e lo si scrive («firma non verificata»).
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


ESTENSIONI = {"pdf": ".pdf", "docx": ".docx", "xlsx": ".xlsx", "p7m": ".p7m"}   # tipi salvati nella cartella della gara
_MACRO = re.compile(r"(^|/)vbaProject\.bin$|(^|/)vbaData\.xml$|^xl/macrosheets/|(^|/)activeX/", re.IGNORECASE)


def tipo_dal_contenuto(dati: bytes) -> str | None:
    """'pdf', 'zip', 'p7m' o None. Si guarda la firma, non il nome. Prima lo ZIP e la busta .p7m: uno ZIP non
    compresso o una busta firmata con un PDF dentro contengono «%PDF-» nei primi byte."""
    if dati[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return "zip"
    if _der_p7m(dati) is not None:
        return "p7m"
    if dati[:1024].lstrip(b"\x00\t\r\n \xef\xbb\xbf").startswith(b"%PDF-") or dati[:1024].find(b"%PDF-") >= 0:
        return "pdf"
    return None


def ufficio(dati: bytes, limiti: "LimitiZip | None" = None) -> str | None:
    """'docx' o 'xlsx' se lo ZIP è un documento Office (Open XML), None se è uno ZIP qualunque (o un altro Office,
    es. PPTX: si ignora). Prima gli stessi controlli degli ZIP (voci, percorsi, password, bombe). Con macro: rifiutato
    (anche se si chiama .docx: conta il contenuto)."""
    if dati[:4] not in (b"PK\x03\x04", b"PK\x05\x06"):
        return None
    nomi = [n for n, _ in _voci_controllate(dati, limiti or LimitiZip(), "documento", leggi=False)]
    if "[Content_Types].xml" not in nomi:
        return None
    tipo = "docx" if "word/document.xml" in nomi else "xlsx" if "xl/workbook.xml" in nomi else None
    if tipo is None:
        return None
    with zipfile.ZipFile(BytesIO(dati)) as z:
        tipi = z.read("[Content_Types].xml")[:200_000].lower()
    if any(_MACRO.search(n) for n in nomi) or b"macroenabled" in tipi or b"vbaproject" in tipi:
        raise FileRifiutato(f"{'Word' if tipo == 'docx' else 'Excel'} con macro: non si conserva")
    return tipo


def tipo_file(dati: bytes, limiti: "LimitiZip | None" = None) -> str | None:
    """'pdf', 'docx', 'xlsx', 'zip' (archivio da aprire) o None. FileRifiutato se è un Office con macro o uno ZIP
    sospetto."""
    tipo = tipo_dal_contenuto(dati)
    if tipo == "zip":
        return ufficio(dati, limiti) or "zip"
    return tipo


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

    def hash_presenti(self, estensioni: tuple[str, ...] = (".pdf",)) -> dict[str, Path]:
        """I file della cartella per hash. Di solito solo i PDF (riconoscimento del disciplinare, scheda); con
        estensioni=tuple(ESTENSIONI.values()) anche DOCX e XLSX."""
        if not self.percorso.exists():
            return {}
        return {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in sorted(self.percorso.iterdir())
                if p.is_file() and p.suffix.lower() in estensioni}

    def salva(self, dati: bytes, nome: str, origine: str) -> FileSalvato:
        """Un PDF, DOCX o XLSX (riconosciuto dal contenuto: l'estensione si corregge)."""
        tipo = tipo_file(dati)
        if tipo not in ESTENSIONI:
            raise FileRifiutato(f"{nome}: non è un PDF, un DOCX o un XLSX")
        est = ESTENSIONI[tipo]
        h = hashlib.sha256(dati).hexdigest()
        for s in self.salvati:
            if s.hash == h:
                return FileSalvato(s.nome, s.percorso, h, len(dati), origine, nuovo=False)
        presenti = self.hash_presenti(tuple(ESTENSIONI.values()))
        if h in presenti:
            f = FileSalvato(presenti[h].name, presenti[h], h, len(dati), origine, nuovo=False)
            self.salvati.append(f)
            return f
        nome = nome_sicuro(nome)
        if not nome.lower().endswith(est):
            nome += est
        self.percorso.mkdir(parents=True, exist_ok=True)
        dest = self.percorso / nome
        n = 2
        while dest.exists():
            dest = self.percorso / f"{nome[:-len(est)]}_{n}{est}"
            n += 1
        if dest.resolve().parent != self.percorso.resolve():
            raise FileRifiutato(f"{nome}: percorso non valido")
        dest.write_bytes(dati)
        f = FileSalvato(dest.name, dest, h, len(dati), origine)
        self.salvati.append(f)
        return f


def _voci_controllate(dati: bytes, limiti: LimitiZip, etichetta: str, leggi: bool = True):
    """(nome, contenuto) di ogni voce (non cartella) con i controlli; contenuto None se leggi=False (si contano lo
    stesso i byte reali, non quelli dichiarati). Rifiuta l'intero archivio se è sospetto. Niente scrittura su disco."""
    try:
        archivio = zipfile.ZipFile(BytesIO(dati))
    except (zipfile.BadZipFile, ValueError) as e:
        raise FileRifiutato(f"{etichetta}: ZIP non valido") from e
    with archivio:
        voci = archivio.infolist()
        if len(voci) > limiti.file_max:
            raise FileRifiutato(f"{etichetta} con {len(voci)} file (massimo {limiti.file_max})")
        totale = 0
        for v in voci:
            nome = v.filename
            parti = PurePosixPath(nome.replace("\\", "/")).parts
            if nome.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", nome) or ".." in parti:
                raise FileRifiutato(f"{etichetta} con un percorso fuori cartella: {nome[:80]}")
            modo = v.external_attr >> 16
            if stat.S_ISLNK(modo):
                raise FileRifiutato(f"{etichetta} con un collegamento simbolico: {nome[:80]}")
            if v.is_dir():
                continue
            if v.flag_bits & 0x1:
                raise FileRifiutato(f"{etichetta} protetto da password: {nome[:80]}")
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
                        raise FileRifiutato(f"{etichetta} troppo grande una volta decompresso (bomba ZIP)")
                    if leggi:
                        pezzi.append(pezzo)
            yield nome, (b"".join(pezzi) if leggi else None)


def voci_zip(dati: bytes, limiti: LimitiZip = LimitiZip(), _livello: int = 0, _prefisso: str = "",
             scarti: list[str] | None = None):
    """Le voci PDF, DOCX, XLSX e P7M (con il documento estratto) di uno ZIP come (nome, byte, nota), con i controlli.
    Rifiuta l'intero archivio se è sospetto; una voce con macro, una busta .p7m illeggibile o di un tipo non gestito si
    salta e si annota in scarti (così il conteggio dei documenti persi è vero)."""
    scarti = scarti if scarti is not None else []
    for nome, contenuto in _voci_controllate(dati, limiti, (_prefisso.rstrip("/") or "archivio")):
        tipo = tipo_dal_contenuto(contenuto)
        if tipo == "zip":
            try:
                doc = ufficio(contenuto, limiti)
            except FileRifiutato as e:
                scarti.append(f"{_prefisso}{nome}: {e}")
                continue
            if not doc:
                if _livello + 1 > limiti.profondita:
                    raise FileRifiutato(f"archivio dentro archivio troppo profondo: {nome[:80]}")
                yield from voci_zip(contenuto, limiti, _livello + 1, f"{_prefisso}{nome}/", scarti)
                continue
        if tipo is None:
            scarti.append(f"{_prefisso}{nome}: ignorato (non è PDF, DOCX, XLSX, ZIP né P7M)")
            continue
        try:
            yield from espandi(contenuto, _prefisso + nome, limiti, scarti)
        except FileRifiutato as e:
            scarti.append(f"{_prefisso}{nome}: {e}")


# ---------------------------------------------------------------- .p7m (compito 17): busta CMS firmata

_OID_SIGNED_DATA = bytes.fromhex("06092a864886f70d010702")      # 1.2.840.113549.1.7.2 (signedData)
NOTA_P7M = "firma non verificata"


def _der_p7m(dati: bytes) -> bytes | None:
    """Il DER della busta, se i byte sono una busta CMS SignedData (DER, oppure base64/PEM come fanno alcuni enti)."""
    if dati[:1] == b"\x30" and _OID_SIGNED_DATA in dati[:64]:
        return dati
    inizio = dati[:80].lstrip()
    if inizio.startswith(b"-----BEGIN") or inizio.startswith(b"MI"):
        import base64
        import binascii

        righe = [r for r in dati.splitlines() if r.strip() and not r.strip().startswith(b"-----")]
        try:
            der = base64.b64decode(b"".join(r.strip() for r in righe), validate=True)
        except (binascii.Error, ValueError):
            return None
        if der[:1] == b"\x30" and _OID_SIGNED_DATA in der[:64]:
            return der
    return None


def estrai_p7m(dati: bytes, limiti: LimitiZip | None = None) -> bytes:
    """Il documento dentro la busta .p7m. La firma NON si verifica (né certificato né integrità): lo dice il fascicolo."""
    from asn1crypto import cms

    der = _der_p7m(dati)
    if der is None:
        raise FileRifiutato("non è una busta .p7m (CMS SignedData)")
    try:
        info = cms.ContentInfo.load(der)
        if info["content_type"].native != "signed_data":
            raise FileRifiutato("busta .p7m senza dati firmati")
        contenuto = info["content"]["encap_content_info"]["content"].native
    except FileRifiutato:
        raise
    except Exception as e:                                         # asn1crypto: ValueError, TypeError, ...
        raise FileRifiutato(f"busta .p7m illeggibile ({type(e).__name__})") from e
    if not contenuto:
        raise FileRifiutato("firma staccata: il documento non è dentro la busta .p7m")
    if len(contenuto) > (limiti or LimitiZip()).voce_max:
        raise FileRifiutato("documento dentro la busta .p7m oltre il limite")
    return bytes(contenuto)


def espandi(dati: bytes, nome: str, limiti: LimitiZip | None = None, scarti: list[str] | None = None,
            _livello: int = 0) -> list[tuple[str, bytes, str]]:
    """Un file come (nome, byte, nota) da salvare: PDF, DOCX, XLSX così come sono; uno ZIP aperto; un .p7m salvato
    com'è PIÙ il documento estratto (nota «firma non verificata»), anche se la busta è dentro un'altra busta (fino a 3).
    FileRifiutato se il file stesso non va (macro, busta illeggibile); [] se il tipo non è gestito."""
    limiti = limiti or LimitiZip()
    scarti = scarti if scarti is not None else []
    tipo = tipo_file(dati, limiti)
    if tipo in ("pdf", "docx", "xlsx"):
        return [(nome, dati, "")]
    if tipo == "zip":
        return list(voci_zip(dati, limiti, scarti=scarti))
    if tipo != "p7m":
        return []
    if _livello >= 3:
        raise FileRifiutato("troppe buste .p7m una dentro l'altra")
    interno = estrai_p7m(dati, limiti)
    nome_interno = nome[:-4] if nome.lower().endswith(".p7m") else nome + "_estratto"
    pezzi = [(nome, dati, f"originale firmato: {NOTA_P7M}")] if _livello == 0 else []
    if tipo_file(interno, limiti) == "zip":
        pezzi += [(f"{nome_interno}/{n}", c, nota or f"dall'archivio firmato {nome}: {NOTA_P7M}")
                  for n, c, nota in voci_zip(interno, limiti, scarti=scarti)]
        return pezzi
    estratti = espandi(interno, nome_interno, limiti, scarti, _livello + 1)
    if not estratti:
        scarti.append(f"{nome}: il documento nella busta non è PDF, DOCX, XLSX né ZIP")
    return pezzi + [(n, c, f"estratto da {nome}: {NOTA_P7M}") for n, c, _ in estratti]
