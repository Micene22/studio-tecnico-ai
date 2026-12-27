"""API della vista 3D a tutto schermo (compito 12): rotte Starlette servite dallo stesso server di Streamlit (st.App).

Riusa le funzioni della vista classica (gare/cruscotto_dati, decisioni, scadenziario, requisiti, impostazioni,
segreti): stessi numeri. Le parti di calcolo sono funzioni pure (barra, podio, fascicolo), provate senza server.

Protezioni (obbligatorie, ognuna col suo test in tests/test_gioco.py):
- token di sessione: generato all'avvio del server, scritto nella pagina /gioco, richiesto su ogni /api;
- Host e Origin solo locali (localhost, 127.0.0.1, ::1): niente DNS rebinding, niente richieste da altri siti;
- nessun CORS: nessuna intestazione Access-Control-*;
- chiave API solo in scrittura: l'API dice al massimo "impostata sì/no" e le ultime 4 cifre.
"""
import json
import re
import secrets
import time as orologio
from pathlib import Path
from dataclasses import replace
from datetime import date, datetime, time
from functools import wraps
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from gare import automazione, avvio_manuale, db, demo
from gare import checklist as ck
from gare import cruscotto_dati as dati
from gare import decisioni as dec
from gare import impostazioni as imp_mod
from gare import scadenziario as scad
from gare import segreti
from gare.agenti import AGENTI
from gare.percorsi import CARTELLA_PROGETTO
from gare.raccoglitore.archivio import ancora_a_mano

TOKEN = secrets.token_urlsafe(32)        # uno per avvio del server: chi non ha aperto /gioco non lo conosce
INTESTAZIONE_TOKEN = "X-Gestionale-Token"
HOST_LOCALI = {"localhost", "127.0.0.1", "::1"}
MASSIMO_CORPO = 16 * 1024
PAGINA = CARTELLA_PROGETTO / "vetrina" / "gioco.html"
RANGO_ESITO = {"posso": 0, "da_verificare": 1, "raggruppamento": 2, "non_posso": 3}
NOME_ESITO = {"posso": "Posso", "da_verificare": "Posso, da verificare", "raggruppamento": "Solo in raggruppamento",
              "non_posso": "Non posso"}
GIORNI_UTILI = 7


def oggi() -> date:
    return demo.data_demo() if demo.attiva() else date.today()


def _euro(v: float | None) -> str:
    if v is None:
        return "—"
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- protezioni

def _nome_host(valore: str) -> str:
    """'localhost:8501' -> 'localhost', '[::1]:8501' -> '::1'."""
    try:
        return urlsplit(f"//{valore}").hostname or ""
    except ValueError:
        return ""


def host_locale(request: Request) -> bool:
    return _nome_host(request.headers.get("host", "")) in HOST_LOCALI


def origine_locale(request: Request) -> bool:
    """Senza Origin (stessa pagina, GET) va bene; con Origin deve essere http(s) su un host locale."""
    origine = request.headers.get("origin")
    if origine is None:
        return True
    parti = urlsplit(origine)
    return parti.scheme in ("http", "https") and (parti.hostname or "") in HOST_LOCALI


def _rifiuto(stato: int, messaggio: str) -> JSONResponse:
    return JSONResponse({"errore": messaggio}, status_code=stato)


async def _corpo_file(request: Request, massimo: int) -> bytes | None:
    """Il file grezzo (un documento alla volta), letto a pezzi: None appena supera il massimo."""
    try:
        if int(request.headers.get("content-length") or 0) > massimo:
            return None
    except ValueError:
        return None
    pezzi, letti = [], 0
    async for pezzo in request.stream():
        letti += len(pezzo)
        if letti > massimo:
            return None
        pezzi.append(pezzo)
    return b"".join(pezzi)


def protetta(funzione, corpo_file: int | None = None, massimo_json: int = MASSIMO_CORPO):
    """Host e Origin locali + token di sessione, poi la funzione (sincrona) in un thread.
    corpo_file: la POST porta un file grezzo (al massimo quei byte) invece del JSON.
    massimo_json: byte massimi del JSON (16 KB; di più solo dove serve, es. il curriculum)."""
    @wraps(funzione)
    async def rotta(request: Request):
        if not host_locale(request):
            return _rifiuto(403, "Host non consentito")
        if not origine_locale(request):
            return _rifiuto(403, "Origine non consentita")
        if not secrets.compare_digest(request.headers.get(INTESTAZIONE_TOKEN, ""), TOKEN):
            return _rifiuto(401, "Token di sessione mancante o non valido: riapri /gioco")
        corpo = {}
        if request.method == "POST" and corpo_file:
            corpo = await _corpo_file(request, corpo_file)
            if corpo is None:
                return _rifiuto(413, f"File troppo grande: al massimo {corpo_file // 2**20} MB")
        elif request.method == "POST":
            grezzo = await request.body()
            if len(grezzo) > massimo_json:
                return _rifiuto(413, "Richiesta troppo grande")
            try:
                corpo = json.loads(grezzo or b"{}")
            except ValueError:
                return _rifiuto(400, "JSON non valido")
            if not isinstance(corpo, dict):
                return _rifiuto(400, "JSON non valido")
        try:
            risultato = await run_in_threadpool(funzione, request, corpo)
        except RichiestaNonValida as e:
            return _rifiuto(e.stato, str(e))
        except db.DatabaseNonDisponibile as e:
            return _rifiuto(503, str(e))
        if isinstance(risultato, Response):        # es. lo ZIP del fascicolo
            risultato.headers["Cache-Control"] = "no-store"
            return risultato
        return JSONResponse(risultato, headers={"Cache-Control": "no-store"})
    return rotta


class RichiestaNonValida(ValueError):
    def __init__(self, messaggio: str, stato: int = 400):
        super().__init__(messaggio)
        self.stato = stato


async def pagina_gioco(request: Request):
    """La pagina 3D con il token di sessione dentro (solo per host locali)."""
    if not host_locale(request):
        return HTMLResponse("Host non consentito", status_code=403)
    html = PAGINA.read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                       "X-Frame-Options": "DENY"})


# ---------------------------------------------------------------- lettura dei dati (come la vista classica)

def _leggi_tutto() -> dict:
    with db.connetti() as conn:
        d = {"gare": dati.leggi_gare(conn), "ultima": dati.leggi_ultima_ricerca(conn),
             "decisioni": dec.correnti(conn), "schede": dati.leggi_schede_ultime(conn),
             "coda": dati.leggi_coda_schede(conn), "agenti": dati.leggi_dati_agenti(conn),
             "spesa": dati.leggi_spesa(conn, imp_mod.carica()), "checklist_righe": ck.leggi(conn)}
    d["oggi"] = oggi()
    d["raccolte"] = {r["bando_id"]: r for r in d["agenti"].raccolte}
    d["profilo"], _ = dati.carica_profilo()
    d["scadenze"] = scad.costruisci(d["gare"], d["decisioni"], d["schede"])
    d["proroghe"] = scad.proroghe(d["gare"], d["decisioni"])
    d["checklist"] = ck.tutte(d["gare"], d["decisioni"], d["schede"], d.pop("checklist_righe"))
    return d


def _vivi() -> dict:
    if demo.attiva():  # nella demo niente giri né ricerche: nessun reparto "al lavoro"
        return {}
    giri = automazione.leggi_ultimi_giri()
    p = automazione.leggi_stato_pianificatore()
    in_corso = p.in_corso if p.attivo else None
    a = avvio_manuale.leggi_avanzamento()
    if a and a.giro == "manuale":     # il giro manuale fa la ricerca come quello del mattino, poi la coda
        in_corso = "mattina" if a.passo in ("avvio", "ricerca") else "manuale"
    return {"giri": giri, "avviso_mattina": automazione.avviso_mattina(giri), "giro_in_corso": in_corso}


def barra(d: dict) -> dict:
    """I 4 numeri vivi della barra: gli stessi del Riepilogo e della Home."""
    u = d["ultima"]
    prossima = scad.prossima(d["scadenze"], d["oggi"])
    return {
        "bandi_nuovi": u.nuovi if u and u.nuovi is not None else None,
        "da_decidere": len(dati.gare_da_decidere(d["gare"], d["decisioni"], d["oggi"])),
        "prossima_scadenza": None if not prossima else {
            "data": prossima.data.isoformat(), "giorni": prossima.giorni(d["oggi"]), "tipo": scad.TIPI[prossima.tipo],
            "id_fonte": prossima.id_fonte, "id_procedura": prossima.id_procedura},
        "spesa_mese_eur": round(d["spesa"].spese_eur.get("mese", 0.0), 2) if d["spesa"] else None,
        "piano": d["spesa"].piano if d["spesa"] else None,
    }


# compito 16: il pulsante del pannello di un agente porta al luogo del gioco, non alla vista classica
LUOGO_DELLA_PAGINA = {"Riepilogo": "bacheca", "Risultati": "podio", "Scadenziario": "calendario"}
# compito 16: dove porta «Vai a» quando non basta la pagina della vista classica (luogo, filtro dell'Archivio)
LUOGO_DELL_AGENTE = {"raccoglitore": ("archivio", "a_mano")}


def dettaglio_agente(s) -> dict:
    """Il pannello completo dell'agente (come quello della vista classica): ultimo lavoro, errori, modello, spesa."""
    return {"ultimo_lavoro": s.ultimo_lavoro, "quando": s.quando.isoformat() if s.quando else None, "esito": s.esito,
            "errori": list(s.errori), "modello": s.modello, "ridotta": s.ridotta,
            "spesa": None if s.spesa is None else {k: float(v) if isinstance(v, (int, float)) and k != "chiamate" else v
                                                     for k, v in s.spesa.items()}}


def riassunto_studio(giorno: date) -> dict:
    from gare.studio.riassunto import riassunto

    return riassunto(giorno, imp_mod.carica().giorni_avviso_studio)


def stato(_request=None, _corpo=None) -> dict:
    d = _leggi_tutto()
    vivi = _vivi()
    studio = riassunto_studio(d["oggi"])                          # compito 17: Archivio dello studio, solo numeri
    from gare.redazione import prodotti
    redazione = prodotti.riassunto(d["gare"], d["decisioni"], d["schede"])
    reparti = dati.stati_reparti(d["gare"], d["ultima"], d["decisioni"], d["schede"], d["scadenze"], d["oggi"],
                                 coda_schede=d["coda"], proroghe=d["proroghe"], studio=studio, redazione=redazione,
                                 **vivi)
    stati = dati.stati_agenti(AGENTI, d["agenti"], d["gare"], d["ultima"], d["decisioni"], d["schede"], d["scadenze"],
                              d["oggi"], coda_schede=d["coda"], proroghe=d["proroghe"],
                              esiti_requisiti=dati.conta_esiti_requisiti(d["schede"], d["oggi"]), studio=studio,
                              redazione=redazione, **vivi)
    profilo, _ = dati.carica_profilo()
    return {
        "oggi": d["oggi"].isoformat(), "demo": demo.attiva(), "studio": profilo.nome,
        "qualita_grafica": imp_mod.carica().qualita_grafica,
        "curriculum_esempio": curriculum_esempio(),
        "barra": barra(d),
        "giro": stato_giro(),
        "reparti": [r.come_dict() for r in reparti],
        "agenti": [{"chiave": a.chiave, "ufficio": a.ufficio, "nome": a.nome, "funzione": a.funzione,
                    "attivo": a.attivo, "personaggio": a.personaggio, "stato": stati[a.chiave].stato,
                    "motivo": stati[a.chiave].motivo,
                    "luogo": LUOGO_DELL_AGENTE.get(a.chiave, (LUOGO_DELLA_PAGINA.get(a.pagina), None))[0],
                    "filtro": LUOGO_DELL_AGENTE.get(a.chiave, (None, None))[1],
                    "dettaglio": dettaglio_agente(stati[a.chiave])} for a in AGENTI],
    }


# ---------------------------------------------------------------- podio

def curriculum_esempio() -> str | None:
    """Compito 16: avviso fisso sugli esiti dei requisiti. 'esempio' (curriculum fittizio), 'incompleto' (profilo
    senza fatturato o servizi) o None."""
    from gare.valuta_requisiti import avviso_curriculum
    return avviso_curriculum()


def esiti_gara(dati_scheda: dict | None, giorno: date):
    """Esiti per lotto della scheda (stesso confronto del riquadro «Requisiti dello studio»), None se non calcolabili."""
    from gare.curriculum import Curriculum
    from gare.requisiti import Equivalenze, confronta
    from gare.scheda import VERSIONI_CON_LOTTI
    from gare.scheda_gara import SchedaGara
    from gare.valuta_requisiti import profilo_predefinito

    if not dati_scheda or dati_scheda.get("versione_prompt") not in VERSIONI_CON_LOTTI:
        return None
    anno = (dati_scheda.get("data_pubblicazione") or giorno).year
    return confronta(SchedaGara.model_validate(dati_scheda["scheda"]), Curriculum.da_file(profilo_predefinito()), anno,
                     Equivalenze.da_file(), qualita=dati_scheda.get("qualita") or "piena")


