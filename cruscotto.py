"""Cruscotto delle gare (Streamlit, solo in locale, senza login).

Avvio:  .venv\\Scripts\\python -m streamlit run cruscotto.py --server.address localhost --server.port 8501
La pagina chiama soltanto i moduli di gare/ (cruscotto_dati, segreti, ricerca_fondo): lì c'è la logica, testata.
"""
from dataclasses import replace
from pathlib import Path
from datetime import date, datetime

import pandas as pd
import streamlit as st

from gare import cruscotto_dati as dati
from gare import automazione, decisioni, demo, home, impostazioni, segreti
from gare.agenti import AGENTI, per_chiave
from gare.pannello_agente import pannello_agente
from gare.pannello_giro import pulsante_avvia_ora
from gare.pannello_raccoglitore import mostra_raccoglitore
from gare import scadenziario as scad
from gare.cerca import euro
from gare.riquadro_requisiti import riquadro_requisiti
from gare.modulo_decisione import modulo_decisione
from gare.db import DatabaseNonDisponibile, connetti
from gare.ricerca_fondo import RICERCA, Ricerca
from gare.costi import FUSO
from gare.triage import Configurazione

st.set_page_config(page_title="Gare – cruscotto", layout="wide")
st.markdown("""<style>
.block-container {padding-top: 2rem;}
div[data-testid="stMetricValue"] {font-size: 1.6rem;}
.semaforo {font-size: 0.92rem; line-height: 1.35;}
</style>""", unsafe_allow_html=True)

COLORI = {"verde": "#2e7d32", "giallo": "#b28704", "rosso": "#c62828"}
MODO_DEMO = demo.attiva()  # dati di esempio nello schema "demo", nessuna chiamata esterna (gare/demo.py)
OGGI = demo.data_demo() if MODO_DEMO else date.today()


# ---------------------------------------------------------------- dati (con cache breve)

@st.cache_resource(ttl=120, show_spinner="Leggo il database…")  # niente pickle: regge le ricariche del codice
def carica():
    imp = impostazioni.carica()
    with connetti() as conn:
        uso = dati.leggi_uso_modello(conn, imp.modello_gemini) if imp.modello_gemini else None
        return (dati.leggi_gare(conn), dati.leggi_ultima_ricerca(conn), (dati.leggi_spesa(conn, imp), uso),
                (decisioni.correnti(conn), dati.leggi_schede_ultime(conn)))


@st.cache_resource(ttl=30, show_spinner=False)
def coda_schede() -> int:
    with connetti() as conn:
        return dati.leggi_coda_schede(conn)


@st.cache_resource(ttl=30, show_spinner=False)
def dati_agenti() -> dati.DatiAgenti:
    with connetti() as conn:
        return dati.leggi_dati_agenti(conn)


@st.cache_resource(ttl=60, show_spinner=False)
def semafori_lenti():
    if MODO_DEMO:
        return dati.stato_database(connetti), dati.Semaforo("LM Studio", "giallo", "Non usato nella demo")
    config = Configurazione.da_env()
    return dati.stato_database(connetti), dati.stato_lm_studio(config.url, config.modello)


def leggi_storico(id_procedura: str):
    """Senza cache: dopo una decisione la pagina deve mostrare subito quella nuova."""
    with connetti() as conn:
        return decisioni.storico(conn, "TED", id_procedura)


@st.cache_resource(ttl=300, show_spinner=False)
def versioni(id_procedura: str):
    with connetti() as conn:
        return dati.leggi_versioni(conn, id_procedura)


@st.cache_resource(ttl=3600, show_spinner="Chiedo a Google i modelli disponibili…")
def modelli_della_chiave(_maschera: str) -> list[str]:
    """Modelli adatti alle schede per la chiave salvata (la maschera serve solo a rinnovare la cache se cambia)."""
    chiave = segreti.leggi_chiave("gemini")
    if chiave is None:
        return []
    ok, _, modelli = segreti.verifica_gemini(chiave.valore)
    return dati.modelli_per_scheda(modelli) if ok else []


@st.cache_resource
def ricerca() -> Ricerca:
    return RICERCA  # una per tutto il server, condivisa col gioco: una sola ricerca alla volta


def euro2(v: float) -> str:
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def mostra_semaforo(s: dati.Semaforo):
    st.markdown(f"<div class='semaforo'><b>{s.nome}</b><br><span style='color:{COLORI[s.colore]}'>●</span> "
                f"{s.frase}</div>", unsafe_allow_html=True)


profilo, nome_profilo = dati.carica_profilo()
errore_db = None
try:
    gare, ultima, (spesa, uso_modello), (decisioni_correnti, schede) = carica()
except DatabaseNonDisponibile as e:
    gare, ultima, spesa, uso_modello, errore_db = [], None, None, None, str(e)
    decisioni_correnti, schede = {}, {}
except Exception as e:  # il cruscotto non deve mai mostrare un traceback
    gare, ultima, spesa, uso_modello = [], None, None, None
    decisioni_correnti, schede = {}, {}
    errore_db = f"Errore nella lettura del database: {type(e).__name__}: {e}"

