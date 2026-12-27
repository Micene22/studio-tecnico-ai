"""Dati demo stabili (compito 8): una dozzina di gare TED reali, le schede Flash, le sintesi e alcune decisioni.

    python -m gare.carica_demo              crea (o ricrea) lo schema "demo" e lo riempie da demo/dati_demo.json
    python -m gare.carica_demo --esporta    rigenera demo/dati_demo.json dallo schema "public" (dati veri)

Il caricamento non legge "public" e non chiama né Gemini né TED: basta un database Postgres vuoto (anche un
altro progetto Supabase) con DATABASE_URL e DB_PASSWORD nel .env. Le gare TED sono avvisi pubblici; il profilo
è quello di uno studio fittizio; le decisioni sono di esempio (chi = "Demo"). Non si esportano i testi dei PDF.
"""
import argparse
import json
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from gare.db import applica_migrazioni, connetti
from gare.demo import DOCUMENTI_DEMO, FILE_DATI, PROFILO_DEMO, SCHEMA_DEMO

DATA_DEMO = "2026-12-01"
# gare della demo (id_fonte; si prendono tutte le versioni della procedura)
GARE = [
    # passano il filtro del profilo
    "826901-2026", "772800-2026", "784663-2026", "825951-2026", "813274-2026", "795337-2026", "795324-2026",
    "825318-2026",
    # hanno la scheda del disciplinare con i requisiti (gemini-3.6-flash, qualità piena)
    "766723-2026", "771601-2026",
    # scartate dal filtro, per mostrare il motivo
    "758845-2026", "790939-2026", "812533-2026",
]
DECISIONI = [  # (id_fonte, decisione, motivo_scarto, nota, creato: lo ricalcola allinea_decisioni)
    ("795324-2026", "partecipo", None, "Requisiti coperti dallo studio: preparare la documentazione.",
     "2026-11-28T10:15:00+01:00"),
    ("772800-2026", "da_approfondire", None, "Leggere il disciplinare: importo e servizi di punta.",
     "2026-11-28T10:20:00+01:00"),
    ("826901-2026", "da_approfondire", None, "Chiedere chiarimenti sul sopralluogo.", "2026-11-30T09:05:00+01:00"),
    ("766723-2026", "scarto", "requisiti", "Servizi di punta da 5 milioni: nessuno nel profilo.",
     "2026-11-30T09:40:00+01:00"),
]
# ordine di inserimento (chiavi esterne) e colonne non copiate
TABELLE = ["esecuzioni", "bandi", "esiti_filtro", "valutazioni_triage", "chiamate_api", "schede_gara",
           "sintesi_requisiti", "decisioni"]


# ---------------------------------------------------------------- conversione (testata senza database)

def a_json(valore):
    if isinstance(valore, (datetime, date)):
        return valore.isoformat()
    if isinstance(valore, Decimal):
        return str(valore)
    if isinstance(valore, list):
        return [a_json(v) for v in valore]
    return valore


def da_json(valore, tipo: str):
    """tipo: udt_name di information_schema ('date', 'timestamptz', 'jsonb', 'numeric', '_numeric', '_text'...)."""
    from psycopg.types.json import Jsonb

    if valore is None:
        return None
    if tipo == "date":
        return date.fromisoformat(valore)
    if tipo == "timestamptz":
        return datetime.fromisoformat(valore)
    if tipo == "jsonb":
        return Jsonb(valore)
    if tipo == "numeric":
        return Decimal(valore)
    if tipo == "_numeric":   # importi_lotti
        return [Decimal(v) for v in valore]
    return valore


# ---------------------------------------------------------------- ordine delle date: trovata → scheda → decisione

MINUTI_DOPO = 5   # una decisione di esempio arriva qualche minuto dopo l'ultimo passo della sua gara


def passi_gara(tabelle: dict) -> dict[str, dict]:
    """Per ogni procedura: quando è stata trovata (primo bando nel database) e l'ultimo passo prima di decidere
    (versioni del bando, triage, schede, sintesi dei requisiti)."""
    bandi = {b["id"]: b for b in tabelle["bandi"]}
    schede = {s["id"]: s for s in tabelle["schede_gara"]}
    passi: dict[str, dict] = {}

    def segna(id_procedura, quando):
        if not quando:
            return
        q = datetime.fromisoformat(quando)
        p = passi.setdefault(id_procedura, {"trovata": q, "ultimo": q})
        p["trovata"], p["ultimo"] = min(p["trovata"], q), max(p["ultimo"], q)

    for b in bandi.values():
        segna(b["id_procedura"], b["creato"])
    for x in tabelle["valutazioni_triage"] + tabelle["schede_gara"]:
        segna(bandi[x["bando_id"]]["id_procedura"], x["creato"])
    for x in tabelle["sintesi_requisiti"]:
        segna(bandi[schede[x["scheda_id"]]["bando_id"]]["id_procedura"], x["creato"])
    return passi


