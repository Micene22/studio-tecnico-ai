"""Raccolte nel database (migrazione 010): quali gare raccogliere, salvataggio dell'esito, documenti in coda scheda."""
import json
from datetime import date

from gare.raccoglitore.raccolta import EsitoRaccolta

TENTATIVI_MASSIMI = 3
DOCUMENTI_IN_SCHEDA = 3            # disciplinare + al massimo 2 capitolati: il resto resta nella cartella

# Gare che hanno passato filtro e valutazione rapida, non scadute, non scartate, senza documenti caricati a mano
# e senza una raccolta già conclusa per questa versione del bando (gli errori si riprovano fino a 3 volte).
_SQL_CANDIDATE = """
SELECT c.id, c.id_fonte, c.url_documenti, c.scadenza
FROM bandi_correnti c
JOIN LATERAL (SELECT passa FROM esiti_filtro WHERE bando_id = c.id ORDER BY esecuzione_id DESC LIMIT 1) ef ON ef.passa
JOIN LATERAL (SELECT pertinente FROM valutazioni_triage WHERE bando_id = c.id AND stato = 'valutato'
              ORDER BY creato DESC LIMIT 1) vt ON vt.pertinente
WHERE (c.scadenza IS NULL OR c.scadenza >= %(oggi)s)
  AND NOT EXISTS (SELECT 1 FROM raccolte r WHERE r.bando_id = c.id
                  AND (r.stato <> 'errore' OR r.tentativi >= %(tentativi)s))
  AND NOT EXISTS (SELECT 1 FROM documenti d JOIN bandi b ON b.id = d.bando_id
                  WHERE b.fonte = c.fonte AND b.id_procedura = c.id_procedura)
  AND COALESCE((SELECT decisione FROM decisioni x WHERE x.fonte = c.fonte AND x.id_procedura = c.id_procedura
                ORDER BY x.creato DESC LIMIT 1), '') <> 'scarto'
ORDER BY c.scadenza NULLS LAST, c.id_fonte
"""


def gare_indicate(conn, id_fonti: list[str]) -> list[dict]:
    """Solo le gare indicate (es. le 3 gare di prova), ultima versione, senza i filtri del giro."""
    numeri = [s.split("-")[0] for s in id_fonti]
    righe = conn.execute("SELECT DISTINCT c.id, c.id_fonte, c.url_documenti, c.scadenza FROM bandi b JOIN bandi_correnti c"
                         " ON c.fonte = b.fonte AND c.id_procedura = b.id_procedura"
                         " WHERE split_part(b.id_fonte, '-', 1) = ANY(%s)", (numeri,)).fetchall()
    return [{"bando_id": r[0], "id_fonte": r[1], "link": list(r[2] or []), "scadenza": r[3]} for r in righe]


def candidate(conn, oggi: date | None = None) -> list[dict]:
    righe = conn.execute(_SQL_CANDIDATE, {"oggi": oggi or date.today(), "tentativi": TENTATIVI_MASSIMI}).fetchall()
    return [{"bando_id": r[0], "id_fonte": r[1], "link": list(r[2] or []), "scadenza": r[3]} for r in righe]


def _file_json(esito: EsitoRaccolta) -> str:
    return json.dumps([{k: v for k, v in f.items() if k != "percorso"} for f in esito.file], ensure_ascii=False)


