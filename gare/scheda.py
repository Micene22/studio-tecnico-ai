"""Scheda del disciplinare: dai PDF caricati a mano a una SchedaGara con le fonti verificate.

Uso:
  python -m gare.scheda <id_fonte> disciplinare.pdf [capitolato.pdf ...] [--forza] [--riservato]
  python -m gare.scheda --modelli          (modelli Gemini disponibili con la chiave in .env)

Flusso: router (SCHEDA_DISCIPLINARE -> API) -> lettura PDF -> stessi file già schedati? fine, nessuna chiamata
-> conteggio token e preventivo -> tetto mensile -> Gemini -> validazione Pydantic (1 nuovo tentativo)
-> controllo delle citazioni -> calcoli in codice -> salvataggio -> scheda leggibile in collaudo/scheda_<id>.md
"""
import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from pydantic import ValidationError

from gare.percorsi import file_collaudo
from gare.calcoli import Calcoli, calcola
from gare.costi import ConfigurazioneCosti, Prezzo, Tetti, controlla_tetti, costo_usd, inizi_periodi, prezzo_modello
from gare.documenti import VERIFICATE, Documento, DocumentoNonLeggibile, cerca_citazione, leggi_pdf
from gare.llm_api import ClientLLM, ErroreAPI, RiservatoSuPianoGratuito, controlla_riservatezza
from gare.router_llm import Compito, Dove, RiservatoSenzaLocale, scegli
from gare.scheda_gara import SchedaGara, schema_json, tutte_le_fonti

CARTELLA_PROGETTO = Path(__file__).parent.parent
VERSIONE_PROMPT = "scheda_v4"  # v4 = v3 + adempimenti: PassOE, contributo ANAC, firma digitale (compito 17)
# Versioni del prompt con lo stesso schema (requisiti per lotto): le accettano requisiti e cruscotto.
# scheda_v3: elenca TUTTE le figure professionali, una per voce (es. il geologo di 795324); le v2 restano valide.
# scheda_v4 (attiva): aggiunge «adempimenti» (facoltativo nello schema: le v2 e v3 restano valide e non si rifanno da sole).
VERSIONI_CON_LOTTI = ("scheda_v2", "scheda_v3", "scheda_v4")
COMPITO = Compito.SCHEDA_DISCIPLINARE


class SchedaNonPossibile(Exception):
    """Condizione che impedisce la scheda prima di qualsiasi chiamata. Messaggio per la persona."""


def carica_prompt(versione: str = VERSIONE_PROMPT) -> str:
    return (Path(__file__).parent / "prompt" / f"{versione}.txt").read_text(encoding="utf-8")


def chiave_documenti(documenti: list[Documento]) -> str:
    return "+".join(sorted(d.hash for d in documenti))


@dataclass
class Verifica:
    campo: str
    valore: object
    documento: str | None
    pagina: int | None
    citazione: str | None
    stato: str                      # verificata | altra_pagina | non_trovata | senza_fonte
    pagina_trovata: int | None = None


def verifica_fonti(scheda: SchedaGara, documenti: list[Documento]) -> list[Verifica]:
    per_lettera = {d.lettera: d for d in documenti}
    verifiche = []
    for campo, valore, fonte in tutte_le_fonti(scheda):
        if fonte is None:
            verifiche.append(Verifica(campo, valore, None, None, None, "senza_fonte"))
            continue
        esito = cerca_citazione(fonte.citazione, per_lettera.get(fonte.documento.strip().upper()), fonte.pagina)
        verifiche.append(Verifica(campo, valore, fonte.documento, fonte.pagina, fonte.citazione,
                                  esito.stato, esito.pagina_trovata))
    return verifiche


@dataclass
class Costo:
    token_ingresso: int = 0
    token_uscita: int = 0
    token_ragionamento: int = 0
    usd: float = 0.0
    eur: float = 0.0
    secondi: float = 0.0
    chiamate: int = 0


@dataclass
class EsitoScheda:
    stato: str                      # completa | gia_presente | da_fare
    bando_id: int
    id_fonte: str
    messaggio: str = ""
    scheda: SchedaGara | None = None
    calcoli: Calcoli | None = None
    verifiche: list[Verifica] = field(default_factory=list)
    costo: Costo = field(default_factory=Costo)
    avvisi: list[str] = field(default_factory=list)
    modello: str = ""   # il modello che ha prodotto la scheda
    scheda_id: int | None = None   # la riga di schede_gara (nel nome del file di collaudo: mai sovrascrivere)

    @property
    def nome_file(self) -> str:
        """scheda_<id_fonte>_<id>.md; senza scheda salvata (da_fare) con data e ora."""
        from datetime import datetime
        coda = self.scheda_id if self.scheda_id is not None else "da_fare_" + datetime.now().strftime("%Y%m%d-%H%M%S")
        return f"scheda_{self.id_fonte}_{coda}.md"

    @property
    def non_verificate(self) -> int:
        return sum(v.stato not in VERIFICATE for v in self.verifiche)


