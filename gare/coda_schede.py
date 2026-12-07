"""Coda delle schede del disciplinare, pensata per il piano gratuito (compito 6).

Uso:
  python -m gare.coda_schede                          elabora la coda (al massimo circa un'ora)
  python -m gare.coda_schede --aggiungi <id> a.pdf …   carica i PDF e mette in coda, senza chiamare le API
  python -m gare.coda_schede --rifai <id>              rimette in coda l'ultima scheda (es. di qualità ridotta)
  python -m gare.coda_schede --elenco                  mostra la coda e le richieste usate oggi per modello

Regole (decisione di progetto: nessuna spesa):
- prima i modelli principali (Flash: 3.6, poi 3.8), una richiesta per scheda e per modello a ogni giro;
- se tutti danno 503 ("high demand"), attese lunghe tra i giri (5, 10, 20 minuti) per al massimo un'ora;
- su 429 (quota) quel modello si ferma per il resto della giornata;
- piano gratuito: nei giri mai oltre il 75% delle richieste al giorno del modello (le azioni manuali fino al 100%) (15 su 20 per i Flash), dai limiti veri di
  prezzi_modelli.toml (15 se non verificati), contando anche i 503 (Google li conta); il giorno della quota comincia a
  mezzanotte del Pacifico (le 09:00 in Italia). Raggiunto il limite la coda si ferma e riprende al giro dopo;
- piano a pagamento: niente limite prudente sulle richieste, frenano i tetti in euro (scheda.py) e i 429 di Google;
- a ogni giro e per ogni modello UNA scheda "sonda" (la più vicina alla scadenza, poi la più piccola): se va,
  le altre una alla volta fino al primo 503; se la sonda dà 503 si passa all'altro Flash, poi si attende
  (un giro a vuoto costa 2 richieste invece di una per scheda e modello);
- alla fine, per chi non ha ancora nessuna scheda, il modello di ripiego (Flash Lite): la scheda è marcata
  "qualità ridotta" e la richiesta RESTA in coda finché non arriva quella Flash;
- una scheda di qualità piena sostituisce quella ridotta per gli stessi documenti.
"""
import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

