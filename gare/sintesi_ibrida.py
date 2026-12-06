"""Sintesi IBRIDA dei requisiti (compito 16, B4; decisione del PM del 05/12/2026, opzione a).

1. Gemini riceve SOLO i requisiti pubblici della gara (dalla scheda del disciplinare) e i nomi dei requisiti: mai il
   curriculum né il profilo dello studio. Restituisce una frase per requisito con i segnaposti {richiesto},
   {disponibile} ed {esito}, più qualche punto di attenzione dal disciplinare.
2. Il codice controlla la risposta: requisiti mancanti o inventati, segnaposti diversi, numeri scritti da Gemini.
   Basta un problema e la parte di Gemini si scarta tutta: restano gli esiti calcolati.
3. Gli esiti li calcola il codice e riempie i segnaposti; anche la conclusione la scrive il codice (niente modello).

Le frasi dipendono solo dalla scheda: si salvano con la scheda e valgono per qualsiasi curriculum.
"""
import json
from datetime import date
import re
from dataclasses import dataclass, field
from pathlib import Path

from gare.requisiti import DA_VERIFICARE, NON_SODDISFATTO, SODDISFATTO, EsitoLotto, EsitoRequisito, _euro

VERSIONE_PROMPT = "sintesi_ibrida_v1"
SEGNAPOSTI = ("{richiesto}", "{disponibile}", "{esito}")
PAROLE_ESITO = {SODDISFATTO: "soddisfatto", NON_SODDISFATTO: "non soddisfatto", DA_VERIFICARE: "da verificare"}
MASSIMO_FRASE = 400
MASSIMO_PUNTI = 4
SCHEMA = {"type": "object", "properties": {
    "frasi": {"type": "array", "items": {"type": "object", "properties": {
        "requisito": {"type": "string"}, "frase": {"type": "string"}}, "required": ["requisito", "frase"]}},
    "punti_attenzione": {"type": "array", "items": {"type": "string"}}}, "required": ["frasi", "punti_attenzione"]}


def carica_prompt() -> str:
    return (Path(__file__).parent / "prompt" / f"{VERSIONE_PROMPT}.txt").read_text(encoding="utf-8")


def nomi_requisiti(scheda: dict, anno: int) -> list[str]:
    """I nomi dei requisiti dipendono solo dalla scheda: si calcolano col curriculum di ESEMPIO (che non si invia)."""
    from gare.curriculum import Curriculum
    from gare.requisiti import Equivalenze, confronta
    from gare.scheda_gara import SchedaGara
    from gare.valuta_requisiti import PROFILO_ESEMPIO

    esiti = confronta(SchedaGara.model_validate(scheda), Curriculum.da_file(PROFILO_ESEMPIO), anno, Equivalenze.da_file())
    return list(dict.fromkeys(x.requisito for e in esiti for x in e.esiti))


def materiale(titolo: str, scheda: dict, nomi: list[str]) -> str:
    """Il solo testo che parte verso Gemini: titolo e requisiti pubblici della gara."""
    return json.dumps({"titolo": titolo, "requisiti": scheda.get("requisiti"),
                       "requisiti_generali": scheda.get("requisiti_generali"), "nomi_requisiti": nomi},
                      ensure_ascii=False)


def _cifre(testo: str) -> set[str]:
    return set(re.findall(r"\d+", testo))


