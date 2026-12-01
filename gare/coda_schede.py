"""Coda delle schede del disciplinare, pensata per il piano gratuito (compito 6).

Uso:
  python -m gare.coda_schede                          elabora la coda (al massimo circa un'ora)
  python -m gare.coda_schede --aggiungi <id> a.pdf …   carica i PDF e mette in coda, senza chiamare le API
  python -m gare.coda_schede --rifai <id>              rimette in coda l'ultima scheda (es. di qualità ridotta)
  python -m gare.coda_schede --elenco                  mostra la coda e le richieste usate oggi per modello

Regole (decisione di Paolo: nessuna spesa):
- prima i modelli principali (Flash: 3.6, poi 3.8), una richiesta per scheda e per modello a ogni giro;
- se tutti danno 503 ("high demand"), attese lunghe tra i giri (5, 10, 20 minuti) per al massimo un'ora;
- su 429 (quota) quel modello si ferma per il resto della giornata;
- mai oltre 15 richieste su 20 al giorno per modello, contando anche i 503 (Google li conta);
  il giorno della quota comincia a mezzanotte del Pacifico (le 09:00 in Italia);
- alla fine, per quello che resta, il modello di ripiego (Flash Lite): la scheda è marcata "qualità ridotta";
- una scheda di qualità piena sostituisce quella ridotta per gli stessi documenti.
"""
import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PRINCIPALI = ["gemini-3.6-flash", "gemini-3.8-flash"]
RIPIEGO = ["gemini-3.5-flash-lite"]
ATTESE_MINUTI = [5, 10, 20]
DURATA_MASSIMA_MINUTI = 60
TETTO_RPD = 15
PACIFICO = ZoneInfo("America/Los_Angeles")


def inizio_giorno_quota(ora: datetime | None = None) -> datetime:
    """Le richieste al giorno di Google si azzerano a mezzanotte ora del Pacifico."""
    ora = (ora or datetime.now(PACIFICO)).astimezone(PACIFICO)
    return ora.replace(hour=0, minute=0, second=0, microsecond=0)


@dataclass
class Piano:
    principali: list[str] = field(default_factory=lambda: list(PRINCIPALI))
    ripiego: list[str] = field(default_factory=lambda: list(RIPIEGO))
    attese_minuti: list[int] = field(default_factory=lambda: list(ATTESE_MINUTI))
    durata_massima_minuti: int = DURATA_MASSIMA_MINUTI
    tetto_rpd: int = TETTO_RPD

    @classmethod
    def da_env(cls) -> "Piano":
        p = cls()
        if v := os.getenv("CODA_MODELLI_PRINCIPALI"):
            p.principali = [m.strip() for m in v.split(",") if m.strip()]
        if (v := os.getenv("CODA_MODELLI_RIPIEGO")) is not None:
            p.ripiego = [m.strip() for m in v.split(",") if m.strip()]
        return p


@dataclass
class Tentativo:
    esito: str          # 'ok' | '503' | '429' | 'errore'
    messaggio: str = ""
    scheda_id: int | None = None


@dataclass
class Resoconto:
    righe: list[str] = field(default_factory=list)
    piene: list[str] = field(default_factory=list)
    ridotte: list[str] = field(default_factory=list)
    restano: list[str] = field(default_factory=list)

    def log(self, testo: str) -> None:
        self.righe.append(testo)
        print(testo, flush=True)


