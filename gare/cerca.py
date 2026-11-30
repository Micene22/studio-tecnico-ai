"""Ricerca da terminale: scarica da TED, filtra con il profilo dello studio, stampa il risultato.

Uso:  python -m gare.cerca [--giorni 7] [--profilo profilo_studio.toml] [--tutti] [--salva]

Con --salva i bandi, gli esiti del filtro e il log dell'esecuzione vanno nel database (vedi gare/db.py).
Delle rettifiche si filtra e si mostra solo l'ultima versione di ogni procedura.
"""
import argparse
import sys
from pathlib import Path

import httpx

from gare.filtro import EsitoFiltro, filtra, lotti_in_fascia
from gare.fonti import ted
from gare.modelli import Bando, ProfiloStudio, ultime_versioni
from gare.triage import Configurazione, RisultatoTriage, Valutatore, descrivi, valuta_e_salva


def euro(valore: float | None) -> str:
    if valore is None:
        return "n.d."
    return f"{valore:,.0f} €".replace(",", ".")


def descrivi_importo(b: Bando, profilo: ProfiloStudio) -> str:
    """Il totale da solo inganna quando ci sono più lotti: indico anche quelli nella fascia del profilo.

    '3 lotti, 1 in fascia: 240.000 € (totale 3.600.000 €)'
    """
    if len(b.importi_lotti) <= 1:
        return euro(b.importo_totale)
    in_fascia = lotti_in_fascia(b, profilo)
    dettaglio = f": {', '.join(euro(v) for v in in_fascia)}" if in_fascia else ""
    return f"{len(b.importi_lotti)} lotti, {len(in_fascia)} in fascia{dettaglio} (totale {euro(b.importo_totale)})"


def regione_testo(b: Bando) -> str:
    regioni, origine = b.regioni_effettive
    if not regioni:
        return "regione n.d."
    return ", ".join(regioni) + (" (sede SA)" if origine == "sede" else "")


def stampa(esiti: list[EsitoFiltro], profilo: ProfiloStudio, tutti: bool, triage: dict | None = None) -> None:
    triage = triage or {}
    for e in esiti if tutti else [e for e in esiti if e.passa]:
        b = e.bando
        segno = "✔" if e.passa else "✘"
        print(f"{segno} {b.id_fonte} | scade {b.scadenza or 'n.d.'} | {descrivi_importo(b, profilo)} | {regione_testo(b)}")
        print(f"   {b.titolo[:110]}")
        print(f"   {b.stazione_appaltante[:80]}")
        if b.rettifica_di:
            print(f"   rettifica di {b.rettifica_di}: {b.motivo_modifica[:100] or 'motivo non indicato'}")
        if not e.passa:
            print(f"   scartato: {'; '.join(e.motivi)}")
        for avviso in e.avvisi:
            print(f"   ⚠ {avviso}")
        if b.id_fonte in triage:
            print(f"   {descrivi(triage[b.id_fonte])}")
        print(f"   {b.url_avviso}\n")


def riepilogo_triage(r: RisultatoTriage) -> str:
    valutati = [e for e in r.esiti.values() if e.stato == "valutato"]
    pertinenti = sum(e.valutazione.pertinente for e in valutati)
    testo = (f"Valutazione rapida: {pertinenti} pertinenti su {len(valutati)} valutati, {r.da_valutare} da valutare"
             f" | {r.nuove} nuove ({r.secondi:.0f} s di modello), {r.gia_fatte} già fatte")
    return testo


def main():
    argomenti = argparse.ArgumentParser(description="Cerca gare su TED e le filtra con il profilo dello studio")
    argomenti.add_argument("--giorni", type=int, default=7)
    argomenti.add_argument("--profilo", default=None, help="file TOML (default: profilo_studio.toml o l'esempio)")
    argomenti.add_argument("--tutti", action="store_true", help="mostra anche i bandi scartati, con il motivo")
    argomenti.add_argument("--salva", action="store_true", help="salva bandi, esiti e log nel database")
    argomenti.add_argument("--valuta", action="store_true",
                           help="valutazione rapida con il modello locale dei bandi che passano il filtro")
    a = argomenti.parse_args()

    percorso = a.profilo or ("profilo_studio.toml" if Path("profilo_studio.toml").exists() else "profilo_studio.example.toml")
    profilo = ProfiloStudio.da_file(percorso)
    scarica = lambda: ted.cerca(profilo.cpv, giorni=a.giorni)  # noqa: E731
    filtra_correnti = lambda bandi: filtra(ultime_versioni(bandi), profilo)  # noqa: E731
    print(f"Profilo: {profilo.nome} ({percorso})")

    if not a.salva:
        bandi = scarica()
        esiti = filtra_correnti(bandi)
        print(f"TED, ultimi {a.giorni} giorni: {len(bandi)} avvisi, {len(esiti)} bandi "
              f"(rettifiche accorpate), {sum(e.passa for e in esiti)} passano il filtro")
        triage = None
        if a.valuta:
            passano = [e.bando for e in esiti if e.passa]
            triage = valuta_e_salva(None, Valutatore(Configurazione.da_env()), [(b, 0) for b in passano], None)
            print(riepilogo_triage(triage) + " (senza --salva le valutazioni non si conservano)")
        print()
        stampa(esiti, profilo, a.tutti, triage.esiti if triage else None)
        return

    import psycopg

    from gare.db import ArchivioPostgres, DatabaseNonDisponibile, applica_migrazioni, connetti, registra_ricerca

    triage = None
    try:
        with connetti() as conn:
            nuove = applica_migrazioni(conn)
            if nuove:
                print(f"Migrazioni applicate: {', '.join(nuove)}")
            archivio = ArchivioPostgres(conn)
            ricerca = registra_ricerca(archivio, scarica, filtra_correnti, "TED",
                                       {"giorni": a.giorni, "profilo": profilo.nome})
            if a.valuta:
                passano = [(e.bando, ricerca.ids[e.bando.id_fonte]) for e in ricerca.esiti if e.passa]
                triage = valuta_e_salva(archivio, Valutatore(Configurazione.da_env()), passano,
                                        ricerca.id_esecuzione)
    except DatabaseNonDisponibile as e:
        print(f"ERRORE database: {e}", file=sys.stderr)
        sys.exit(2)
    except psycopg.Error as e:
        print(f"ERRORE database: {str(e).strip().splitlines()[0] if str(e).strip() else e!r}"
              "\nBandi ed esiti si scrivono insieme: o tutti o nessuno.", file=sys.stderr)
        sys.exit(2)
    except (httpx.HTTPError, RuntimeError) as e:
        print(f"ERRORE TED: {e}\nL'errore è registrato nel log dell'esecuzione.", file=sys.stderr)
        sys.exit(3)

    c, esiti = ricerca.conteggi, ricerca.esiti
    print(f"TED, ultimi {a.giorni} giorni: {sum(e.passa for e in esiti)} bandi passano il filtro su {len(esiti)}")
    print(f"Salvati: {c.nuovi} nuovi, {c.rettifiche} rettifiche, {c.aggiornati} aggiornati, {c.invariati} invariati")
    if triage:
        print(riepilogo_triage(triage))
    print()
    stampa(esiti, profilo, a.tutti, triage.esiti if triage else None)


if __name__ == "__main__":
    main()
