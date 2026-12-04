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
import secrets
from dataclasses import replace
from datetime import date
from functools import wraps
from urllib.parse import urlsplit

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse

from gare import automazione, db, demo
from gare import cruscotto_dati as dati
from gare import decisioni as dec
from gare import impostazioni as imp_mod
from gare import scadenziario as scad
from gare import segreti
from gare.agenti import AGENTI
from gare.percorsi import CARTELLA_PROGETTO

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


def protetta(funzione):
    """Host e Origin locali + token di sessione, poi la funzione (sincrona) in un thread."""
    @wraps(funzione)
    async def rotta(request: Request):
        if not host_locale(request):
            return _rifiuto(403, "Host non consentito")
        if not origine_locale(request):
            return _rifiuto(403, "Origine non consentita")
        if not secrets.compare_digest(request.headers.get(INTESTAZIONE_TOKEN, ""), TOKEN):
            return _rifiuto(401, "Token di sessione mancante o non valido: riapri /gioco")
        corpo = {}
        if request.method == "POST":
            grezzo = await request.body()
            if len(grezzo) > MASSIMO_CORPO:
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
             "spesa": dati.leggi_spesa(conn, imp_mod.carica())}
    d["oggi"] = oggi()
    d["profilo"], _ = dati.carica_profilo()
    d["scadenze"] = scad.costruisci(d["gare"], d["decisioni"], d["schede"])
    d["proroghe"] = scad.proroghe(d["gare"], d["decisioni"])
    return d


def _vivi() -> dict:
    if demo.attiva():  # nella demo niente giri né ricerche: nessun reparto "al lavoro"
        return {}
    giri = automazione.leggi_ultimi_giri()
    p = automazione.leggi_stato_pianificatore()
    return {"giri": giri, "avviso_mattina": automazione.avviso_mattina(giri),
            "giro_in_corso": p.in_corso if p.attivo else None}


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


def stato(_request=None, _corpo=None) -> dict:
    d = _leggi_tutto()
    vivi = _vivi()
    reparti = dati.stati_reparti(d["gare"], d["ultima"], d["decisioni"], d["schede"], d["scadenze"], d["oggi"],
                                 coda_schede=d["coda"], proroghe=d["proroghe"], **vivi)
    stati = dati.stati_agenti(AGENTI, d["agenti"], d["gare"], d["ultima"], d["decisioni"], d["schede"], d["scadenze"],
                              d["oggi"], coda_schede=d["coda"], proroghe=d["proroghe"],
                              esiti_requisiti=dati.conta_esiti_requisiti(d["schede"], d["oggi"]), **vivi)
    profilo, _ = dati.carica_profilo()
    return {
        "oggi": d["oggi"].isoformat(), "demo": demo.attiva(), "studio": profilo.nome,
        "qualita_grafica": imp_mod.carica().qualita_grafica,
        "barra": barra(d),
        "reparti": [r.come_dict() for r in reparti],
        "agenti": [{"chiave": a.chiave, "ufficio": a.ufficio, "nome": a.nome, "funzione": a.funzione,
                    "attivo": a.attivo, "personaggio": a.personaggio, "stato": stati[a.chiave].stato,
                    "motivo": stati[a.chiave].motivo} for a in AGENTI],
    }


# ---------------------------------------------------------------- podio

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


# ---------------------------------------------------------------- fascicolo (come il dettaglio di Risultati)

def fascicolo(g: dati.Gara, dati_scheda: dict | None, storico: list, versioni: list, giorno: date,
              profilo) -> dict:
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
    sintesi = dati_scheda.get("sintesi")
    if sintesi and sintesi["stato"] == "ok":
        f["sintesi"] = {"testo": sintesi["testo"]}
    elif sintesi and sintesi["stato"] == "scartata":
        f["sintesi"] = {"scartata": "Sintesi scartata: conteneva numeri non presenti negli esiti. Valgono gli esiti."}
    return f


def _gara(gare: list, id_procedura: str) -> dati.Gara:
    g = next((x for x in gare if x.id_procedura == id_procedura), None)
    if g is None:
        raise RichiestaNonValida("Gara non trovata", 404)
    return g


