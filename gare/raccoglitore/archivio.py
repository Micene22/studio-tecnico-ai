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


# Compito 15: gare «a mano» non scadute da ritentare. Si ritenta quando cambia il modulo della piattaforma (il link
# ora è riconosciuto da un altro modulo, es. 826901 con il modulo Lazio) oppure una volta al giorno; mai quando il
# blocco è robots.txt o l'accesso riservato (lì si ritenta solo se cambia il modulo). Al massimo RITENTATIVI_PER_GIRO.
RITENTATIVI_PER_GIRO = 10
_MOTIVI_SENZA_RITENTATIVO = ("robots.txt", "serve l'accesso", "portale senza raccolta automatica",
                             "nessun link ai documenti nell'avviso")

_SQL_A_MANO = """
SELECT r.bando_id, c.id_fonte, c.url_documenti, c.scadenza, r.piattaforma, r.motivo, r.aggiornato
FROM raccolte r JOIN bandi_correnti c ON c.id = r.bando_id
WHERE r.stato = 'da_caricare_a_mano'
  AND (c.scadenza IS NULL OR c.scadenza >= %(oggi)s)
  AND NOT EXISTS (SELECT 1 FROM documenti d JOIN bandi b ON b.id = d.bando_id
                  WHERE b.fonte = c.fonte AND b.id_procedura = c.id_procedura)
  AND COALESCE((SELECT decisione FROM decisioni x WHERE x.fonte = c.fonte AND x.id_procedura = c.id_procedura
                ORDER BY x.creato DESC LIMIT 1), '') <> 'scarto'
ORDER BY c.scadenza NULLS LAST, c.id_fonte
"""


def va_ritentata(piattaforma: str, motivo: str, aggiornato, link: list[str], oggi: date) -> str | None:
    """Perché ritentarla (testo per il log), o None."""
    from gare.raccoglitore.portali import portale_per

    portale = portale_per(link[0]) if link else None
    if portale is None or not portale.supportato:
        return None
    if portale.nome != piattaforma:
        return f"nuovo modulo: {portale.nome}"
    if any(m in (motivo or "") for m in _MOTIVI_SENZA_RITENTATIVO):
        return None
    giorno = aggiornato.astimezone().date() if hasattr(aggiornato, "astimezone") else aggiornato
    return "nuovo tentativo del giorno" if giorno is None or giorno < oggi else None


def da_ritentare(conn, oggi: date | None = None, massimo: int = RITENTATIVI_PER_GIRO) -> list[dict]:
    oggi = oggi or date.today()
    gare = []
    for bando_id, id_fonte, link, scadenza, piattaforma, motivo, aggiornato in conn.execute(
            _SQL_A_MANO, {"oggi": oggi}).fetchall():
        perche = va_ritentata(piattaforma, motivo, aggiornato, list(link or []), oggi)
        if perche:
            gare.append({"bando_id": bando_id, "id_fonte": id_fonte, "link": list(link or []), "scadenza": scadenza,
                         "ritento": perche})
    gare.sort(key=lambda g: not g["ritento"].startswith("nuovo modulo"))     # prima i moduli nuovi
    return gare[:massimo]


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


def _accoda_documenti(archivio, bando_id: int, file: list[dict], leggi_pdf, riservato: bool = False) -> int | None:
    """Disciplinare (A) e fino a 2 capitolati: salvati in documenti e messi in coda per la scheda.
    riservato (caricamento a mano): i documenti si salvano (segnati riservati) ma la scheda NON va in coda. Un riservato
    va sempre al modello locale (router_llm) e la scheda del disciplinare in locale non si fa: in coda darebbe solo
    errore. Con i documenti salvati, accoda_raccolte_senza_coda non la riprende."""
    ordine = ([f for f in file if f["ruolo"] == "disciplinare"]
              + [f for f in file if f["ruolo"] == "capitolato"])[:DOCUMENTI_IN_SCHEDA]
    documenti = [leggi_pdf(f["percorso"], lettera=chr(ord("A") + i), riservato=riservato) for i, f in enumerate(ordine)]
    ids = [archivio.salva_documento(bando_id, d) for d in documenti]
    if riservato:
        return None
    return archivio.accoda(bando_id, ids, "documenti dal Raccoglitore")