def registra_tentativi_falliti(archivio, client, modello, versione_prompt, bando_id, tetti,
                               compito: str = COMPITO.value) -> None:
    """Google conta anche le richieste fallite: ognuna va in chiamate_api, a costo zero, col modello provato."""
    for tentativo in getattr(client, "tentativi_falliti", []):
        modello_provato, errore = tentativo if isinstance(tentativo, tuple) else (modello, tentativo)
        archivio.registra_chiamata(compito, modello_provato, versione_prompt, bando_id, 0, 0, 0, 0.0, tetti, 0.0,
                                   "errore", errore)


def prepara_scheda(archivio, client: ClientLLM, id_fonte: str, documenti: list[Documento], *,
                   profilo_hardware: str, tetti: Tetti, prezzo: Prezzo,
                   max_token_uscita: int, forza: bool = False,
                   versione_prompt: str = VERSIONE_PROMPT, una_chiamata: bool = False,
                   qualita: str = "piena") -> EsitoScheda:
    """una_chiamata: niente conteggio dei token via API (stima locale) e niente secondo tentativo sulla
    validazione: per quando la quota giornaliera del modello è quasi finita."""
    riservato = any(d.riservato for d in documenti)
    try:
        dove = scegli(COMPITO, profilo_hardware, riservato=riservato)
    except RiservatoSenzaLocale as e:
        raise SchedaNonPossibile(str(e)) from e
    if dove != Dove.API:
        raise SchedaNonPossibile(f"Profilo '{profilo_hardware}': la scheda del disciplinare in locale non è supportata "
                                 "(il modello locale non ha il contesto per un disciplinare). Nessun ripiego sulle API.")
    try:
        controlla_riservatezza(riservato, tetti.piano == "pagamento")
    except RiservatoSuPianoGratuito as e:
        raise SchedaNonPossibile(str(e)) from e

    if riservato and hasattr(client, "ripiego"):
        client.ripiego = False  # un documento riservato non cambia modello da solo
    bando = archivio.bando_corrente(id_fonte)
    if bando is None:
        raise SchedaNonPossibile(f"Il bando {id_fonte} non è nel database: prima `python -m gare.cerca --salva`.")
    bando_id, id_corrente = bando
    esito = EsitoScheda("da_fare", bando_id, id_corrente)
    if id_corrente != id_fonte:
        esito.avvisi.append(f"{id_fonte} ha una versione più recente: la scheda va su {id_corrente}")
    for d in documenti:
        esito.avvisi += d.avvisi

    with archivio.transazione():
        for d in documenti:
            archivio.salva_documento(bando_id, d)
    chiave = chiave_documenti(documenti)
    modello = client.modello

    if not forza:
        esistente = archivio.scheda_esistente(bando_id, chiave, modello, versione_prompt)
        if esistente is not None:
            esito.stato, esito.messaggio = "gia_presente", "Stessi documenti, modello e prompt: scheda già fatta, nessuna chiamata."
            esito.scheda, esito.calcoli = esistente["scheda"], esistente["calcoli"]
            esito.verifiche = esistente["verifiche"]
            esito.scheda_id = esistente.get("id")
            return esito

    istruzioni = carica_prompt(versione_prompt)
    testo = "\n\n".join(d.testo_per_llm() for d in documenti)

    def da_fare(messaggio: str, chiamata_id: int | None = None) -> EsitoScheda:
        archivio.salva_scheda(bando_id, chiave, modello, versione_prompt, "da_fare", errore=messaggio,
                              chiamata_id=chiamata_id)
        esito.stato, esito.messaggio = "da_fare", messaggio
        return esito

    if una_chiamata:
        token_previsti = (len(istruzioni) + len(testo)) // 3  # stima prudente: in italiano ~3-4 caratteri per token
    else:
        try:
            token_previsti = client.conta_token(istruzioni, testo)
        except ErroreAPI as e:
            return da_fare(f"Conteggio dei token non riuscito: {e}")
    preventivo_eur = tetti.in_eur(costo_usd(prezzo, token_previsti, max_token_uscita))
    controllo = controlla_tetti(archivio.spese_periodi(inizi_periodi()), preventivo_eur, tetti)
    if controllo.stato == "blocco":
        return da_fare(controllo.messaggio)
    if controllo.stato == "avviso":
        esito.avvisi.append(controllo.messaggio)

    schema = schema_json()
    ultimo_errore, chiamata_id = "", None
    for _tentativo in ((1,) if una_chiamata else (1, 2)):
        inizio = time.perf_counter()
        try:
            risposta = client.genera(istruzioni, testo, schema)
        except ErroreAPI as e:
            secondi = round(time.perf_counter() - inizio, 2)
            registra_tentativi_falliti(archivio, client, modello, versione_prompt, bando_id, tetti)
            archivio.registra_chiamata(COMPITO.value, modello, versione_prompt, bando_id, 0, 0, 0, 0.0, tetti,
                                       secondi, "errore", str(e))
            return da_fare(str(e))
        secondi = round(time.perf_counter() - inizio, 2)
        registra_tentativi_falliti(archivio, client, modello, versione_prompt, bando_id, tetti)
        usato = risposta.modello or modello
        prezzo_usato = prezzo
        if usato != modello:
            esito.avvisi.append(f"{modello} sovraccarico: la scheda l'ha fatta {usato} (modello di ripiego)")
            try:
                prezzo_usato = prezzo_modello(usato)
            except ConfigurazioneCosti:
                esito.avvisi.append(f"Prezzo di {usato} non in prezzi_modelli.toml: costo calcolato col prezzo di {modello}")
        usd = costo_usd(prezzo_usato, risposta.token_ingresso, risposta.token_uscita + risposta.token_ragionamento)
        c = esito.costo
        c.token_ingresso += risposta.token_ingresso
        c.token_uscita += risposta.token_uscita
        c.token_ragionamento += risposta.token_ragionamento
        c.usd += usd
        c.eur += tetti.in_eur(usd)
        c.secondi += secondi
        c.chiamate += 1
        try:
            scheda = SchedaGara.model_validate_json(risposta.testo)
        except ValidationError as e:
            ultimo_errore = f"risposta non conforme allo schema: {str(e).splitlines()[0]}"
            archivio.registra_chiamata(COMPITO.value, usato, versione_prompt, bando_id, risposta.token_ingresso,
                                       risposta.token_uscita, risposta.token_ragionamento, usd, tetti, secondi,
                                       "errore", ultimo_errore[:1000])
            continue
        chiamata_id = archivio.registra_chiamata(
            COMPITO.value, usato, versione_prompt, bando_id, risposta.token_ingresso, risposta.token_uscita,
            risposta.token_ragionamento, usd, tetti, secondi, "ok", None)
        break
    else:
        return da_fare(f"Dopo 2 tentativi: {ultimo_errore}")

    esito.scheda = scheda
    esito.verifiche = verifica_fonti(scheda, documenti)
    esito.calcoli = calcola(scheda)
    with archivio.transazione():
        if forza:
            archivio.sostituisci_schede(bando_id, chiave, modello, versione_prompt)
        esito.modello = usato
        nuova = archivio.salva_scheda(bando_id, chiave, usato, versione_prompt, "completa", qualita=qualita, scheda=scheda,
                                      calcoli=esito.calcoli, verifiche=esito.verifiche, chiamata_id=chiamata_id)
        archivio.chiudi_tentativi_superati(bando_id, nuova)
        esito.scheda_id = nuova
    esito.stato = "completa"
    esito.messaggio = (f"Scheda completa: {len(esito.verifiche)} dati, "
                       f"{esito.non_verificate} citazioni non verificate.")
    return esito


