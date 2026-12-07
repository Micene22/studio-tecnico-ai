"""Documenti di gara caricati a mano (compito 16, blocco 4).

D2 - trascinati nel fascicolo: un file alla volta, con gli stessi controlli del Raccoglitore (firma PDF/ZIP, ZIP
     sicuri), al massimo 60 MB a file e 250 MB a gara. Poi «Riconosci e metti in coda»: il disciplinare si riconosce
     come per il Raccoglitore (o lo sceglie la persona) e la scheda va in coda.
D3 - messi in dati/da_associare/: il programma propone la gara (numero dell'avviso nel nome o nella prima pagina, CIG
     della scheda, parole del titolo) ma associa SOLO con il clic della persona. Il file associato si sposta in
     dati/da_associare/associati/ (mai cancellato).
La cartella della gara (dati/documenti/<id_fonte>/) è la fonte di verità: si riconosce tra tutti i PDF che contiene.
"""
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from gare.percorsi import CARTELLA_PROGETTO
from gare.raccoglitore import disciplinare as disc
from gare.raccoglitore.file_sicuri import (ESTENSIONI, NOTA_P7M, Cartella, FileRifiutato, LimitiZip, espandi, nome_sicuro,
                                           tipo_dal_contenuto)
from gare.raccoglitore.raccolta import EsitoRaccolta, prima_pagina_pdf

LIMITE_FILE = 60 * 2**20
LIMITE_GARA = 250 * 2**20
PIATTAFORMA = "Caricamento a mano"
CARTELLA_DA_ASSOCIARE = CARTELLA_PROGETTO / "dati" / "da_associare"
FILE_DA_ASSOCIARE = 50                 # al massimo nell'elenco


def _byte_cartella(cartella: Cartella) -> int:
    return sum(p.stat().st_size for p in cartella.percorso.iterdir() if p.is_file()) if cartella.percorso.exists() else 0


def salva_file(cartella: Cartella, dati: bytes, nome: str, limiti_zip: LimitiZip = LimitiZip(),
               scarti: list[str] | None = None) -> list[str]:
    """Un PDF, DOCX, XLSX, P7M (originale più documento estratto) o uno ZIP (dentro gli stessi tipi) nella cartella
    della gara. Restituisce i nomi salvati (anche già presenti). scarti: dove annotare le voci saltate dentro uno ZIP."""
    nome = nome_sicuro(nome)
    if len(dati) > LIMITE_FILE:
        raise FileRifiutato(f"{nome}: {len(dati) // 2**20} MB, oltre il limite di {LIMITE_FILE // 2**20} MB a file")
    tipo = tipo_dal_contenuto(dati)
    try:
        voci = espandi(dati, nome, limiti_zip, scarti)
    except FileRifiutato as e:
        raise FileRifiutato(f"{nome}: {e}") from e
    if not voci and tipo == "zip":
        raise FileRifiutato(f"{nome}: archivio senza PDF, DOCX, XLSX o P7M")
    if not voci:
        raise FileRifiutato(f"{nome}: non è un PDF, uno ZIP, un DOCX, un XLSX né un P7M (si riconosce dal contenuto, "
                            "non dal nome)")
    nuovi = sum(len(c) for _, c, _ in voci)
    if _byte_cartella(cartella) + nuovi > LIMITE_GARA:
        raise FileRifiutato(f"{nome}: la gara supererebbe {LIMITE_GARA // 2**20} MB di documenti")
    salvati = []
    for n, c, nota in voci:
        dove = f"caricato a mano: {nome}" if n == nome else f"caricato a mano: {nome} → {n}"
        salvati.append(cartella.salva(c, n, f"{dove} ({nota})" if nota else dove).nome)
    return salvati


