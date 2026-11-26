"""Ricerca da terminale: scarica da TED, filtra con il profilo dello studio, stampa il risultato.

Uso:  python -m gare.cerca [--giorni 7] [--profilo profilo_studio.toml] [--tutti]
"""
import argparse
from pathlib import Path

from gare.filtro import filtra
from gare.fonti import ted
from gare.modelli import ProfiloStudio


def euro(valore: float | None) -> str:
    if valore is None:
        return "n.d."
    return f"{valore:,.0f} €".replace(",", ".")


def main():
    argomenti = argparse.ArgumentParser(description="Cerca gare su TED e le filtra con il profilo dello studio")
    argomenti.add_argument("--giorni", type=int, default=7)
    argomenti.add_argument("--profilo", default=None, help="file TOML (default: profilo_studio.toml o l'esempio)")
    argomenti.add_argument("--tutti", action="store_true", help="mostra anche i bandi scartati, con il motivo")
    a = argomenti.parse_args()

    percorso = a.profilo or ("profilo_studio.toml" if Path("profilo_studio.toml").exists() else "profilo_studio.example.toml")
    profilo = ProfiloStudio.da_file(percorso)

    bandi = ted.cerca(profilo.cpv, giorni=a.giorni)
    esiti = filtra(bandi, profilo)
    passano = [e for e in esiti if e.passa]
    print(f"Profilo: {profilo.nome} ({percorso})")
    print(f"TED, ultimi {a.giorni} giorni: {len(bandi)} bandi, {len(passano)} passano il filtro\n")

    for e in esiti if a.tutti else passano:
        b = e.bando
        segno = "✔" if e.passa else "✘"
        print(f"{segno} {b.id_fonte} | scade {b.scadenza or 'n.d.'} | {euro(b.importo_totale)} | {', '.join(b.regioni) or 'Italia'}")
        print(f"   {b.titolo[:110]}")
        print(f"   {b.stazione_appaltante[:80]}")
        if not e.passa:
            print(f"   scartato: {'; '.join(e.motivi)}")
        print(f"   {b.url_avviso}\n")


if __name__ == "__main__":
    main()
