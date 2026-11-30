"""Cruscotto delle gare (Streamlit, solo in locale, senza login).

Avvio:  .venv\\Scripts\\python -m streamlit run cruscotto.py --server.address localhost --server.port 8501
La pagina chiama soltanto i moduli di gare/ (cruscotto_dati, segreti, ricerca_fondo): lì c'è la logica, testata.
"""
from datetime import date

import pandas as pd
import streamlit as st

from gare import cruscotto_dati as dati
from gare import impostazioni, segreti
from gare.cerca import euro
from gare.db import DatabaseNonDisponibile, connetti
from gare.ricerca_fondo import Ricerca
from gare.triage import Configurazione

st.set_page_config(page_title="Gare – cruscotto", layout="wide")
st.markdown("""<style>
.block-container {padding-top: 2rem;}
div[data-testid="stMetricValue"] {font-size: 1.6rem;}
.semaforo {font-size: 0.92rem; line-height: 1.35;}
</style>""", unsafe_allow_html=True)

COLORI = {"verde": "#2e7d32", "giallo": "#b28704", "rosso": "#c62828"}
OGGI = date.today()


# ---------------------------------------------------------------- dati (con cache breve)

@st.cache_resource(ttl=120, show_spinner="Leggo il database…")  # niente pickle: regge le ricariche del codice
def carica():
    with connetti() as conn:
        return dati.leggi_gare(conn), dati.leggi_ultima_ricerca(conn), dati.leggi_spesa(conn, impostazioni.carica())


@st.cache_resource(ttl=60, show_spinner=False)
def semafori_lenti():
    config = Configurazione.da_env()
    return dati.stato_database(connetti), dati.stato_lm_studio(config.url, config.modello)


@st.cache_resource(ttl=300, show_spinner=False)
def versioni(id_procedura: str):
    with connetti() as conn:
        return dati.leggi_versioni(conn, id_procedura)


@st.cache_resource
def ricerca() -> Ricerca:
    return Ricerca()  # una per tutto il server: una sola ricerca alla volta


def modello_gemini() -> str:
    import os

    return os.getenv("GEMINI_MODEL", "").strip()


def euro2(v: float) -> str:
    return f"{v:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def mostra_semaforo(s: dati.Semaforo):
    st.markdown(f"<div class='semaforo'><b>{s.nome}</b><br><span style='color:{COLORI[s.colore]}'>●</span> "
                f"{s.frase}</div>", unsafe_allow_html=True)


profilo, nome_profilo = dati.carica_profilo()
errore_db = None
try:
    gare, ultima, spesa = carica()
except DatabaseNonDisponibile as e:
    gare, ultima, spesa, errore_db = [], None, None, str(e)
except Exception as e:  # il cruscotto non deve mai mostrare un traceback
    gare, ultima, spesa, errore_db = [], None, None, f"Errore nella lettura del database: {type(e).__name__}: {e}"

st.title("Gare d'appalto")
st.caption(f"Servizi di ingegneria e architettura · profilo: {profilo.nome} ({nome_profilo}) · {OGGI:%d/%m/%Y}")
if errore_db:
    st.error(errore_db)

principale, destra = st.columns([3, 1], gap="large")

# ---------------------------------------------------------------- pannello a destra: chiavi API