def chiave_classifica(esito: str, giorni: int | None) -> tuple:
    """Esito dei requisiti prima di tutto; a parità, la scadenza utile più vicina (almeno 7 giorni), poi le altre."""
    utile = giorni is not None and giorni >= GIORNI_UTILI
    return (RANGO_ESITO[esito], 0 if utile else 1, giorni if giorni is not None else 10**6)


def _carta(g: dati.Gara, d: dict, giorno: date) -> dict:
    decisione = d["decisioni"].get(g.id_procedura)
    return {"id_procedura": g.id_procedura, "id_fonte": g.id_fonte, "titolo": g.titolo,
            "stazione": g.stazione_appaltante, "regione": g.regione_in_tabella,
            "importo": _euro(sum(g.importi_lotti)) if g.importi_lotti else "—", "lotti": len(g.importi_lotti),
            "scadenza": g.scadenza.isoformat() if g.scadenza else None, "giorni": g.giorni_mancanti(giorno),
            "giudizio": g.giudizio, "decisione": decisione.decisione if decisione else None,
            "decisione_etichetta": decisione.etichetta if decisione else None}


def lotti_utili(g: dati.Gara, lotti: list, profilo) -> list:
    """Gara a più lotti: contano i lotti nella fascia d'importo dello studio (se nessuno lo è, tutti)."""
    if profilo is None or len(g.importi_lotti) < 2:
        return lotti
    in_fascia = g.lotti_in_fascia(profilo)
    numeri = {str(i) for i, v in enumerate(g.importi_lotti, 1) if v in in_fascia}
    scelti = [x for x in lotti if x.lotto is None or str(x.lotto) in numeri]
    return scelti or lotti


def raccolta_breve(r: dict | None) -> dict | None:
    """Esito del Raccoglitore per il fascicolo e «Da leggere»: stato, motivo, link (solo http/https), file."""
    if not r:
        return None
    link = r["link"] if str(r["link"]).startswith(("http://", "https://")) else None
    return {"stato": r["stato"], "nome": dati.NOMI_RACCOLTA[r["stato"]], "motivo": r["motivo"], "link": link,
            "file": [f["nome"] for f in r["file"]][:12], "disciplinare": r["disciplinare"]}


def podio(d: dict) -> dict:
    """Podio (3), fila (il resto della classifica), «Da leggere» (senza esito dei requisiti), scadute, fuori filtro.

    In classifica solo le gare che passano il filtro, non scadute e con l'esito dei requisiti (decisione PM 04/12/2026).
    """
    giorno = d["oggi"]
    classificate, da_leggere, scadute, fuori = [], [], [], []
    for g in d["gare"]:
        carta = _carta(g, d, giorno)
        if not g.passa:
            fuori.append(carta | {"motivo": "; ".join(g.motivi_scarto)})
            continue
        giorni = g.giorni_mancanti(giorno)
        if giorni is not None and giorni < 0:
            scadute.append(carta)
            continue
        scheda = d["schede"].get(g.id_procedura)
        try:
            lotti = esiti_gara(scheda, giorno)
        except Exception as e:  # un confronto rotto non deve fermare il podio: la gara resta da leggere
            lotti, carta["errore"] = None, f"{type(e).__name__}: {e}"
        if not lotti:
            carta["cartello"] = "scheda da rifare" if scheda else "scheda da fare"
            if ancora_a_mano(r := (d.get("raccolte") or {}).get(g.id), bool(scheda)):
                carta["cartello"] = dati.NOMI_RACCOLTA[r["stato"]]
                carta["raccolta"] = raccolta_breve(r)
            carta["triage"] = g.motivo_modello if g.triage_stato == "valutato" else None
            da_leggere.append(carta)
            continue
        migliore = min(lotti_utili(g, lotti, d.get("profilo")), key=lambda x: RANGO_ESITO[x.esito])
        carta |= {"esito": migliore.esito, "esito_nome": NOME_ESITO[migliore.esito], "esito_testo": migliore.testo,
                  "lotto": migliore.lotto if len(lotti) > 1 else None}
        classificate.append(carta)
    classificate.sort(key=lambda c: chiave_classifica(c["esito"], c["giorni"]))
    da_leggere.sort(key=lambda c: (c["giorni"] is None, c["giorni"] or 0))
    return {"podio": classificate[:3], "fila": classificate[3:], "da_leggere": da_leggere, "scadute": scadute,
            "fuori_filtro": fuori}


def api_podio_dati(_request=None, _corpo=None) -> dict:
    return podio(_leggi_tutto())


# ---------------------------------------------------------------- compito 16 (A1-A4): Archivio, tutte le gare

FILTRI_ARCHIVIO = {"tutte": "Tutte", "passano": "Passano", "da_leggere": "Da leggere", "a_mano": "Da caricare a mano",
                   "fuori_gara": "Fuori gara", "scadute": "Scadute"}
GIUDIZI = ("pertinente", "non pertinente", "da valutare", "—")
PER_PAGINA = 50


def criteri_archivio(q: dict) -> tuple[str, dati.Criteri, str, int]:
    """Dai parametri della richiesta: filtro principale, filtri come Risultati, ricerca libera, pagina. Valori validati."""
    filtro = q.get("filtro") or "tutte"
    if filtro not in FILTRI_ARCHIVIO:
        raise RichiestaNonValida("Filtro non valido")
    giudizi = [x for x in (q.get("giudizi") or "").split(",") if x]
    if any(x not in GIUDIZI for x in giudizi):
        raise RichiestaNonValida("Giudizio non valido")
    regioni = [x.strip()[:60] for x in (q.get("regioni") or "").split(",") if x.strip()][:30]
    entro = q.get("entro") or ""
    if entro not in ("", "7", "14", "30"):
        raise RichiestaNonValida("Scadenza non valida: 7, 14 o 30 giorni")
    try:
        pagina = max(0, min(int(q.get("pagina") or 0), 10_000))
    except ValueError as e:
        raise RichiestaNonValida("Pagina non valida") from e
    criteri = dati.Criteri(solo_passano=False, giudizi=giudizi, regioni=regioni,
                           entro_giorni=int(entro) if entro else None, nascondi_scadute=False,
                           nascondi_sede_fuori_zona=q.get("sede") == "1")
    return filtro, criteri, " ".join(str(q.get("q") or "").split())[:100].casefold(), pagina


