"""Raccoglitore nel giro (giro.ps1, passo 'raccoglitore', dopo la ricerca e prima della coda delle schede).

  python -m gare.raccoglitore                 raccoglie i documenti delle gare che hanno passato il triage
  python -m gare.raccoglitore --solo ID ...    solo queste gare (id_fonte), es. le gare di prova
  python -m gare.raccoglitore --elenco         mostra le ultime raccolte

In demo non scarica niente.
"""
import argparse
import sys
import time

DURATA_MASSIMA_MINUTI = 30


def main():
    a = argparse.ArgumentParser(description="Raccoglitore dei documenti di gara (solo pagine pubbliche)")
    a.add_argument("--solo", nargs="+", metavar="ID_FONTE")
    a.add_argument("--elenco", action="store_true")
    a.add_argument("--senza-coda", action="store_true", help="registra l'esito senza mettere in coda le schede")
    args = a.parse_args()

    from dotenv import load_dotenv

    from gare import demo
    from gare.percorsi import CARTELLA_PROGETTO

    load_dotenv(CARTELLA_PROGETTO / ".env")
    if demo.attiva():
        print("Demo: il Raccoglitore non scarica niente.")
        return

    from gare.db import DatabaseNonDisponibile, applica_migrazioni, connetti
    from gare.raccoglitore import archivio
    from gare.raccoglitore.raccolta import raccogli
    from gare.raccoglitore.rete import Rete

    try:
        with connetti() as conn:
            applica_migrazioni(conn)
            if args.elenco:
                for r in archivio.leggi_raccolte(conn, 30):
                    print(f"- {r['id_fonte']} [{r['piattaforma']}] {r['stato']}: {r['motivo']}")
                return
            if not args.solo and not args.senza_coda:          # compito 15: raccolte di prova mai messe in coda
                for id_fonte, cosa in archivio.accoda_raccolte_senza_coda(conn):
                    print(f"- {id_fonte} (già raccolta): {cosa}", flush=True)
            gare = archivio.gare_indicate(conn, args.solo) if args.solo else archivio.candidate(conn)
            if not args.solo:                                  # compito 15: gare a mano da ritentare (con un tetto)
                gia = {g["bando_id"] for g in gare}
                gare += [g for g in archivio.da_ritentare(conn) if g["bando_id"] not in gia]
            if not gare:
                print("Nessuna gara da raccogliere.")
                return
            rete, inizio, conti = Rete(), time.monotonic(), {}
            for g in gare:
                if time.monotonic() - inizio > DURATA_MASSIMA_MINUTI * 60:
                    print(f"Tempo massimo ({DURATA_MASSIMA_MINUTI} minuti): le altre al prossimo giro.")
                    break
                t0 = time.monotonic()
                esito = raccogli(g["id_fonte"], g["link"], rete)
                secondi = time.monotonic() - t0
                coda = archivio.salva(conn, g["bando_id"], esito, accoda=not args.senza_coda)
                conti[esito.stato] = conti.get(esito.stato, 0) + 1
                print(f"- {g['id_fonte']} [{esito.piattaforma}] {esito.stato}: {esito.motivo}"
                      + (f" · ritentata ({g['ritento']})" if g.get("ritento") else "")
                      + (" · scheda in coda" if coda else ""), flush=True)
                print(f"    {secondi:.0f} s · {len(esito.file)} file · {rete.scaricati / 2**20:.1f} MB · link: {esito.link}")
                for f in esito.file:
                    print(f"    · {f['nome']} ({f['byte'] // 1024} KB, PDF, {f['ruolo']}) da {f['origine'][:100]}")
                for avviso in esito.avvisi[:5]:
                    print(f"    {avviso}")
            print("Fatto: " + ", ".join(f"{n} {s}" for s, n in sorted(conti.items())))
    except DatabaseNonDisponibile as e:
        sys.exit(f"ERRORE: {e}")


if __name__ == "__main__":
    main()