st.title("Gare d'appalto")
st.caption(f"Servizi di ingegneria e architettura · profilo: {profilo.nome} ({nome_profilo}) · {OGGI:%d/%m/%Y}")
if MODO_DEMO:
    st.markdown(f"<div style='background:#eef3fb;border-left:3px solid #4a76b8;padding:0.35rem 0.8rem;"
                f"font-size:0.9rem;margin-bottom:0.6rem'><b>{demo.BANNER}</b> · situazione al {OGGI:%d/%m/%Y} · "
                "avvisi TED pubblici, studio fittizio · nessuna chiamata ad API, TED o modello locale</div>",
                unsafe_allow_html=True)
if errore_db:
    st.error(errore_db)

principale, destra = st.columns([3, 1], gap="large")

# ---------------------------------------------------------------- pannello a destra: chiavi API

chiave, verificata = None, None
with destra:
    if MODO_DEMO:
        with st.container(border=True):
            st.markdown("##### Modalità demo")
            st.markdown("Dati di esempio caricati con `python -m gare.carica_demo` nello schema **demo** del "
                        "database. Chiavi API, impostazioni di spesa, ricerca su TED e giri automatici sono "
                        "disattivati: la demo non spende quota.")
            st.caption("Le decisioni prese qui restano nello schema demo; ricaricandolo si torna ai dati di partenza.")
    else:
        with st.container(border=True):
            st.markdown("##### Chiavi API")
            st.markdown("**Google Gemini**")
            chiave = segreti.leggi_chiave("gemini")
            verifica = st.session_state.get("verifica_gemini")  # (maschera, riuscita, messaggio, modelli)
            verificata = verifica[1] if verifica and chiave and verifica[0] == segreti.maschera(chiave.valore) else None
            if chiave:
                dove = "file del progetto (.cruscotto)" if chiave.origine == "file" else "variabile d'ambiente"
                st.markdown(f"Attuale: `{segreti.maschera(chiave.valore)}`  \n<small>{dove}</small>",
                            unsafe_allow_html=True)
            else:
                st.markdown("Nessuna chiave salvata.")

            def salva():
                try:
                    segreti.salva_chiave(st.session_state.get("nuova_chiave", ""), "gemini")
                    st.session_state["msg_chiave"] = ("ok", "Chiave salvata nel file del progetto.")
                    st.session_state.pop("verifica_gemini", None)
                except segreti.ChiaveNonValida as e:
                    st.session_state["msg_chiave"] = ("errore", str(e))
                except Exception as e:
                    st.session_state["msg_chiave"] = ("errore", f"Salvataggio non riuscito: {type(e).__name__}")

            # in un modulo: campo e pulsante arrivano insieme, poi il campo si svuota
            with st.form("chiave_gemini", clear_on_submit=True, border=False):
                st.text_input("Nuova chiave", type="password", key="nuova_chiave", placeholder="AIza…",
                              help="Si copia da Google AI Studio → Get API key")
                st.form_submit_button("Salva", on_click=salva, width="stretch", type="primary")
            c2, c3 = st.columns(2)
            if c2.button("Verifica", width="stretch", disabled=chiave is None):
                with st.spinner("Chiedo a Google l'elenco dei modelli…"):
                    ok, messaggio, modelli = segreti.verifica_gemini(chiave.valore)
                st.session_state["verifica_gemini"] = (segreti.maschera(chiave.valore), ok, messaggio, modelli)
                st.rerun()
            if c3.button("Elimina", width="stretch", disabled=chiave is None or chiave.origine != "file"):
                st.session_state["conferma_elimina"] = True
            if st.session_state.get("conferma_elimina"):
                st.warning("Eliminare la chiave dal file del progetto?")
                s1, s2 = st.columns(2)
                if s1.button("Sì, elimina", width="stretch"):
                    segreti.elimina_chiave("gemini")
                    st.session_state.pop("verifica_gemini", None)
                    st.session_state["msg_chiave"] = ("ok", "Chiave eliminata.")
                    st.session_state["conferma_elimina"] = False
                    st.rerun()
                if s2.button("Annulla", width="stretch"):
                    st.session_state["conferma_elimina"] = False
                    st.rerun()

            if msg := st.session_state.pop("msg_chiave", None):
                (st.success if msg[0] == "ok" else st.error)(msg[1])
            if verifica and verificata is not None:
                (st.success if verifica[1] else st.error)(verifica[2])
                if verifica[3]:
                    with st.expander("Modelli disponibili"):
                        st.code("\n".join(verifica[3]), language=None)
            st.caption("La chiave resta in CodeMVP/.cruscotto/segreti.json (escluso da git): si cancella con la "
                       "cartella del progetto. Mai nel codice, nei log o nel database. A schermo solo mascherata.")

            # scelta del modello: solo con una chiave valida, dall'elenco che restituisce Google
            if chiave is not None:
                disponibili = modelli_della_chiave(segreti.maschera(chiave.valore))
                imp_modello = impostazioni.carica()
                if disponibili:
                    attuale = imp_modello.modello_gemini
                    opzioni = disponibili if attuale in disponibili or not attuale else [attuale] + disponibili
                    gratuito = imp_modello.piano == "gratuito"
                    scelto = st.selectbox("Modello per le schede", opzioni,
                                          index=opzioni.index(attuale) if attuale in opzioni else 0,
                                          format_func=lambda m: m + (" — non disponibile col piano gratuito"
                                                                     if gratuito and dati.limiti_gratuiti(m).non_disponibile
                                                                     else ""),
                                          help="Modelli di testo Flash, Flash-Lite e Pro disponibili con questa chiave")
                    st.caption(dati.descrivi_prezzo(scelto)
                               + ("" if attuale in disponibili or not attuale else " · ⚠ il modello salvato non è più nell'elenco"))
                    if scelto != attuale and st.button("Usa questo modello", width="stretch"):
                        impostazioni.salva(replace(imp_modello, modello_gemini=scelto))
                        st.session_state["msg_chiave"] = ("ok", f"Modello impostato: {scelto}")
                        st.rerun()
                else:
                    st.caption("Elenco dei modelli non disponibile: premi «Verifica» per controllare la chiave.")

        with st.container(border=True):
            st.markdown("##### Spesa API")
            imp = impostazioni.carica()
            with st.form("impostazioni_spesa", border=False):
                piano = st.radio("Piano della chiave", ["gratuito", "pagamento"], horizontal=True,
                                 index=0 if imp.piano == "gratuito" else 1,
                                 format_func=lambda p: "Gratuito" if p == "gratuito" else "A pagamento",
                                 help="Col piano gratuito i documenti riservati non vanno mai alle API")
                st.caption("Tetti in euro (vuoto = nessun tetto). Avviso all'80%; oltre il 100% blocco, "
                           "ma col **piano gratuito i tetti avvisano, non bloccano**.")
                giorno = st.number_input("Tetto giornaliero (€)", min_value=0.0, value=imp.tetto_giorno_eur,
                                         step=0.5, format="%.2f", placeholder="nessun tetto")
                settimana = st.number_input("Tetto settimanale (€)", min_value=0.0, value=imp.tetto_settimana_eur,
                                            step=1.0, format="%.2f", placeholder="nessun tetto")
                mese = st.number_input("Tetto mensile (€)", min_value=0.0, value=imp.tetto_mese_eur,
                                       step=1.0, format="%.2f", placeholder="nessun tetto")
                cambio = st.number_input("Cambio USD → EUR", min_value=0.01, value=imp.cambio_usd_eur, step=0.01,
                                         format="%.4f")
                if imp.cambio_da_aggiornare:
                    st.caption("⚠ Cambio indicativo: da aggiornare")
                if st.form_submit_button("Salva", width="stretch", type="primary"):
                    try:
                        # il modello resta quello scelto nel pannello (se viene dal .env non lo si copia nel file)
                        modello = imp.modello_gemini if imp.origini.get("modello_gemini") == "impostazioni" else None
                        impostazioni.salva(replace(
                            imp, tetto_giorno_eur=giorno or None, tetto_settimana_eur=settimana or None,
                            tetto_mese_eur=mese or None, piano=piano, cambio_usd_eur=cambio, modello_gemini=modello))
                        st.session_state["msg_spesa"] = ("ok", "Impostazioni salvate.")
                        carica.clear()
                    except ValueError as e:
                        st.session_state["msg_spesa"] = ("errore", str(e))
                    st.rerun()
            if msg := st.session_state.pop("msg_spesa", None):
                (st.success if msg[0] == "ok" else st.error)(msg[1])
            st.caption("Salvate in .cruscotto/impostazioni.json, su questo PC; valgono prima del .env.")