def elabora(elementi: list[dict], prova, richieste_oggi, piano: Piano, aggiorna=lambda *a, **k: None,
            dormi=time.sleep, adesso=time.monotonic) -> Resoconto:
    """Logica della coda, senza rete né database.

    prova(elemento, modello, qualita) -> Tentativo; richieste_oggi(modello) -> int (già usate oggi);
    aggiorna(elemento, **campi) salva lo stato. Funzione pura rispetto al tempo: dormi/adesso si iniettano.
    """
    r = Resoconto()
    da_fare = list(elementi)
    esauriti: set[str] = set()
    inizio = adesso()

    def disponibile(modello: str) -> bool:
        if modello in esauriti:
            return False
        if richieste_oggi(modello) >= piano.tetto_rpd:
            r.log(f"  {modello}: già {piano.tetto_rpd} richieste oggi (tetto prudente su 20), non lo uso")
            esauriti.add(modello)
            return False
        return True

    def tenta(elemento, modelli: list[str], qualita: str) -> bool:
        for modello in modelli:
            if not disponibile(modello):
                continue
            try:
                t = prova(elemento, modello, qualita)
            except Exception as e:  # una scheda difettosa non deve fermare tutta la coda
                t = Tentativo("errore", f"{type(e).__name__}: {e}")
            aggiorna(elemento, tentativo=True, errore=None if t.esito == "ok" else t.messaggio[:500])
            if t.esito == "ok":
                aggiorna(elemento, stato="fatta", qualita=qualita, scheda_id=t.scheda_id)
                (r.piene if qualita == "piena" else r.ridotte).append(elemento["id_fonte"])
                r.log(f"  {elemento['id_fonte']}: scheda {'di qualità ' + qualita} con {modello}")
                return True
            r.log(f"  {elemento['id_fonte']}: {modello} → {t.esito} {t.messaggio[:120]}")
            if t.esito == "429":
                esauriti.add(modello)  # quota dell'account: inutile insistere oggi
        return False

    # 1) modelli principali, con attese lunghe tra un giro e l'altro
    attese = list(piano.attese_minuti)
    giro = 1
    while da_fare:
        r.log(f"Giro {giro} con i modelli principali ({', '.join(piano.principali)}): {len(da_fare)} schede")
        da_fare = [e for e in da_fare if not tenta(e, piano.principali, "piena")]
        if not da_fare or not attese or not any(m not in esauriti for m in piano.principali):
            break
        attesa = attese.pop(0)
        if (adesso() - inizio) + attesa * 60 > piano.durata_massima_minuti * 60:
            break
        r.log(f"Attendo {attesa} minuti (modelli sovraccarichi), poi riprovo")
        dormi(attesa * 60)
        giro += 1

    # 2) ripiego per quello che resta: qualità ridotta, marcata
    if da_fare and piano.ripiego:
        r.log(f"Ripiego ({', '.join(piano.ripiego)}) per {len(da_fare)} schede: qualità ridotta")
        da_fare = [e for e in da_fare if not tenta(e, piano.ripiego, "ridotta")]
    r.restano = [e["id_fonte"] for e in da_fare]
    if r.restano:
        r.log(f"Restano in coda: {', '.join(r.restano)} (si riprova alla prossima esecuzione)")
    return r


# ---------------------------------------------------------------- collegamento con Gemini e database

def classifica(esito) -> Tentativo:
    """EsitoScheda -> Tentativo ('ok' anche se la scheda c'era già per quei documenti e quel modello)."""
    if esito.stato in ("completa", "gia_presente"):
        return Tentativo("ok", esito.messaggio)
    m = esito.messaggio or ""
    if "HTTP 503" in m or "HTTP 500" in m or "HTTP 502" in m or "HTTP 504" in m:
        return Tentativo("503", m)
    if "HTTP 429" in m:
        return Tentativo("429", m)
    return Tentativo("errore", m)