def file_della_cartella(cartella: Cartella, precedenti: list[dict] | None = None) -> list[dict]:
    """Tutti i documenti della cartella (PDF, DOCX, XLSX, P7M), con l'origine della raccolta precedente quando c'è.
    firma: per un .p7m e per il documento estratto accanto («X.pdf» con «X.pdf.p7m») dice che la firma non è verificata."""
    origini = {f["hash"]: f.get("origine", "") for f in precedenti or []}
    presenti = cartella.hash_presenti(tuple(ESTENSIONI.values()))
    return [{"nome": p.name, "hash": h, "byte": p.stat().st_size, "origine": origini.get(h, "caricato a mano"),
             "percorso": p, "ruolo": "altro", "tipo": p.suffix.lower().lstrip("."), "firma": nota_firma(p)}
            for h, p in sorted(presenti.items(), key=lambda x: x[1].name)]


def nota_firma(p: Path) -> str:
    if p.suffix.lower() == ".p7m":
        return f"originale firmato: {NOTA_P7M}"
    if (p.parent / (p.name + ".p7m")).exists():
        return f"estratto da {p.name}.p7m: {NOTA_P7M}"
    return ""


def riconosci(file: list[dict], scelto: str | None = None, prima_pagina=None) -> tuple[str | None, str]:
    """(disciplinare, perché). scelto: il nome indicato dalla persona, che vince sul riconoscimento."""
    file = [f for f in file if f["nome"].lower().endswith(".pdf")]          # DOCX e XLSX non vanno in scheda
    if scelto is not None:
        if scelto not in {f["nome"] for f in file}:
            raise FileRifiutato("il disciplinare scelto non è tra i PDF della gara")
        return scelto, "scelto a mano"
    if not file:
        return None, "nessun PDF"
    return disc.scegli(file, prima_pagina or (lambda f: prima_pagina_pdf(f["percorso"])))


def esito_caricamento(id_fonte: str, file: list[dict], scelto: str | None, precedente: dict | None,
                      prima_pagina=None) -> EsitoRaccolta:
    """Come un esito del Raccoglitore: 'scaricati' (si mette in coda) se il disciplinare c'è, altrimenti 'da_controllare'."""
    esito = EsitoRaccolta(id_fonte, PIATTAFORMA, (precedente or {}).get("link") or "")
    esito.file = file
    nome, perche = riconosci(file, scelto, prima_pagina)
    for f in file:
        f["ruolo"] = "disciplinare" if f["nome"] == nome else disc.ruolo_dal_nome(f["nome"])
        if (f["ruolo"] == "disciplinare" and f["nome"] != nome) or not f["nome"].lower().endswith(".pdf"):
            f["ruolo"] = "altro"
    esito.disciplinare = nome
    if nome:
        esito.stato, esito.motivo = "scaricati", f"{len(file)} documenti caricati a mano, disciplinare {perche}"
    else:
        esito.stato, esito.motivo = "da_controllare", f"{len(file)} documenti caricati a mano, ma {perche}: sceglilo"
    return esito


# ---------------------------------------------------------------- D3: cartella dati/da_associare

NUMERO_AVVISO = re.compile(r"(?<!\d)(\d{5,7})[-_ ](20\d{2})(?!\d)")
CIG = re.compile(r"\b(?=[0-9A-Z]{10}\b)(?=[0-9A-Z]*\d)(?=[0-9A-Z]*[A-Z])[0-9A-Z]{10}\b")
PAROLA = re.compile(r"[a-zà-ù]{5,}")
SOGLIA_TITOLO = 0.6


@dataclass
class Proposta:
    id_procedura: str
    id_fonte: str
    titolo: str
    perche: str


def _parole(testo: str) -> set[str]:
    return set(PAROLA.findall((testo or "").lower()))


