"""Collaudo della valutazione rapida: confronta il modello con il giudizio di una persona su bandi reali.

Uso:  python -m gare.collaudo_triage collaudo/triage_esempio.csv [--obiettivo 18]

File CSV (separatore ';', intestazione obbligatoria):
    id_fonte;giudizio;note
    805671-2026;no;sorveglianza sanitaria, CPV di ingegneria ma non è un servizio tecnico
giudizio: si / no (pertinente per lo studio). Le note sono facoltative.

Scarica i bandi da TED, li valuta SEMPRE (niente cache, niente database) e stampa accordi e disaccordi.
Un bando rimasto 'da valutare' conta come disaccordo.
"""
import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

from gare.fonti import ted
from gare.modelli import Bando
from gare.triage import Configurazione, EsitoTriage, Valutatore

SI = {"si", "sì", "s", "yes", "true", "1", "pertinente"}
NO = {"no", "n", "false", "0", "non pertinente"}


@dataclass
class Giudizio:
    id_fonte: str
    pertinente: bool
    note: str = ""


@dataclass
class Riga:
    giudizio: Giudizio
    bando: Bando | None
    esito: EsitoTriage | None

    @property
    def accordo(self) -> bool:
        return (self.esito is not None and self.esito.stato == "valutato"
                and self.esito.valutazione.pertinente == self.giudizio.pertinente)


def leggi_giudizi(percorso: str | Path) -> list[Giudizio]:
    giudizi = []
    with open(percorso, encoding="utf-8-sig", newline="") as f:
        for n, r in enumerate(csv.DictReader(f, delimiter=";"), start=2):
            valore = (r.get("giudizio") or "").strip().lower()
            if valore not in SI | NO:
                raise ValueError(f"{percorso}, riga {n}: giudizio '{valore}' non valido (usa si / no)")
            giudizi.append(Giudizio(r["id_fonte"].strip(), valore in SI, (r.get("note") or "").strip()))
    return giudizi


def confronta(giudizi: list[Giudizio], bandi: list[Bando], valutatore) -> list[Riga]:
    per_id = {b.id_fonte: b for b in bandi}
    trovati = [per_id[g.id_fonte] for g in giudizi if g.id_fonte in per_id]
    esiti = dict(zip((b.id_fonte for b in trovati), valutatore.valuta_tutti(trovati)))
    return [Riga(g, per_id.get(g.id_fonte), esiti.get(g.id_fonte)) for g in giudizi]


def _si_no(valore: bool) -> str:
    return "sì" if valore else "no"


def stampa_tabella(righe: list[Riga], obiettivo: int) -> int:
    """Stampa la tabella e restituisce il numero di accordi."""
    print(f"{'':2} {'bando':<12} {'Persona':<7} {'AI':<6} {'conf.':<6} {'sec.':>5}  motivo del modello / problema")
    for r in righe:
        if r.bando is None:
            ai, conf, sec, testo = "-", "-", "", "bando non trovato su TED"
        elif r.esito.stato != "valutato":
            ai, conf, sec, testo = "?", "-", f"{r.esito.secondi:.1f}", f"da valutare: {r.esito.errore}"
        else:
            v = r.esito.valutazione
            ai, conf, sec, testo = _si_no(v.pertinente), v.confidenza, f"{r.esito.secondi:.1f}", v.motivo
        segno = "✔" if r.accordo else "✘"
        print(f"{segno:2} {r.giudizio.id_fonte:<12} {_si_no(r.giudizio.pertinente):<7} {ai:<6} {conf:<6} {sec:>5}  {testo[:90]}")

    accordi = sum(r.accordo for r in righe)
    print(f"\nAccordo: {accordi}/{len(righe)} (obiettivo almeno {obiettivo}) -> {'SUPERATO' if accordi >= obiettivo else 'NON superato'}")
    disaccordi = [r for r in righe if not r.accordo]
    if disaccordi:
        print("\nDisaccordi:")
        for r in disaccordi:
            titolo = r.bando.titolo[:100] if r.bando else "(non trovato)"
            print(f"  {r.giudizio.id_fonte}: {titolo}")
            if r.giudizio.note:
                print(f"     nota della persona: {r.giudizio.note}")
    return accordi


def main():
    argomenti = argparse.ArgumentParser(description="Collaudo della valutazione rapida contro il giudizio di una persona")
    argomenti.add_argument("file", help="CSV id_fonte;giudizio;note")
    argomenti.add_argument("--obiettivo", type=int, default=18)
    a = argomenti.parse_args()

    giudizi = leggi_giudizi(a.file)
    config = Configurazione.da_env()
    print(f"Modello: {config.modello} | prompt: {config.versione_prompt} | {len(giudizi)} bandi\n")
    bandi = ted.per_numeri([g.id_fonte for g in giudizi])
    accordi = stampa_tabella(confronta(giudizi, bandi, Valutatore(config)), a.obiettivo)
    sys.exit(0 if accordi >= a.obiettivo else 1)


if __name__ == "__main__":
    main()