with destra:
    with st.container(border=True):
        st.markdown("##### Chiavi API")
        st.markdown("**Google Gemini**")
        chiave = segreti.leggi_chiave("gemini")
        verifica = st.session_state.get("verifica_gemini")  # (maschera, riuscita, messaggio, modelli)
        verificata = verifica[1] if verifica and chiave and verifica[0] == segreti.maschera(chiave.valore) else None
        if chiave:
            dove = "Gestore credenziali di Windows" if chiave.origine == "keyring" else "variabile d'ambiente"
            st.markdown(f"Attuale: `{segreti.maschera(chiave.valore)}`  \n<small>{dove}</small>",
                        unsafe_allow_html=True)
        else:
            st.markdown("Nessuna chiave salvata.")

        def salva():
            try:
                segreti.salva_chiave(st.session_state.get("nuova_chiave", ""), "gemini")
                st.session_state["msg_chiave"] = ("ok", "Chiave salvata nel Gestore credenziali di Windows.")
                st.session_state.pop("verifica_gemini", None)
            except segreti.ChiaveNonValida as e:
                st.session_state["msg_chiave"] = ("errore", str(e))
            except Exception as e:
                st.session_state["msg_chiave"] = ("errore", f"Salvataggio non riuscito: {type(e).__name__}")

        # in un modulo: campo e pulsante arrivano insieme, poi il campo si svuota
        with st.form("chiave_gemini", clear_on_submit=True, border=False):
            st.text_input("Nuova chiave", type="password", key="nuova_chiave", placeholder="AIza…",
                          help="Si copia da Google AI Studio → Get API key")
            st.form_submit_button("Salva", on_click=salva, use_container_width=True, type="primary")
        c2, c3 = st.columns(2)
        if c2.button("Verifica", use_container_width=True, disabled=chiave is None):
            with st.spinner("Chiedo a Google l'elenco dei modelli…"):
                ok, messaggio, modelli = segreti.verifica_gemini(chiave.valore)
            st.session_state["verifica_gemini"] = (segreti.maschera(chiave.valore), ok, messaggio, modelli)
            st.rerun()
        if c3.button("Elimina", use_container_width=True, disabled=chiave is None or chiave.origine != "keyring"):
            st.session_state["conferma_elimina"] = True
        if st.session_state.get("conferma_elimina"):
            st.warning("Eliminare la chiave dal Gestore credenziali?")
            s1, s2 = st.columns(2)
            if s1.button("Sì, elimina", use_container_width=True):
                segreti.elimina_chiave("gemini")
                st.session_state.pop("verifica_gemini", None)
                st.session_state["msg_chiave"] = ("ok", "Chiave eliminata.")
                st.session_state["conferma_elimina"] = False
                st.rerun()
            if s2.button("Annulla", use_container_width=True):
                st.session_state["conferma_elimina"] = False
                st.rerun()

        if msg := st.session_state.pop("msg_chiave", None):
            (st.success if msg[0] == "ok" else st.error)(msg[1])
        if verifica and verificata is not None:
            (st.success if verifica[1] else st.error)(verifica[2])
            if verifica[3]:
                with st.expander("Modelli disponibili"):
                    st.code("\n".join(verifica[3]), language=None)
        st.caption("La chiave resta nel Gestore credenziali di Windows di questo PC: non va in file, "
                   "nel codice o nel database. A schermo solo mascherata.")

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
            if st.form_submit_button("Salva", use_container_width=True, type="primary"):
                try:
                    impostazioni.salva(impostazioni.Impostazioni(
                        tetto_giorno_eur=giorno or None, tetto_settimana_eur=settimana or None,
                        tetto_mese_eur=mese or None, piano=piano, cambio_usd_eur=cambio))
                    st.session_state["msg_spesa"] = ("ok", "Impostazioni salvate.")
                    carica.clear()
                except ValueError as e:
                    st.session_state["msg_spesa"] = ("errore", str(e))
                st.rerun()
        if msg := st.session_state.pop("msg_spesa", None):
            (st.success if msg[0] == "ok" else st.error)(msg[1])
        st.caption("Salvate in .cruscotto/impostazioni.json, su questo PC; valgono prima del .env.")

# ---------------------------------------------------------------- area principale

with principale:
    scheda_riepilogo, scheda_risultati = st.tabs(["Riepilogo", "Risultati"])