def api_fascicolo_dati(request: Request, _corpo=None) -> dict:
    id_procedura = request.query_params.get("id", "")
    with db.connetti() as conn:
        gare = dati.leggi_gare(conn)
        g = _gara(gare, id_procedura)
        schede = dati.leggi_schede_ultime(conn)
        storico = dec.storico(conn, "TED", id_procedura)
        versioni = dati.leggi_versioni(conn, id_procedura)
    profilo, _ = dati.carica_profilo()
    return fascicolo(g, schede.get(id_procedura), storico, versioni, oggi(), profilo)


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
    return {"ok": True, "etichetta": d.etichetta, "chi": d.chi, "messaggio": f"Registrato per {g.id_fonte}: {dec.DECISIONI[scelta]}"}


# ---------------------------------------------------------------- menu: chiavi, spesa, impostazioni, esecuzione

def stato_chiave() -> dict:
    """MAI la chiave: solo se c'è, da dove viene e le ultime 4 cifre."""
    if demo.attiva():
        return {"demo": True, "impostata": False, "ultime4": None, "origine": None}
    c = segreti.leggi_chiave()
    return {"demo": False, "impostata": c is not None, "ultime4": c.valore[-4:] if c else None,
            "origine": c.origine if c else None}


def api_menu_dati(_request=None, _corpo=None) -> dict:
    imp = imp_mod.carica()
    with db.connetti() as conn:
        spesa = dati.leggi_spesa(conn, imp)
        totale_demo = dati.leggi_totale_chiamate(conn) if demo.attiva() else None
    servizi = [dati.stato_database(db.connetti), dati.stato_profilo()]
    p = automazione.leggi_stato_pianificatore()
    giri = {} if demo.attiva() else automazione.leggi_ultimi_giri()
    return {
        "demo": demo.attiva(), "info_demo": demo.BANNER if demo.attiva() else None,
        "chiave": stato_chiave(),
        "spesa": None if spesa is None else {
            "piano": spesa.piano, "periodi": {k: round(v, 4) for k, v in spesa.spese_eur.items()},
            "tetti": spesa.tetti, "stati": {k: spesa.stato(k) for k in spesa.spese_eur},
            "uso_oggi": spesa.uso_giorno, "totale_demo": totale_demo},
        "impostazioni": {"piano": imp.piano, "tetto_giorno_eur": imp.tetto_giorno_eur,
                         "tetto_settimana_eur": imp.tetto_settimana_eur, "tetto_mese_eur": imp.tetto_mese_eur,
                         "cambio_usd_eur": imp.cambio_usd_eur, "qualita_grafica": imp.qualita_grafica},
        "servizi": [{"nome": s.nome, "colore": s.colore, "testo": s.frase} for s in servizi],
        "esecuzione": {"spenta": demo.attiva(), "attivo": p.attivo, "in_corso": p.in_corso, "prossimo": p.prossimo,
                       "prossimo_alle": p.prossimo_alle.isoformat() if p.prossimo_alle else None,
                       "avviso": None if demo.attiva() else automazione.avviso_mattina(giri),
                       "giri": {k: {"inizio": v.inizio.isoformat() if v.inizio else None, "esito": v.esito,
                                    "passi": v.passi} for k, v in giri.items()}},
    }


def api_chiave_dati(_request, corpo: dict) -> dict:
    if demo.attiva():
        raise RichiestaNonValida("Nella demo le chiavi API sono disattivate", 403)
    try:
        segreti.salva_chiave(str(corpo.get("chiave") or ""))
    except segreti.ChiaveNonValida as e:
        raise RichiestaNonValida(str(e)) from e
    return stato_chiave()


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
    modello = attuali.modello_gemini if attuali.origini.get("modello_gemini") == "impostazioni" else None
    try:
        imp_mod.salva(replace(attuali, modello_gemini=modello, **campi))
    except ValueError as e:
        raise RichiestaNonValida(str(e)) from e
    return api_menu_dati()["impostazioni"]


api_stato = protetta(stato)
api_podio = protetta(api_podio_dati)
api_fascicolo = protetta(api_fascicolo_dati)
api_decisione = protetta(api_decisione_dati)
api_menu = protetta(api_menu_dati)
api_chiave = protetta(api_chiave_dati)
api_impostazioni = protetta(api_impostazioni_dati)