def archivio(d: dict, filtro: str, criteri: dati.Criteri, cerca: str = "", pagina: int = 0) -> dict:
    """Tutte le gare con le stesse categorie del Podio (classifica, da leggere, scadute, fuori filtro) e i filtri di
    Risultati (filtra_gare); in più la ricerca libera su titolo, stazione e numero dell'avviso. 50 per pagina.
    Con «Tutte» l'ordine è a gruppi (classifica, da leggere, fuori gara); con un filtro singolo, per scadenza."""
    pd = podio(d)
    categoria = {}
    for nome, carte in (("classifica", pd["podio"] + pd["fila"]), ("da_leggere", pd["da_leggere"]),
                        ("scadute", pd["scadute"]), ("fuori_filtro", pd["fuori_filtro"])):
        for c in carte:
            categoria[c["id_procedura"]] = (nome, c)
    giorno = d["oggi"]

    def nel_filtro(g, filtro: str) -> bool:
        cat, carta = categoria.get(g.id_procedura, ("fuori_filtro", {}))
        giorni = g.giorni_mancanti(giorno)
        return {"tutte": True, "passano": bool(g.passa), "da_leggere": cat == "da_leggere",
                "a_mano": cat == "da_leggere" and bool(carta.get("raccolta")),
                "fuori_gara": cat in ("scadute", "fuori_filtro"),
                "scadute": giorni is not None and giorni < 0}[filtro]

    def trovata(g) -> bool:
        return not cerca or any(cerca in (x or "").casefold() for x in (g.titolo, g.stazione_appaltante, g.id_fonte))

    scelte = [g for g in dati.filtra_gare(d["gare"], criteri, giorno) if nel_filtro(g, filtro) and trovata(g)]
    if filtro == "tutte":
        # prima chi passa nell'ordine del Podio, poi Da leggere (con Da caricare a mano), per ultime Fuori gara e
        # Scadute; dentro un filtro singolo resta l'ordine per scadenza di filtra_gare (decisione PM 05/12/2026)
        ordine_podio = {c["id_procedura"]: i for i, c in enumerate(pd["podio"] + pd["fila"])}
        gruppo = {"classifica": 0, "da_leggere": 1, "fuori_filtro": 2, "scadute": 2}
        scelte.sort(key=lambda g: (gruppo[categoria.get(g.id_procedura, ("fuori_filtro",))[0]],
                                   ordine_podio.get(g.id_procedura, 0)))
    pagina = min(pagina, max(0, (len(scelte) - 1) // PER_PAGINA))
    righe = []
    for g in scelte[pagina * PER_PAGINA:(pagina + 1) * PER_PAGINA]:
        cat, carta = categoria.get(g.id_procedura, ("fuori_filtro", {}))
        righe.append(_carta(g, d, giorno) | {k: carta[k] for k in ("esito", "esito_nome", "cartello", "raccolta", "motivo")
                                            if k in carta} | {"categoria": cat})
    conta = {f: sum(1 for g in d["gare"] if nel_filtro(g, f)) for f in FILTRI_ARCHIVIO}
    return {"filtro": filtro, "filtri": FILTRI_ARCHIVIO, "conta": conta, "totale": len(scelte), "pagina": pagina,
            "per_pagina": PER_PAGINA, "righe": righe, "giudizi": list(GIUDIZI),
            "regioni": sorted({x for g in d["gare"] for x in g.regioni_effettive[0]})}


_DATI_ARCHIVIO = {"quando": 0.0, "dati": None}
SECONDI_ARCHIVIO = 15         # i dati costano ~2 s: i clic sui filtri entro 15 s riusano la stessa lettura


def dati_archivio() -> dict:
    if _DATI_ARCHIVIO["dati"] is None or orologio.monotonic() - _DATI_ARCHIVIO["quando"] > SECONDI_ARCHIVIO:
        _DATI_ARCHIVIO.update(dati=_leggi_tutto(), quando=orologio.monotonic())
    return _DATI_ARCHIVIO["dati"]


def api_gare_dati(request: Request, _corpo=None) -> dict:
    filtro, criteri, cerca, pagina = criteri_archivio(dict(request.query_params))
    return archivio(dati_archivio(), filtro, criteri, cerca, pagina)


# ---------------------------------------------------------------- fascicolo (come il dettaglio di Risultati)

def fascicolo(g: dati.Gara, dati_scheda: dict | None, storico: list, versioni: list, giorno: date,
              profilo, raccolta: dict | None = None) -> dict:
    regioni, origine = g.regioni_effettive
    if origine == "esecuzione":
        regione = f"{', '.join(regioni)} (luogo di esecuzione)"
    elif origine == "sede":
        regione = (f"{', '.join(regioni)}, dalla sede della stazione appaltante: l'avviso indica solo «Italia» come "
                   "luogo di esecuzione")
    else:
        regione = "non indicata: verificare sul disciplinare (il filtro non l'ha scartata)"
    if g.triage_stato == "valutato":
        modello = f"{'Pertinente' if g.pertinente else 'Non pertinente'} (confidenza {g.confidenza}) — {g.motivo_modello}"
    elif g.passa:
        modello = "da valutare" + (f" — {g.errore_triage}" if g.errore_triage else "")
    else:
        modello = None
    giorni = g.giorni_mancanti(giorno)
    fascia = g.lotti_in_fascia(profilo) if g.importi_lotti else []
    f = {
        "id_procedura": g.id_procedura, "id_fonte": g.id_fonte, "bando_id": g.id, "titolo": g.titolo,
        "stazione": g.stazione_appaltante + (f" ({g.citta_stazione})" if g.citta_stazione else ""),
        "url_avviso": g.url_avviso, "url_documenti": g.url_documenti[:5],
        "modello": modello, "scarto_filtro": "; ".join(g.motivi_scarto) if g.passa is False else None,
        "regione": regione, "avvisi_filtro": g.avvisi_filtro,
        "scadenza": (f"{g.scadenza:%d/%m/%Y} ({giorni} giorni)" if g.scadenza
                     else "non indicata nell'avviso: verificarla sul disciplinare"),
        "lotti": [{"numero": i, "importo": _euro(v), "in_fascia": v in fascia} for i, v in enumerate(g.importi_lotti, 1)],
        "fascia": f"{_euro(profilo.importo_min)} – {_euro(profilo.importo_max)}",
        "scheda": None, "requisiti": None, "sintesi": None,
        "versioni": [{"id_fonte": x.id_fonte, "testo": (f"{x.id_fonte} del {x.data_pubblicazione:%d/%m/%Y}"
                                                       + (f", scade {x.scadenza:%d/%m/%Y}" if x.scadenza else "")
                                                       if x.data_pubblicazione else x.id_fonte),
                      "etichetta": dati.etichetta_versione(x, {v.id_fonte for v in versioni})} for x in versioni],
        "decisione": None if not storico else {"etichetta": storico[0].etichetta, "decisione": storico[0].decisione,
                                               "chi": storico[0].chi, "nota": storico[0].nota,
                                               "quando": storico[0].creato.isoformat() if storico[0].creato else None},
        "storico": [{"etichetta": x.etichetta, "chi": x.chi, "nota": x.nota,
                     "quando": x.creato.isoformat() if x.creato else None} for x in storico],
        "decisioni_possibili": dec.DECISIONI, "motivi_scarto": dec.MOTIVI_SCARTO,
        "raccolta": raccolta_breve(raccolta) if raccolta and (raccolta["stato"] == "scaricati"
                                                             or ancora_a_mano(raccolta, dati_scheda is not None)) else None,
    }
    if dati_scheda is None:
        return f
    evidenza, altri = dati.avvisi_scheda(dati_scheda)
    k = dati_scheda.get("calcoli") or {}
    righe = [f"Base di gara del servizio: {_euro(k.get('totale_servizio'))}"]
    if k.get("totale_voci_accessorie"):
        righe.append(f"Voci accessorie: {_euro(k['totale_voci_accessorie'])} · totale "
                     f"{_euro(k.get('totale_con_accessorie'))}")
    righe.append(f"Lavori: {_euro(k.get('totale_lavori'))}")
    for x in k.get("fatturato_per_lotto") or []:
        righe.append(f"Fatturato richiesto{' lotto ' + x['lotto'] if x.get('lotto') else ''}: {_euro(x.get('importo'))}")
    f["scheda"] = {"evidenza": evidenza, "altri": altri, "ridotta": dati_scheda.get("qualita") == "ridotta",
                   "info": (f"{dati_scheda['modello']} · prompt {dati_scheda['versione_prompt']} · citazioni non "
                            f"verificate: {dati_scheda['non_verificate']}"
                            + (" · fatta su una versione precedente dell'avviso" if dati_scheda["bando_id"] != g.id
                               else "")),
                   "righe": righe}
    try:
        lotti = esiti_gara(dati_scheda, giorno)
    except Exception as e:
        f["requisiti"] = {"errore": f"Confronto non riuscito: {type(e).__name__}: {e}"}
        return f
    if lotti is None:
        f["requisiti"] = {"errore": "Servono i requisiti per lotto della scheda v2: rifare la scheda."}
        return f
    f["requisiti"] = {"lotti": [{
        "lotto": x.lotto, "esito": x.esito, "testo": x.testo, "condizioni": x.condizioni,
        "requisiti": [{"stato": r.stato, "requisito": r.requisito, "dettaglio": r.dettaglio,
                       "mandante": r.serve_a_un_mandante, "note": r.note} for r in x.esiti]} for x in lotti]}
    f["sintesi"] = sintesi_fascicolo(dati_scheda.get("sintesi"), lotti)
    return f


def sintesi_fascicolo(sintesi: dict | None, lotti: list) -> dict:
    """B4: il testo si compone in codice con gli esiti di oggi. Le frasi di Gemini (dalla sola scheda pubblica) ci
    sono solo se hanno passato il controllo; altrimenti restano gli esiti e la conclusione del programma."""
    from gare import sintesi_ibrida as si

    ibrida = sintesi is not None and sintesi.get("versione_prompt") == si.VERSIONE_PROMPT
    frasi = (sintesi.get("frasi") or {}) if ibrida and sintesi["stato"] == "ok" else {}
    s = {"testo": si.componi(lotti, frasi.get("frasi"), frasi.get("punti")), "con_gemini": bool(frasi),
         "nota": None, "avviso": None}
    if frasi:
        s["nota"] = ("Frasi di Gemini scritte dalla sola scheda pubblica della gara (il curriculum non parte); "
                     "esiti, valori e conclusione calcolati dal programma.")
    elif ibrida and sintesi["stato"] == "scartata":
        s["avviso"] = ("Le frasi di Gemini non rispettavano le regole (" + "; ".join(sintesi.get("problemi") or [])[:300]
                       + "): scartate. Valgono gli esiti calcolati.")
    elif ibrida and sintesi["stato"] == "errore":
        s["avviso"] = "L'ultima richiesta a Gemini non è riuscita: qui solo gli esiti calcolati."
    return s                    # le sintesi di prima del B4 (testo libero, sintesi_v1) stanno in Versioni (sintesi_precedenti)


def sintesi_precedenti(conn, id_procedura: str) -> list[dict]:
    """Le sintesi di prima del B4 (testo libero, sintesi_v1): restano nel database e si vedono in Versioni."""
    if conn.execute("SELECT to_regclass('sintesi_requisiti')").fetchone()[0] is None:
        return []
    righe = conn.execute(
        "SELECT r.creato, r.stato, r.testo, r.modello FROM sintesi_requisiti r JOIN schede_gara s ON s.id = r.scheda_id"
        " JOIN bandi b ON b.id = s.bando_id WHERE b.id_procedura = %s AND r.versione_prompt = 'sintesi_v1'"
        " ORDER BY r.creato DESC LIMIT 10", (id_procedura,)).fetchall()
    return [{"quando": c.isoformat() if c else None, "stato": st, "testo": t, "modello": m} for c, st, t, m in righe]


def _gara(gare: list, id_procedura: str) -> dati.Gara:
    g = next((x for x in gare if x.id_procedura == id_procedura), None)
    if g is None:
        raise RichiestaNonValida("Gara non trovata", 404)
    return g


def api_fascicolo_dati(request: Request, _corpo=None) -> dict:
    return fascicolo_completo(request.query_params.get("id", ""))[0]


def fascicolo_completo(id_procedura: str) -> tuple[dict, dict | None]:
    """(fascicolo per la vetrina, scheda grezza del disciplinare o None)."""
    with db.connetti() as conn:
        gare = dati.leggi_gare(conn)
        g = _gara(gare, id_procedura)
        schede = dati.leggi_schede_ultime(conn)
        storico = dec.storico(conn, "TED", id_procedura)
        versioni = dati.leggi_versioni(conn, id_procedura)
        raccolta = next((r for r in dati.leggi_dati_agenti(conn).raccolte if r["bando_id"] == g.id), None)
        precedenti = sintesi_precedenti(conn, id_procedura)
        righe = ck.leggi(conn, id_procedura).get(id_procedura, [])
    profilo, _ = dati.carica_profilo()
    f = fascicolo(g, schede.get(id_procedura), storico, versioni, oggi(), profilo, raccolta)
    acceso = not demo.attiva()
    return f | {"checklist": checklist_gara(g, schede.get(id_procedura), righe, storico), "curriculum_esempio": curriculum_esempio(), "sintesi_precedenti": precedenti, "azioni": {   # blocco 3
        "sintesi": acceso and bool((f["requisiti"] or {}).get("lotti")),
        "rifai_scheda": acceso and f["scheda"] is not None,
        "riprova_raccolta": acceso and raccolta is not None and raccolta["stato"] != "scaricati"},
        "contenuto_zip": contenuto_zip(g.id_fonte), "redazione": redazione_gara(g, schede.get(id_procedura), storico)}, schede.get(id_procedura)


def contenuto_zip(id_fonte: str) -> dict:
    """Compito 17, blocco 2: quanti file della gara andranno nello ZIP (per la scheda «Fascicolo»)."""
    from gare import fascicolo_zip as fz

    documenti, prodotti = fz.file_della_gara(id_fonte, *((demo.DOCUMENTI_DEMO, demo.PRODOTTI_DEMO) if demo.attiva() else ()))
    return {"documenti": [{"nome": p.name, "byte": p.stat().st_size} for p in documenti],
            "prodotti": [{"nome": p.name, "byte": p.stat().st_size} for p in prodotti],
            "nome": fz.nome_zip(id_fonte), "demo": demo.attiva()}


def api_fascicolo_zip_dati(request: Request, _corpo=None) -> Response:
    """GET ?id=: lo ZIP del fascicolo, costruito al momento (niente sul disco). È una lettura: niente conferma, anche
    nella demo (con LEGGIMI.txt che lo dice)."""
    from gare import fascicolo_zip as fz

    f, dati_scheda = fascicolo_completo(request.query_params.get("id", ""))
    quando = datetime.combine(oggi(), datetime.now().time().replace(microsecond=0))     # nella demo: la data della demo
    documenti, prodotti = fz.file_della_gara(f["id_fonte"], *((demo.DOCUMENTI_DEMO, demo.PRODOTTI_DEMO) if demo.attiva() else ()))
    voci = fz.voci_fascicolo(f, dati_scheda, f["checklist"], documenti, prodotti, quando, demo.attiva())
    return Response(fz.zip_fascicolo(voci, quando), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{fz.nome_zip(f["id_fonte"])}"',
                             "X-Content-Type-Options": "nosniff"})


def checklist_gara(g, dati_scheda: dict | None, righe: list[dict], storico: list) -> dict:
    giorno = oggi()
    voci = ck.applica(ck.voci_della_gara(g, dati_scheda), righe)
    return {"voci": [v.come_dict(giorno) for v in voci], "riassunto": ck.riassunto(voci, giorno),
            "con_scheda": dati_scheda is not None, "giorni_avviso": ck.GIORNI_AVVISO,
            "partecipo": bool(storico) and storico[0].decisione == "partecipo"}


def api_checklist_dati(request: Request, corpo: dict) -> dict:
    """Compito 17, blocco 1. GET ?id=: la checklist della gara. POST {id_procedura, azione 'spunta'|'aggiungi'|'togli',
    chiave, fatto, nota, testo, scadenza}: una riga nuova (non si cancella mai nulla). Funziona anche nella demo
    (scrive nello schema demo, come il timbro)."""
    post = request is not None and request.method == "POST"
    id_procedura = str((corpo.get("id_procedura") if post else request.query_params.get("id")) or "")
    with db.connetti() as conn:
        if post:
            db.applica_migrazioni(conn)            # la 012 anche nello schema demo, se non c'è ancora
        g = _gara(dati.leggi_gare(conn), id_procedura)
        dati_scheda = dati.leggi_schede_ultime(conn).get(id_procedura)
        storico = dec.storico(conn, "TED", id_procedura)
        righe = ck.leggi(conn, id_procedura).get(id_procedura, [])
        if post:
            voci = ck.applica(ck.voci_della_gara(g, dati_scheda), righe)
            try:
                nuove = ck.modifica(corpo, voci, oggi())
            except ck.VoceNonValida as e:
                raise RichiestaNonValida(str(e)) from e
            for riga in nuove:
                ck.registra(conn, id_procedura, riga, dec.nome_utente())
            righe = ck.leggi(conn, id_procedura).get(id_procedura, [])
    _DATI_ARCHIVIO["dati"] = None
    return checklist_gara(g, dati_scheda, righe, storico)


def api_decisione_dati(_request, corpo: dict) -> dict:
    """Il timbro: stessa validazione e stesso salvataggio del modulo della vista classica."""
    id_procedura = str(corpo.get("id_procedura") or "")
    scelta = corpo.get("decisione")
    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), id_procedura)
        try:
            d = dec.valida(dec.Decisione("TED", g.id_procedura, g.id, scelta,
                                         corpo.get("motivo_scarto") if scelta == "scarto" else None,
                                         str(corpo.get("nota") or "")[:500], dec.nome_utente(), g.scadenza))
        except dec.DecisioneNonValida as e:
            raise RichiestaNonValida(str(e)) from e
        dec.registra(conn, d)
    _DATI_ARCHIVIO["dati"] = None                  # l'Archivio mostra subito il nuovo timbro
    return {"ok": True, "etichetta": d.etichetta, "chi": d.chi, "messaggio": f"Registrato per {g.id_fonte}: {dec.DECISIONI[scelta]}"}


# ---------------------------------------------------------------- compito 13: pulsante «Avvia ora»

def _ora_locale(v: datetime | None) -> str | None:
    return v.astimezone().isoformat() if v else None      # giro.ps1 scrive l'ora locale senza fuso


def stato_giro() -> dict:
    """Giro in corso (pianificato o manuale, stesso lucchetto) e ultimo giro registrato. In demo: niente."""
    if demo.attiva():
        return {"disponibile": False, "in_corso": False, "passo": None, "ultimo": None}
    a = avvio_manuale.leggi_avanzamento()
    giri = automazione.leggi_ultimi_giri()
    ultimo = max(giri.values(), key=lambda g: g.inizio or datetime.min, default=None)
    return {
        "disponibile": True, "in_corso": a is not None or avvio_manuale.giro_in_corso(),
        "passo": None if a is None else {"giro": a.giro, "modo": a.modo, "passo": a.passo,
                                         "nome": avvio_manuale.NOMI_PASSO.get(a.passo, a.passo),
                                         "inizio": _ora_locale(a.inizio)},
        "ultimo": None if ultimo is None else {"giro": ultimo.giro, "modo": ultimo.modo, "esito": ultimo.esito,
                                               "inizio": _ora_locale(ultimo.inizio), "fine": _ora_locale(ultimo.fine),
                                               "passi": ultimo.passi, "numeri": _numeri_giro(ultimo)},
    }