# ---------------------------------------------------------------- riverifica senza chiamate

def riverifica(archivio, id_fonte: str, documenti: list[Documento]) -> EsitoScheda:
    """Ricalcola controllo delle citazioni e calcoli sull'ultima scheda salvata per questi documenti.

    Nessuna chiamata alle API: serve quando migliora il codice dei controlli (non il prompt).
    """
    bando = archivio.bando_corrente(id_fonte)
    if bando is None:
        raise SchedaNonPossibile(f"Il bando {id_fonte} non è nel database.")
    bando_id, id_corrente = bando
    salvata = archivio.ultima_scheda(bando_id, chiave_documenti(documenti), VERSIONI_CON_LOTTI)
    if salvata is None:
        raise SchedaNonPossibile(f"Nessuna scheda completa per {id_corrente} con questi documenti: niente da riverificare.")
    esito = EsitoScheda("completa", bando_id, id_corrente, scheda=salvata["scheda"], modello=salvata["modello"],
                        scheda_id=salvata["id"])
    esito.verifiche = verifica_fonti(esito.scheda, documenti)
    esito.calcoli = calcola(esito.scheda)
    archivio.aggiorna_verifiche(salvata["id"], esito.calcoli, esito.verifiche)
    tin, tout, tthink, usd, eur, secondi = salvata["costo"]
    esito.costo = Costo(tin, tout, tthink, usd, eur, secondi, 1)
    esito.messaggio = (f"Riverificata senza chiamate: {len(esito.verifiche)} dati, "
                       f"{esito.non_verificate} citazioni non verificate.")
    return esito