# ---------------------------------------------------------------- area principale

home.apri_scheda_richiesta()  # pulsante del pannello di un agente: apre la scheda giusta
with principale:
    scheda_home, scheda_riepilogo, scheda_risultati, scheda_scadenze = st.tabs(
        list(home.SCHEDE), key=home.CHIAVE_SCHEDE, on_change="rerun")

scadenze = scad.costruisci(gare, decisioni_correnti, schede)
proroghe = scad.proroghe(gare, decisioni_correnti)
URGENZA = {"rossa": "#c62828", "ambra": "#b26a00", "normale": "", "passata": "#9e9e9e"}


# ---- home 3D (compiti 9 e 10): stati veri di reparti e agenti, riletti ogni 20 secondi senza ricaricare la scena
@st.fragment(run_every=20)
def mostra_home():
    try:
        gare_, ultima_, _, (decisioni_, schede_) = carica()
        coda, da = coda_schede(), dati_agenti()
    except Exception:  # database assente: stessi dati (vuoti) del resto della pagina
        gare_, ultima_, decisioni_, schede_, coda, da = gare, ultima, decisioni_correnti, schede, 0, dati.DatiAgenti()
    scadenze_ = scad.costruisci(gare_, decisioni_, schede_)
    if MODO_DEMO:  # nella demo niente giri né ricerche: nessun reparto "al lavoro"
        vivi = {}
    else:
        p = automazione.leggi_stato_pianificatore()
        giri_ = automazione.leggi_ultimi_giri()
        s = ricerca().stato()
        vivi = {"giri": giri_, "avviso_mattina": automazione.avviso_mattina(giri_),  # come il Riepilogo
                "giro_in_corso": p.in_corso if p.attivo else None, "ricerca_in_corso": bool(s and s.in_corso)}
    proroghe_ = scad.proroghe(gare_, decisioni_)
    from gare.studio.riassunto import riassunto as riassunto_studio
    studio_ = riassunto_studio(OGGI, impostazioni.carica().giorni_avviso_studio)   # compito 17: solo numeri
    from gare.redazione.prodotti import riassunto as riassunto_redazione
    redazione_ = riassunto_redazione(gare_, decisioni_, schede_)
    reparti = dati.stati_reparti(gare_, ultima_, decisioni_, schede_, scadenze_, OGGI, coda_schede=coda,
                                 proroghe=proroghe_, studio=studio_, redazione=redazione_, **vivi)
    stati = dati.stati_agenti(AGENTI, da, gare_, ultima_, decisioni_, schede_, scadenze_, OGGI, coda_schede=coda,
                              proroghe=proroghe_, esiti_requisiti=dati.conta_esiti_requisiti(schede_, OGGI),
                              studio=studio_, redazione=redazione_, **vivi)
    scelto = home.campus(reparti, stati, forza_2d=st.query_params.get("vetrina") == "2d")
    if scelto and (agente := per_chiave(scelto)):
        pannello_agente(agente, stati[scelto], apri_pagina=home.apri_scheda, chiudi=home.chiudi_pannello)
    st.caption(" · ".join(f"**{r.nome}**: {dati.NOMI_STATI[r.stato]}"
                          + (f" ({', '.join(r.etichette)})" if r.stato != "in_arrivo" else "") for r in reparti)
               + f" · aggiornato alle {datetime.now():%H:%M:%S}. Clic su un edificio per entrare nell'ufficio, "
               "clic su un agente per il suo pannello.")