def proponi(nome: str, testo: str, gare: list, cig_per_gara: dict[str, set[str]]) -> Proposta | None:
    """La gara più probabile per un file: numero dell'avviso nel nome, poi nella prima pagina, poi il CIG, poi il titolo.
    Nessuna proposta se il titolo è incerto (meno del 60% delle parole) o se due gare si equivalgono."""
    per_fonte = {g.id_fonte: g for g in gare}

    def p(g, perche):
        return Proposta(g.id_procedura, g.id_fonte, g.titolo, perche)

    for testo_cercato, dove in ((nome, "dal numero dell'avviso nel nome del file"),
                                (testo, "dal numero dell'avviso nella prima pagina")):
        for m in NUMERO_AVVISO.finditer(testo_cercato or ""):
            if (g := per_fonte.get(f"{m.group(1)}-{m.group(2)}")) is not None:
                return p(g, dove)
    cig = set(CIG.findall(f"{nome} {testo}".upper()))
    if cig:
        trovate = [g for g in gare if cig & cig_per_gara.get(g.id_procedura, set())]
        if len(trovate) == 1:
            return p(trovate[0], "dal CIG")
    parole = _parole(f"{nome.replace('_', ' ')} {testo}")
    punteggi = []
    for g in gare:
        del_titolo = _parole(g.titolo)
        if len(del_titolo) >= 3:
            punteggi.append((len(del_titolo & parole) / len(del_titolo), g))
    punteggi.sort(key=lambda x: -x[0])
    if punteggi and punteggi[0][0] >= SOGLIA_TITOLO and (len(punteggi) == 1 or punteggi[1][0] < punteggi[0][0]):
        return p(punteggi[0][1], f"dal titolo ({round(100 * punteggi[0][0])}% delle parole)")
    return None


def cig_delle_schede(schede: dict) -> dict[str, set[str]]:
    """id_procedura -> CIG dei lotti nella scheda del disciplinare (se c'è)."""
    risultato = {}
    for id_procedura, d in schede.items():
        valori = {str(((lotto or {}).get("cig") or {}).get("valore") or "").upper().strip()
                  for lotto in (d.get("scheda") or {}).get("lotti") or []}
        risultato[id_procedura] = {v for v in valori if CIG.fullmatch(v)}
    return risultato


def elenco_da_associare(gare: list, schede: dict, cartella: Path = CARTELLA_DA_ASSOCIARE) -> list[dict]:
    """I file della cartella (non le sottocartelle), con il tipo dal contenuto e la gara proposta."""
    cartella.mkdir(parents=True, exist_ok=True)
    cig = cig_delle_schede(schede)
    voci = []
    for p in sorted((x for x in cartella.iterdir() if x.is_file()), key=lambda x: x.name.lower())[:FILE_DA_ASSOCIARE]:
        with open(p, "rb") as f:
            inizio = f.read(1024)
        tipo = tipo_dal_contenuto(inizio)
        voce = {"nome": p.name, "byte": p.stat().st_size, "tipo": tipo, "proposta": None,
                "avviso": None if tipo else "non è un PDF né uno ZIP: non si può associare"}
        if tipo and p.stat().st_size > LIMITE_FILE:
            voce["avviso"], tipo = f"oltre {LIMITE_FILE // 2**20} MB: non si può associare", None
        if tipo:
            testo = prima_pagina_pdf(p) if tipo == "pdf" else ""
            proposta = proponi(p.name, testo, gare, cig)
            voce["proposta"] = proposta.__dict__ if proposta else None
        voci.append(voce)
    return voci


def file_da_associare(nome: str, cartella: Path = CARTELLA_DA_ASSOCIARE) -> Path:
    """Solo un nome che è nell'elenco della cartella: mai un percorso scelto da fuori."""
    presenti = {p.name: p for p in cartella.iterdir() if p.is_file()} if cartella.exists() else {}
    if nome not in presenti:
        raise FileRifiutato("file non trovato in dati/da_associare")
    return presenti[nome]


def sposta_in_associati(percorso: Path, id_fonte: str) -> Path:
    """Il file associato non si cancella: va in dati/da_associare/associati/ con il numero della gara davanti."""
    dest_dir = percorso.parent / "associati"
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / nome_sicuro(f"{id_fonte}_{percorso.name}")
    n = 2
    while dest.exists():
        dest = dest_dir / nome_sicuro(f"{id_fonte}_{n}_{percorso.name}")
        n += 1
    shutil.move(str(percorso), str(dest))
    return dest
