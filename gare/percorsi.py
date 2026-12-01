"""Percorsi comuni. I file per il collaudo vanno SEMPRE in GestionaleING/collaudo/, da qualunque cartella si lanci."""
from pathlib import Path

CARTELLA_PROGETTO = Path(__file__).resolve().parent.parent      # CodeMVP
CARTELLA_COLLAUDO = CARTELLA_PROGETTO.parent / "collaudo"       # GestionaleING/collaudo


def file_collaudo(nome: str) -> Path:
    CARTELLA_COLLAUDO.mkdir(exist_ok=True)
    return CARTELLA_COLLAUDO / nome