with scheda_home:
    if scheda_home.open is not False:  # la scena 3D si disegna solo quando la Home è visibile
        mostra_home()

# ---- riepilogo
with scheda_riepilogo:
    st.markdown("##### Stato dei servizi")
    db, lm = semafori_lenti()
    colonne = st.columns(4)
    for colonna, s in zip(colonne, [db, lm, dati.Semaforo("Chiave Gemini", "giallo", "Non usata nella demo") if MODO_DEMO
                                           else dati.stato_chiave(chiave, verificata), dati.stato_profilo()]):
        with colonna:
            mostra_semaforo(s)

    # ---- esecuzione automatica (compito 7): pianificatore interno, nessuna modifica al sistema
    st.markdown("##### Esecuzione automatica")
    pianificatore = automazione.leggi_stato_pianificatore()
    giri = {} if MODO_DEMO else automazione.leggi_ultimi_giri()
    if MODO_DEMO:
        st.markdown("Nella demo i giri automatici (06:00 ricerca e schede, 22:00 schede) sono spenti.")
    elif (avviso := automazione.avviso_mattina(giri)):
        st.error(avviso, icon="⏰")
    if MODO_DEMO:
        stato_p = ""
    elif pianificatore.attivo:
        stato_p = (f"🟢 Pianificatore attivo · giro in corso: **{pianificatore.in_corso}**" if pianificatore.in_corso else
                   f"🟢 Pianificatore attivo · prossimo giro: **{pianificatore.prossimo}** "
                   f"{pianificatore.prossimo_alle:%d/%m %H:%M}" if pianificatore.prossimo_alle else "🟢 Pianificatore attivo")
    else:
        stato_p = ("🔴 Pianificatore non attivo: i giri automatici partono solo aprendo il gestionale con "
                   "`Avvia_gestionale.bat` (doppio clic) e restano attivi finché la sua finestra è aperta.")
    if stato_p:
        st.markdown(stato_p)
    c = st.columns(3) if not MODO_DEMO else []
    for colonna, nome_giro, ora in zip(c, ("mattina", "sera", "manuale"), ("06:00", "22:00", "Avvia ora")):
        with colonna:
            g_ = giri.get(nome_giro)
            righe = [f"**Giro {nome_giro}** ({ora})"]
            if g_ and g_.inizio:
                segno = "🟢" if g_.esito == "ok" else "🔴"
                righe.append(f"{segno} ultimo giro {g_.inizio:%d/%m %H:%M}, {g_.esito}"
                             + (f" ({', '.join(f'{k}: {v}' for k, v in g_.passi.items())})" if g_.esito != "ok" else ""))
                righe.append(f"<small>log: {Path(g_.log).name}</small>")
            else:
                righe.append("nessun giro registrato")
            st.markdown("  \n".join(righe), unsafe_allow_html=True)
    if not MODO_DEMO:
        pulsante_avvia_ora()

    st.divider()
    try:
        _raccolte = [] if MODO_DEMO else dati_agenti().raccolte
    except Exception:  # database assente: il resto del Riepilogo dice già perché
        _raccolte = []
    _g = giri.get("manuale") or giri.get("mattina")
    _ultimo = None
    if _g and "raccoglitore" in _g.passi:
        _ultimo = (f"Ultimo giro ({_g.giro}) {_g.inizio:%d/%m %H:%M}: "
                   + ("🟢 ok" if str(_g.passi["raccoglitore"]) == "0" else "🔴 errore, vedi il log"))
    mostra_raccoglitore(_raccolte, demo=MODO_DEMO, ultimo_passo=_ultimo)

    r = dati.riepiloga(gare, ultima, OGGI)
    st.divider()
    st.markdown("##### Ultima ricerca")
    if r.ultima is None:
        st.info("Nessuna ricerca ancora: usa «Cerca gare ora».")
    else:
        u = r.ultima
        c = st.columns(4)
        c[0].metric("Quando", f"{u.iniziata:%d/%m %H:%M}" if u.iniziata else "—")
        c[1].metric("Avvisi trovati", u.trovati if u.trovati is not None else "—")
        c[2].metric("Nuovi", u.nuovi if u.nuovi is not None else "—")
        c[3].metric("Rettifiche", u.rettifiche if u.rettifiche is not None else "—")
        if u.errore:
            st.error(f"La ricerca si è fermata con un errore: {u.errore}")
        elif u.finita is None:
            st.warning("La ricerca non risulta conclusa.")

    for p_ in proroghe:
        st.error(f"**{p_.testo}** · {p_.id_fonte} – {p_.titolo[:90]}", icon="📅")
    st.markdown("##### Le mie decisioni")
    conta = {k: sum(d.decisione == k for d in decisioni_correnti.values()) for k in decisioni.DECISIONI}
    prossima = scad.prossima(scadenze, OGGI)
    c = st.columns(4)
    c[0].metric("Partecipo", conta["partecipo"])
    c[1].metric("Da approfondire", conta["da_approfondire"])
    c[2].metric("Scartate", conta["scarto"])
    if prossima:
        c[3].metric("Prossima scadenza", f"{prossima.data:%d/%m}",
                    help=f"{scad.TIPI[prossima.tipo]} · {prossima.id_fonte} · tra {prossima.giorni(OGGI)} giorni")
        st.caption(f"Prossima: **{scad.TIPI[prossima.tipo]}** di {prossima.id_fonte} il {prossima.data:%d/%m/%Y}"
                   f"{' ore ' + prossima.ora if prossima.ora else ''} (tra {prossima.giorni(OGGI)} giorni)")
    else:
        c[3].metric("Prossima scadenza", "—")

    st.markdown("##### Gare")
    c = st.columns(4)
    c[0].metric("Passano il filtro", r.passano, help=f"su {r.totale} bandi in archivio")
    c[1].metric("Pertinenti per il modello", r.pertinenti)
    c[2].metric("Da valutare", r.da_valutare, help="LM Studio spento o risposta non valida: si riprovano alla prossima ricerca")
    c[3].metric("Scadono entro 7 giorni", r.scadono_7_giorni)

    st.markdown("##### Spesa API")
    if spesa is None:
        st.markdown("Non disponibile senza database.")
    elif MODO_DEMO:
        with connetti() as conn_:
            tot = dati.leggi_totale_chiamate(conn_)
        migliaia = lambda n: f"{n:,}".replace(",", ".")  # noqa: E731
        st.markdown(f"Le schede e le sintesi della demo sono costate **{tot['chiamate']} chiamate** a Gemini "
                    f"({migliaia(tot['token_ingresso'])} token in ingresso, {migliaia(tot['token_uscita'])} in "
                    f"uscita) su {tot['gare']} gare: costo reale **0 €** col piano gratuito, costo equivalente a "
                    f"pagamento {euro2(tot['costo_eur'])}.")
    else:
        if spesa.piano == "gratuito":
            st.caption("Piano **gratuito**: costo reale 0 €. Qui sotto il costo *equivalente* se fosse a pagamento "
                       "(prezzi_modelli.toml). **Piano gratuito: i tetti avvisano, non bloccano.**")
        else:
            st.caption("Piano **a pagamento**: costo stimato con prezzi_modelli.toml.")
        c = st.columns(3)
        for colonna, periodo, nome in zip(c, ("giorno", "settimana", "mese"), ("Oggi", "Settimana", "Mese")):
            with colonna:
                speso, tetto = spesa.spese_eur.get(periodo, 0.0), spesa.tetti.get(periodo)
                if tetto:
                    stato = spesa.stato(periodo)
                    st.progress(min(spesa.quota(periodo), 1.0), text=f"{nome}: {euro2(speso)} su {euro2(tetto)}")
                    if stato == "superato" and spesa.piano == "gratuito":
                        st.warning("Tetto superato: solo avviso (piano gratuito, costo reale 0 €)", icon="⚠️")
                    elif stato == "superato":
                        st.error("Tetto raggiunto: nuove chiamate bloccate", icon="⛔")
                    elif stato == "oltre l'80%":
                        st.warning("Oltre l'80% del tetto", icon="⚠️")
                else:
                    st.markdown(f"**{nome}:** {euro2(speso)}  \n<small>nessun tetto</small>", unsafe_allow_html=True)
        u = spesa.uso_giorno
        st.caption(f"Uso di oggi (tutti i modelli): {u['chiamate']} chiamate, {u['token_ingresso']:,} token in "
                   f"ingresso, {u['token_uscita']:,} in uscita".replace(",", "."))

        modello = impostazioni.carica().modello_gemini
        if modello and spesa.piano == "gratuito":
            limiti = dati.limiti_gratuiti(modello)
            st.markdown(f"###### Limiti del piano gratuito · {modello}")
            if limiti.non_disponibile:
                st.error("Modello non disponibile col piano gratuito (limiti 0): sceglierne un altro.", icon="⛔")
            elif uso_modello is not None:
                if dati.limite_google_recente(uso_modello, datetime.now(FUSO)):
                    st.error("Limite di Google raggiunto (risposta 429 nell'ultima ora): aspetta e riprova.", icon="⛔")
                c = st.columns(3)
                for colonna, k in zip(c, dati.contatori_limiti(uso_modello, limiti)):
                    with colonna:
                        if k.limite:
                            st.progress(min(k.quota, 1.0), text=f"{k.nome}: {k.usato:,} / {k.limite:,}".replace(",", "."))
                            if k.stato in ("raggiunto", "oltre l'80%"):
                                st.warning("Limite raggiunto" if k.stato == "raggiunto" else "Oltre l'80% del limite",
                                           icon="⚠️")
                        else:
                            st.markdown(f"**{k.nome}:** {k.usato:,}  \n<small>limite non verificato</small>".replace(",", "."),
                                        unsafe_allow_html=True)
            fonte = f"verificati il {limiti.verificato}" if limiti.noti else "non verificati"
            st.caption(f"Limiti da prezzi_modelli.toml ({fonte}). Contatori calcolati dalle chiamate registrate "
                       "da questo programma · [controllali su AI Studio](https://aistudio.google.com/rate-limit)")

    st.divider()
    st.markdown("##### Cerca gare ora")
    st.caption("La stessa ricerca di `cerca --salva --valuta`: TED, filtro, valutazione rapida con LM Studio."
               + (" **Disattivata nella demo.**" if MODO_DEMO else ""))
    giorni = st.number_input("Giorni da controllare", min_value=1, max_value=90, value=7, step=1, disabled=MODO_DEMO)
    in_corso = (s := ricerca().stato()) is not None and s.in_corso
    if st.button("Cerca gare ora", type="primary", disabled=in_corso or MODO_DEMO):
        ricerca().avvia(int(giorni))
        st.session_state["ricerca_avviata"] = True
        st.rerun()

    @st.fragment(run_every=2)
    def avanzamento():
        s = ricerca().stato()
        if s is None or not st.session_state.get("ricerca_avviata"):
            return
        if s.in_corso:
            st.info("Ricerca in corso… puoi continuare a usare la pagina.")
        elif s.riuscita:
            st.success("Ricerca conclusa: risultati aggiornati.")
        else:
            st.error(f"Ricerca non riuscita (codice {s.codice_uscita}). Dettagli qui sotto.")
        if s.ultime_righe:
            st.code("\n".join(s.ultime_righe), language=None)
        if not s.in_corso and not st.session_state.get("ricerca_mostrata"):
            st.session_state["ricerca_mostrata"] = True
            carica.clear()
            semafori_lenti.clear()
            st.rerun(scope="app")
        if s.in_corso:
            st.session_state["ricerca_mostrata"] = False

    avanzamento()