def controlla(risposta, nomi: list[str]) -> tuple[dict[str, str], list[str], list[str]]:
    """(frasi per requisito, punti di attenzione, problemi). Con un solo problema la parte di Gemini va scartata."""
    problemi = []
    if not isinstance(risposta, dict) or not isinstance(risposta.get("frasi"), list) \
            or not isinstance(risposta.get("punti_attenzione"), list):
        return {}, [], ["risposta senza frasi o punti di attenzione"]
    frasi = {}
    for f in risposta["frasi"]:
        if not isinstance(f, dict) or not isinstance(f.get("requisito"), str) or not isinstance(f.get("frase"), str):
            problemi.append("frase non valida")
            continue
        if f["requisito"] in frasi:
            problemi.append(f"{f['requisito']}: frase doppia")
        frasi[f["requisito"]] = f["frase"].strip()
    if inventati := sorted(set(frasi) - set(nomi)):
        problemi.append(f"requisiti inventati: {', '.join(inventati)}")
    if mancanti := sorted(set(nomi) - set(frasi)):
        problemi.append(f"requisiti mancanti: {', '.join(mancanti)}")
    for nome, frase in frasi.items():
        if len(frase) > MASSIMO_FRASE:
            problemi.append(f"{nome}: frase troppo lunga")
        if altri := sorted(set(re.findall(r"\{[^{}]*\}", frase)) - set(SEGNAPOSTI)):
            problemi.append(f"{nome}: segnaposti non ammessi {', '.join(altri)}")
        senza = re.sub(r"\{[^{}]*\}", "", frase)
        if "{" in senza or "}" in senza:
            problemi.append(f"{nome}: parentesi graffe fuori dai segnaposti")
        if "{esito}" not in frase:
            problemi.append(f"{nome}: manca {{esito}}")
        if extra := sorted(_cifre(senza) - _cifre(nome)):
            problemi.append(f"{nome}: numeri scritti da Gemini ({', '.join(extra)})")
    punti = [p.strip() for p in risposta["punti_attenzione"] if isinstance(p, str) and p.strip()]
    if len(punti) != len(risposta["punti_attenzione"]) or len(punti) > MASSIMO_PUNTI:
        problemi.append("punti di attenzione non validi")
    for p in punti:
        if _cifre(p):
            problemi.append(f"punto di attenzione con numeri: {p[:80]}")
        if "{" in p or "}" in p or len(p) > MASSIMO_FRASE:
            problemi.append(f"punto di attenzione non valido: {p[:80]}")
    return frasi, punti, problemi


# ---------------------------------------------------------------- il codice compone

def _valore(x: EsitoRequisito, v: float | None) -> str:
    if v is None:
        return "—"
    return _euro(v) if x.requisito.startswith(("Fatturato", "Servizi")) else f"{v:g}"


def riempi(frase: str, x: EsitoRequisito) -> str:
    """Sostituzione semplice (niente str.format: una graffa sola non deve rompere nulla)."""
    return (frase.replace("{richiesto}", _valore(x, x.richiesto)).replace("{disponibile}", _valore(x, x.disponibile))
            .replace("{esito}", PAROLE_ESITO.get(x.stato, x.stato)))


def conclusione(esiti: list[EsitoLotto]) -> str:
    """Scritta dal codice a partire dagli esiti: nessun fatto che gli esiti non dicano."""
    parti = []
    for e in esiti:
        esito = e.testo.rstrip(".")
        esito = esito[:1].lower() + esito[1:]
        frase = (f"lotto {e.lotto}: " if e.lotto else "") + esito
        if e.condizioni:                    # si regge da sola: le condizioni si ripetono qui (decisione PM 05/12/2026)
            frase += ", a queste condizioni: " + "; ".join(c.rstrip(".") for c in e.condizioni)
        frase += "."
        non = [x.requisito for x in e.esiti if x.stato == NON_SODDISFATTO]
        if non:
            frase += f" Non soddisfatti: {'; '.join(non)}."
        # da verificare, uno per uno: i requisiti da verificare e ogni nota (es. un'equivalenza) con i requisiti a cui vale
        punti: dict[str, list[str]] = {}
        for x in e.esiti:
            if x.stato == DA_VERIFICARE:
                punti.setdefault(x.requisito, [])
            for n in x.note:
                punti.setdefault(n.rstrip("."), []).append(x.requisito)
        if punti:
            frase += " Da verificare: " + "; ".join(f"{p} ({', '.join(r)})" if r else p for p, r in punti.items()) + "."
        parti.append(frase)
    return " ".join(parti)