_NUMERI_GIRI: dict = {}          # (inizio, fine) -> numeri: un giro finito non cambia più


def _numeri_giro(u) -> dict | None:
    """Compito 15: i numeri dell'ultimo giro finito, con le righe dell'avviso di fine giro. None se non si leggono."""
    if u.inizio is None or u.fine is None:
        return None
    chiave = (u.inizio, u.fine)
    if chiave not in _NUMERI_GIRI:
        try:
            with db.connetti() as conn:
                n = dati.numeri_giro(conn, u.inizio, u.fine)
        except Exception:                               # database giù: l'avviso mostra solo l'esito
            return None
        _NUMERI_GIRI.clear()
        _NUMERI_GIRI[chiave] = n | {"righe": dati.righe_numeri_giro(n)}
    return _NUMERI_GIRI[chiave]


def conferma_giro(coda: int, spesa) -> dict:
    """Cosa mostrare prima di partire: schede in coda e quanto resta dei tetti (None = nessun tetto)."""
    residui, superati = {}, []
    if spesa is not None:
        for periodo, tetto in spesa.tetti.items():
            speso = spesa.spese_eur.get(periodo, 0.0)
            residui[periodo] = None if not tetto else round(max(0.0, tetto - speso), 2)
            if tetto and speso >= tetto:
                superati.append(periodo)
    gratuito = spesa is not None and spesa.piano == "gratuito"
    if not superati:
        avviso = None
    elif gratuito:      # decisione di Paolo (05/12/2026): col piano gratuito i tetti in euro sono solo informativi
        avviso = ("Tetto superato nella spesa equivalente: col piano gratuito è solo un'informazione, il giro fa anche "
                  "le schede. Frenano solo i limiti del piano (richieste al minuto e al giorno).")
    else:
        avviso = ("Tetto di spesa raggiunto: il giro farà la ricerca e si fermerà prima delle schede, come quello "
                  "automatico.")
    return {"coda": coda, "residui": residui, "tetti_superati": superati, "gratuito": gratuito, "avviso": avviso}


AVVISO_FATTURAZIONE = ("Piano gratuito: nessun addebito. Attenzione: se sul progetto Google è attiva la fatturazione, "
                       "le chiamate si pagano davvero e i tetti vanno riattivati scegliendo 'a pagamento'.")


def stati_spesa(spesa) -> dict:
    """Stato di ogni periodo; col piano gratuito un tetto superato è solo informativo (non blocca)."""
    stati = {k: spesa.stato(k) for k in spesa.spese_eur}
    if spesa.piano == "gratuito":
        stati = {k: "superato (solo informativo)" if v == "superato" else v for k, v in stati.items()}
    return stati


def api_giro_dati(_request=None, _corpo=None) -> dict:
    if demo.attiva():
        raise RichiestaNonValida("Nella demo i giri sono spenti", 403)
    with db.connetti() as conn:
        coda = dati.leggi_coda_schede(conn)
        spesa = dati.leggi_spesa(conn, imp_mod.carica())
    return stato_giro() | {"conferma": conferma_giro(coda, spesa)}


def api_avvia_giro_dati(_request, corpo: dict) -> dict:
    if demo.attiva():
        raise RichiestaNonValida("Nella demo i giri sono spenti", 403)
    if corpo.get("conferma") is not True:
        raise RichiestaNonValida("Serve la conferma: il giro usa TED, il modello locale e le API delle schede")
    try:
        pid = avvio_manuale.avvia()
    except avvio_manuale.AvvioNonPossibile as e:
        raise RichiestaNonValida(str(e), 409) from e
    return {"avviato": True, "pid": pid, "messaggio": "Giro avviato: l'avanzamento compare nel flusso degli eventi"}


# ---------------------------------------------------------------- menu: chiavi, spesa, impostazioni, esecuzione

def stato_chiave() -> dict:
    """MAI la chiave: solo se c'è, da dove viene e le ultime 4 cifre."""
    if demo.attiva():
        return {"demo": True, "impostata": False, "ultime4": None, "origine": None}
    c = segreti.leggi_chiave()
    return {"demo": False, "impostata": c is not None, "ultime4": c.valore[-4:] if c else None,
            "origine": c.origine if c else None}


DESCRIZIONE_PROFILI = {
    "solo_api": "tutto con le API (nessun modello locale)",
    "base": "PC senza GPU: valutazione rapida in locale, schede via API",
    "standard": "GPU da 12-16 GB: valutazione rapida in locale, schede via API",
    "dati_in_casa": "tutto in locale (niente API)",
}


def limiti_piano_gratuito(conn, imp, ora: datetime | None = None) -> dict | None:
    """Compito 16: i limiti del piano gratuito del modello scelto (come nel Riepilogo della vista classica)."""
    from gare.costi import FUSO

    if imp.piano != "gratuito" or not imp.modello_gemini:
        return None
    lim = dati.limiti_gratuiti(imp.modello_gemini)
    uso = dati.leggi_uso_modello(conn, imp.modello_gemini)
    return {"modello": imp.modello_gemini, "non_disponibile": lim.non_disponibile, "verificato": lim.verificato,
            "google_429": dati.limite_google_recente(uso, ora or datetime.now(FUSO)),
            "contatori": [{"nome": k.nome, "usato": k.usato, "limite": k.limite, "quota": k.quota, "stato": k.stato}
                          for k in dati.contatori_limiti(uso, lim)]}


def api_menu_dati(_request=None, _corpo=None) -> dict:
    imp = imp_mod.carica()
    with db.connetti() as conn:
        spesa = dati.leggi_spesa(conn, imp)
        totale_demo = dati.leggi_totale_chiamate(conn) if demo.attiva() else None
        limiti = None if demo.attiva() else limiti_piano_gratuito(conn, imp)
    servizi = [dati.stato_database(db.connetti), dati.stato_profilo()]
    p = automazione.leggi_stato_pianificatore()
    giri = {} if demo.attiva() else automazione.leggi_ultimi_giri()
    return {
        "demo": demo.attiva(), "info_demo": demo.BANNER if demo.attiva() else None,
        "chiave": stato_chiave(),
        "modello": None if demo.attiva() else {
            "attuale": imp.modello_gemini, "descrizione": dati.descrivi_prezzo(imp.modello_gemini) if imp.modello_gemini else "",
            "da": imp.origini.get("modello_gemini")},
        "spesa": None if spesa is None else {
            "piano": spesa.piano, "periodi": {k: round(v, 4) for k, v in spesa.spese_eur.items()},
            "tetti": spesa.tetti, "stati": stati_spesa(spesa),
            "avviso_piano": AVVISO_FATTURAZIONE if spesa.piano == "gratuito" else None,
            "uso_oggi": spesa.uso_giorno, "totale_demo": totale_demo, "limiti": limiti},
        "impostazioni": {"piano": imp.piano, "tetto_giorno_eur": imp.tetto_giorno_eur,
                         "tetto_settimana_eur": imp.tetto_settimana_eur, "tetto_mese_eur": imp.tetto_mese_eur,
                         "cambio_usd_eur": imp.cambio_usd_eur, "qualita_grafica": imp.qualita_grafica,
                         "profilo_hardware": imp.profilo_hardware, "modello_locale": imp.modello_locale,
                         "profili_hardware": DESCRIZIONE_PROFILI, "giorni_avviso_studio": imp.giorni_avviso_studio},
        "servizi": [{"nome": s.nome, "colore": s.colore, "testo": s.frase} for s in servizi],
        "esecuzione": {"spenta": demo.attiva(), "attivo": p.attivo, "in_corso": p.in_corso, "prossimo": p.prossimo,
                       "prossimo_alle": p.prossimo_alle.isoformat() if p.prossimo_alle else None,
                       "avviso": None if demo.attiva() else automazione.avviso_mattina(giri),
                       "giri": {k: {"inizio": v.inizio.isoformat() if v.inizio else None, "esito": v.esito,
                                    "passi": v.passi, "modo": v.modo} for k, v in giri.items()},
                       "giro": stato_giro()},
    }


_MODELLI_DELLA_CHIAVE: dict[str, list[str]] = {}       # maschera della chiave -> modelli adatti (ultima verifica)


def _modelli_descritti(modelli: list[str], piano: str) -> list[dict]:
    return [{"nome": m, "descrizione": dati.descrivi_prezzo(m),
             "non_disponibile": piano == "gratuito" and dati.limiti_gratuiti(m).non_disponibile} for m in modelli]


def api_chiave_dati(_request, corpo: dict, verifica=None) -> dict:
    """Compito 16: salva (predefinita), verifica, elimina (con conferma), modello (scelto fra quelli verificati)."""
    if demo.attiva():
        raise RichiestaNonValida("Nella demo le chiavi API sono disattivate", 403)
    azione = corpo.get("azione") or "salva"
    if azione == "salva":
        try:
            segreti.salva_chiave(str(corpo.get("chiave") or ""))
        except segreti.ChiaveNonValida as e:
            raise RichiestaNonValida(str(e)) from e
        return stato_chiave()
    chiave = segreti.leggi_chiave()
    if chiave is None:
        raise RichiestaNonValida("Nessuna chiave salvata")
    maschera = segreti.maschera(chiave.valore)
    imp = imp_mod.carica()
    if azione == "verifica":                    # una chiamata a Google (elenco dei modelli): gratuita
        ok, messaggio, modelli = (verifica or segreti.verifica_gemini)(chiave.valore)
        adatti = dati.modelli_per_scheda(modelli) if ok else []
        _MODELLI_DELLA_CHIAVE[maschera] = adatti
        return stato_chiave() | {"verifica": {"ok": ok, "messaggio": messaggio,
                                              "modelli": _modelli_descritti(adatti, imp.piano)}}
    if azione == "elimina":
        if corpo.get("conferma") is not True:
            raise RichiestaNonValida("Serve la conferma per eliminare la chiave")
        if chiave.origine != "file":
            raise RichiestaNonValida("La chiave viene da una variabile d'ambiente: qui si elimina solo quella del file")
        segreti.elimina_chiave("gemini")
        _MODELLI_DELLA_CHIAVE.pop(maschera, None)
        return stato_chiave()
    if azione == "modello":
        scelto = str(corpo.get("modello") or "")
        if scelto not in _MODELLI_DELLA_CHIAVE.get(maschera, []):
            raise RichiestaNonValida("Modello non nell'elenco della chiave: premi prima «Verifica»")
        imp_mod.salva(replace(imp, modello_gemini=scelto))
        return stato_chiave() | {"modello": scelto}
    raise RichiestaNonValida("Azione non valida")


def percorso_lms() -> Path | None:
    """Come giro.ps1: lms nel PATH, altrimenti .lmstudio/bin/lms.exe nella cartella dell'utente."""
    import shutil
    trovato = shutil.which("lms")
    if trovato:
        return Path(trovato)
    p = Path.home() / ".lmstudio" / "bin" / "lms.exe"
    return p if p.exists() else None


def modelli_locali(esegui=None) -> dict:
    """Compito 16: i modelli di testo installati in LM Studio (`lms ls --json`), per la tendina delle Impostazioni.
    Se LM Studio non risponde resta il testo libero, con l'avviso. esegui: per i test (restituisce lo stdout)."""
    import subprocess
    if esegui is None:
        lms = percorso_lms()
        if lms is None:
            return {"disponibile": False, "modelli": [], "avviso": "LM Studio non trovato: scrivi il nome del modello a mano."}

        def esegui():
            return subprocess.run([str(lms), "ls", "--json"], capture_output=True, text=True, timeout=15,
                                  encoding="utf-8", errors="replace").stdout
    try:
        elenco = json.loads(esegui() or "")
        modelli = sorted({m["modelKey"] for m in elenco if isinstance(m, dict) and m.get("type") == "llm"
                          and imp_mod.MODELLO_LOCALE_VALIDO.match(str(m.get("modelKey") or ""))})
    except Exception:                              # json rovinato, timeout, lms che non parte
        return {"disponibile": False, "modelli": [], "avviso": "LM Studio non risponde: scrivi il nome del modello a mano."}
    if not modelli:
        return {"disponibile": False, "modelli": [], "avviso": "Nessun modello di testo installato in LM Studio."}
    return {"disponibile": True, "modelli": modelli, "avviso": None}


def api_modelli_locali_dati(_request=None, _corpo=None) -> dict:
    if demo.attiva():
        raise RichiestaNonValida("Nella demo i modelli locali non si cambiano", 403)
    return modelli_locali()