# ---- risultati
with scheda_risultati:
    f = st.columns([1.3, 1.5, 1.5, 1.1, 1.2])
    mostra = f[0].radio("Mostra", ["Solo quelle che passano", "Tutte"], label_visibility="visible")
    giudizi = f[1].multiselect("Giudizio del modello", ["pertinente", "non pertinente", "da valutare", "—"],
                                 placeholder="Tutti")
    regioni = f[2].multiselect("Regione", sorted({x for g in gare for x in g.regioni_effettive[0]}), placeholder="Tutte")
    scadenza = f[3].selectbox("Scadenza", ["Qualsiasi", "Entro 7 giorni", "Entro 14 giorni", "Entro 30 giorni"])
    scadute = f[4].checkbox("Anche scadute")
    nascondi_sede = f[4].checkbox("Nascondi sede fuori zona",
                                  help="Gare con il solo luogo «Italia» e la stazione appaltante fuori dalle regioni del profilo")
    criteri = dati.Criteri(solo_passano=mostra.startswith("Solo"), giudizi=giudizi, regioni=regioni,
                           entro_giorni=None if scadenza == "Qualsiasi" else int(scadenza.split()[1]),
                           nascondi_scadute=not scadute, nascondi_sede_fuori_zona=nascondi_sede)
    elenco = dati.filtra_gare(gare, criteri, OGGI)

    def importo(g: dati.Gara) -> str:
        if len(g.importi_lotti) <= 1:
            return euro(sum(g.importi_lotti) if g.importi_lotti else None)
        in_fascia = g.lotti_in_fascia(profilo)
        return f"{len(g.importi_lotti)} lotti, {len(in_fascia)} in fascia"

    tabella = pd.DataFrame([{
        "Scadenza": g.scadenza, "Giorni": g.giorni_mancanti(OGGI), "Filtro": "✔" if g.passa else "✘",
        "Modello": g.giudizio,
        "Decisione": decisioni_correnti[g.id_procedura].etichetta if g.id_procedura in decisioni_correnti else "",
        "Titolo": g.titolo, "Stazione appaltante": g.stazione_appaltante,
        "Regione": g.regione_in_tabella, "Importo": importo(g), "Avviso": g.id_fonte,
    } for g in elenco])
    st.caption(f"{len(elenco)} gare · clic su una riga per il dettaglio")
    if tabella.empty:
        st.info("Nessuna gara con questi filtri.")
        selezione = []
    else:
        stile = tabella.style.map(lambda v: "color: #b26a00; font-weight: 600" if str(v).startswith("⚠") else "",
                                  subset=["Regione"])
        evento = st.dataframe(
            stile, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
            key="tabella_gare",
            column_config={
                "Scadenza": st.column_config.DateColumn(format="DD/MM/YYYY", width="small"),
                "Giorni": st.column_config.NumberColumn(width="small"),
                "Filtro": st.column_config.TextColumn(width="small"),
                "Titolo": st.column_config.TextColumn(width="large"),
            })
        selezione = evento.selection.rows

    if selezione:
        g = elenco[selezione[0]]
        st.divider()
        st.markdown(f"#### {g.titolo[:160]}")
        st.caption(f"{g.stazione_appaltante}{' (' + g.citta_stazione + ')' if g.citta_stazione else ''} · avviso {g.id_fonte}")
        d1, d2 = st.columns([3, 2], gap="large")
        with d1:
            if g.triage_stato == "valutato":
                testo = "Pertinente" if g.pertinente else "Non pertinente"
                st.markdown(f"**Modello:** {testo} (confidenza {g.confidenza}) — {g.motivo_modello}")
            elif g.passa:
                st.markdown(f"**Modello:** da valutare{' — ' + g.errore_triage if g.errore_triage else ''}")
            if g.passa is False:
                st.markdown("**Scartata dal filtro:** " + "; ".join(g.motivi_scarto))
            regioni, origine = g.regioni_effettive
            if origine == "esecuzione":
                st.markdown(f"**Regione:** {', '.join(regioni)} (luogo di esecuzione)")
            elif origine == "sede":
                st.markdown(f"**Regione:** {', '.join(regioni)}, dalla sede della stazione appaltante: l'avviso indica "
                            "solo «Italia» come luogo di esecuzione")
            else:
                st.markdown("**Regione:** non indicata: verificare sul disciplinare (il filtro non l'ha scartata)")
            for avviso in g.avvisi_filtro:
                st.warning(avviso, icon="⚠️")
            giorni_mancanti = g.giorni_mancanti(OGGI)
            st.markdown(f"**Scadenza:** {g.scadenza:%d/%m/%Y} ({giorni_mancanti} giorni)" if g.scadenza
                        else "**Scadenza:** non indicata nell'avviso: verificarla sul disciplinare")
            if g.importi_lotti:
                fascia = g.lotti_in_fascia(profilo)
                righe = [f"- Lotto {i}: {euro(v)}{'  ← in fascia' if v in fascia else ''}"
                         for i, v in enumerate(g.importi_lotti, start=1)]
                st.markdown("**Importi per lotto** (fascia del profilo: "
                            f"{euro(profilo.importo_min)} – {euro(profilo.importo_max)})\n" + "\n".join(righe))
            dati_scheda = schede.get(g.id_procedura)
            st.markdown("**Scheda del disciplinare**")
            if dati_scheda is None:
                st.caption("Nessuna scheda: si crea caricando il PDF con `python -m gare.scheda`.")
            else:
                evidenza, altri = dati.avvisi_scheda(dati_scheda)
                for a in evidenza:  # il sistema sa quando non sa: in evidenza
                    st.error(f"**{a}**", icon="⚠️")
                k = dati_scheda.get("calcoli") or {}
                if dati_scheda.get("qualita") == "ridotta":
                    st.warning("**Scheda di qualità ridotta (modello di ripiego): verificare i dati per lotto.**",
                               icon="⚠️")
                    if not MODO_DEMO and st.button("Rifai con il modello principale", key=f"rifai_{g.id_procedura}",
                                                   width="stretch"):
                        from gare.coda_schede import rimetti_in_coda
                        from gare.db_schede import ArchivioSchede
                        with connetti() as conn:
                            st.session_state["msg_coda"] = rimetti_in_coda(ArchivioSchede(conn), g.id_fonte)
                    if msg := st.session_state.pop("msg_coda", None):
                        st.info(f"{msg}. La coda la elabora `python -m gare.coda_schede` (Flash con attese lunghe).")
                st.caption(f"{dati_scheda['modello']} · prompt {dati_scheda['versione_prompt']} · "
                           f"citazioni non verificate: {dati_scheda['non_verificate']}"
                           + (" · fatta su una versione precedente dell'avviso"
                              if dati_scheda["bando_id"] != g.id else ""))
                righe_scheda = [f"- Base di gara del servizio: {euro(k.get('totale_servizio'))}"]
                if k.get("totale_voci_accessorie"):
                    righe_scheda.append(f"- Voci accessorie: {euro(k['totale_voci_accessorie'])} · totale "
                                        f"{euro(k.get('totale_con_accessorie'))}")
                righe_scheda.append(f"- Lavori: {euro(k.get('totale_lavori'))}")
                for f_ in k.get("fatturato_per_lotto") or []:
                    righe_scheda.append(f"- Fatturato richiesto{' lotto ' + f_['lotto'] if f_.get('lotto') else ''}: "
                                        f"{euro(f_.get('importo'))}")
                st.markdown("\n".join(righe_scheda))
                if altri:
                    with st.expander(f"Da verificare ({len(altri)})"):
                        st.markdown("\n".join(f"- {a}" for a in altri))
                riquadro_requisiti(dati_scheda, OGGI)

            # ---- decisione della persona (componente testato: gare/modulo_decisione.py)
            storia = leggi_storico(g.id_procedura)  # lettura fresca: "Attuale" giusto subito dopo il salvataggio

            def registra_decisione(d):
                with connetti() as conn:
                    decisioni.registra(conn, d)

            def dopo_salvataggio():
                carica.clear()

            modulo_decisione(fonte="TED", id_procedura=g.id_procedura, bando_id=g.id, id_fonte=g.id_fonte,
                             descrizione_gara=f"{g.stazione_appaltante} – {g.titolo}", scadenza=g.scadenza,
                             attuale=storia[0] if storia else None, registra=registra_decisione,
                             dopo_salvataggio=dopo_salvataggio)
            if storia:
                with st.expander(f"Storico delle decisioni ({len(storia)})"):
                    for d_ in storia:
                        st.markdown(f"- {d_.creato.astimezone():%d/%m/%Y %H:%M} · **{d_.etichetta}** · {d_.chi}"
                                    + (f" — {d_.nota}" if d_.nota else ""))
        with d2:
            st.link_button("Apri l'avviso su TED", g.url_avviso, width="stretch")
            for i, url in enumerate(g.url_documenti[:5], start=1):
                st.link_button(f"Documenti di gara{f' ({i})' if len(g.url_documenti) > 1 else ''}", url,
                               width="stretch")
            if g.rettifica_di or len(v := versioni(g.id_procedura)) > 1:
                st.markdown("**Versioni dell'avviso**")
                elenco_versioni = versioni(g.id_procedura)
                scaricati = {x.id_fonte for x in elenco_versioni}
                for x in elenco_versioni:
                    etichetta = dati.etichetta_versione(x, scaricati)
                    st.markdown(f"- {x.id_fonte} del {x.data_pubblicazione:%d/%m/%Y}"
                                f"{', scade ' + format(x.scadenza, '%d/%m/%Y') if x.scadenza else ''} — {etichetta}"
                                if x.data_pubblicazione else f"- {x.id_fonte} — {etichetta}")