def frase_per(frasi: dict[str, str] | None, requisito: str) -> str | None:
    """Per nome esatto; se no, una frase salvata quando i nomi di iscrizioni e abilitazioni erano troncati a 80
    caratteri (prima del blocco 4): la chiave è l'inizio del nome intero."""
    if not frasi:
        return None
    if requisito in frasi:
        return frasi[requisito]
    simili = [k for k in frasi if len(k) >= 40 and requisito.startswith(k)]
    return frasi[max(simili, key=len)] if simili else None


def componi(esiti: list[EsitoLotto], frasi: dict[str, str] | None, punti: list[str] | None) -> str:
    """Il testo della sintesi: esiti per lotto, una riga per requisito (frase di Gemini o riga del codice), punti di
    attenzione (solo se la parte di Gemini è valida) e la conclusione del codice."""
    righe = []
    for e in esiti:
        righe.append(f"{'Lotto ' + str(e.lotto) if e.lotto else 'Gara'}: {e.testo.rstrip('.')}.")
        righe += [f"Condizione: {c}" for c in e.condizioni]
        for x in e.esiti:
            f = frase_per(frasi, x.requisito)
            righe.append("• " + (riempi(f, x) if f else f"{x.requisito}: {PAROLE_ESITO.get(x.stato, x.stato)}."))
        righe.append("")
    if punti:
        righe.append("Punti di attenzione dal disciplinare:")
        righe += [f"• {p}" for p in punti]
        righe.append("")
    righe.append("Conclusione: " + conclusione(esiti))
    return "\n".join(righe)


# ---------------------------------------------------------------- la chiamata

@dataclass
class EsitoFrasi:
    stato: str                      # 'ok' | 'scartata' (la parte di Gemini non rispetta le regole) | 'errore'
    frasi: dict[str, str] = field(default_factory=dict)
    punti: list[str] = field(default_factory=list)
    problemi: list[str] = field(default_factory=list)
    errore: str = ""
    token_ingresso: int = 0
    token_uscita: int = 0
    token_ragionamento: int = 0
    modello: str = ""


def chiedi_frasi(client, titolo: str, scheda: dict, nomi: list[str]) -> EsitoFrasi:
    from gare.llm_api import ErroreAPI

    try:
        r = client.genera(carica_prompt(), materiale(titolo, scheda, nomi), SCHEMA)
    except ErroreAPI as e:
        return EsitoFrasi("errore", errore=str(e), modello=client.modello)
    base = dict(token_ingresso=r.token_ingresso, token_uscita=r.token_uscita, token_ragionamento=r.token_ragionamento,
                modello=r.modello or client.modello)
    try:
        risposta = json.loads(r.testo)
    except (ValueError, TypeError):
        return EsitoFrasi("errore", errore="risposta non valida", **base)
    frasi, punti, problemi = controlla(risposta, nomi)
    if problemi:
        return EsitoFrasi("scartata", problemi=problemi, **base)
    return EsitoFrasi("ok", frasi, punti, **base)


# ---------------------------------------------------------------- con database, tetti e limiti del piano

class SintesiNonPossibile(Exception):
    """Prima della chiamata: profilo senza API, chiave mancante, tetto (a pagamento) o limite del piano gratuito."""


MASSIMO_TOKEN_USCITA = 4000