def api_impostazioni_dati(_request, corpo: dict) -> dict:
    if demo.attiva():
        raise RichiestaNonValida("Nella demo le impostazioni non si salvano (la qualità grafica resta in questo browser)",
                                 403)
    attuali = imp_mod.carica()
    campi = {}
    for nome in ("tetto_giorno_eur", "tetto_settimana_eur", "tetto_mese_eur", "cambio_usd_eur"):
        if nome in corpo:
            v = corpo[nome]
            if v in (None, ""):
                campi[nome] = None
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                campi[nome] = float(v)
            else:
                raise RichiestaNonValida(f"{nome}: numero non valido")
    for nome in ("piano", "qualita_grafica"):
        if nome in corpo:
            campi[nome] = str(corpo[nome])
    if "giorni_avviso_studio" in corpo:                          # compito 17
        v = corpo["giorni_avviso_studio"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v):
            raise RichiestaNonValida("Giorni di avviso: numero intero non valido")
        campi["giorni_avviso_studio"] = int(v)
    origini = dict(attuali.origini)
    for nome in ("profilo_hardware", "modello_locale"):        # compito 16: dal gioco, non più dal .env
        if nome in corpo and str(corpo[nome] or "").strip() != getattr(attuali, nome):
            campi[nome] = str(corpo[nome] or "").strip()
            origini[nome] = "impostazioni"
    modello = attuali.modello_gemini if attuali.origini.get("modello_gemini") == "impostazioni" else None
    try:
        imp_mod.salva(replace(attuali, modello_gemini=modello, origini=origini, **campi))
    except ValueError as e:
        raise RichiestaNonValida(str(e)) from e
    return api_menu_dati()["impostazioni"]


# ---------------------------------------------------------------- Fase 3: Bacheca, Calendario, Cantiere, eventi

SCAGLIONI_LAVORI = (1_000_000, 5_000_000, 20_000_000)   # € di lavori: gru e ponteggi in 4 grandezze
GIORNI_CHIUSURA = 7                                       # cantiere «in chiusura» a 7 giorni o meno dalla scadenza
_cache_servizi = {"quando": 0.0, "valore": None}


def fine_giornata(giorno: date) -> datetime:
    from gare.costi import FUSO
    return datetime.combine(giorno, time(23, 59, 59), FUSO)


def importo_breve(v: float | None) -> str:
    if not v:
        return "—"
    if v >= 1_000_000:
        return f"{v / 1_000_000:.2f} M€".replace(".", ",")
    return f"{round(v / 1000)} k€"


def servizi() -> list[dict]:
    """Lampadine della Bacheca: gli stessi semafori del Riepilogo (letti al massimo una volta al minuto).

    Chiave Gemini: solo «presente» e le ultime 4 cifre, mai la chiave.
    """
    if _cache_servizi["valore"] is not None and orologio.monotonic() - _cache_servizi["quando"] < 60:
        return _cache_servizi["valore"]
    lista = [dati.stato_database(db.connetti)]
    if demo.attiva():
        lista += [dati.Semaforo("LM Studio", "giallo", "Non usato nella demo"),
                  dati.Semaforo("Chiave Gemini", "giallo", "Non usata nella demo")]
    else:
        from gare.triage import Configurazione
        config = Configurazione.da_env()
        lista.append(dati.stato_lm_studio(config.url, config.modello))
        c = segreti.leggi_chiave()
        lista.append(dati.Semaforo("Chiave Gemini", "verde" if c else "rosso",
                                   f"presente, termina con ••••{c.valore[-4:]}" if c else "assente: inseriscila da Chiavi"))
    lista.append(dati.stato_profilo())
    p = automazione.leggi_stato_pianificatore()
    lista.append(dati.Semaforo("Pianificatore", "giallo" if demo.attiva() else "verde" if p.attivo else "rosso",
                               "spento nella demo" if demo.attiva() else "acceso" if p.attivo
                               else "non attivo: avvialo con Avvia_gestionale.bat"))
    valore = [{"nome": x.nome, "colore": x.colore, "testo": x.frase} for x in lista]
    _cache_servizi.update(quando=orologio.monotonic(), valore=valore)
    return valore


def bacheca(d: dict, lampadine: list[dict]) -> dict:
    """Il Riepilogo appeso in piazza: stessi numeri della pagina Riepilogo."""
    r = dati.riepiloga(d["gare"], d["ultima"], d["oggi"])
    u = d["ultima"]
    conta = {k: 0 for k in dec.DECISIONI}
    for x in d["decisioni"].values():
        conta[x.decisione] = conta.get(x.decisione, 0) + 1
    per_id = {g.id_procedura: g for g in d["gare"]}
    ultime = sorted((x for x in d["decisioni"].values() if x.creato), key=lambda x: x.creato, reverse=True)[:4]
    sp = d["spesa"]
    return {
        "ricerca": None if not u else {
            "iniziata": u.iniziata.isoformat() if u.iniziata else None, "finita": u.finita.isoformat() if u.finita else None,
            "trovati": u.trovati, "nuovi": u.nuovi, "rettifiche": u.rettifiche, "errore": getattr(u, "errore", None)},
        "gare": {"totale": r.totale, "passano": r.passano, "pertinenti": r.pertinenti, "non_pertinenti": r.non_pertinenti,
                 "da_valutare": r.da_valutare, "scadono_7_giorni": r.scadono_7_giorni},
        "decisioni": {"conta": conta, "nomi": dec.DECISIONI,
                      "da_decidere": len(dati.gare_da_decidere(d["gare"], d["decisioni"], d["oggi"])),
                      "ultime": [{"id_procedura": x.id_procedura,
                                  "id_fonte": per_id[x.id_procedura].id_fonte if x.id_procedura in per_id else x.id_procedura,
                                  "etichetta": x.etichetta, "chi": x.chi, "quando": x.creato.isoformat()} for x in ultime]},
        "servizi": lampadine,
        "spesa": None if sp is None else {"piano": sp.piano, "periodi": {k: round(v, 4) for k, v in sp.spese_eur.items()},
                                          "tetti": sp.tetti, "stati": stati_spesa(sp)},
    }


def proroghe(d: dict) -> list[dict]:
    """C4: gare in Partecipo con la scadenza cambiata da una rettifica (avviso rosso in Calendario e Bacheca)."""
    procedure = {g.id_fonte: g.id_procedura for g in d["gare"]}
    return [{"testo": p.testo, "id_fonte": p.id_fonte, "titolo": p.titolo, "id_procedura": procedure.get(p.id_fonte)}
            for p in d.get("proroghe") or []]


def avvisi_checklist(d: dict) -> list[dict]:
    """Compito 17, blocco 1: voci non spuntate delle gare in Partecipo che scadono entro ck.GIORNI_AVVISO giorni."""
    giorno = d["oggi"]
    return [{"id_procedura": c.id_procedura, "id_fonte": c.id_fonte, "titolo": c.titolo, "testo": v.testo,
             "scadenza": v.scadenza.isoformat(), "giorni": v.giorni(giorno), "urgenza": v.urgenza(giorno)}
            for c in d.get("checklist") or [] for v in ck.avvisi(c.voci, giorno)]


def calendario(d: dict) -> dict:
    """Le scadenze dello Scadenziario (gare in Partecipo e Da approfondire), con il colore del giorno."""
    giorno = d["oggi"]
    return {"oggi": giorno.isoformat(), "proroghe": proroghe(d), "checklist": avvisi_checklist(d), "scadenze": [{
        "data": x.data.isoformat(), "ora": x.ora, "tipo": x.tipo, "tipo_nome": scad.TIPI[x.tipo], "id_fonte": x.id_fonte,
        "id_procedura": x.id_procedura, "titolo": x.titolo, "decisione": x.decisione,
        "decisione_nome": dec.DECISIONI.get(x.decisione, x.decisione), "origine": x.origine, "giorni": x.giorni(giorno),
        "urgenza": x.urgenza(giorno)} for x in d["scadenze"]]}


def scaglione(lavori: float | None) -> int:
    """1-4: la grandezza di gru e ponteggi segue l'importo dei lavori."""
    if not lavori:
        return 1
    return 1 + sum(lavori >= soglia for soglia in SCAGLIONI_LAVORI)


def fase_cantiere(giorni: int | None) -> str:
    if giorni is None or giorni > GIORNI_CHIUSURA:
        return "preparazione"
    return "chiusura" if giorni >= 0 else "presentata"


NOMI_FASE = {"preparazione": "offerta in preparazione", "chiusura": "in chiusura", "presentata": "offerta presentata?"}


def cantiere(d: dict) -> dict:
    """Un lotto di cantiere per ogni gara in Partecipo (decisione corrente)."""
    giorno = d["oggi"]
    lotti = []
    for g in d["gare"]:
        x = d["decisioni"].get(g.id_procedura)
        if x is None or x.decisione != "partecipo":
            continue
        calcoli = (d["schede"].get(g.id_procedura) or {}).get("calcoli") or {}
        lavori = calcoli.get("totale_lavori")
        giorni = g.giorni_mancanti(giorno)
        fase = fase_cantiere(giorni)
        lotti.append({"id_procedura": g.id_procedura, "id_fonte": g.id_fonte, "titolo": g.titolo,
                      "stazione": g.stazione_appaltante, "importo": _euro(sum(g.importi_lotti)) if g.importi_lotti else "—",
                      "lavori": _euro(lavori) if lavori else None, "lavori_breve": importo_breve(lavori),
                      "scadenza": g.scadenza.isoformat() if g.scadenza else None, "giorni": giorni,
                      "fase": fase, "fase_nome": NOMI_FASE[fase], "scaglione": scaglione(lavori)})
    lotti.sort(key=lambda c: (c["giorni"] is None, c["giorni"] if c["giorni"] is not None else 0))
    return {"lotti": lotti}


NOMI_GIRO = {"mattina": "del mattino", "sera": "della sera", "manuale": "manuale (Avvia ora)"}


def eventi(d: dict, creati_bandi: dict, quanti: int = 12, giri: dict | None = None,
           avanzamento: "avvio_manuale.Avanzamento | None" = None) -> list[dict]:
    """Flusso degli eventi, dai dati veri: bandi arrivati o scartati dal filtro, ricerche, schede pronte, decisioni,
    giri (in corso, finiti, con errori). Mai dopo la fine di «oggi» (nella demo il 01/12/2026: niente eventi «dal
    futuro»). I giri arrivano da logs/ (mai nella demo)."""
    limite = fine_giornata(d["oggi"])
    per_id = {g.id_procedura: g for g in d["gare"]}
    elenco = []
    for g in d["gare"]:
        quando = creati_bandi.get(g.id)
        if quando and g.passa is False:
            motivo = g.motivi_scarto[0] if g.motivi_scarto else "fuori profilo"
            elenco.append({"tipo": "scartata", "quando": quando, "id_procedura": g.id_procedura,
                           "testo": f"Scartata dal filtro {g.id_fonte} · {motivo}"})
        elif quando:
            regioni = g.regioni_effettive[0]
            regione = (", ".join(regioni[:2]) + (f" +{len(regioni) - 2}" if len(regioni) > 2 else "")) or "regione n.d."
            elenco.append({"tipo": "bando", "quando": quando, "id_procedura": g.id_procedura,
                           "testo": f"Nuovo bando {g.id_fonte} · {regione} · {importo_breve(sum(g.importi_lotti))}"})
    u = d.get("ultima")
    if u and u.finita:
        testo = (f"Ricerca TED: errore · {u.errore}" if getattr(u, "errore", None)
                 else f"Ricerca TED: {u.trovati or 0} trovati, {u.nuovi or 0} nuovi")
        elenco.append({"tipo": "errore" if getattr(u, "errore", None) else "ricerca", "quando": u.finita,
                       "id_procedura": None, "testo": testo})
    for g in (giri or {}).values():
        if g.fine:
            sbagliati = [k for k, v in g.passi.items() if k != "lm_studio" and str(v) != "0"]
            testo = f"Giro {NOMI_GIRO.get(g.giro, g.giro)} finito · " + (
                "ok" if g.esito == "ok" else f"errori ({', '.join(sbagliati) or g.esito})")
            elenco.append({"tipo": "giro" if g.esito == "ok" else "errore", "quando": g.fine.astimezone(),
                           "id_procedura": None, "testo": testo})
    if avanzamento is not None:
        elenco.append({"tipo": "in_corso", "quando": (avanzamento.ora or avanzamento.inizio or datetime.now()).astimezone(),
                       "id_procedura": None, "testo": f"Giro {NOMI_GIRO.get(avanzamento.giro, avanzamento.giro)} in corso · "
                       f"{avvio_manuale.NOMI_PASSO.get(avanzamento.passo, avanzamento.passo)}"})
    per_bando = {g.id: g for g in d["gare"]}
    for r in (d.get("raccolte") or {}).values():
        g = per_bando.get(r["bando_id"])
        if g and r.get("aggiornato"):
            testo = {"scaricati": f"Documenti scaricati {g.id_fonte} · {len(r['file'])} file",
                     "da_controllare": f"Documenti da controllare {g.id_fonte}",
                     "da_caricare_a_mano": f"Documenti da caricare a mano {g.id_fonte}",
                     "errore": f"Raccoglitore: errore su {g.id_fonte}, si riprova"}[r["stato"]]
            elenco.append({"tipo": "documenti" if r["stato"] == "scaricati" else "a_mano" if r["stato"] != "errore"
                           else "errore", "quando": r["aggiornato"], "id_procedura": g.id_procedura, "testo": testo})
    for idp, s in d["schede"].items():
        if s.get("creato") and idp in per_id:
            elenco.append({"tipo": "scheda", "quando": s["creato"], "id_procedura": idp,
                           "testo": f"Scheda pronta {per_id[idp].id_fonte}"})
    for idp, x in d["decisioni"].items():
        if x.creato and idp in per_id:
            elenco.append({"tipo": "decisione", "quando": x.creato, "id_procedura": idp,
                           "testo": f"{x.etichetta} · {per_id[idp].id_fonte}"})
    for e in elenco:          # orari senza fuso (file dei giri, dati di prova): ora locale
        if e["quando"].tzinfo is None:
            e["quando"] = e["quando"].astimezone()
    elenco = [e for e in elenco if e["quando"] <= limite]
    elenco.sort(key=lambda e: e["quando"], reverse=True)
    return [e | {"quando": e["quando"].isoformat()} for e in elenco[:quanti]]