# ---- riepilogo
with scheda_riepilogo:
    st.markdown("##### Stato dei servizi")
    db, lm = semafori_lenti()
    colonne = st.columns(4)
    for colonna, s in zip(colonne, [db, lm, dati.stato_chiave(chiave, verificata), dati.stato_profilo()]):
        with colonna:
            mostra_semaforo(s)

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

    st.markdown("##### Gare")
    c = st.columns(4)
    c[0].metric("Passano il filtro", r.passano, help=f"su {r.totale} bandi in archivio")
    c[1].metric("Pertinenti per il modello", r.pertinenti)
    c[2].metric("Da valutare", r.da_valutare, help="LM Studio spento o risposta non valida: si riprovano alla prossima ricerca")
    c[3].metric("Scadono entro 7 giorni", r.scadono_7_giorni)

    st.markdown("##### Spesa API")
    if spesa is None:
        st.markdown("Non disponibile senza database.")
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
        limiti = dati.limiti_gratuiti(modello_gemini())
        testo_limiti = "limiti del piano gratuito: non verificati"
        if limiti and limiti.verificato:
            parti = [f"{v} {n}" for n, v in (("richieste/min", limiti.richieste_al_minuto),
                                              ("richieste/giorno", limiti.richieste_al_giorno),
                                              ("token/min", limiti.token_al_minuto)) if v]
            testo_limiti = f"limiti del piano gratuito: {', '.join(parti)} (verificati il {limiti.verificato})"
        st.caption(f"Uso di oggi: {u['chiamate']} chiamate, {u['token_ingresso']:,} token in ingresso, "
                   f"{u['token_uscita']:,} in uscita · {testo_limiti}".replace(",", "."))

    st.divider()
    st.markdown("##### Cerca gare ora")
    st.caption("La stessa ricerca di `cerca --salva --valuta`: TED, filtro, valutazione rapida con LM Studio.")
    giorni = st.number_input("Giorni da controllare", min_value=1, max_value=90, value=7, step=1)
    in_corso = (s := ricerca().stato()) is not None and s.in_corso
    if st.button("Cerca gare ora", type="primary", disabled=in_corso):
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
        "Modello": g.giudizio, "Titolo": g.titolo, "Stazione appaltante": g.stazione_appaltante,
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
            stile, hide_index=True, use_container_width=True, on_select="rerun", selection_mode="single-row",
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
            for avviso in g.avvisi_filtro:
                st.warning(avviso, icon="⚠️")
            else:
                st.markdown("**Regione:** non indicata: verificare sul disciplinare (il filtro non l'ha scartata)")
            giorni_mancanti = g.giorni_mancanti(OGGI)
            st.markdown(f"**Scadenza:** {g.scadenza:%d/%m/%Y} ({giorni_mancanti} giorni)" if g.scadenza
                        else "**Scadenza:** non indicata nell'avviso: verificarla sul disciplinare")
            if g.importi_lotti:
                fascia = g.lotti_in_fascia(profilo)
                righe = [f"- Lotto {i}: {euro(v)}{'  ← in fascia' if v in fascia else ''}"
                         for i, v in enumerate(g.importi_lotti, start=1)]
                st.markdown("**Importi per lotto** (fascia del profilo: "
                            f"{euro(profilo.importo_min)} – {euro(profilo.importo_max)})\n" + "\n".join(righe))
            st.info("La scheda del disciplinare comparirà qui quando il compito 3 sarà concluso.")
        with d2:
            st.link_button("Apri l'avviso su TED", g.url_avviso, use_container_width=True)
            for i, url in enumerate(g.url_documenti[:5], start=1):
                st.link_button(f"Documenti di gara{f' ({i})' if len(g.url_documenti) > 1 else ''}", url,
                               use_container_width=True)
            if g.rettifica_di or len(v := versioni(g.id_procedura)) > 1:
                st.markdown("**Versioni dell'avviso**")
                elenco_versioni = versioni(g.id_procedura)
                scaricati = {x.id_fonte for x in elenco_versioni}
                for x in elenco_versioni:
                    etichetta = dati.etichetta_versione(x, scaricati)
                    st.markdown(f"- {x.id_fonte} del {x.data_pubblicazione:%d/%m/%Y}"
                                f"{', scade ' + format(x.scadenza, '%d/%m/%Y') if x.scadenza else ''} — {etichetta}"
                                if x.data_pubblicazione else f"- {x.id_fonte} — {etichetta}")

with principale:
    if st.button("Aggiorna dal database", help="Rilegge i dati (si aggiornano anche da soli ogni 2 minuti)"):
        carica.clear()
        semafori_lenti.clear()
        st.rerun()
