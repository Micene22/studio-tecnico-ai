"""Requisiti dello studio contro quelli di una gara, da terminale: esiti per lotto e (a richiesta) sintesi via API.

Uso:
  python -m gare.valuta_requisiti <id_fonte> [--profilo file.toml] [--sintesi] [--modello gemini-3.6-flash]

Serve una scheda del disciplinare scheda_v2 nel database (python -m gare.scheda ...). Gli esiti li calcola il codice;
--sintesi fa UNA chiamata alle API (compito SINTESI del router) e la registra in chiamate_api.
Scrive anche collaudo/requisiti_<id>.md.
"""
import argparse
import hashlib
import os
import sys
import time
from pathlib import Path

from gare.percorsi import CARTELLA_COLLAUDO, file_collaudo
from gare.curriculum import Curriculum
from gare.requisiti import DA_VERIFICARE, NON_SODDISFATTO, SODDISFATTO, EsitoLotto, Equivalenze, _euro, confronta
from gare.scheda_gara import SchedaGara

CARTELLA_PROGETTO = Path(__file__).parent.parent
PROFILO_ESEMPIO = CARTELLA_PROGETTO / "profilo_studio.example.toml"      # unico file di esempio (compito 16)
from gare.scheda import VERSIONI_CON_LOTTI  # noqa: E402
SEGNI = {SODDISFATTO: "🟢", NON_SODDISFATTO: "🔴", DA_VERIFICARE: "🟡"}


def profilo_predefinito() -> Path:
    """Il curriculum per i requisiti: demo → studio della demo; profilo_studio.toml valido (con il curriculum) → quello;
    altrimenti l'unico file di esempio, profilo_studio.example.toml (lo stesso che vale per la ricerca)."""
    from gare import demo
    if demo.attiva():
        return demo.PROFILO_DEMO
    vero = CARTELLA_PROGETTO / "profilo_studio.toml"
    return vero if errore_profilo(vero) is None else PROFILO_ESEMPIO


def errore_profilo(percorso: Path) -> str | None:
    """None se il file è un profilo completo (ricerca e curriculum con almeno un servizio), altrimenti il perché."""
    from gare.curriculum import Curriculum
    from gare.modelli import ProfiloStudio
    if not percorso.exists():
        return "il profilo dello studio non è ancora stato inserito"
    try:
        ProfiloStudio.da_file(percorso)
        cv = Curriculum.da_file(percorso)
    except Exception as e:                       # toml rovinato o campi non validi
        return f"profilo non valido: {str(e)[:200]}"
    if not cv.servizi:
        return "il profilo non ha ancora il curriculum (servizi svolti)"
    return None


def curriculum_di_esempio() -> bool:
    """Compito 16: gli esiti dei requisiti vengono dal curriculum fittizio (avviso fisso in Bacheca e nel fascicolo)."""
    from gare import demo
    return not demo.attiva() and profilo_predefinito() == PROFILO_ESEMPIO


def profilo_fittizio(percorso: Path) -> bool:
    """Curriculum inventato (demo o esempio): solo questi possono andare alle API (sintesi)."""
    from gare import demo
    fittizi = {demo.PROFILO_DEMO.resolve(), PROFILO_ESEMPIO.resolve(), (CARTELLA_COLLAUDO / "profilo_demo_studio.toml").resolve()}
    return Path(percorso).resolve() in fittizi


def impronta_file(percorso: Path) -> str:
    return hashlib.sha256(percorso.read_bytes()).hexdigest()[:16]


def _intero(v) -> str:
    """5.0 -> "5"; None -> ""."""
    return "" if v is None else (f"{v:g}" if isinstance(v, float) else str(v))


def in_markdown(id_fonte: str, titolo: str, profilo: str, esiti: list[EsitoLotto], sintesi=None) -> str:
    r = [f"# Requisiti – {id_fonte}", "", titolo, "", f"Profilo: {profilo}", ""]
    if sintesi is not None:
        if sintesi.stato == "ok":
            r += ["## Sintesi", "", sintesi.testo, ""]
        elif sintesi.stato == "scartata":
            r += ["## Sintesi SCARTATA", "",
                  f"Numeri non presenti negli esiti: {', '.join(sintesi.numeri_non_trovati)}. Valgono gli esiti qui sotto.", "",
                  f"> {sintesi.testo}", ""]
        else:
            r += [f"## Sintesi non disponibile: {sintesi.errore}", ""]
    for e in esiti:
        r += [f"## {'Lotto ' + e.lotto if e.lotto else 'Gara'}: {e.testo}", ""]
        r += [f"- {c}" for c in e.condizioni]
        r += ["", "| | requisito | richiesto | studio | mancante | dettaglio |", "|---|---|---|---|---|---|"]
        for x in e.esiti:
            dettaglio = x.dettaglio + ("".join(f" · {n}" for n in x.note))
            numeri = x.requisito.startswith(("Fatturato", "Servizi"))
            r.append(f"| {SEGNI[x.stato]} | {x.requisito} | {_euro(x.richiesto) if numeri else _intero(x.richiesto)} | "
                     f"{_euro(x.disponibile) if numeri else _intero(x.disponibile)} | "
                     f"{_euro(x.mancante) if numeri and x.mancante else ''} | {dettaglio.replace('|', '/')} |")
        r.append("")
        # righe del curriculum usate, per il controllo a mano senza riaprire il profilo
        usate = [(x.requisito, x.servizi_usati) for x in e.esiti if x.servizi_usati]
        if usate:
            r += ["**Righe del curriculum usate**", ""]
            for requisito, righe in usate:
                r.append(f"- {requisito}:")
                r += [f"    - {riga}" for riga in righe]
            r.append("")
    return "\n".join(r) + "\n"