# ---------------------------------------------------------------- chiamata di prova

SCHEMA_PROVA = {"type": "object", "properties": {"risposta": {"type": "string"}}, "required": ["risposta"]}


def chiamata_di_prova(archivio, client: ClientLLM, tetti: Tetti, prezzo: Prezzo) -> dict:
    """Chiamata minima (poche centinaia di token) registrata in chiamate_api come compito 'prova'.

    Serve a verificare chiave, modello, output strutturato, ragionamento e registrazione del costo.
    """
    inizio = time.perf_counter()
    try:
        r = client.genera("Rispondi in italiano, con una sola parola.", "Di che colore è il cielo sereno?", SCHEMA_PROVA)
    except ErroreAPI as e:
        registra_tentativi_falliti(archivio, client, client.modello, "prova_v1", None, tetti, compito="prova")
        archivio.registra_chiamata("prova", client.modello, "prova_v1", None, 0, 0, 0, 0.0, tetti,
                                   round(time.perf_counter() - inizio, 2), "errore", str(e))
        raise
    secondi = round(time.perf_counter() - inizio, 2)
    registra_tentativi_falliti(archivio, client, client.modello, "prova_v1", None, tetti, compito="prova")
    usd = costo_usd(prezzo, r.token_ingresso, r.token_uscita + r.token_ragionamento)
    id_chiamata = archivio.registra_chiamata("prova", client.modello, "prova_v1", None, r.token_ingresso,
                                             r.token_uscita, r.token_ragionamento, usd, tetti, secondi, "ok", None)
    return {"id": id_chiamata, "risposta": r.testo, "token_ingresso": r.token_ingresso, "token_uscita": r.token_uscita,
            "token_ragionamento": r.token_ragionamento, "costo_equivalente_usd": usd,
            "costo_equivalente_eur": tetti.in_eur(usd), "costo_reale_eur": 0.0 if tetti.piano == "gratuito" else tetti.in_eur(usd),
            "piano": tetti.piano, "secondi": secondi}


# ---------------------------------------------------------------- scheda leggibile

_SEGNO = {"verificata": "✔", "verificata_abbreviata": "✔…", "altra_pagina": "⚠", "non_trovata": "✘", "senza_fonte": "✘"}