def salva(conn, bando_id: int, esito: EsitoRaccolta, leggi_pdf=None, accoda: bool = True) -> int | None:
    """Scrive l'esito; se i documenti ci sono e il disciplinare è riconosciuto, li salva e mette in coda la scheda.
    Restituisce l'id della richiesta in coda (None se non accodata). accoda=False: solo l'esito (prove)."""
    from gare.db_schede import ArchivioSchede
    from gare.documenti import DocumentoNonLeggibile
    from gare.documenti import leggi_pdf as _leggi

    leggi_pdf = leggi_pdf or _leggi
    coda_id = None
    archivio = ArchivioSchede(conn)
    with archivio.transazione():
        if esito.stato == "scaricati" and accoda:
            ordine = ([f for f in esito.file if f["ruolo"] == "disciplinare"]
                      + [f for f in esito.file if f["ruolo"] == "capitolato"])[:DOCUMENTI_IN_SCHEDA]
            try:
                documenti = [leggi_pdf(f["percorso"], lettera=chr(ord("A") + i)) for i, f in enumerate(ordine)]
            except DocumentoNonLeggibile as e:
                esito.stato, esito.motivo = "da_controllare", f"documenti scaricati, ma non leggibili: {e}"
            else:
                ids = [archivio.salva_documento(bando_id, d) for d in documenti]
                coda_id = archivio.accoda(bando_id, ids, "documenti dal Raccoglitore")
        conn.execute(
            "INSERT INTO raccolte (bando_id, piattaforma, link, stato, motivo, file, disciplinare, avvisi, coda_id)"
            " VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb, %s)"
            " ON CONFLICT (bando_id) DO UPDATE SET piattaforma = EXCLUDED.piattaforma, link = EXCLUDED.link,"
            " stato = EXCLUDED.stato, motivo = EXCLUDED.motivo, file = EXCLUDED.file,"
            " disciplinare = EXCLUDED.disciplinare, avvisi = EXCLUDED.avvisi,"
            " coda_id = COALESCE(EXCLUDED.coda_id, raccolte.coda_id),"
            " tentativi = raccolte.tentativi + 1, aggiornato = now()",
            (bando_id, esito.piattaforma, esito.link, esito.stato, esito.motivo, _file_json(esito),
             esito.disciplinare, json.dumps(esito.avvisi, ensure_ascii=False), coda_id))
    return coda_id


def leggi_raccolte(conn, quante: int = 200) -> list[dict]:
    righe = conn.execute(
        "SELECT r.bando_id, b.id_fonte, b.titolo, r.piattaforma, r.link, r.stato, r.motivo, r.file, r.disciplinare,"
        " r.avvisi, r.tentativi, r.aggiornato, EXISTS (SELECT 1 FROM documenti d JOIN bandi x ON x.id = d.bando_id"
        "  WHERE x.fonte = b.fonte AND x.id_procedura = b.id_procedura)"
        " FROM raccolte r JOIN bandi b ON b.id = r.bando_id"
        " ORDER BY r.aggiornato DESC LIMIT %s", (quante,)).fetchall()
    chiavi = ("bando_id", "id_fonte", "titolo", "piattaforma", "link", "stato", "motivo", "file", "disciplinare",
              "avvisi", "tentativi", "aggiornato", "documenti_caricati")
    return [dict(zip(chiavi, r)) for r in righe]


def ancora_a_mano(r: dict | None, ha_scheda: bool = False) -> bool:
    """Il cartello «da caricare a mano / da controllare» vale solo finché la gara non ha né documenti né scheda."""
    return bool(r) and r["stato"] in ("da_caricare_a_mano", "da_controllare") and not ha_scheda         and not r.get("documenti_caricati")


def copertura(raccolte: list[dict]) -> list[dict]:
    """Per piattaforma: gare, con documenti (scaricati o da controllare), a mano, errori, percentuale raccolta."""
    per = {}
    for r in raccolte:
        p = per.setdefault(r["piattaforma"], {"piattaforma": r["piattaforma"], "gare": 0, "documenti": 0,
                                              "a_mano": 0, "errori": 0})
        p["gare"] += 1
        p["documenti"] += r["stato"] in ("scaricati", "da_controllare")
        p["a_mano"] += r["stato"] == "da_caricare_a_mano"
        p["errori"] += r["stato"] == "errore"
    righe = sorted(per.values(), key=lambda p: (-p["gare"], p["piattaforma"]))
    for p in righe:
        p["percentuale"] = round(100 * p["documenti"] / p["gare"]) if p["gare"] else 0
    return righe