def main():
    a = argparse.ArgumentParser(description="Requisiti dello studio contro quelli della gara")
    a.add_argument("id_fonte")
    a.add_argument("--profilo", default=None)
    a.add_argument("--sintesi", action="store_true", help="una chiamata alle API per la sintesi motivata")
    a.add_argument("--modello", default=None)
    args = a.parse_args()

    from gare.cruscotto_dati import leggi_schede_ultime
    from gare.db import DatabaseNonDisponibile, applica_migrazioni, connetti
    from gare.db_schede import ArchivioSchede

    percorso = Path(args.profilo) if args.profilo else profilo_predefinito()
    cv = Curriculum.da_file(percorso)
    try:
        with connetti() as conn:
            applica_migrazioni(conn)
            archivio = ArchivioSchede(conn)
            bando = archivio.bando_corrente(args.id_fonte)
            if bando is None:
                sys.exit(f"ERRORE: il bando {args.id_fonte} non è nel database")
            riga = conn.execute("SELECT id_procedura, titolo, data_pubblicazione FROM bandi WHERE id = %s",
                                (bando[0],)).fetchone()
            dati = leggi_schede_ultime(conn).get(riga[0])
            scheda_id = conn.execute(
                "SELECT s.id FROM schede_gara s JOIN bandi b ON b.id = s.bando_id WHERE b.id_procedura = %s"
                " AND s.stato = 'completa' AND s.versione_prompt = ANY(%s) ORDER BY s.id DESC LIMIT 1",
                (riga[0], list(VERSIONI_CON_LOTTI))).fetchone()
            if dati is None or dati["versione_prompt"] not in VERSIONI_CON_LOTTI or scheda_id is None:
                sys.exit(f"ERRORE: serve una scheda con i requisiti per lotto ({', '.join(VERSIONI_CON_LOTTI)}) "
                         f"per {args.id_fonte} (python -m gare.scheda ...)")
            anno = riga[2].year if riga[2] else time.localtime().tm_year
            esiti = confronta(SchedaGara.model_validate(dati["scheda"]), cv, anno, Equivalenze.da_file(),
                              qualita=dati.get("qualita") or "piena")

            sintesi = None
            if args.sintesi:
                sintesi = fai_sintesi(conn, archivio, args, riga[1], esiti, scheda_id[0], percorso, bando[0])
    except DatabaseNonDisponibile as e:
        sys.exit(f"ERRORE database: {e}")

    testo = in_markdown(bando[1], riga[1], percorso.name, esiti, sintesi)
    uscita = file_collaudo(f"requisiti_{bando[1]}.md")
    uscita.write_text(testo, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # console Windows (cp1252) e simboli 🟢🟡🔴
    print(testo)
    print(f"Salvato in {uscita}")


def fai_sintesi(conn, archivio, args, titolo, esiti, scheda_id, percorso, bando_id):
    from gare import impostazioni
    from gare.costi import Tetti, costo_usd, prezzo_modello
    from gare.llm_api import ClientGemini, ConfigGemini, ErroreAPI
    from gare.router_llm import Compito, Dove, scegli
    from gare.sintesi import VERSIONE_PROMPT, EsitoSintesi, scrivi_sintesi

    if not profilo_fittizio(percorso):     # compito 16: il curriculum vero non va mai alle API esterne
        return EsitoSintesi("errore", errore="sintesi disattivata con il profilo vero dello studio: manderebbe a Gemini "
                                             "dati del curriculum (fatturato, servizi). Decisione in attesa.")
    if scegli(Compito.SINTESI, impostazioni.carica().profilo_hardware) != Dove.API:
        return EsitoSintesi("errore", errore="la sintesi in locale non è supportata con questo profilo hardware")
    try:
        config = ConfigGemini.da_env()
    except ErroreAPI as e:
        return EsitoSintesi("errore", errore=str(e))
    if args.modello:
        config.modello = args.modello
    tetti = Tetti.da_impostazioni(impostazioni.carica())
    client = ClientGemini(config, attese=())  # una sola chiamata: la quota giornaliera è piccola
    inizio = time.perf_counter()
    esito = scrivi_sintesi(client, titolo, esiti)
    secondi = round(time.perf_counter() - inizio, 2)
    try:
        usd = costo_usd(prezzo_modello(esito.modello or config.modello), esito.token_ingresso,
                        esito.token_uscita + esito.token_ragionamento)
    except Exception:
        usd = 0.0
    chiamata_id = archivio.registra_chiamata("sintesi", esito.modello or config.modello, VERSIONE_PROMPT, bando_id,
                                             esito.token_ingresso, esito.token_uscita, esito.token_ragionamento, usd,
                                             tetti, secondi, "errore" if esito.stato == "errore" else "ok",
                                             esito.errore or None)
    conn.execute(
        "INSERT INTO sintesi_requisiti (scheda_id, profilo, impronta_profilo, stato, testo, numeri_non_trovati, errore,"
        " modello, versione_prompt, chiamata_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (scheda_id, percorso.name, impronta_file(percorso), esito.stato, esito.testo, esito.numeri_non_trovati,
         esito.errore or None, esito.modello or config.modello, VERSIONE_PROMPT, chiamata_id))
    return esito


if __name__ == "__main__":
    main()