def _euro(v: float | None) -> str:
    return "n.d." if v is None else f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def in_markdown(esito: EsitoScheda, titolo_bando: str = "") -> str:
    r = [f"# Scheda {esito.id_fonte}", "", titolo_bando, "",
         f"Stato: **{esito.stato}**. {esito.messaggio}", ""]
    if esito.modello:
        r += [f"Modello: {esito.modello}", ""]
    c = esito.costo
    if c.chiamate:
        r += [f"Costo: {c.eur:.4f} € ({c.usd:.4f} USD) | token: {c.token_ingresso} in ingresso, "
              f"{c.token_uscita} in uscita, {c.token_ragionamento} di ragionamento | {c.secondi:.0f} s | "
              f"{c.chiamate} chiamate", ""]
    for a in esito.avvisi:
        r.append(f"> {a}")
    if esito.verifiche:
        n = len(esito.verifiche)
        r += ["", f"## Dati ({n}, citazioni non verificate: {esito.non_verificate})", "",
              "| | campo | valore | fonte | citazione |", "|---|---|---|---|---|"]
        for v in esito.verifiche:
            fonte = f"Doc {v.documento} p. {v.pagina}" if v.documento else "—"
            if v.stato == "altra_pagina":
                fonte += f" (trovata a p. {v.pagina_trovata})"
            valore = json.dumps(v.valore, ensure_ascii=False) if not isinstance(v.valore, str) else v.valore
            citazione = (v.citazione or "").replace("|", "/").replace("\n", " ")
            r.append(f"| {_SEGNO[v.stato]} | {v.campo} | {valore.replace('|', '/')[:150]} | {fonte} | {citazione[:200]} |")
    if esito.calcoli:
        k = esito.calcoli
        r += ["", "## Calcoli (fatti dal codice)", "",
              f"- Totale a base di gara del servizio: {_euro(k.totale_servizio)}"]
        if k.totale_voci_accessorie:
            r.append(f"- Voci accessorie (supporto, opzioni, ...): {_euro(k.totale_voci_accessorie)} · "
                     f"totale con le voci accessorie: {_euro(k.totale_con_accessorie)}")
        for f in k.fatturato_per_lotto:
            r.append(f"- Fatturato globale richiesto{' (lotto ' + f.lotto + ')' if f.lotto else ''}: {_euro(f.importo)}")
        if k.chiarimenti_calcolata:
            r.append(f"- Termine dei chiarimenti calcolato dal termine relativo: {k.chiarimenti_calcolata}")
        if k.sopralluogo_calcolata:
            r.append(f"- Termine del sopralluogo calcolato dal termine relativo: {k.sopralluogo_calcolata}")
        r += [
              f"- Totale lavori: {_euro(k.totale_lavori)}"]
        r += [f"- Lavori {codice}: {_euro(v)}" for codice, v in sorted(k.lavori_per_id.items())]
        for s in k.servizi_richiesti:
            r.append(f"- Servizi {s.tipo} {s.id_opera or ''}{' (lotto ' + s.lotto + ')' if s.lotto else ''}: "
                     f"{s.coefficiente} × {_euro(s.importo_lavori_id)} = "
                     f"{_euro(s.importo_calcolato)} (nel testo: {_euro(s.importo_nel_testo)})")
        r.append(f"- Punti tecnica + economica: {k.totale_punti} | somma sub-criteri: {k.totale_subcriteri}")
        if k.giorni_alla_scadenza is not None:
            r.append(f"- Giorni alla scadenza dell'offerta: {k.giorni_alla_scadenza}")
        if k.da_verificare:
            r += ["", "## Da verificare", ""] + [f"- {a}" for a in k.da_verificare]
    return "\n".join(r) + "\n"


# ---------------------------------------------------------------- terminale