PRINCIPALI = ["gemini-3.6-flash", "gemini-3.8-flash"]
RIPIEGO = ["gemini-3.5-flash-lite"]
ATTESE_MINUTI = [5, 10, 20]
DURATA_MASSIMA_MINUTI = 60
TETTO_RPD = 15                  # piano gratuito, limiti del modello non verificati
QUOTA_RPD = 0.75                # piano gratuito: margine sui limiti veri (Google conta anche le richieste fallite)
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
    piano: str = "gratuito"                 # 'gratuito' | 'pagamento' (impostazioni)
    limiti_rpd: dict[str, int | None] = field(default_factory=dict)   # richieste al giorno vere, per modello

    def tetto(self, modello: str, quota: float = QUOTA_RPD) -> int | None:
        """Richieste al giorno oltre le quali il modello non si usa più oggi. None = nessun limite (a pagamento).
        quota: 75% per i giri automatici; le azioni manuali arrivano al 100% (decisione di Paolo, 05/12/2026)."""
        if self.piano != "gratuito":
            return None
        vero = self.limiti_rpd.get(modello)
        return self.tetto_rpd if vero is None else int(vero * quota)

    @classmethod
    def da_env(cls, piano: str = "gratuito") -> "Piano":
        p = cls(piano=piano)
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
    limiti: list[str] = field(default_factory=list)     # modelli fermati dai limiti del piano (o da un 429)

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
        tetto = piano.tetto(modello)
        if tetto is not None and (usate := richieste_oggi(modello)) >= tetto:
            r.log(f"  {modello}: limite del piano gratuito raggiunto ({usate} richieste oggi, massimo {tetto}): "
                  "non lo uso, la coda riprende al prossimo giro")
            esauriti.add(modello)
            r.limiti.append(modello)
            return False
        return True

    def ordine(e):  # scadenza più vicina, a parità la scheda più piccola (meno token)
        return (e.get("scadenza") or date.max, e.get("caratteri") or 0, e["id_fonte"])

    def una(elemento, modello: str, qualita: str) -> Tentativo:
        """Una richiesta. 'ok' chiude (qualità piena) o aggiorna (ridotta: l'elemento resta in coda per il Flash)."""
        try:
            t = prova(elemento, modello, qualita)
        except Exception as e:  # una scheda difettosa non deve fermare tutta la coda
            t = Tentativo("errore", f"{type(e).__name__}: {e}")
        aggiorna(elemento, tentativo=True, errore=None if t.esito == "ok" else t.messaggio[:500])
        if t.esito == "ok":
            if qualita == "piena":
                aggiorna(elemento, stato="fatta", qualita="piena", scheda_id=t.scheda_id)
                r.piene.append(elemento["id_fonte"])
            else:
                aggiorna(elemento, qualita="ridotta", scheda_id=t.scheda_id)  # resta in coda: l'obiettivo è il Flash
                elemento["qualita"] = "ridotta"
                r.ridotte.append(elemento["id_fonte"])
            r.log(f"  {elemento['id_fonte']}: scheda di qualità {qualita} con {modello}")
        else:
            r.log(f"  {elemento['id_fonte']}: {modello} → {t.esito} {t.messaggio[:120]}")
            if t.esito == "429":
                esauriti.add(modello)  # quota dell'account: inutile insistere oggi
                r.limiti.append(modello)
                r.log(f"  {modello}: limite di Google raggiunto (429): la coda riprende al prossimo giro")
        return t

    def giro_con_sonda(modelli: list[str], qualita: str, candidati: list[dict]) -> set[int]:
        """Per ogni modello: UNA scheda sonda (la più urgente); se va, le altre una alla volta fino al primo 503.
        Se la sonda dà 503, si passa al modello successivo. Restituisce gli id riusciti."""
        riusciti: set[int] = set()
        for modello in modelli:
            restanti = [e for e in sorted(candidati, key=ordine)
                        if e["id"] not in riusciti and (e["id"], modello) not in scartati]
            if not restanti:
                break
            if not disponibile(modello):
                continue
            for i, elemento in enumerate(restanti):
                if not disponibile(modello):
                    break
                t = una(elemento, modello, qualita)
                if t.esito == "ok":
                    riusciti.add(elemento["id"])
                    continue
                if t.esito == "errore":
                    scartati.add((elemento["id"], modello))  # errore della scheda con questo modello: non fa più da sonda
                    continue
                break  # 503 o 429: inutile insistere con questo modello in questo giro
        return riusciti

    scartati: set[tuple[int, str]] = set()

    # 1) modelli principali, con una sonda per giro e attese lunghe
    attese = list(piano.attese_minuti)
    giro = 1
    while da_fare:
        r.log(f"Giro {giro} con i modelli principali ({', '.join(piano.principali)}): {len(da_fare)} schede")
        fatti = giro_con_sonda(piano.principali, "piena", da_fare)
        da_fare = [e for e in da_fare if e["id"] not in fatti]
        utili = [e for e in da_fare if any((e["id"], m) not in scartati for m in piano.principali)]
        if not utili or not attese or not any(m not in esauriti for m in piano.principali):
            break
        attesa = attese.pop(0)
        if (adesso() - inizio) + attesa * 60 > piano.durata_massima_minuti * 60:
            break
        r.log(f"Attendo {attesa} minuti (modelli sovraccarichi), poi riprovo")
        dormi(attesa * 60)
        giro += 1

    # 2) ripiego solo per chi non ha ancora nessuna scheda: qualità ridotta, l'elemento resta in coda per il Flash
    senza_scheda = [e for e in da_fare if e.get("qualita") != "ridotta"]
    if senza_scheda and piano.ripiego:
        r.log(f"Ripiego ({', '.join(piano.ripiego)}) per {len(senza_scheda)} schede: qualità ridotta")
        giro_con_sonda(piano.ripiego, "ridotta", senza_scheda)
    r.restano = [e["id_fonte"] for e in da_fare]
    if r.restano:
        r.log(f"Restano in coda per il Flash: {', '.join(r.restano)} (si riprova alla prossima esecuzione)")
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
    from gare.costi import limiti_gratuiti
    piano = Piano.da_env(impostazioni.carica().piano)
    piano.limiti_rpd = {m: limiti_gratuiti(m).richieste_al_giorno for m in piano.principali + piano.ripiego}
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
                    tetto = piano.tetto(m)
                    print(f"  {m}: {archivio.richieste_dal(m, inizio_quota)} richieste oggi (dalle {inizio_quota:%H:%M})"
                          + (f", massimo {tetto}" if tetto is not None else ""))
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
                        profilo_hardware=impostazioni.carica().profilo_hardware, tetti=tetti,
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
                    esito.scheda_id = esito.scheda_id or t.scheda_id
                    file_collaudo(esito.nome_file).write_text(
                        in_markdown(esito, archivio.titolo_bando(esito.bando_id)), encoding="utf-8")
                return t

            def aggiorna(elemento, **campi):
                archivio.aggiorna_coda(elemento["id"], **campi)

            r = elabora(elementi, prova, lambda m: archivio.richieste_dal(m, inizio_quota), piano, aggiorna)
            print(f"\nFatto: {len(r.piene)} in qualità piena, {len(r.ridotte)} ridotte, {len(r.restano)} ancora in coda.")
            if r.limiti and r.restano:
                print(f"Coda ferma per i limiti del piano ({', '.join(dict.fromkeys(r.limiti))}): riprende al prossimo giro.")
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