def _creati_bandi(conn, gare: list) -> dict:
    ids = [g.id for g in gare]
    if not ids:
        return {}
    return dict(conn.execute("SELECT id, creato FROM bandi WHERE id = ANY(%s)", (ids,)).fetchall())


def api_luoghi_dati(_request=None, _corpo=None) -> dict:
    d = _leggi_tutto()
    with db.connetti() as conn:
        creati = _creati_bandi(conn, d["gare"])
    giri = None if demo.attiva() else automazione.leggi_ultimi_giri()
    avanzamento = None if demo.attiva() else avvio_manuale.leggi_avanzamento()
    studio = scadenze_studio(d["oggi"])                          # compito 17: DURC, polizze, iscrizioni
    return {"bacheca": bacheca(d, servizi()) | {"proroghe": proroghe(d), "checklist": avvisi_checklist(d),
                                                "studio": studio["avvisi"], "studio_da_inserire": studio["da_inserire"]},
            "calendario": calendario(d) | {"studio": studio["scadenze"], "studio_soglia": studio["soglia"]},
            "cantiere": cantiere(d), "archivio": {"totale": len(d["gare"])},
            "eventi": eventi(d, creati, giri=giri, avanzamento=avanzamento)}


def api_raccoglitore_dati(_request=None, _corpo=None) -> dict:
    """Pannello del Raccoglitore: copertura per piattaforma, documenti scaricati, gare bloccate e perché, ultimo giro."""
    from gare.raccoglitore.archivio import copertura
    if demo.attiva():
        return {"demo": True, "copertura": [], "scaricate": [], "bloccate": [], "ultimo_giro": None}
    with db.connetti() as conn:
        raccolte = dati.leggi_dati_agenti(conn).raccolte
    giri = automazione.leggi_ultimi_giri()
    con = [g for g in giri.values() if g.inizio and "raccoglitore" in g.passi]
    u = max(con, key=lambda g: g.inizio, default=None)

    def voce(r):
        return raccolta_breve(r) | {"id_fonte": r["id_fonte"], "titolo": r["titolo"], "piattaforma": r["piattaforma"],
                                    "quando": r["aggiornato"].isoformat() if r["aggiornato"] else None}
    return {"demo": False, "copertura": copertura(raccolte),
            "scaricate": [voce(r) for r in raccolte if r["stato"] == "scaricati"][:30],
            "bloccate": [voce(r) for r in raccolte if r["stato"] != "scaricati"][:30],
            "ultimo_giro": None if u is None else {"giro": NOMI_GIRO.get(u.giro, u.giro), "inizio": u.inizio.isoformat(),
                                                   "ok": str(u.passi["raccoglitore"]) == "0"}}


# ---------------------------------------------------------------- compito 16: log dei giri (Esecuzione)

NOME_LOG = re.compile(r"^giro_\d{8}_(mattina|sera|manuale)\.log$")
RIGHE_LOG = 400
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_ERRORE_LOG = re.compile(r"ERRORE|Traceback|Exception|errore di rete|codice di uscita [1-9-]", re.IGNORECASE)


def elenco_log(cartella: Path | None = None) -> list[str]:
    cartella = cartella or automazione.CARTELLA_LOGS
    if not cartella.exists():
        return []
    log = [p for p in cartella.iterdir() if p.is_file() and NOME_LOG.match(p.name)]
    return [p.name for p in sorted(log, key=lambda p: p.stat().st_mtime, reverse=True)]       # dal più recente


def righe_log(testo: str, quante: int = RIGHE_LOG) -> list[str]:
    """Le ultime righe, pulite: niente codici di colore e una sola riga per le barre di avanzamento di LM Studio."""
    righe = []
    for r in testo.splitlines():
        r = _ANSI.sub("", r).replace("\r", "").rstrip()
        if not r.strip() or not any(c.isalnum() for c in r):
            continue
        if righe and r.lstrip().startswith("Loading ") and righe[-1].lstrip().startswith("Loading "):
            righe[-1] = r                       # avanzamento: si tiene l'ultima
            continue
        righe.append(r)
    return righe[-quante:]


def api_log_dati(request, _corpo=None, cartella: Path | None = None) -> dict:
    """Solo i file logs/giro_<data>_<giro>.log, scelti da un elenco: il nome si confronta, mai un percorso libero."""
    if demo.attiva():
        raise RichiestaNonValida("Nella demo non ci sono giri né log", 403)
    cartella = cartella or automazione.CARTELLA_LOGS
    file = elenco_log(cartella)
    richiesto = request.query_params.get("file") if request is not None else None
    if not file:
        return {"file": [], "nome": None, "righe": [], "errori": []}
    if richiesto and richiesto not in file:
        raise RichiestaNonValida("Log non trovato", 404)
    nome = richiesto or file[0]
    percorso = cartella / nome
    with open(percorso, "rb") as f:                 # solo la coda: i log del giorno possono essere lunghi
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 1_000_000))
        testo = f.read().decode("utf-8-sig", errors="replace")
    righe = righe_log(testo)
    return {"file": file[:60], "nome": nome, "righe": righe,
            "errori": [i for i, r in enumerate(righe) if _ERRORE_LOG.search(r)]}


# ---------------------------------------------------------------- compito 16, blocco 3: azioni che accodano o costano

def _conferma(corpo: dict, cosa: str) -> None:
    if demo.attiva():
        raise RichiestaNonValida(f"Nella demo {cosa} è spento", 403)
    if corpo.get("conferma") is not True:
        raise RichiestaNonValida(f"Serve la conferma per {cosa}")


def _gara_e_scheda(conn, id_procedura: str) -> tuple:
    g = _gara(dati.leggi_gare(conn), id_procedura)
    return g, dati.leggi_schede_ultime(conn).get(g.id_procedura)


def api_sintesi_dati(request: Request, corpo: dict) -> dict:
    """B4. GET: cosa costa e se si può (prima della conferma). POST {id_procedura, conferma}: UNA chiamata a Gemini
    con la sola scheda pubblica; il testo si compone in codice con gli esiti (il curriculum non parte mai)."""
    from gare import sintesi_ibrida as si
    from gare.costi import ConfigurazioneCosti
    from gare.db_schede import ArchivioSchede
    from gare.llm_api import ConfigGemini, ErroreAPI

    if demo.attiva():
        raise RichiestaNonValida("Nella demo le API sono spente", 403)
    post = request is not None and request.method == "POST"
    id_procedura = str((corpo.get("id_procedura") if post else request.query_params.get("id")) or "")
    if post:
        _conferma(corpo, "la sintesi")
    with db.connetti() as conn:
        db.applica_migrazioni(conn)
        g, dati_scheda = _gara_e_scheda(conn, id_procedura)
        if dati_scheda is None or esiti_gara(dati_scheda, oggi()) is None:
            raise RichiestaNonValida("Serve prima la scheda del disciplinare con i requisiti per lotto", 409)
        try:
            if not post:
                modello = ConfigGemini.da_env().modello
                nomi = si.nomi_requisiti(dati_scheda["scheda"], (dati_scheda.get("data_pubblicazione") or oggi()).year)
                c = si.controlli(ArchivioSchede(conn), imp_mod.carica(), modello,
                                 len(si.materiale(g.titolo, dati_scheda["scheda"], nomi)))
                return c | {"possibile": True, "requisiti": len(nomi),
                            "cosa_parte": "solo i requisiti pubblici della gara (dalla scheda): il curriculum resta qui"}
            esito = si.fai(conn, dati_scheda, g.titolo)
        except (si.SintesiNonPossibile, ErroreAPI, ConfigurazioneCosti) as e:     # chiave mancante, prezzo assente...
            if not post:
                return {"possibile": False, "motivo": str(e)}
            raise RichiestaNonValida(str(e), 409) from e
    messaggi = {"ok": f"Sintesi pronta per {g.id_fonte}",
                "scartata": "Gemini non ha rispettato le regole: la sua parte è scartata, restano gli esiti calcolati",
                "errore": f"Richiesta a Gemini non riuscita: {esito.errore[:200]}"}
    return {"stato": esito.stato, "messaggio": messaggi[esito.stato], "problemi": esito.problemi[:10]}


def api_rifai_scheda_dati(_request, corpo: dict) -> dict:
    """B5: rimette in coda l'ultima scheda con gli stessi documenti. Solo accoda: la fa il giro (o «Avvia ora»)."""
    from gare.coda_schede import rimetti_in_coda
    from gare.db_schede import ArchivioSchede

    _conferma(corpo, "rifare la scheda")
    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), str(corpo.get("id_procedura") or ""))
        testo = rimetti_in_coda(ArchivioSchede(conn), g.id_fonte)
    if not testo.endswith(("messo in coda", "era già in coda")):
        raise RichiestaNonValida(testo, 409)
    return {"ok": True, "messaggio": f"{testo}: la scheda si rifà al prossimo giro (o con ▶️ Avvia ora)"}


def _nessun_giro(cosa: str) -> None:
    if avvio_manuale.giro_in_corso():
        raise RichiestaNonValida(f"C'è un giro in corso: {cosa} dopo, quando finisce", 409)


def stato_processo(p) -> dict:
    s = p.stato()
    return {"in_corso": False, "riuscita": None, "righe": []} if s is None else {
        "in_corso": s.in_corso, "riuscita": None if s.in_corso else s.riuscita, "righe": s.ultime_righe}


def api_ricerca_dati(request: Request, corpo: dict) -> dict:
    """E5. GET: avanzamento. POST {giorni 1-90, conferma}: la stessa ricerca della vista classica (TED, filtro,
    valutazione rapida in locale), niente API a pagamento. Una sola ricerca alla volta, mai durante un giro."""
    from gare.ricerca_fondo import RICERCA

    if demo.attiva():
        raise RichiestaNonValida("Nella demo la ricerca è spenta", 403)
    if request is None or request.method != "POST":
        return stato_processo(RICERCA)
    _conferma(corpo, "la ricerca")
    giorni = corpo.get("giorni")
    if not isinstance(giorni, int) or isinstance(giorni, bool) or not 1 <= giorni <= 90:
        raise RichiestaNonValida("Giorni da controllare: un numero da 1 a 90")
    _nessun_giro("la ricerca")
    if not RICERCA.avvia(giorni):
        raise RichiestaNonValida("C'è già una ricerca in corso", 409)
    return {"ok": True, "messaggio": f"Ricerca avviata sugli ultimi {giorni} giorni"}


def api_riprova_raccolta_dati(_request, corpo: dict) -> dict:
    """E7: ritenta il Raccoglitore su UNA gara a mano (stesse regole: robots.txt, solo pagine pubbliche, tetti)."""
    import sys

    from gare.ricerca_fondo import RACCOLTA

    _conferma(corpo, "la raccolta")
    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), str(corpo.get("id_procedura") or ""))
        r = next((x for x in dati.leggi_dati_agenti(conn).raccolte if x["bando_id"] == g.id), None)
    if r is not None and r["stato"] == "scaricati":
        raise RichiestaNonValida("I documenti di questa gara sono già scaricati", 409)
    _nessun_giro("la raccolta")
    if not RACCOLTA.avvia(comando=[sys.executable, "-m", "gare.raccoglitore", "--solo", g.id_fonte]):
        raise RichiestaNonValida("C'è già una raccolta in corso", 409)
    return {"ok": True, "messaggio": f"Raccolta avviata per {g.id_fonte}: l'esito compare nel fascicolo"}


# ---------------------------------------------------------------- compito 16, blocco 4: documenti a mano (D2, D3)

def _raccolta_di(conn, g) -> dict | None:
    return next((r for r in dati.leggi_dati_agenti(conn).raccolte if r["bando_id"] == g.id), None)