# Compito 15: gare «scaricati» mai messe in coda (es. 795337, raccolta di prova con --senza-coda), ancora valide e
# senza documenti né scheda: si accodano al giro dopo, con i file già nella cartella (nessun nuovo download).
_SQL_SENZA_CODA = """
SELECT r.bando_id, c.id_fonte, r.file
FROM raccolte r JOIN bandi_correnti c ON c.id = r.bando_id
WHERE r.stato = 'scaricati' AND r.coda_id IS NULL
  AND (c.scadenza IS NULL OR c.scadenza >= %(oggi)s)
  AND NOT EXISTS (SELECT 1 FROM documenti d JOIN bandi b ON b.id = d.bando_id
                  WHERE b.fonte = c.fonte AND b.id_procedura = c.id_procedura)
  AND NOT EXISTS (SELECT 1 FROM schede_gara s JOIN bandi b ON b.id = s.bando_id
                  WHERE b.fonte = c.fonte AND b.id_procedura = c.id_procedura AND s.stato = 'completa')
  AND COALESCE((SELECT decisione FROM decisioni x WHERE x.fonte = c.fonte AND x.id_procedura = c.id_procedura
                ORDER BY x.creato DESC LIMIT 1), '') <> 'scarto'
ORDER BY c.scadenza NULLS LAST, c.id_fonte
"""


def accoda_raccolte_senza_coda(conn, oggi: date | None = None, leggi_pdf=None, radice=None) -> list[tuple[str, str]]:
    """Mette in coda le gare già raccolte ma mai accodate. Restituisce (id_fonte, esito) per il riepilogo del giro."""
    from gare.db_schede import ArchivioSchede
    from gare.documenti import DocumentoNonLeggibile
    from gare.documenti import leggi_pdf as _leggi
    from gare.raccoglitore.file_sicuri import Cartella

    leggi_pdf = leggi_pdf or _leggi
    fatti = []
    for bando_id, id_fonte, file in conn.execute(_SQL_SENZA_CODA, {"oggi": oggi or date.today()}).fetchall():
        cartella = Cartella(id_fonte, radice) if radice else Cartella(id_fonte)
        file = [dict(f, percorso=cartella.percorso / f["nome"]) for f in (file or [])]
        mancanti = [f["nome"] for f in file if f["ruolo"] in ("disciplinare", "capitolato") and not f["percorso"].exists()]
        if mancanti or not any(f["ruolo"] == "disciplinare" for f in file):
            fatti.append((id_fonte, f"non in coda: file non più nella cartella ({', '.join(mancanti) or 'disciplinare'})"))
            continue
        archivio = ArchivioSchede(conn)
        try:
            with archivio.transazione():
                coda_id = _accoda_documenti(archivio, bando_id, file, leggi_pdf)
                # solo la coda: «aggiornato» resta l'ora della raccolta (il riquadro di fine giro conta le raccolte da lì)
                conn.execute("UPDATE raccolte SET coda_id = %s WHERE bando_id = %s", (coda_id, bando_id))
        except DocumentoNonLeggibile as e:
            fatti.append((id_fonte, f"non in coda: documenti non leggibili ({e})"))
            continue
        fatti.append((id_fonte, "scheda in coda" if coda_id else "già in coda"))
    return fatti


def salva(conn, bando_id: int, esito: EsitoRaccolta, leggi_pdf=None, accoda: bool = True,
          riservato: bool = False) -> int | None:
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
            try:
                coda_id = _accoda_documenti(archivio, bando_id, esito.file, leggi_pdf, riservato)
            except DocumentoNonLeggibile as e:
                esito.stato, esito.motivo = "da_controllare", f"documenti scaricati, ma non leggibili: {e}"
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