# ---- scadenziario
with scheda_scadenze:
    st.caption("Gare in **Partecipo** e **Da approfondire**: chiarimenti, sopralluogo e offerta. Date dalla scheda del "
               "disciplinare se c'è, altrimenti dalla scadenza TED. Rosso: meno di 3 giorni · ambra: meno di 7.")
    for p_ in proroghe:
        st.error(f"**{p_.testo}** · {p_.id_fonte} – {p_.titolo[:90]}", icon="📅")
    anche_passate = st.checkbox("Mostra anche le scadenze passate")
    righe_sc = scad.visibili(scadenze, OGGI, anche_passate)
    if not righe_sc:
        st.info("Nessuna scadenza: decidi «Partecipo» o «Da approfondire» su una gara, dalla scheda Risultati.")
    else:
        tab_sc = pd.DataFrame([{
            "Data": s.data, "Ora": s.ora or "", "Giorni": s.giorni(OGGI), "Tipo": scad.TIPI[s.tipo],
            "Gara": s.titolo, "Avviso": s.id_fonte, "Decisione": decisioni.DECISIONI[s.decisione], "Fonte": s.origine,
            "_urgenza": s.urgenza(OGGI)} for s in righe_sc])
        colori = tab_sc.pop("_urgenza")
        stile_sc = tab_sc.style.apply(
            lambda riga: [f"color: {URGENZA[colori[riga.name]]}; font-weight: 600"
                          if URGENZA[colori[riga.name]] and c in ("Data", "Giorni", "Tipo") else "" for c in riga.index],
            axis=1)
        st.dataframe(stile_sc, hide_index=True, width="stretch", column_config={
            "Data": st.column_config.DateColumn(format="DD/MM/YYYY", width="small"),
            "Giorni": st.column_config.NumberColumn(width="small"),
            "Gara": st.column_config.TextColumn(width="large")})

with principale:
    if st.button("Aggiorna dal database", help="Rilegge i dati (si aggiornano anche da soli ogni 2 minuti)"):
        carica.clear()
        semafori_lenti.clear()
        st.rerun()