def documenti_gara(g, precedente: dict | None, radice: Path | None = None) -> dict:
    from gare.raccoglitore import caricamento as car
    from gare.raccoglitore.file_sicuri import Cartella

    cartella = Cartella(g.id_fonte, radice) if radice else Cartella(g.id_fonte)
    file = car.file_della_cartella(cartella, (precedente or {}).get("file"))
    nome, perche = car.riconosci(file) if file else (None, "nessun documento")
    return {"file": [{"nome": f["nome"], "byte": f["byte"], "origine": f["origine"], "tipo": f["tipo"], "firma": f["firma"]} for f in file],
            "proposto": nome, "perche": perche, "limite_file_mb": car.LIMITE_FILE // 2**20,
            "limite_gara_mb": car.LIMITE_GARA // 2**20,
            "occupati_mb": round(sum(f["byte"] for f in file) / 2**20, 1)}


def api_documenti_dati(request: Request, corpo) -> dict:
    """D2. GET ?id=: i documenti nella cartella della gara e il disciplinare proposto.
    POST ?id=&nome= con il file grezzo: un PDF, DOCX, XLSX o uno ZIP, stessi controlli del Raccoglitore."""
    from gare.raccoglitore import caricamento as car
    from gare.raccoglitore.file_sicuri import Cartella, FileRifiutato

    if demo.attiva():
        raise RichiestaNonValida("Nella demo il caricamento dei documenti è spento", 403)
    id_procedura = request.query_params.get("id", "")
    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), id_procedura)
        precedente = _raccolta_di(conn, g)
    if request.method != "POST":
        return documenti_gara(g, precedente)
    nome = str(request.query_params.get("nome") or "documento")[:200]
    if not corpo:
        raise RichiestaNonValida("File vuoto")
    scarti = []
    try:
        salvati = car.salva_file(Cartella(g.id_fonte), corpo, nome, scarti=scarti)
    except FileRifiutato as e:
        raise RichiestaNonValida(f"File rifiutato: {e}") from e
    messaggio = f"{nome}: {len(salvati)} {'documento' if len(salvati) == 1 else 'documenti'} nella cartella di {g.id_fonte}"
    if scarti:
        messaggio += f" (saltati: {'; '.join(scarti)[:300]})"
    return documenti_gara(g, precedente) | {"salvati": salvati, "scartati": scarti, "messaggio": messaggio}


def _concludi(conn, g, scelto: str | None, riservato: bool) -> dict:
    """Disciplinare riconosciuto (o scelto) → stessa strada del Raccoglitore: esito salvato e scheda in coda."""
    from gare.raccoglitore import archivio as arc
    from gare.raccoglitore import caricamento as car
    from gare.raccoglitore.file_sicuri import Cartella, FileRifiutato

    precedente = _raccolta_di(conn, g)
    cartella = Cartella(g.id_fonte)
    file = car.file_della_cartella(cartella, (precedente or {}).get("file"))
    if not file:
        raise RichiestaNonValida("Nessun documento nella cartella della gara", 409)
    try:
        esito = car.esito_caricamento(g.id_fonte, file, scelto, precedente)
    except FileRifiutato as e:
        raise RichiestaNonValida(str(e)) from e
    coda_id = arc.salva(conn, g.id, esito, riservato=riservato)
    _DATI_ARCHIVIO["dati"] = None
    if esito.stato != "scaricati":
        return {"stato": esito.stato, "messaggio": esito.motivo}
    if riservato:
        return {"stato": esito.stato, "messaggio": f"{esito.motivo}. Documenti riservati: salvati, ma nessuna scheda "
                "automatica (non vanno alle API e il modello locale non fa la scheda del disciplinare): si leggono a mano."}
    return {"stato": esito.stato, "messaggio": f"{esito.motivo}. "
            + ("Scheda in coda: la fa il prossimo giro (o ▶️ Avvia ora)." if coda_id else "La scheda era già in coda.")}


def api_documenti_fine_dati(_request, corpo: dict) -> dict:
    """D2: «Riconosci e metti in coda» {id_procedura, disciplinare (facoltativo), riservato, conferma}."""
    _conferma(corpo, "il caricamento")
    scelto = corpo.get("disciplinare")
    if scelto is not None and not isinstance(scelto, str):
        raise RichiestaNonValida("Disciplinare non valido")
    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), str(corpo.get("id_procedura") or ""))
        return _concludi(conn, g, scelto, corpo.get("riservato") is True)


def api_da_associare_dati(request: Request, corpo: dict) -> dict:
    """D3. GET: i file di dati/da_associare con la gara proposta. POST {nome, id_procedura, conferma}: associa (solo
    col clic della persona), il file va nella cartella della gara e in da_associare/associati/, poi coda."""
    from gare.raccoglitore import caricamento as car
    from gare.raccoglitore.file_sicuri import Cartella, FileRifiutato

    if demo.attiva():
        raise RichiestaNonValida("Nella demo la cartella da associare è spenta", 403)
    if request is None or request.method != "POST":
        with db.connetti() as conn:
            gare = dati.leggi_gare(conn)
            schede = dati.leggi_schede_ultime(conn)
        giorno = oggi()
        aperte = sorted((g for g in gare if g.scadenza is None or g.scadenza >= giorno),
                        key=lambda g: (g.scadenza or date.max, g.id_fonte))
        return {"cartella": "dati/da_associare", "file": car.elenco_da_associare(gare, schede),
                "gare": [{"id_procedura": g.id_procedura, "id_fonte": g.id_fonte, "titolo": g.titolo[:120]}
                         for g in aperte]}
    _conferma(corpo, "l'associazione")
    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), str(corpo.get("id_procedura") or ""))
        try:
            percorso = car.file_da_associare(str(corpo.get("nome") or ""))
            if percorso.stat().st_size > car.LIMITE_FILE:
                raise FileRifiutato(f"oltre {car.LIMITE_FILE // 2**20} MB")
            salvati = car.salva_file(Cartella(g.id_fonte), percorso.read_bytes(), percorso.name)
        except FileRifiutato as e:
            raise RichiestaNonValida(f"File rifiutato: {e}") from e
        car.sposta_in_associati(percorso, g.id_fonte)
        esito = _concludi(conn, g, None, False)
    return esito | {"messaggio": f"{percorso.name} associato a {g.id_fonte} ({len(salvati)} PDF). {esito['messaggio']}"}


api_log = protetta(api_log_dati)
api_raccoglitore = protetta(api_raccoglitore_dati)
api_giro = protetta(api_giro_dati)
api_avvia_giro = protetta(api_avvia_giro_dati)
api_stato = protetta(stato)
api_podio = protetta(api_podio_dati)
api_gare = protetta(api_gare_dati)
api_modelli_locali = protetta(api_modelli_locali_dati)
api_fascicolo = protetta(api_fascicolo_dati)
api_fascicolo_zip = protetta(api_fascicolo_zip_dati)
# ---------------------------------------------------------------- compito 16, blocco 5: profilo dello studio (G1, G2)

def profilo_per_il_pannello() -> dict:
    from gare import profilo_studio as ps
    from gare.valuta_requisiti import avviso_curriculum, errore_profilo

    if demo.attiva():
        d = ps.leggi(demo.PROFILO_DEMO) | {"origine": "demo"}
    else:
        d = ps.leggi()
    d.update(sola_lettura=demo.attiva(), regioni=ps.REGIONI, codici_opera=ps.codici_opera(),
             curriculum_avviso=avviso_curriculum(),
             stato=None if demo.attiva() else errore_profilo(ps.FILE_PROFILO))
    if d["stato"] is None and d["curriculum_avviso"] == "incompleto":
        d["stato"] = "il curriculum non ha ancora il fatturato per anno"
    return d


def api_profilo_dati(request: Request, corpo: dict) -> dict:
    """G1/G2. GET: profilo di ricerca e curriculum. POST {parte: 'ricerca'|'curriculum', dati}: controlla tutto, copia il
    file precedente in .cruscotto/profili/ e scrive profilo_studio.toml. Il profilo non va mai alle API esterne."""
    from gare import profilo_studio as ps

    if request is None or request.method != "POST":
        return profilo_per_il_pannello()
    if demo.attiva():
        raise RichiestaNonValida("Nella demo il profilo dello studio non si modifica", 403)
    parte = corpo.get("parte")
    if parte not in ("ricerca", "curriculum", "anagrafica"):     # anagrafica: compito 17 (anche a mano)
        raise RichiestaNonValida("parte: 'ricerca', 'curriculum' o 'anagrafica'")
    try:
        esito = ps.salva(parte, corpo.get("dati"))
    except ps.ProfiloNonValido as e:
        raise RichiestaNonValida("Non salvato: " + "; ".join(e.errori[:20])
                                 + (f" (e altri {len(e.errori) - 20})" if len(e.errori) > 20 else "")) from e
    _DATI_ARCHIVIO["dati"] = None
    cosa = {"ricerca": "Profilo di ricerca", "curriculum": "Curriculum", "anagrafica": "Anagrafica"}[parte]
    return profilo_per_il_pannello() | {
        "messaggio": f"{cosa} salvato in profilo_studio.toml"
                     + (f" (copia del precedente: {esito['copia']})" if esito["copia"] else "") + ".",
        "avvisi": esito["avvisi"]}


api_decisione = protetta(api_decisione_dati)
api_menu = protetta(api_menu_dati)
api_chiave = protetta(api_chiave_dati)
api_impostazioni = protetta(api_impostazioni_dati)
api_luoghi = protetta(api_luoghi_dati)
api_sintesi = protetta(api_sintesi_dati)
api_rifai_scheda = protetta(api_rifai_scheda_dati)
api_ricerca = protetta(api_ricerca_dati)
api_riprova_raccolta = protetta(api_riprova_raccolta_dati)
api_documenti = protetta(api_documenti_dati, corpo_file=60 * 2**20)
api_documenti_fine = protetta(api_documenti_fine_dati)
api_da_associare = protetta(api_da_associare_dati)
api_profilo = protetta(api_profilo_dati, massimo_json=512 * 1024)
api_checklist = protetta(api_checklist_dati)


# ---------------------------------------------------------------- compito 17, blocco 3: archivio dello studio

def _archivio_studio():
    from gare.studio.archivio import ArchivioStudio, Embedder

    return ArchivioStudio(embedder=None if demo.attiva() else Embedder())


def elenco_studio(archivio) -> dict:
    from gare.studio.archivio import CATEGORIE, LIMITE_ARCHIVIO, LIMITE_FILE

    documenti = [{"id": r["id"], "categoria": r["categoria"], "nome": r["nome"], "tipo": r["tipo"], "byte": r["byte"],
                  "pagine": r["pagine"], "stato": r["stato"], "nota": r["nota"], "caricato": r["caricato"]}
                 for r in archivio.indice.documenti()]
    per_categoria = {c: sum(d["categoria"] == c for d in documenti) for c in CATEGORIE}
    return {"categorie": [{"chiave": c, "nome": n, "documenti": per_categoria[c]} for c, n in CATEGORIE.items()],
            "documenti": documenti, "conteggi": archivio.indice.conteggi(), "demo": demo.attiva(),
            "limite_file_mb": LIMITE_FILE // 2**20, "limite_archivio_mb": LIMITE_ARCHIVIO // 2**20,
            "occupati_mb": round(sum(d["byte"] for d in documenti) / 2**20, 1)}


def api_studio_dati(request: Request, corpo) -> dict:
    """GET: categorie e documenti dell'archivio dello studio (mai il testo). POST ?categoria=&nome= con il file grezzo:
    stessi controlli dei documenti di gara; PNG/JPG solo in «Firme e loghi». Tutto resta su questo PC."""
    from gare.raccoglitore.file_sicuri import FileRifiutato

    archivio = _archivio_studio()
    if request.method != "POST":
        return elenco_studio(archivio)
    if demo.attiva():
        raise RichiestaNonValida("Nella demo il caricamento dei documenti dello studio è spento", 403)
    if not corpo:
        raise RichiestaNonValida("File vuoto")
    categoria = str(request.query_params.get("categoria") or "")
    nome = str(request.query_params.get("nome") or "documento")[:200]
    try:
        esito = archivio.carica(categoria, corpo, nome)
    except FileRifiutato as e:
        raise RichiestaNonValida(f"File rifiutato: {e}") from e
    parti = [f"{len(esito.salvati)} {'documento salvato' if len(esito.salvati) == 1 else 'documenti salvati'}"]
    if esito.gia_presenti:
        parti.append(f"già presenti: {'; '.join(esito.gia_presenti)[:200]}")
    if esito.scartati:
        parti.append(f"saltati: {'; '.join(esito.scartati)[:200]}")
    if any(s["stato"] == "scansione" for s in esito.salvati):
        parti.append("scansione senza testo: i dati si inseriscono a mano")
    return elenco_studio(archivio) | {"esito": {"salvati": esito.salvati, "gia_presenti": esito.gia_presenti,
                                                "scartati": esito.scartati, "avvisi": esito.avvisi},
                                      "messaggio": f"{nome}: " + " · ".join(parti + esito.avvisi)}