def main():
    a = argparse.ArgumentParser(description="Coda delle schede del disciplinare (piano gratuito)")
    a.add_argument("--aggiungi", nargs="+", metavar=("ID_FONTE", "PDF"), help="id_fonte e PDF da mettere in coda")
    a.add_argument("--rifai", metavar="ID_FONTE", help="rimette in coda l'ultima scheda con il modello principale")
    a.add_argument("--elenco", action="store_true")
    a.add_argument("--senza-attese", action="store_true", help="un solo giro, senza attese (per le prove)")
    args = a.parse_args()

    from dotenv import load_dotenv

    from gare import impostazioni
    from gare.costi import ConfigurazioneCosti, Tetti, prezzo_modello
    from gare.db import DatabaseNonDisponibile, applica_migrazioni, connetti
    from gare.db_schede import ArchivioSchede
    from gare.documenti import DocumentoNonLeggibile, leggi_pdf
    from gare.llm_api import ClientGemini, ConfigGemini, ErroreAPI
    from gare.percorsi import CARTELLA_PROGETTO, file_collaudo
    from gare.scheda import SchedaNonPossibile, in_markdown, prepara_scheda

    load_dotenv(CARTELLA_PROGETTO / ".env")
    piano = Piano.da_env()
    if args.senza_attese:
        piano.attese_minuti = []
    try:
        with connetti() as conn:
            applica_migrazioni(conn)
            archivio = ArchivioSchede(conn)

            if args.aggiungi:
                id_fonte, pdf = args.aggiungi[0], args.aggiungi[1:]
                bando = archivio.bando_corrente(id_fonte)
                if bando is None or not pdf:
                    sys.exit(f"ERRORE: servono un bando nel database e almeno un PDF ({id_fonte})")
                documenti = [leggi_pdf(f, lettera=chr(ord("A") + i)) for i, f in enumerate(pdf)]
                with archivio.transazione():
                    ids = [archivio.salva_documento(bando[0], d) for d in documenti]
                    nuovo = archivio.accoda(bando[0], ids, "nuovi documenti")
                print(f"{bando[1]}: {'messo in coda' if nuovo else 'era già in coda'} ({len(ids)} documenti)")
                return

            if args.rifai:
                print(rimetti_in_coda(archivio, args.rifai))
                return

            inizio_quota = inizio_giorno_quota().astimezone()
            if args.elenco:
                for e in archivio.in_coda():
                    print(f"- {e['id_fonte']}: {e['motivo'] or 'da fare'} · tentativi {e['tentativi']}")
                for m in piano.principali + piano.ripiego:
                    print(f"  {m}: {archivio.richieste_dal(m, inizio_quota)} richieste oggi (dalle {inizio_quota:%H:%M})")
                return

            elementi = archivio.in_coda()
            if not elementi:
                print("Coda vuota.")
                return
            config = ConfigGemini.da_env()
            tetti = Tetti.da_impostazioni(impostazioni.carica())

            def prova(elemento, modello, qualita):
                config.modello = modello
                config.modelli_ripiego = []  # il ripiego lo decide la coda
                documenti = archivio.documenti_per_id(elemento["documenti_ids"])
                try:
                    esito = prepara_scheda(
                        archivio, ClientGemini(config, attese=()), elemento["id_fonte"], documenti,
                        profilo_hardware=os.getenv("PROFILO_HARDWARE", "standard"), tetti=tetti,
                        prezzo=prezzo_modello(modello), max_token_uscita=config.max_token_uscita
                        + config.budget_ragionamento, una_chiamata=True, qualita=qualita)
                except (SchedaNonPossibile, ConfigurazioneCosti) as e:
                    return Tentativo("errore", str(e))
                t = classifica(esito)
                if t.esito == "ok":
                    from gare.scheda import chiave_documenti
                    chiave = chiave_documenti(documenti)
                    t.scheda_id = archivio.ultima_scheda_id(esito.bando_id, chiave, esito.modello or modello)
                    if qualita == "piena":
                        archivio.sostituisci_ridotte(esito.bando_id, chiave)
                    file_collaudo(f"scheda_{esito.id_fonte}.md").write_text(
                        in_markdown(esito, archivio.titolo_bando(esito.bando_id)), encoding="utf-8")
                return t

            def aggiorna(elemento, **campi):
                archivio.aggiorna_coda(elemento["id"], **campi)

            r = elabora(elementi, prova, lambda m: archivio.richieste_dal(m, inizio_quota), piano, aggiorna)
            print(f"\nFatto: {len(r.piene)} in qualità piena, {len(r.ridotte)} ridotte, {len(r.restano)} ancora in coda.")
    except (DatabaseNonDisponibile, DocumentoNonLeggibile, ErroreAPI) as e:
        sys.exit(f"ERRORE: {e}")


def rimetti_in_coda(archivio, id_fonte: str) -> str:
    """Rimette in coda l'ultima scheda della gara, con gli stessi documenti (pulsante 'Rifai' del cruscotto)."""
    bando = archivio.bando_corrente(id_fonte)
    if bando is None:
        return f"{id_fonte}: bando non nel database"
    riga = archivio.conn.execute(
        "SELECT s.bando_id, s.chiave_documenti FROM schede_gara s JOIN bandi b ON b.id = s.bando_id"
        " JOIN bandi c ON c.id_procedura = b.id_procedura AND c.id = %s"
        " WHERE s.stato IN ('completa', 'da_fare') ORDER BY s.id DESC LIMIT 1", (bando[0],)).fetchone()
    if riga is None:
        return f"{id_fonte}: nessun documento caricato (usa --aggiungi)"
    ids = archivio.documenti_della_scheda(riga[0], riga[1])
    if not ids:
        return f"{id_fonte}: documenti non trovati"
    nuovo = archivio.accoda(riga[0], ids, "rifare con il modello principale")
    return f"{id_fonte}: {'messo in coda' if nuovo else 'era già in coda'}"


if __name__ == "__main__":
    main()
