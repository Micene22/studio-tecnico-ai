"""Le bozze sul disco: dati/prodotti/<id gara>/<Nome>_v<N>.docx (nella demo demo/prodotti). Mai sovrascritte: ogni
generazione è una versione nuova. Il fascicolo ZIP le prende da qui (06_Prodotti)."""
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from gare import demo
from gare.raccoglitore.file_sicuri import Cartella
from gare.redazione.contesto import Contesto
from gare.redazione.dgue import dgue
from gare.redazione.economica import garanzia_e_offerta
from gare.redazione.domanda import dichiarazioni, domanda
from gare.redazione.tecnica import struttura_tecnica


@dataclass(frozen=True)
class Tipo:
    nome: str
    file: str
    agente: str                      # chi la prepara (gare/agenti.py)
    crea: Callable[[Contesto], bytes]


TIPI: dict[str, Tipo] = {
    "domanda": Tipo("Domanda di partecipazione", "Domanda_di_partecipazione", "compilatore", domanda),
    "dichiarazioni": Tipo("Dichiarazioni integrative", "Dichiarazioni_integrative", "compilatore", dichiarazioni),
    "dgue": Tipo("DGUE, parti II-VI", "DGUE_parti_II-VI", "dgue", dgue),
    "economica": Tipo("Garanzia e offerta economica", "Garanzia_e_offerta_economica", "economica", garanzia_e_offerta),
    "tecnica": Tipo("Offerta tecnica, struttura", "Offerta_tecnica_struttura", "tecnica", struttura_tecnica),
}


class BozzaNonPossibile(ValueError):
    pass


def radice() -> Path:
    from gare.fascicolo_zip import CARTELLA_PRODOTTI
    return demo.PRODOTTI_DEMO if demo.attiva() else CARTELLA_PRODOTTI


def cartella(id_fonte: str, base: Path | None = None) -> Path:
    return Cartella(id_fonte, base or radice()).percorso


def elenco(id_fonte: str, base: Path | None = None) -> list[dict]:
    """Le bozze della gara, l'ultima versione per prima."""
    d = cartella(id_fonte, base)
    uscita = []
    for chiave, t in TIPI.items():
        for p in d.glob(f"{t.file}_v*.docx") if d.is_dir() else []:
            if m := re.fullmatch(rf"{re.escape(t.file)}_v(\d+)\.docx", p.name):
                st = p.stat()
                uscita.append({"tipo": chiave, "nome": t.nome, "file": p.name, "versione": int(m[1]), "byte": st.st_size,
                               "creato": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
    ordine = list(TIPI)
    return sorted(uscita, key=lambda x: (ordine.index(x["tipo"]), -x["versione"]))


def percorso_file(id_fonte: str, file: str, base: Path | None = None) -> Path:
    """Solo un file dell'elenco: il nome che arriva dalla rete non diventa mai un percorso."""
    if file not in {x["file"] for x in elenco(id_fonte, base)}:
        raise BozzaNonPossibile("Bozza non trovata")
    return cartella(id_fonte, base) / file


def crea(c: Contesto, tipi: list[str] | None = None, base: Path | None = None) -> list[str]:
    """Prepara le bozze (tutte, o i tipi indicati) e restituisce i nomi dei file nuovi. Prima le compone tutte in
    memoria: se una non riesce non resta niente a metà."""
    scelti = list(tipi or TIPI)
    if sconosciuti := [t for t in scelti if t not in TIPI]:
        raise BozzaNonPossibile(f"bozza sconosciuta: {', '.join(map(str, sconosciuti))[:80]}")
    if not c.scheda:
        raise BozzaNonPossibile("Serve la scheda del disciplinare")
    pronte = [(TIPI[t], TIPI[t].crea(c)) for t in scelti]
    d = cartella(c.gara["id_fonte"], base)
    d.mkdir(parents=True, exist_ok=True)
    presenti = elenco(c.gara["id_fonte"], base)
    nuovi = []
    for t, dati in pronte:
        n = max((x["versione"] for x in presenti if x["nome"] == t.nome), default=0) + 1
        while True:
            p = d / f"{t.file}_v{n}.docx"
            try:
                with open(p, "xb") as f:             # «x»: se il file c'è già non lo tocca
                    f.write(dati)
                break
            except FileExistsError:
                n += 1
        nuovi.append(p.name)
    return nuovi


def partecipate(gare: list, decisioni: dict) -> list:
    return [g for g in gare if (d := decisioni.get(g.id_procedura)) is not None and d.decisione == "partecipo"]


def riassunto(gare: list, decisioni: dict, schede: dict, base: Path | None = None) -> dict:
    """Per l'edificio e gli agenti: quante gare con «Partecipo», quante bozze, quante gare aspettano (per agente)."""
    r = {"gare": 0, "senza_scheda": 0, "bozze": 0, "ultima": None,
         "agenti": {t.agente: {"mancano": 0, "bozze": 0, "ultima": None} for t in TIPI.values()}}
    for g in partecipate(gare, decisioni):
        r["gare"] += 1
        fatte = elenco(g.id_fonte, base)
        for x in fatte:
            a = r["agenti"][TIPI[x["tipo"]].agente]
            r["bozze"] += 1
            a["bozze"] += 1
            a["ultima"] = max(filter(None, (a["ultima"], x)), key=lambda y: y["creato"])
        if g.id_procedura not in schede:
            r["senza_scheda"] += 1
            continue
        for agente, a in r["agenti"].items():
            a["mancano"] += any(t.agente == agente and k not in {x["tipo"] for x in fatte} for k, t in TIPI.items())
    return r