def api_studio_cerca_dati(request: Request, _corpo) -> dict:
    """GET ?q=: ricerca nell'archivio dello studio. Parole (FTS5) sempre, significato se LM Studio risponde."""
    domanda = " ".join(str(request.query_params.get("q") or "").split())[:200]
    if len(domanda) < 2:
        raise RichiestaNonValida("Scrivi almeno due caratteri")
    risultati, come = _archivio_studio().cerca(domanda)
    return {"domanda": domanda, "come": come,
            "risultati": [{"documento_id": r.documento_id, "nome": r.nome, "categoria": r.categoria,
                           "pagina": r.pagina, "frase": r.frase, "come": r.come} for r in risultati]}


TIPI_MIME = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "p7m": "application/pkcs7-mime",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
             "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def api_studio_file_dati(request: Request, _corpo=None) -> Response:
    """GET ?id=: il file (PDF e immagini da vedere nel browser, gli altri da scaricare)."""
    from urllib.parse import quote

    from gare.raccoglitore.file_sicuri import FileRifiutato

    try:
        doc_id = int(request.query_params.get("id", ""))
    except ValueError as e:
        raise RichiestaNonValida("Documento non valido") from e
    archivio = _archivio_studio()
    try:
        percorso = archivio.percorso(doc_id)
    except FileRifiutato as e:
        raise RichiestaNonValida(str(e), 404) from e
    tipo = archivio.indice.documento(doc_id)["tipo"]
    modo = "inline" if tipo in ("pdf", "png", "jpg") else "attachment"
    return Response(percorso.read_bytes(), media_type=TIPI_MIME.get(tipo, "application/octet-stream"),
                    headers={"Content-Disposition": f"{modo}; filename*=UTF-8''{quote(percorso.name)}",
                             "X-Content-Type-Options": "nosniff"})


def _documento_id(valore) -> int:
    try:
        return int(valore)
    except (TypeError, ValueError) as e:
        raise RichiestaNonValida("Documento non valido") from e


def _estrattore():
    from gare.studio.estrazione import Estrattore

    return Estrattore(_archivio_studio().indice)


def api_studio_proposte_dati(request: Request, _corpo) -> dict:
    """GET ?id=: i campi proposti dal modello locale per il documento, con pagina, citazione e ultima decisione."""
    from gare.studio.estrazione import EstrazioneNonPossibile

    try:
        return _estrattore().campi(_documento_id(request.query_params.get("id")))
    except EstrazioneNonPossibile as e:
        raise RichiestaNonValida(str(e), 404) from e


def api_studio_estrai_dati(request: Request, corpo: dict) -> dict:
    """POST {id}: estrazione con il modello LOCALE (mai le API). Il modello propone, la persona decide campo per campo."""
    from gare.studio.estrazione import EstrazioneNonPossibile

    if demo.attiva():
        raise RichiestaNonValida("Nella demo l'estrazione con il modello locale è spenta", 403)
    doc_id = _documento_id(corpo.get("id"))
    estrattore = _estrattore()
    try:
        estrattore.estrai(doc_id)
    except EstrazioneNonPossibile as e:
        raise RichiestaNonValida(str(e), 409) from e
    return estrattore.campi(doc_id)


def api_studio_decidi_dati(request: Request, corpo: dict) -> dict:
    """POST {proposta_id, azione: confermata|modificata|scartata, valore?}: una riga nuova, lo storico resta."""
    from gare.studio.estrazione import EstrazioneNonPossibile

    if demo.attiva():
        raise RichiestaNonValida("Nella demo le decisioni sui documenti dello studio non si salvano", 403)
    try:
        return _estrattore().decidi(_documento_id(corpo.get("proposta_id")), str(corpo.get("azione") or ""),
                                    dec.nome_utente(), corpo.get("valore"))
    except EstrazioneNonPossibile as e:
        raise RichiestaNonValida(str(e)) from e


def _data_riferimento(valore) -> date | None:
    if valore in (None, ""):
        return None
    try:
        return date.fromisoformat(str(valore))
    except ValueError as e:
        raise RichiestaNonValida("Data di riferimento non valida (AAAA-MM-GG)") from e


def api_studio_profilo_dati(request: Request, corpo: dict) -> dict:
    """GET ?data=: cosa si può portare nel profilo dai campi CONFERMATI (anagrafica, organico contato con il
    confronto, servizi dai certificati, fatturato dai bilanci). POST {parte, documento_id?, importi?, sostituisci?,
    data?, conferma: true}: scrive UNA parte con profilo_studio.salva (copia del file precedente)."""
    from gare import profilo_studio as ps
    from gare.studio import al_profilo

    if demo.attiva():
        raise RichiestaNonValida("Nella demo il profilo non si scrive dai documenti dello studio", 403)
    estrattore = _estrattore()
    if request.method != "POST":
        return al_profilo.quadro(estrattore, _data_riferimento(request.query_params.get("data")))
    if corpo.get("conferma") is not True:
        raise RichiestaNonValida("Serve la conferma per scrivere nel profilo")
    importi = corpo.get("importi")
    if importi is not None and not isinstance(importi, dict):
        raise RichiestaNonValida("Importi non validi")
    documento = corpo.get("documento_id")
    try:
        esito = al_profilo.applica(estrattore, str(corpo.get("parte") or ""),
                                   documento_id=None if documento in (None, "") else _documento_id(documento),
                                   importi=importi, sostituisci=corpo.get("sostituisci") is True,
                                   riferimento=_data_riferimento(corpo.get("data")))
    except al_profilo.NonApplicabile as e:
        raise RichiestaNonValida(str(e), 409) from e
    except ps.ProfiloNonValido as e:
        raise RichiestaNonValida("Non salvato: " + "; ".join(e.errori[:20])) from e
    _DATI_ARCHIVIO["dati"] = None
    return esito | {"quadro": al_profilo.quadro(estrattore, _data_riferimento(corpo.get("data")))}


def _scadenziario_studio():
    from gare.studio.scadenze import Scadenziario

    return Scadenziario(_estrattore())


def scadenze_studio(oggi: date) -> dict:
    """Per Bacheca e Calendario: se l'archivio dello studio non si legge, nessun avviso (la Bacheca resta intatta)."""
    from gare.studio.archivio import radice_predefinita

    vuoto = {"oggi": oggi.isoformat(), "soglia": None, "scadenze": [], "avvisi": [], "da_inserire": [], "chiuse": []}
    if not (radice_predefinita() / "indice.db").exists():   # archivio mai usato: niente da creare per leggerlo
        return vuoto
    try:
        return _scadenziario_studio().quadro(oggi, imp_mod.carica().giorni_avviso_studio)
    except Exception as e:                                 # indice rovinato o bloccato: mai il testo dei documenti
        return vuoto | {"errore": f"archivio dello studio non leggibile ({type(e).__name__})"}


def api_studio_scadenze_dati(request: Request, corpo: dict) -> dict:
    """GET: scadenze dello studio (dai documenti confermati e a mano). POST {azione: aggiungi, tipo, descrizione, data,
    documento_id?} oppure {azione: chiudi, id, nota?}: la scadenza chiusa resta, con chi e quando."""
    from gare.studio.scadenze import ScadenzaNonValida

    giorno = oggi()                                               # nella demo la data fissa dei dati
    if request.method != "POST":
        return scadenze_studio(giorno)
    if demo.attiva():
        raise RichiestaNonValida("Nella demo le scadenze dello studio non si modificano", 403)
    sc = _scadenziario_studio()
    azione = corpo.get("azione")
    try:
        if azione == "aggiungi":
            documento = corpo.get("documento_id")
            sc.aggiungi(str(corpo.get("tipo") or ""), str(corpo.get("descrizione") or ""), str(corpo.get("data") or ""),
                        dec.nome_utente(), None if documento in (None, "") else _documento_id(documento))
            messaggio = "Scadenza aggiunta"
        elif azione == "chiudi":
            sc.chiudi(_documento_id(corpo.get("id")), dec.nome_utente(), str(corpo.get("nota") or ""))
            messaggio = "Scadenza chiusa (resta nello storico)"
        else:
            raise RichiestaNonValida("azione: 'aggiungi' o 'chiudi'")
    except ScadenzaNonValida as e:
        raise RichiestaNonValida(str(e)) from e
    return sc.quadro(giorno, imp_mod.carica().giorni_avviso_studio) | {"messaggio": messaggio}


api_studio = protetta(api_studio_dati, corpo_file=60 * 2**20)
api_studio_cerca = protetta(api_studio_cerca_dati)
api_studio_file = protetta(api_studio_file_dati)
api_studio_proposte = protetta(api_studio_proposte_dati)
api_studio_estrai = protetta(api_studio_estrai_dati)
api_studio_decidi = protetta(api_studio_decidi_dati)
api_studio_profilo = protetta(api_studio_profilo_dati)
api_studio_scadenze = protetta(api_studio_scadenze_dati)


# ---------------------------------------------------------------- Ufficio Redazione (compito 17, blocco 4)

def redazione_gara(g, dati_scheda: dict | None, storico: list) -> dict:
    """Le bozze di una gara e se si possono preparare (serve «Partecipo» e la scheda; nella demo sono già pronte)."""
    from gare.redazione import prodotti

    if demo.attiva():
        perche = "Nella demo le bozze sono già pronte: si scaricano, non si rigenerano"
    elif not storico or storico[0].decisione != "partecipo":
        perche = "Le bozze si preparano per le gare con «Partecipo»"
    elif not dati_scheda:
        perche = "Serve la scheda del disciplinare"
    else:
        perche = None
    return {"id_procedura": g.id_procedura, "id_fonte": g.id_fonte, "titolo": g.titolo, "perche_no": perche,
            "bozze": prodotti.elenco(g.id_fonte), "tipi": {k: t.nome for k, t in prodotti.TIPI.items()}, "demo": demo.attiva()}


def api_redazione_dati(request: Request, corpo: dict) -> dict:
    """GET: le gare con «Partecipo» e le loro bozze. POST {id_procedura, tipi?}: prepara le bozze in DOCX (versioni
    nuove, mai sovrascritte) sul PC. Niente AI, niente Supabase, niente API."""
    from gare.redazione import contesto, prodotti

    if request.method != "POST":
        with db.connetti() as conn:
            gare, correnti, schede = dati.leggi_gare(conn), dec.correnti(conn), dati.leggi_schede_ultime(conn)
        return {"demo": demo.attiva(), "gare": [redazione_gara(g, schede.get(g.id_procedura), [correnti[g.id_procedura]])
                                                 for g in prodotti.partecipate(gare, correnti)]}
    if demo.attiva():
        raise RichiestaNonValida("Nella demo le bozze sono già pronte: non si rigenerano", 403)
    id_procedura, tipi = str(corpo.get("id_procedura") or ""), corpo.get("tipi")
    if tipi is not None and not (isinstance(tipi, list) and tipi and all(isinstance(t, str) for t in tipi)):
        raise RichiestaNonValida("Bozze da preparare non valide")
    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), id_procedura)
        dati_scheda = dati.leggi_schede_ultime(conn).get(id_procedura)
        storico = dec.storico(conn, "TED", id_procedura)
    if perche := redazione_gara(g, dati_scheda, storico)["perche_no"]:
        raise RichiestaNonValida(perche, 409)
    gara = {"id_fonte": g.id_fonte, "id_procedura": g.id_procedura, "titolo": g.titolo, "stazione": g.stazione_appaltante,
            "scadenza": g.scadenza.isoformat() if g.scadenza else None}
    try:
        nuovi = prodotti.crea(contesto.costruisci(gara, dati_scheda, datetime.now()), tipi)
    except prodotti.BozzaNonPossibile as e:
        raise RichiestaNonValida(str(e)) from e
    return redazione_gara(g, dati_scheda, storico) | {"nuovi": nuovi, "messaggio": f"Pronte {len(nuovi)} bozze: controllare i campi segnalati"
                                                      if len(nuovi) != 1 else f"Pronta {nuovi[0]}: controllare i campi segnalati"}


def api_redazione_file_dati(request: Request, _corpo=None) -> Response:
    """GET ?id=<procedura>&file=<nome dell'elenco>: scarica una bozza."""
    from urllib.parse import quote

    from gare.redazione import prodotti

    with db.connetti() as conn:
        g = _gara(dati.leggi_gare(conn), request.query_params.get("id", ""))
    try:
        p = prodotti.percorso_file(g.id_fonte, request.query_params.get("file", ""))
    except prodotti.BozzaNonPossibile as e:
        raise RichiestaNonValida(str(e), 404) from e
    return Response(p.read_bytes(), media_type=TIPI_MIME["docx"],
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(p.name)}",
                             "X-Content-Type-Options": "nosniff"})


api_redazione = protetta(api_redazione_dati)
api_redazione_file = protetta(api_redazione_file_dati)