def fine_della_demo(data_demo: str) -> datetime:
    from gare.costi import FUSO
    return datetime.combine(date.fromisoformat(data_demo), time(23, 59, 59), FUSO)


def allinea_decisioni(dati: dict) -> None:
    """Le decisioni di esempio vengono dopo la gara trovata, il triage, la scheda e la sintesi (mai prima), e
    entro la fine del giorno della demo. Si applica a ogni export."""
    passi = passi_gara(dati["tabelle"])
    limite = fine_della_demo(dati["data_demo"])
    for d in dati["tabelle"]["decisioni"]:
        quando = (passi[d["id_procedura"]]["ultimo"] + timedelta(minutes=MINUTI_DOPO)).replace(second=0, microsecond=0)
        if quando > limite:
            raise ValueError(f"decisione su {d['id_procedura']} dopo la fine del giorno della demo ({quando})")
        d["creato"] = quando.isoformat()


# ---------------------------------------------------------------- esportazione da public

def _righe(conn, sql: str, parametri=()) -> list[dict]:
    cur = conn.execute(sql, parametri)
    nomi = [c.name for c in cur.description]
    return [{n: a_json(v) for n, v in zip(nomi, r)} for r in cur.fetchall()]


def esporta(conn) -> dict:
    conn.execute("SET search_path TO public")
    procedure = [r[0] for r in conn.execute(
        "SELECT DISTINCT id_procedura FROM bandi WHERE id_fonte = ANY(%s)", (GARE,)).fetchall()]
    bandi = _righe(conn, "SELECT * FROM bandi WHERE id_procedura = ANY(%s) ORDER BY id", (procedure,))
    ids = [b["id"] for b in bandi]
    esiti = _righe(conn, "SELECT * FROM esiti_filtro WHERE bando_id = ANY(%s) ORDER BY id", (ids,))
    triage = _righe(conn, "SELECT * FROM valutazioni_triage WHERE bando_id = ANY(%s) ORDER BY id", (ids,))
    schede = _righe(conn, "SELECT * FROM schede_gara WHERE bando_id = ANY(%s) AND stato = 'completa' ORDER BY id",
                    (ids,))
    sintesi = _righe(conn, "SELECT * FROM sintesi_requisiti WHERE scheda_id = ANY(%s) ORDER BY id",
                     ([s["id"] for s in schede],))
    # il profilo demo è la copia di collaudo/profilo_demo_studio.toml senza il commento interno: stessa sostanza
    from gare.percorsi import CARTELLA_COLLAUDO
    from gare.valuta_requisiti import impronta_file
    originale = CARTELLA_COLLAUDO / "profilo_demo_studio.toml"
    if originale.exists():
        for s in sintesi:
            if s["impronta_profilo"] == impronta_file(originale):
                s["impronta_profilo"] = impronta_file(PROFILO_DEMO)
    chiamate_ids = {x["chiamata_id"] for x in schede + sintesi if x.get("chiamata_id")}
    chiamate = _righe(conn, "SELECT * FROM chiamate_api WHERE id = ANY(%s) ORDER BY id", (list(chiamate_ids),))
    for c in chiamate:
        if c["bando_id"] not in ids:
            c["bando_id"] = None
    esecuzioni_ids = {e["esecuzione_id"] for e in esiti} | {t["esecuzione_id"] for t in triage if t["esecuzione_id"]}
    esecuzioni = _righe(conn, "SELECT * FROM esecuzioni WHERE id = ANY(%s) ORDER BY id", (list(esecuzioni_ids),))

    per_fonte = {b["id_fonte"]: b for b in bandi}
    decisioni = [{"id": i, "fonte": "TED", "id_procedura": per_fonte[f]["id_procedura"], "bando_id": per_fonte[f]["id"],
                  "decisione": d, "motivo_scarto": m, "nota": n, "chi": "Demo",
                  "scadenza_alla_decisione": per_fonte[f]["scadenza"], "creato": c}
                 for i, (f, d, m, n, c) in enumerate(DECISIONI, start=1)]
    dati = {"data_demo": DATA_DEMO, "nota": "Avvisi TED pubblici; profilo fittizio; decisioni di esempio.",
            "tabelle": {"esecuzioni": esecuzioni, "bandi": bandi, "esiti_filtro": esiti,
                        "valutazioni_triage": triage, "chiamate_api": chiamate, "schede_gara": schede,
                        "sintesi_requisiti": sintesi, "decisioni": decisioni}}
    allinea_decisioni(dati)
    return dati