def controlli(archivio, imp, modello: str, materiale_caratteri: int) -> dict:
    """Quello che si mostra prima della conferma e che si ricontrolla prima della chiamata.
    Col piano gratuito i tetti in euro informano soltanto; frena il limite di richieste al giorno del modello."""
    from gare.coda_schede import Piano, inizio_giorno_quota
    from gare.costi import Tetti, controlla_tetti, costo_usd, inizi_periodi, limiti_gratuiti, prezzo_modello
    from gare.router_llm import Compito, Dove, scegli

    if scegli(Compito.SINTESI, imp.profilo_hardware) != Dove.API:
        raise SintesiNonPossibile("Con il profilo hardware «tutto in locale» la sintesi non usa le API: restano "
                                  "gli esiti e la conclusione calcolati dal programma.")
    tetti = Tetti.da_impostazioni(imp)
    preventivo_eur = tetti.in_eur(costo_usd(prezzo_modello(modello), materiale_caratteri // 3 + 400, MASSIMO_TOKEN_USCITA))
    controllo = controlla_tetti(archivio.spese_periodi(inizi_periodi()), preventivo_eur, tetti)
    if controllo.stato == "blocco":
        raise SintesiNonPossibile(controllo.messaggio)
    limite = None
    if imp.piano == "gratuito":
        lim = limiti_gratuiti(modello)
        if lim.non_disponibile:
            raise SintesiNonPossibile(f"{modello} non è disponibile col piano gratuito: scegline un altro in 🔑 Chiavi.")
        tetto = Piano(limiti_rpd={modello: lim.richieste_al_giorno}).tetto(modello, quota=1.0)   # azione manuale: 100%
        usate = archivio.richieste_dal(modello, inizio_giorno_quota())
        if usate >= tetto:
            raise SintesiNonPossibile(f"Limite del piano gratuito raggiunto per {modello} ({usate} richieste oggi, "
                                      f"massimo {tetto}): riprova dopo le 09:00, quando Google azzera il conteggio.")
        limite = {"usate": usate, "massimo": tetto}
    return {"modello": modello, "piano": imp.piano, "preventivo_eur": round(preventivo_eur, 4),
            "tetti": controllo.stato, "messaggio_tetti": controllo.messaggio, "limite": limite}


def fai(conn, dati_scheda: dict, titolo: str, client=None) -> EsitoFrasi:
    """UNA chiamata a Gemini con la sola scheda pubblica; registra la chiamata e salva le frasi con la scheda."""
    import time

    from gare import impostazioni
    from gare.costi import Tetti, costo_usd, prezzo_modello
    from gare.db_schede import ArchivioSchede
    from gare.llm_api import ClientGemini, ConfigGemini, ErroreAPI

    archivio = ArchivioSchede(conn)
    imp = impostazioni.carica()
    if client is None:
        try:
            config = ConfigGemini.da_env()
        except ErroreAPI as e:
            raise SintesiNonPossibile(str(e)) from e
        client = ClientGemini(config, attese=())        # una sola chiamata: Google conta anche quelle fallite
    anno = (dati_scheda.get("data_pubblicazione") or date.today()).year
    nomi = nomi_requisiti(dati_scheda["scheda"], anno)
    controlli(archivio, imp, client.modello, len(materiale(titolo, dati_scheda["scheda"], nomi)))
    inizio = time.perf_counter()
    esito = chiedi_frasi(client, titolo, dati_scheda["scheda"], nomi)
    secondi = round(time.perf_counter() - inizio, 2)
    modello = esito.modello or client.modello
    try:
        usd = costo_usd(prezzo_modello(modello), esito.token_ingresso, esito.token_uscita + esito.token_ragionamento)
    except Exception:
        usd = 0.0
    with conn.transaction():
        chiamata_id = archivio.registra_chiamata("sintesi", modello, VERSIONE_PROMPT, dati_scheda["bando_id"],
                                                 esito.token_ingresso, esito.token_uscita, esito.token_ragionamento,
                                                 usd, Tetti.da_impostazioni(imp), secondi,
                                                 "errore" if esito.stato == "errore" else "ok", esito.errore or None)
        conn.execute(
            "INSERT INTO sintesi_requisiti (scheda_id, profilo, impronta_profilo, stato, testo, errore, modello,"
            " versione_prompt, chiamata_id, frasi, problemi) VALUES (%s, '', '', %s, '', %s, %s, %s, %s, %s, %s)",
            (dati_scheda["scheda_id"], esito.stato, esito.errore or None, modello, VERSIONE_PROMPT, chiamata_id,
             json.dumps({"frasi": esito.frasi, "punti": esito.punti}, ensure_ascii=False) if esito.stato == "ok" else None,
             esito.problemi))
    return esito