def main():
    argomenti = argparse.ArgumentParser(description="Scheda del disciplinare da PDF caricati a mano")
    argomenti.add_argument("id_fonte", nargs="?", help="bando già nel database, es. 813274-2026")
    argomenti.add_argument("file", nargs="*", help="PDF: disciplinare, capitolato, ... (diventano Documento A, B, ...)")
    argomenti.add_argument("--forza", action="store_true", help="rifà la scheda anche se esiste già")
    argomenti.add_argument("--riservato", action="store_true", help="segna i documenti come riservati")
    argomenti.add_argument("--modelli", action="store_true", help="elenca i modelli Gemini disponibili ed esce")
    argomenti.add_argument("--una-chiamata", action="store_true",
                           help="una sola richiesta a Gemini: niente nuovi tentativi né conteggio token via API "
                                "(quando la quota giornaliera è quasi finita)")
    argomenti.add_argument("--modello", default=None, help="modello per questa esecuzione (altrimenti quello scelto "
                                                            "nel cruscotto o GEMINI_MODEL)")
    argomenti.add_argument("--ripiego", default=None,
                           help="modelli di ripiego su 503, separati da virgola (altrimenti GEMINI_MODELLI_RIPIEGO)")
    argomenti.add_argument("--riverifica", action="store_true",
                           help="ricalcola citazioni e calcoli sull'ultima scheda salvata, senza chiamare le API")
    argomenti.add_argument("--prova", action="store_true",
                           help="chiamata minima di prova, registrata in chiamate_api (verifica chiave, modello e costo)")
    a = argomenti.parse_args()

    from gare.llm_api import ClientGemini, ConfigGemini

    try:
        config = ConfigGemini.da_env()
    except ErroreAPI as e:
        print(f"ERRORE: {e}", file=sys.stderr)
        sys.exit(2)
    if a.modello:
        config.modello = a.modello
    if a.ripiego is not None:
        config.modelli_ripiego = [m.strip() for m in a.ripiego.split(",") if m.strip() and m.strip() != config.modello]
    attese = () if a.una_chiamata else None
    nuovo_client = (lambda: ClientGemini(config, attese=())) if attese == () else (lambda: ClientGemini(config))
    if a.modelli:
        print("\n".join(ClientGemini(config).elenca_modelli()))
        return
    if a.prova:
        from gare import impostazioni
        from gare.db import DatabaseNonDisponibile, applica_migrazioni, connetti
        from gare.db_schede import ArchivioSchede

        try:
            tetti, prezzo = Tetti.da_impostazioni(impostazioni.carica()), prezzo_modello(config.modello)
            with connetti() as conn:
                applica_migrazioni(conn)
                esito = chiamata_di_prova(ArchivioSchede(conn), nuovo_client(), tetti, prezzo)
        except (ConfigurazioneCosti, DatabaseNonDisponibile, ErroreAPI) as e:
            print(f"ERRORE: {e}", file=sys.stderr)
            sys.exit(2)
        print(f"Modello {config.modello}, piano {esito['piano']}: risposta {esito['risposta']}")
        print(f"Token: {esito['token_ingresso']} in ingresso, {esito['token_uscita']} in uscita, "
              f"{esito['token_ragionamento']} di ragionamento · {esito['secondi']} s")
        print(f"Costo reale {esito['costo_reale_eur']:.6f} € · costo equivalente {esito['costo_equivalente_eur']:.6f} € "
              f"({esito['costo_equivalente_usd']:.6f} USD) · registrata in chiamate_api con id {esito['id']}")
        return
    if not a.id_fonte or not a.file:
        argomenti.error("servono id_fonte e almeno un PDF")
    if a.riverifica:
        from gare.db import DatabaseNonDisponibile, connetti
        from gare.db_schede import ArchivioSchede

        try:
            documenti = [leggi_pdf(f, lettera=chr(ord("A") + i)) for i, f in enumerate(a.file)]
            with connetti() as conn:
                archivio = ArchivioSchede(conn)
                esito = riverifica(archivio, a.id_fonte, documenti)
                titolo = archivio.titolo_bando(esito.bando_id)
        except (DocumentoNonLeggibile, SchedaNonPossibile, DatabaseNonDisponibile) as e:
            print(f"ERRORE: {e}", file=sys.stderr)
            sys.exit(2)
        testo = in_markdown(esito, titolo)
        uscita = file_collaudo(esito.nome_file)
        uscita.write_text(testo, encoding="utf-8")
        print(testo)
        print(f"Scheda riverificata salvata in {uscita}")
        return

    import psycopg

    from gare.db import DatabaseNonDisponibile, applica_migrazioni, connetti
    from gare.db_schede import ArchivioSchede

    load_dotenv(CARTELLA_PROGETTO / ".env")
    try:
        documenti = [leggi_pdf(f, lettera=chr(ord("A") + i), riservato=a.riservato) for i, f in enumerate(a.file)]
        from gare import impostazioni

        tetti, prezzo = Tetti.da_impostazioni(impostazioni.carica()), prezzo_modello(config.modello)
        with connetti() as conn:
            applica_migrazioni(conn)
            archivio = ArchivioSchede(conn)
            esito = prepara_scheda(
                archivio, nuovo_client(), a.id_fonte, documenti,
                profilo_hardware=impostazioni.carica().profilo_hardware, tetti=tetti, prezzo=prezzo, max_token_uscita=config.max_token_uscita + config.budget_ragionamento,
                forza=a.forza, una_chiamata=a.una_chiamata)
            titolo = archivio.titolo_bando(esito.bando_id)
    except (DocumentoNonLeggibile, SchedaNonPossibile, ConfigurazioneCosti, DatabaseNonDisponibile, ValueError) as e:
        print(f"ERRORE: {e}", file=sys.stderr)
        sys.exit(2)
    except psycopg.Error as e:
        print(f"ERRORE database: {str(e).strip().splitlines()[0] if str(e).strip() else e!r}", file=sys.stderr)
        sys.exit(2)

    if prezzo.verificato == "":
        esito.avvisi.append(f"Prezzo di {config.modello} non ancora verificato sul listino (prezzi_modelli.toml)")
    testo = in_markdown(esito, titolo)
    uscita = file_collaudo(esito.nome_file)
    uscita.parent.mkdir(exist_ok=True)
    uscita.write_text(testo, encoding="utf-8")
    print(testo)
    print(f"Scheda salvata anche in {uscita}")
    sys.exit(0 if esito.stato in ("completa", "gia_presente") else 1)


if __name__ == "__main__":
    main()