# ---------------------------------------------------------------- caricamento nello schema demo

def copia_documenti(dati: dict, origine=None, destinazione=None) -> dict[str, int]:
    """Compito 17, blocco 2: i documenti (pubblici) delle gare della demo già scaricati in dati/documenti/<id>/ si
    copiano in demo/documenti/<id>/, per lo ZIP del fascicolo. Si copia soltanto (l'originale resta) e solo PDF, DOCX
    e XLSX; un file già presente uguale non si ricopia. Restituisce id_fonte -> file copiati."""
    import shutil

    from gare.raccoglitore.file_sicuri import CARTELLA_DOCUMENTI, ESTENSIONI, Cartella

    origine, destinazione = origine or CARTELLA_DOCUMENTI, destinazione or DOCUMENTI_DEMO
    copiati = {}
    for id_fonte in sorted({b["id_fonte"] for b in dati["tabelle"].get("bandi", [])}):
        da, a = Cartella(id_fonte, origine).percorso, Cartella(id_fonte, destinazione).percorso
        if not da.is_dir():
            continue
        n = 0
        for p in sorted(da.iterdir()):
            if not p.is_file() or p.suffix.lower() not in ESTENSIONI.values():
                continue
            dest = a / p.name
            if dest.exists() and dest.stat().st_size == p.stat().st_size and dest.read_bytes() == p.read_bytes():
                continue
            a.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            n += 1
        copiati[id_fonte] = n
    return copiati


def carica(conn, dati: dict, schema: str = SCHEMA_DEMO) -> dict[str, int]:
    """Ricrea lo schema da zero (solo lo schema demo: mai public) e inserisce le righe con gli id originali."""
    if schema == "public":
        raise ValueError("lo schema public contiene i dati veri: la demo va in uno schema dedicato")
    with conn.transaction():
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        conn.execute(f'CREATE SCHEMA "{schema}"')
    conn.execute(f'SET search_path TO "{schema}"')
    applica_migrazioni(conn)
    conteggi = {}
    with conn.transaction():
        for tabella in TABELLE:
            righe = dati["tabelle"].get(tabella, [])
            tipi = dict(conn.execute(
                "SELECT column_name, udt_name FROM information_schema.columns WHERE table_schema = %s"
                " AND table_name = %s", (schema, tabella)).fetchall())
            for riga in righe:
                colonne = [c for c in riga if c in tipi]
                valori = [da_json(riga[c], tipi[c]) for c in colonne]
                conn.execute(
                    f"INSERT INTO {tabella} ({', '.join(colonne)}) OVERRIDING SYSTEM VALUE "
                    f"VALUES ({', '.join(['%s'] * len(colonne))})", valori)
            if righe:  # le prossime righe (es. una decisione presa durante la demo) continuano dopo l'ultimo id
                conn.execute(f"SELECT setval(pg_get_serial_sequence('{tabella}', 'id'), "
                             f"(SELECT max(id) FROM {tabella}))")
            conteggi[tabella] = len(righe)
    return conteggi


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Dati demo stabili nello schema 'demo'")
    parser.add_argument("--esporta", action="store_true", help="rigenera demo/dati_demo.json dai dati veri")
    args = parser.parse_args()
    with connetti(schema="public" if args.esporta else SCHEMA_DEMO) as conn:
        if args.esporta:
            dati = esporta(conn)
            FILE_DATI.parent.mkdir(exist_ok=True)
            FILE_DATI.write_text(json.dumps(dati, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"Esportate {', '.join(f'{k}: {len(v)}' for k, v in dati['tabelle'].items())} → {FILE_DATI}")
        else:
            dati = json.loads(FILE_DATI.read_text(encoding="utf-8"))
            conteggi = carica(conn, dati)
            print(f"Schema '{SCHEMA_DEMO}' pronto: {', '.join(f'{k} {v}' for k, v in conteggi.items())}.")
            copiati = copia_documenti(dati)
            print(f"Documenti delle gare demo in {DOCUMENTI_DEMO}: "
                  + (", ".join(f"{k} ({v} nuovi)" for k, v in copiati.items()) or "nessuno in dati/documenti"))
            from gare.studio.demo_studio import prepara as prepara_studio
            print(prepara_studio())                     # compito 17: documenti FITTIZI dell'archivio dello studio
            from gare.redazione.demo_bozze import prepara as prepara_bozze
            print(prepara_bozze())                      # compito 17: bozze della Domanda per la gara con «Partecipo»
            print("Avvio della demo: Avvia_demo.bat (oppure MODALITA_DEMO=1 e il cruscotto).")


if __name__ == "__main__":
    main()
